import os
from dataclasses import dataclass, field


@dataclass
class Config:
    """Application runtime configuration."""

    app_data_path: str = field(
        default_factory=lambda: os.getenv("FLET_APP_STORAGE_DATA", os.getcwd())
    )
    report_url: str = "https://alisher-company.com/api/report"
    app_version: str = "1.0.1"


config = Config()
