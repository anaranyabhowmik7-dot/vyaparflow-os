import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "VyaparFlow OS — Unified AI Wholesale ERP & Khata Engine"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./vyaparflow.db")
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "vyaparflow-dev-secret-key-2026")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    CORS_ORIGINS: list[str] = ["*"]

    SHOP_NAME: str = os.getenv("SHOP_NAME", "Sri Lakshmi Wholesale Traders")
    SHOP_GSTIN: str = os.getenv("SHOP_GSTIN", "37AABCS1429B1Z5")
    SHOP_ADDRESS: str = os.getenv(
        "SHOP_ADDRESS",
        "One Town Wholesale Market, Vijayawada, AP 520001",
    )
    SHOP_PHONE: str = os.getenv("SHOP_PHONE", "+91-9848012345")
    SHOP_UPI_ID: str = os.getenv("SHOP_UPI_ID", "srilakshmi.wholesale@upi")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
