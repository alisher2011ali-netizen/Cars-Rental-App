import asyncio
import logging
import platform
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

import httpx
from core.config import config, normalize_image_path
from core.models import (
    Car,
    Image,
    ImageType,
    Payment,
    PaymentType,
    Rental,
    Tenant,
    engine,
    init_db,
    session_factory,
)
from parsing.parser import process_sber_pdf
from PIL import Image as PILImage
from PIL import ImageOps
from services.localization import localization
from sqlalchemy import delete, select

IMAGE_SUBDIRS: dict[str, str] = {
    "car_photo": "cars/photos",
    "car_doc": "cars/docs",
    "tenant_avatar": "tenants/avatars",
    "tenant_doc": "tenant/docs",
}

logger = logging.getLogger(__name__)


class Connector:
    """Coordinate database persistence, file management, and external data parsing."""

    def __init__(self) -> None:
        pass

    def _process_and_save(
        self, src_path: str, dst_path: str, max_size: int = 1600, quality: int = 82
    ) -> None:
        Path(dst_path).parent.mkdir(parents=True, exist_ok=True)

        with PILImage.open(src_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            img.thumbnail((max_size, max_size), PILImage.Resampling.LANCZOS)
            img.save(dst_path, format="JPEG", quality=quality, optimize=True)

    async def save_image(
        self,
        image_path: str,
        object_id: int,
        img_type: ImageType,
    ) -> str:
        """Настоящий неблокирующий асинхронный метод для Flet."""
        try:
            if img_type not in IMAGE_SUBDIRS:
                logger.warning(f"Unknown image type '{img_type}', saving under 'other'.")
            subdir = IMAGE_SUBDIRS.get(img_type, "other")

            unique = uuid.uuid4().hex[:8]
            file_name = f"{object_id}_{unique}.jpg"
            rel_path = (Path("images") / subdir / file_name).as_posix()
            dst_path = str(Path(config.app_data_path) / "images" / subdir / file_name)

            await asyncio.to_thread(self._process_and_save, image_path, dst_path)
            with session_factory() as db:
                new_image = Image(
                    type=img_type,
                    object_id=object_id,
                    path=rel_path,
                )
                db.add(new_image)
                db.commit()
                db.refresh(new_image)
        except Exception:
            logger.exception(
                f"An error occurred while saving the image for {img_type} {object_id} from '{image_path}'."
            )
            return ""

        logger.info(f"New IMAGE created. ID: {new_image.id} type={img_type}")
        return dst_path

    def save_statement(self, file_path: str) -> bool:
        """Parse an external bank PDF statement and persist new transactions, skipping duplicates."""
        try:
            data = process_sber_pdf(file_path)
            with session_factory() as db:
                existing_codes = set(
                    db.scalars(
                        select(Payment.authorisation_code).where(
                            Payment.authorisation_code.is_not(None)
                        )
                    ).all()
                )
                added_count = 0
                skipped_count = 0

                for payment in data:
                    raw_code = payment.get("authorisation_code")
                    code: int | None = None
                    if raw_code not in (None, ""):
                        try:
                            code = int(raw_code)
                        except (TypeError, ValueError):
                            logger.warning(
                                f"Invalid authorisation_code '{raw_code}' in statement '{file_path}'."
                            )
                            code = None

                    if code is not None and code in existing_codes:
                        skipped_count += 1
                        continue

                    # Infer transaction direction based on sign since raw statements combine both flows
                    payment["type"] = (
                        PaymentType.income
                        if payment["value_account_currency"] >= 0
                        else PaymentType.expense
                    )
                    payment["amount"] = payment["value_account_currency"]

                    new_payment = Payment(is_parsed=True, **payment)
                    db.add(new_payment)
                    if code is not None:
                        existing_codes.add(code)
                    added_count += 1
                db.commit()
            logger.info(
                f"Statement '{file_path}' parsed successfully: {added_count} imported, {skipped_count} duplicates skipped."
            )
            return True

        except Exception:
            logger.exception(
                f"An error when trying to parse statement. File: {file_path}"
            )
            return False

    async def send_report(
        self,
        comment: str = "",
        url: str | None = None,
    ) -> tuple[bool, str]:
        """Upload the application log file and optional user comment to the report server."""
        target_url = (url or config.report_url).strip()
        if not target_url:
            logger.warning("Cannot send report: report_url is not configured.")
            return False, localization.server_url_not_configured

        log_path = Path(config.app_data_path) / "logs" / "app.log"
        if log_path.exists():
            log_bytes = await asyncio.to_thread(log_path.read_bytes)
        else:
            logger.warning(f"Log file not found at '{log_path}', sending empty report.")
            log_bytes = b"(app.log not found)\n"

        form_data = {
            "comment": comment.strip(),
            "platform": platform.system(),
            "app_version": config.app_version,
        }
        files = {
            "file": ("app.log", log_bytes, "text/plain"),
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    target_url,
                    data=form_data,
                    files=files,
                )

            if 200 <= response.status_code < 300:
                logger.info(
                    f"Diagnostic report sent successfully to '{target_url}' (bytes={len(log_bytes)})."
                )
                return True, ""

            logger.warning(
                f"Report upload failed with status {response.status_code}: {response.text[:200]}"
            )
            return False, localization.server_error.format(
                status_code=response.status_code
            )
        except Exception:
            logger.exception(f"Failed to send diagnostic report to '{target_url}'.")
            return False, localization.server_connection_failed

    @staticmethod
    def _normalize_db_image_paths(conn: sqlite3.Connection) -> int:
        """Rewrite legacy absolute image paths in the SQLite images table to relative POSIX paths."""
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='images'"
        ).fetchone()
        if not has_table:
            return 0
        rows = conn.execute("SELECT id, path FROM images").fetchall()
        updates = [
            (normalize_image_path(path), img_id)
            for img_id, path in rows
            if path and normalize_image_path(path) != path
        ]
        if updates:
            conn.executemany("UPDATE images SET path = ? WHERE id = ?", updates)
            conn.commit()
        return len(updates)

    def _build_backup_bytes_sync(self) -> bytes:
        """Create a ZIP archive bytes buffer containing a consistent SQLite snapshot and images."""
        data_root = Path(config.app_data_path)
        db_file = data_root / "main.db"
        images_dir = data_root / "images"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            zip_path = tmp_root / "backup.zip"
            file_count = 0

            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                if db_file.exists():
                    snapshot_db = tmp_root / "main.db"
                    with (
                        closing(sqlite3.connect(str(db_file))) as src_conn,
                        closing(sqlite3.connect(str(snapshot_db))) as dst_conn,
                    ):
                        src_conn.backup(dst_conn)
                        self._normalize_db_image_paths(dst_conn)
                    zf.write(snapshot_db, arcname="main.db")
                    file_count += 1
                else:
                    logger.warning(
                        f"Database file not found at '{db_file}' while creating backup."
                    )

                if images_dir.exists():
                    for img_file in images_dir.rglob("*"):
                        if img_file.is_file():
                            arcname = (
                                Path("images") / img_file.relative_to(images_dir)
                            ).as_posix()
                            zf.write(img_file, arcname=arcname)
                            file_count += 1

            zip_bytes = zip_path.read_bytes()
        logger.info(
            f"Backup archive created: {file_count} file(s), {len(zip_bytes)} bytes."
        )
        return zip_bytes

    async def create_backup_bytes(self) -> bytes:
        """Build a backup ZIP archive asynchronously without blocking the UI loop."""
        return await asyncio.to_thread(self._build_backup_bytes_sync)

    def _restore_backup_sync(self, zip_path: str) -> tuple[bool, str]:
        """Validate a backup ZIP archive and restore main.db and images into app_data_path."""
        src_zip = Path(zip_path)
        if not src_zip.is_file() or not zipfile.is_zipfile(src_zip):
            logger.warning(f"Invalid backup archive selected: '{zip_path}'.")
            return False, localization.restore_invalid_archive

        data_root = Path(config.app_data_path)
        db_file = data_root / "main.db"
        images_dir = data_root / "images"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir).resolve()
            with zipfile.ZipFile(src_zip, "r") as zf:
                members = zf.infolist()
                has_db = False
                for member in members:
                    target = (tmp_root / member.filename).resolve()
                    if not target.is_relative_to(tmp_root):
                        logger.warning(
                            f"Blocked unsafe path '{member.filename}' in backup archive."
                        )
                        return False, localization.restore_invalid_archive
                    if member.filename == "main.db" and not member.is_dir():
                        has_db = True

                if not has_db:
                    logger.warning(
                        f"Backup archive '{zip_path}' does not contain main.db."
                    )
                    return False, localization.restore_invalid_archive

                zf.extractall(tmp_root)

            extracted_db = tmp_root / "main.db"
            try:
                with closing(sqlite3.connect(str(extracted_db))) as check_conn:
                    res = check_conn.execute("PRAGMA quick_check").fetchone()
                    if not res or res[0] != "ok":
                        logger.warning(
                            f"SQLite integrity check failed for extracted backup '{zip_path}': {res}."
                        )
                        return False, localization.restore_invalid_archive
            except sqlite3.Error:
                logger.warning(
                    f"Extracted main.db from '{zip_path}' is not a valid SQLite database."
                )
                return False, localization.restore_invalid_archive

            engine.dispose()
            for suffix in ("-wal", "-shm", "-journal"):
                wal_path = Path(f"{db_file}{suffix}")
                if wal_path.exists():
                    wal_path.unlink(missing_ok=True)

            data_root.mkdir(parents=True, exist_ok=True)
            shutil.copy2(extracted_db, db_file)
            with closing(sqlite3.connect(str(db_file))) as restored_conn:
                normalized_count = self._normalize_db_image_paths(restored_conn)
            if normalized_count:
                logger.info(
                    f"Normalized {normalized_count} legacy image path(s) in restored database."
                )

            extracted_images = tmp_root / "images"
            if images_dir.exists():
                shutil.rmtree(images_dir, ignore_errors=True)
            if extracted_images.is_dir():
                shutil.copytree(extracted_images, images_dir)

        init_db()
        logger.info(f"Backup restored successfully from '{zip_path}'.")
        return True, ""

    async def restore_backup(self, zip_path: str) -> tuple[bool, str]:
        """Restore database and images from a ZIP backup without blocking the UI loop."""
        try:
            return await asyncio.to_thread(self._restore_backup_sync, zip_path)
        except Exception:
            logger.exception(f"Failed to restore backup from '{zip_path}'.")
            return False, localization.restore_failed

    def _clear_all_data_sync(self) -> None:
        """Delete all database records and remove stored images from disk."""
        with session_factory() as db:
            db.execute(delete(Payment))
            db.execute(delete(Rental))
            db.execute(delete(Image))
            db.execute(delete(Car))
            db.execute(delete(Tenant))
            db.commit()

        images_dir = Path(config.app_data_path) / "images"
        if images_dir.exists():
            shutil.rmtree(images_dir, ignore_errors=True)

    async def clear_all_data(self) -> bool:
        """Erase all user data from database and storage."""
        try:
            await asyncio.to_thread(self._clear_all_data_sync)
            logger.warning(
                "All application data (database records and images) cleared by user."
            )
            return True
        except Exception:
            logger.exception("Failed to clear all application data.")
            return False
