"""AlgaDoc server entry point for current Open-Meteo forecasts."""
from .service import WeatherService


def weather(request: dict) -> dict:
    """Return the weather block, preserving any archive fallback and its dates."""
    return WeatherService().fetch(request, mode="live")
