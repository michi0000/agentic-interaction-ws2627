import time

import requests

from ..config import DATA_BASE_URL
from ..event_logger import log_event
from ..Utils.utils import normalize_location


def get_weather(date: str , city: str):
    """
    Reads weather information for a specific date.
    """
    start = time.time()
    url = f"{DATA_BASE_URL}/weather/{normalize_location(city)}/{date}.json"

   # print(url)
    try:
        response = requests.get(url, timeout=10)
        duration_ms = int((time.time() - start) * 1000)
        if response.status_code == 404:
            result = {
                "date": date,
                "city": city,
                "found": False,
                "message": (
                    "Weather data is unavailable for this city and date (404 File not found)."
                ),
            }
            log_event(
                event="tool_result",
                tool="get_weather",
                args={"date": date, "city": city},
                ok=False,
                duration_ms=duration_ms,
            )
            return result
        response.raise_for_status()
        result = response.json()
        log_event(
            event="tool_result",
            tool="get_weather",
            args={"date": date, "city": city},
            ok=True,
            duration_ms=duration_ms,
        )
        return result
    except Exception as e:
        duration_ms = int((time.time() - start) * 1000)
        log_event(
            event="tool_result",
            tool="get_weather",
            args={"date": date, "city": city},
            ok=False,
            duration_ms=duration_ms,
        )
        return {
            "error": str(e)
        }


WEATHER_TOOL = {
        "type": "function",
        "isirreversible": False,
        "function": {
            "name": "get_weather",
            "description": (
                    "Read weather information for a specific city and date. "
                    "Use whenever the user asks about weather, rain, sunshine, "
                    "temperature, forecast, climate conditions or whether a "
                    "special clothing is needed."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "Date in format YYYY-MM-DD"
                    },
                    "city": {
                        "type": "string",
                        "description": "City for which to retrieve weather information"
                    }
                },
                "required": ["date", "city"],
                "additionalProperties": False
            }
        }
    }

