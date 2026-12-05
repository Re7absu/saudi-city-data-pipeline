import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[3]
CLEANED_DIR = BASE_DIR / "data" / "cleaned"

valid_df = pd.read_parquet(CLEANED_DIR / "weather_cleaned.parquet")
rejected_df = pd.read_parquet(CLEANED_DIR / "weather_rejected.parquet")

print("VALID")
print(valid_df.shape)
print(valid_df.columns.tolist())
print(valid_df.dtypes)

print("\nREJECTED")
print(rejected_df.shape)
print(rejected_df.columns.tolist())
print(rejected_df.dtypes)