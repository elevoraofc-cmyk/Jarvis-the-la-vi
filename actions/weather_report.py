"""
Clima. Sem cidade dita, é SEMPRE Fernandópolis, São Paulo (a cidade do dono).
Os dados vêm da Open-Meteo (gratuita, sem chave) e voltam como texto para o
JARVIS falar; o navegador só abre se a consulta falhar.
"""
import webbrowser
from urllib.parse import quote_plus

HOME_CITY = "Fernandópolis, São Paulo"
HOME_LAT, HOME_LON = -20.2836, -50.2463

_WMO = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "heavy freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "heavy freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm with hail",
}


def _geocode(city: str):
    import requests
    r = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "pt", "format": "json"},
        timeout=8,
    )
    r.raise_for_status()
    res = (r.json().get("results") or [None])[0]
    if not res:
        raise ValueError(f"city not found: {city}")
    label = ", ".join(x for x in (res.get("name"), res.get("admin1")) if x)
    return label, res["latitude"], res["longitude"]


def _fetch(lat: float, lon: float) -> dict:
    import requests
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
                       "weather_code,wind_speed_10m,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max",
            "timezone": "America/Sao_Paulo",
            "forecast_days": 3,
        },
        timeout=8,
    )
    r.raise_for_status()
    return r.json()


def weather_action(parameters: dict, player=None, session_memory=None) -> str:
    city = (parameters.get("city") or "").strip()
    when = (parameters.get("time") or "today").strip().lower()

    try:
        if city and city.lower().replace("í", "i").split(",")[0] not in ("fernandopolis",):
            label, lat, lon = _geocode(city)
        else:
            label, lat, lon = HOME_CITY, HOME_LAT, HOME_LON

        data = _fetch(lat, lon)
        cur, day = data["current"], data["daily"]
        idx = 1 if when in ("tomorrow", "amanha", "amanhã") else 0

        desc_d = _WMO.get(day["weather_code"][idx], "variable conditions")
        daily = (f"{'Tomorrow' if idx else 'Today'}: {desc_d}, "
                 f"min {round(day['temperature_2m_min'][idx])}°C, "
                 f"max {round(day['temperature_2m_max'][idx])}°C, "
                 f"chance of rain {day['precipitation_probability_max'][idx]}%.")
        if idx == 0:
            now = (f"Right now in {label}: {round(cur['temperature_2m'])}°C "
                   f"(feels like {round(cur['apparent_temperature'])}°C), "
                   f"{_WMO.get(cur['weather_code'], 'variable conditions')}, "
                   f"humidity {cur['relative_humidity_2m']}%, "
                   f"wind {round(cur['wind_speed_10m'])} km/h. ")
            msg = now + daily
        else:
            msg = f"Forecast for {label}. " + daily
        _log(msg, player)
        return msg
    except Exception as e:
        _log(f"live weather failed: {e}", player)

    # Plano B: abre a busca do Google com a cidade do dono.
    place = city or HOME_CITY
    try:
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(f'clima em {place} {when}')}")
        return f"I could not read the live data, so I opened the weather for {place} in the browser."
    except Exception as e:
        return f"I could not get the weather for {place}: {e}"


def _log(message: str, player=None) -> None:
    print(f"[Weather] {message}")
    if player:
        try:
            player.write_log(f"JARVIS: {message}")
        except Exception:
            pass


TOOL = {
    "name": "weather_report",
    "description": (
        "Gets the current weather and the forecast and returns it as data for you to "
        "say. Use it whenever the user asks about the weather, temperature or whether "
        "it will rain. If the user does not name a city, DO NOT ask and leave 'city' "
        "empty: the default is always the user's home city, Fernandópolis, São Paulo. "
        "Only fill 'city' when the user explicitly names a different place. "
        "'time' is 'today' (default) or 'tomorrow'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "city": {"type": "STRING",
                     "description": "Only if the user names another city; otherwise leave empty."},
            "time": {"type": "STRING", "description": "today or tomorrow"},
        },
        "required": [],
    },
    "handler": weather_action,
}
