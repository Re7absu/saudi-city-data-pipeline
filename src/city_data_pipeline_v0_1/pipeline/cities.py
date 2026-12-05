"""The ten Saudi cities the pipeline collects.

The API is queried by coordinates, not by name, because names are ambiguous:
"Hail" has returned Hailar (China) and "Jazan" has returned a town in Iran.

- key:  used in raw file names (e.g. data/raw/2026-12-05/hail_20-32-52.json)
- name: the city name stored in the database (stable, whatever the API calls it)
"""

CITIES = [
    {"key": "riyadh", "name": "Riyadh", "lat": 24.6408, "lon": 46.7728},
    {"key": "jeddah", "name": "Jeddah", "lat": 21.5169, "lon": 39.2192},
    {"key": "dammam", "name": "Dammam", "lat": 26.4258, "lon": 50.1142},
    {"key": "makkah", "name": "Makkah", "lat": 21.4267, "lon": 39.8261},
    {"key": "madinah", "name": "Al Madinah", "lat": 24.4686, "lon": 39.6142},
    {"key": "abha", "name": "Abha", "lat": 18.2164, "lon": 42.5053},
    {"key": "tabuk", "name": "Tabuk", "lat": 28.3833, "lon": 36.5833},
    {"key": "hail", "name": "Ha'il", "lat": 27.5164, "lon": 41.6969},
    {"key": "jazan", "name": "Jazan", "lat": 16.8892, "lon": 42.5511},
    {"key": "buraidah", "name": "Buraidah", "lat": 26.3317, "lon": 43.9717},
]

CITIES_BY_KEY = {city["key"]: city for city in CITIES}

# A response further than this from the requested city is treated as wrong.
MAX_LOCATION_DISTANCE_KM = 50
