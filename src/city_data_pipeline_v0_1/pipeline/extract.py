import os
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from city_data_pipeline_v0_1.pipeline.cities import CITIES

raw_dir = Path("./data/raw")

load_dotenv()
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")

base_url = "https://api.weatherapi.com/v1/current.json"

# Seconds to wait between cities so we stay under the free-plan rate limit.
REQUEST_DELAY_SECONDS = 1
REQUEST_TIMEOUT_SECONDS = 15

# HTTP status codes worth retrying: 429 = rate limited, 5xx = server problems.
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def is_retryable(error: BaseException) -> bool:
    """Retry on network problems, rate limits (429) and server errors (5xx)."""
    if isinstance(
        error, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
    ):
        return True
    if isinstance(error, requests.exceptions.HTTPError):
        response = error.response
        return response is not None and response.status_code in RETRYABLE_STATUS_CODES
    return False


@retry(
    retry=retry_if_exception(is_retryable),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    stop=stop_after_attempt(3),
    reraise=True,
)
def get_weather(city):
    # Query by "lat,lon": names like "Hail" can resolve to the wrong country
    params = {"key": WEATHER_API_KEY, "q": f"{city['lat']},{city['lon']}", "aqi": "yes"}
    response = requests.get(base_url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    # raise_for_status(): Raises an HTTPError for unsuccessful HTTP responses.
    response.raise_for_status()
    return response


def main():
    if not WEATHER_API_KEY:
        raise ValueError("Weather API KEY is missing")

    # Create the date folder once
    date_folder = raw_dir / datetime.now().strftime("%Y-%m-%d")
    date_folder.mkdir(parents=True, exist_ok=True)

    for city in CITIES:
        try:
            response = get_weather(city)

            # Save raw response before processing
            timestamp = datetime.now().strftime("%H-%M-%S")
            filename = f"{city['key']}_{timestamp}.json"
            file_path = date_folder / filename
            file_path.write_bytes(response.content)
            print(f"Saved: {file_path}")

            # Process the response after saving
            data = response.json()
            temperature = data["current"]["temp_c"]
            humidity = data["current"]["humidity"]
            print(
                f"{city['name']} : Temperature = {temperature}°C, "
                f"Humidity = {humidity}%"
            )

        except requests.exceptions.RequestException as error:
            print(f"Failed to fetch {city['name']}: {error}")

        # Respect the API rate limit between cities
        time.sleep(REQUEST_DELAY_SECONDS)


if __name__ == "__main__":
    main()
