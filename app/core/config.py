import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    """Application runtime configuration."""

    app_data_path: str = field(
        default_factory=lambda: os.getenv("FLET_APP_STORAGE_DATA", os.getcwd())
    )
    report_url: str = "https://alisher-company.com/api/report"
    app_version: str = "1.0.4"


config = Config()


def normalize_image_path(path: str | None) -> str:
    """Convert any stored image path under 'images/' into a portable relative POSIX path."""
    if not path:
        return ""
    norm = path.replace("\\", "/")
    if norm.startswith("images/"):
        return norm
    idx = norm.rfind("/images/")
    if idx != -1:
        return norm[idx + 1 :]
    return path


def resolve_image_path(path: str | None) -> str:
    """Resolve a relative or legacy absolute 'images/...' path against app_data_path."""
    if not path:
        return ""
    norm = normalize_image_path(path)
    if norm.startswith("images/"):
        return str(Path(config.app_data_path) / Path(*norm.split("/")))
    return path
