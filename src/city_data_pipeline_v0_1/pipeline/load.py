import os
import psycopg
import json
from pathlib import Path
from datetime import datetime, timezone
import hashlib
from psycopg.types.json import Jsonb
from dotenv import load_dotenv

# Project paths
BASE_DIR = Path(__file__).resolve().parents[3]
raw_dir = BASE_DIR / "data" / "raw" 

# Environment variables
load_dotenv(BASE_DIR / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")




def load_raw_data():

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL is missing")
    
    files = list(raw_dir.rglob("*.json"))

    if not files:
        raise FileNotFoundError(f"No JSON files found in {raw_dir}")
    
    inserted = 0
    skipped = 0


    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:

            for file in files:
                # Read JSON file
                with open(file,"r" , encoding="utf-8") as f:
                    data=json.load(f)
                # Extract city
                city = data.get("location",{}).get("name")
                if not city:
                 raise ValueError(f"City not found in {file.name}")
                fetched_at = datetime.now(timezone.utc)
                response_hash = hashlib.sha256(
                    json.dumps(data, sort_keys=True).encode("utf-8")
                ).hexdigest()
                cur.execute(
                    """
                    INSERT INTO raw.raw_api_responses
                    (city, fetched_at, response_data, response_hash)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (response_hash)
                    DO NOTHING
                    """,
                    (city, fetched_at, Jsonb(data), response_hash)
                )
                if cur.rowcount == 1:
                    inserted += 1
                else:
                    skipped += 1
        print(f"Inserted records: {inserted}")
        print(f"Skipped duplicates: {skipped}")
            

if __name__ == "__main__":
    load_raw_data()