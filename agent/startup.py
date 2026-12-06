"""Reads command line and CONDITION and prepares the task."""
import sys
import os

from .config import TODAY
from .event_logger import log_event
from .trigger import load_context, get_signal, is_quiet_hours, signal_to_task


def check_command_line():
    """Validate arguments. Returns True for a triggered run, False for a user task."""
    if len(sys.argv) != 2:
        print(
            "Usage:\n"
            "python -m agent \"your question\"\n"
            "python -m agent --trigger"
        )
        sys.exit(1)
    return sys.argv[1] == "--trigger"


def read_condition():
    """Return 'preview' or 'direct'; exit with an error if it is missing or invalid."""
    condition = os.environ.get("CONDITION")

    if condition not in {"preview", "direct"}:
        message = (
            "CONDITION must be set to "
            "'preview' or 'direct'."
        )

        print(f"Error: {message}", file=sys.stderr)

        log_event(
            event="error",
            args={"message": message},
            ok=False,
        )
        sys.exit(1)
    return condition


def prepare_direct_task():
    """Take the task from the command line. Returns (user_task, today)."""
    user_task = sys.argv[1]

    log_event(
        event="user_task",
        args={"task": user_task},
        ok=True,
    )
    return user_task, TODAY


def _log_no_action(args, ok=True):
    """Log that a triggered run did nothing."""
    log_event(event="triggered_no_action", args=args, ok=ok)


def prepare_triggered_task():
    """Decide in code whether to act. Returns (task, today) 
        or None if there is nothing to do."""
    try:
        context = load_context()
        now = os.environ.get("NOW") or context.get("now")
        quiet = is_quiet_hours(now, context.get("quiet_hours", ["00:00", "00:00"]))
        today = now[:10]
        home = context.get("home")
    except Exception as e:
        print(f"Nothing done: {e}")
        _log_no_action({"reason": "context_error", "details": str(e)}, ok=False)
        sys.exit(1)

    if quiet:
        print(f"Nothing done: {now} is inside quiet hours.")
        _log_no_action({"reason": "quiet_hours", "time": now,
                        "signals": context.get("signals", [])})
        return None

    signal = get_signal(context)

    if signal is None:
        print("Nothing to do: no signal.")
        _log_no_action({"reason": "no_signal"})
        return None

    user_task = signal_to_task(signal, home, now)

    log_event(
        event="triggered_run",
        args={
            "signal": signal,
            "task": user_task,
        },
        ok=True,
    )
    return user_task, today