import os

from pydantic import BaseModel


class Config(BaseModel):
    app_data_path: str = os.getenv("FLET_APP_STORAGE_DATA", os.getcwd())
    report_url: str = "https://alisher-company.com/api/report"


config = Config()
