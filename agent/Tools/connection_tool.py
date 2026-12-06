import time

import requests

from ..config import DATA_BASE_URL
from ..event_logger import log_event
from ..Utils.utils import normalize_location

def get_connection(date: str , departure: str, destination: str):
    """
    Reads train information for a specific date.
    """
    start = time.time()
    url = f"{DATA_BASE_URL}/transit/{normalize_location(departure)}/{normalize_location(destination)}/{date}.json"
   # print(url)
    try:
        response = requests.get(url, timeout=10)
        duration_ms = int((time.time() - start) * 1000)
        if response.status_code == 404:
            result = {
                "date": date,
                "departure": departure,
                "destination": destination,
                "found": False,
                "message": (
                    "Train data is unavailable for this route and date (404 File not found)."
                ),
            }
            log_event(
                event="tool_result",
                tool="get_connection",
                args={"date": date, "departure": departure, "destination": destination},
                ok=False,
                duration_ms=duration_ms,
            )
            return result
        response.raise_for_status()
        result = response.json()
        log_event(
            event="tool_result",
            tool="get_connection",
            args={"date": date, "departure": departure, "destination": destination},
            ok=True,
            duration_ms=duration_ms,
        )
        return result
    except Exception as e:
        duration_ms = int((time.time() - start) * 1000)
        log_event(
            event="tool_result",
            tool="get_connection",
            args={"date": date, "departure": departure, "destination": destination},
            ok=False,
            duration_ms=duration_ms,
        )
        return {
            "error": str(e)
        }


CONNECTION_TOOL = {
        "type": "function",
        "isirreversible": False,
        "function": {
            "name": "get_connection",
            "description": (
                        "Read train connection information for a specific date and route. "
                        "Use whenever the user asks about train schedules, departure times, "
                        "arrival times, connections, routes, journeys or travel information."
                        "Use for departure and destination only the city name, not the station name."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "Date in format YYYY-MM-DD"
                    },
                    "departure": {
                        "type": "string",
                        "description": "Departure city"
                    },
                    "destination": {
                        "type": "string",
                        "description": "Destination city"
                    }
                },
                "required": ["date", "departure", "destination"],
                "additionalProperties": False
            }
        }
    }

