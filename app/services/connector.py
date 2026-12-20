import asyncio
import logging
import platform
import uuid
from pathlib import Path

import httpx
from core.config import config
from core.models import (
    Image,
    ImageType,
    Payment,
    PaymentType,
    session_factory,
)
from parsing.parser import process_sber_pdf
from PIL import Image as PILImage
from PIL import ImageOps
from sqlalchemy import select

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
            dst_path = str(Path(config.app_data_path) / "images" / subdir / file_name)

            await asyncio.to_thread(self._process_and_save, image_path, dst_path)
            with session_factory() as db:
                new_image = Image(
                    type=img_type,
                    object_id=object_id,
                    path=dst_path,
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
            return False, "Адрес сервера для отправки отчёта не настроен."

        log_path = Path(config.app_data_path) / "logs" / "app.log"
        if log_path.exists():
            log_bytes = await asyncio.to_thread(log_path.read_bytes)
        else:
            logger.warning(f"Log file not found at '{log_path}', sending empty report.")
            log_bytes = b"(app.log not found)\n"

        form_data = {
            "comment": comment.strip(),
            "platform": platform.system(),
            "app_version": "0.1v Alfa",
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
            return False, f"Ошибка сервера: {response.status_code}"
        except Exception:
            logger.exception(f"Failed to send diagnostic report to '{target_url}'.")
            return False, "Не удалось подключиться к серверу."
