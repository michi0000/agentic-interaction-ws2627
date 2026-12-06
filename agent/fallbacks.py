"""What happens at the step limit and when something goes wrong."""
import sys
import json
import time

from .config import MODEL, MAX_STEPS, client
from .event_logger import log_event
from .prompts import build_limit_instruction, build_recovery_instruction


def step_limit_reached(state):
    """True if the model-call limit is reached after a pending summary."""
    return state["limit_pending"] and state["model_calls"] >= MAX_STEPS


def _ask_without_tools(state, instruction):
    """Ask the model once without tools, using the task plus an extra instruction."""
    messages = [
        state["messages"][0],
        state["messages"][1],
        {"role": "user", "content": instruction},
    ]
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        temperature=0,
    )
    return response.choices[0].message.content


def report_step_limit_fallback(state):
    """
    Fallback response used when the model-call limit has been
    reached and no model-generated summary is available.

    Returns the calendar information gathered so far and
    terminates the run with an error status.
    """
    answer = (
        "Execution stopped because the model-call limit was reached. "
        "Calendar results gathered so far: "
        f"{json.dumps(state['tool_results'], ensure_ascii=False)}. "
        "Dates not listed were not retrieved; please submit a new "
        "request for them."
    )
    print(answer)
    log_event(
        event="error",
        args={"message": "step_limit_reached", "answer": answer},
        ok=False,
    )
    sys.exit(1)


def summarize_at_step_limit(state):
    """Ask the model for a partial result at the step limit, then exit."""
    start = time.time()
    answer = _ask_without_tools(state, build_limit_instruction(state["tool_results"]))
    duration_ms = int((time.time() - start) * 1000)
    if answer is None:
        raise ValueError(
            "Model returned no partial answer at the step limit"
        )

    print(answer)
    log_event(
        event="error",
        args={
            "message": "step_limit_reached",
            "answer": answer,
        },
        ok=False,
        duration_ms=duration_ms,
    )
    sys.exit(1)


def _is_rate_limit(error_message):
    """True if the error message looks like an API rate limit."""
    return (
        "429" in error_message
        or "rate limit" in error_message
        or "tokens per day" in error_message
    )


def _report_rate_limit(error_message):
    """Tell the user the API limit was reached and exit."""
    answer = (
        "The request could not be completed because the API usage limit "
        "has been reached.\n\n"
        "Please wait a few minutes and try again. "
        "If the problem persists, the API quota may need to be increased."
    )

    print(answer)

    log_event(
        event="error",
        args={
            "message": "rate_limit_reached",
            "details": error_message,
        },
        ok=False,
    )

    sys.exit(1)


def _recover_from_parsing_error(state):
    """Try one more model call without tools to still give a final answer."""
    try:
        if state["model_calls"] >= MAX_STEPS:
            raise ValueError(
                "Model-call limit reached before parsing recovery"
            )
        state["model_calls"] += 1
        start = time.time()
        answer = _ask_without_tools(state, build_recovery_instruction(state["tool_results"]))
        duration_ms = int((time.time() - start) * 1000)
        if answer is None:
            raise ValueError(
                "Model returned no final answer after a parsing error"
            )
        print(answer)
        log_event(
            event="final",
            args={"answer": answer},
            ok=True,
            duration_ms=duration_ms,
        )
    except Exception as recovery_error:
        if state["model_calls"] >= MAX_STEPS:
            report_step_limit_fallback(state)
        log_event(
            event="error",
            args={"message": str(recovery_error)},
            ok=False,
        )
        print(f"Error: {recovery_error}")
        sys.exit(1)


def handle_error(e, state):
    """Log the error and choose the right reaction: step limit, rate limit, parsing or generic."""
    log_event(
        event="error",
        args={"message": str(e)},
        ok=False,
    )

    if step_limit_reached(state):
        report_step_limit_fallback(state)

    error_message = str(e).lower()

    # Inform the user instead of exposing raw provider errors.
    if _is_rate_limit(error_message):
        _report_rate_limit(error_message)

    # Handle parsing errors from the model response.
    if "could not be parsed" in error_message or isinstance(e, json.JSONDecodeError):
        _recover_from_parsing_error(state)
        return

    print(f"Error: {e}")
    sys.exit(1)