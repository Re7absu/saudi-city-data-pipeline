import os
import psycopg
from pathlib import Path
from dotenv import load_dotenv


# Project directory
BASE_DIR = Path(__file__).resolve().parents[3]

# Load environment variables
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")


# Create database connection
def get_connection():

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL not found in .env")

    return psycopg.connect(DATABASE_URL)