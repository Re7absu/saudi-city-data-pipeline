
import os
import requests
from pathlib import Path
from dotenv import load_dotenv


# 1. Load API key

PROJECT_ROOT = Path(__file__).resolve().parents[3]

load_dotenv(PROJECT_ROOT / ".env")

API_KEY = os.getenv("WEATHER_API_KEY")

if not API_KEY:
    raise ValueError("API key not found in .env")


# 2. API configuration

BASE_URL = "https://api.weatherapi.com/v1/current.json"

cities = [
    "Riyadh, Saudi Arabia",
    "Jeddah, Saudi Arabia",
    "Dammam, Saudi Arabia",
    "Makkah, Saudi Arabia",
    "Madinah, Saudi Arabia",
    "Abha, Saudi Arabia",
    "Tabuk, Saudi Arabia",
    "Hail, Ha'il, Saudi Arabia",
    "Jazan, Saudi Arabia",
    "Buraidah, Saudi Arabia",
]


# 3. Test API for every city

for city in cities:

    params = {
        "key": API_KEY,
        "q": city,
        "aqi": "yes"
    }

    print("\n" + "=" * 45)
    print("Requested city:", city)

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            timeout=15
        )

        print("HTTP Status:", response.status_code)

        response.raise_for_status()

        data = response.json()

        location = data.get("location", {})

        print("API City Name:", location.get("name"))
        print("Region:", location.get("region"))
        print("Country:", location.get("country"))
        print("Latitude:", location.get("lat"))
        print("Longitude:", location.get("lon"))

    except requests.exceptions.RequestException as error:

        print("API Request Error:", error)

    except ValueError as error:

        print("Response Error:", error)


print("\nAPI TEST FINISHED")
