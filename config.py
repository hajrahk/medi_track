"""Central configuration. All secrets come from environment variables (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    DEBUG = os.getenv("FLASK_DEBUG", "0") == "1"

    # --- Database ---
    DB_SERVER = os.getenv("DB_SERVER", r"localhost\SQLEXPRESS")
    DB_NAME = os.getenv("DB_NAME", "MediTrackDB")
    DB_DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")
    DB_TRUSTED_CONNECTION = os.getenv("DB_TRUSTED_CONNECTION", "yes").lower() == "yes"
    DB_USER = os.getenv("DB_USER", "")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_TRUST_SERVER_CERTIFICATE = os.getenv("DB_TRUST_SERVER_CERTIFICATE", "yes")

    # --- OCR ---
    TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")

    # --- Uploads ---
    UPLOAD_ORIGINAL_DIR = BASE_DIR / "uploads" / "original"
    UPLOAD_PROCESSED_DIR = BASE_DIR / "uploads" / "processed"
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "8")) * 1024 * 1024

    # --- Session cookies ---
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # --- Expiry thresholds (days); made editable in Settings in a later milestone ---
    EXPIRY_CRITICAL_DAYS = 30
    EXPIRY_NEAR_DAYS = 90

    @classmethod
    def validate(cls):
        if not cls.SECRET_KEY:
            raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and set it.")
