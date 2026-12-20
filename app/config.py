from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///market.db"
    jwt_secret: str = Field(min_length=32)
    access_minutes: int = Field(15, gt=0)
    refresh_days: int = Field(7, gt=0)
    cors_origins: str = "http://localhost:3000"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "products"
    s3_key: str
    s3_secret: str
    s3_region: str = "us-east-1"
    rates_url: str = "https://www.cbr.ru/scripts/XML_daily.asp"


settings = Settings()
