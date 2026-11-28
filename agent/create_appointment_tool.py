import json
import time
from pathlib import Path

from .event_logger import log_event

CALENDAR_FILE = Path("var/calendar.jsonl")


def create_appointment(
    date: str,
    start: str,
    end: str,
    all_day: bool,
    title: str,
    location: str
):
    """
    Creates a new appointment and appends it
    to var/calendar.jsonl as one JSON line.
    """

    start_time = time.time()

    appointment = {
        "date": date,
        "start": start,
        "end": end,
        "all_day": all_day,
        "title": title,
        "location": location
    }

    try:
        CALENDAR_FILE.parent.mkdir(parents=True, exist_ok=True)

        with open(CALENDAR_FILE, "a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    appointment,
                    ensure_ascii=False
                ) + "\n"
            )

        duration_ms = int((time.time() - start_time) * 1000)

        log_event(
            event="tool_result",
            tool="create_appointment",
            args=appointment,
            ok=True,
            duration_ms=duration_ms,
        )

        return {
            "success": True,
            "message": "Appointment created successfully.",
            "appointment": appointment
        }

    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)

        log_event(
            event="tool_result",
            tool="create_appointment",
            args=appointment,
            ok=False,
            duration_ms=duration_ms,
        )

        return {
            "success": False,
            "error": str(e)
        }


CREATE_APPOINTMENT_TOOL = {
        "type": "function",
        "function": {
            "name": "create_appointment",
            "description": (
                "Create a new appointment."
                "Use whenever the user wants to add,"
                "schedule, book or create a meeting,"
                "appointment or event."
                "Always collect: date, start time, end time and title"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "Date in format YYYY-MM-DD"
                    },
                    "start": {
                        "type": "string",
                        "description": "Start time in format HH:MM"
                    },
                    "end": {
                        "type": "string",
                        "description": "End time in format HH:MM"
                    },
                    "title": {
                        "type": "string",
                        "description": "Appointment title"
                    },
                    "location": {
                        "type": "string",
                        "description": "Location of the appointment"
                    },
                    "all_day": {
                        "type": "boolean",
                        "description": "True if this is an all-day appointment"
                    }
                },
                "required": [
                    "date",
                    "start",
                    "end",
                    "title"
                ],
                "additionalProperties": False
            }
        }
    }
