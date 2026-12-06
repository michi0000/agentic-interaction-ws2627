"""The conversation between model and tools."""
import json
import time

from .config import MODEL, MAX_STEPS, client
from .event_logger import log_event
from .prompts import build_system_prompt
from .Tools.tool_runner import MODEL_TOOLS, show_plan, execute_tool_call
from .fallbacks import (
    step_limit_reached,
    summarize_at_step_limit,
    report_step_limit_fallback,
    handle_error,
)


def _create_state(user_task, today):
    """Create the dictionary that holds everything the run has to remember."""
    return {
        # Initialize the conversation with system instructions.
        "messages": [
            {"role": "system", "content": build_system_prompt(today)},
            {"role": "user", "content": user_task},
        ],
        # Successfully retrieved tool results.
        "tool_results": [],
        "model_calls": 0,
        # True: the next iteration generates a step-limit summary.
        "limit_pending": False,
    }


def _call_model(messages):
    """Call the model once. Returns (assistant message, duration in ms)."""
    start = time.time()
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=MODEL_TOOLS,
        temperature=0,
    )
    duration_ms = int((time.time() - start) * 1000)
    return response.choices[0].message, duration_ms


def _finish(assistant_message, duration_ms):
    """Print and log the final answer."""
    answer = assistant_message.content
    if not answer:
        raise ValueError(
            "Model returned neither tool calls nor a final answer"
        )
    print(answer)
    log_event(
        event="final",
        args={"answer": answer},
        ok=True,
        duration_ms=duration_ms,
    )


def _to_history_entry(assistant_message):
    """Convert the assistant message into the format needed for the next call."""
    return {
        "role": "assistant",
        "content": assistant_message.content,
        "tool_calls": [
            {
                "id": tool_call.id,
                "type": tool_call.type,
                "function": {
                    "name": tool_call.function.name,
                    "arguments": tool_call.function.arguments,
                },
            }
            for tool_call in assistant_message.tool_calls
        ],
    }


def _handle_tool_calls(assistant_message, condition, duration_ms, state):
    """Run all requested tools and append their results to the conversation."""
    tool_calls = assistant_message.tool_calls
    state["messages"].append(_to_history_entry(assistant_message))

    if condition == "preview":
        show_plan(tool_calls)

    for tool_call in tool_calls:
        result = execute_tool_call(
            tool_call, condition, duration_ms, state["tool_results"]
        )
        state["messages"].append(
            {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )


def run_agent(user_task, today, condition):
    """Agent loop: ask the model, run tools, repeat until an answer or the step limit."""
    state = _create_state(user_task, today)

    try:
        # Each loop iteration corresponds to exactly one model call.
        while state["model_calls"] < MAX_STEPS:
            state["model_calls"] += 1

            if state["limit_pending"]:
                summarize_at_step_limit(state)

            assistant_message, duration_ms = _call_model(state["messages"])

            if not assistant_message.tool_calls:
                _finish(assistant_message, duration_ms)
                return

            _handle_tool_calls(assistant_message, condition, duration_ms, state)

            if state["model_calls"] >= MAX_STEPS - 1:
                state["limit_pending"] = True

        if step_limit_reached(state):
            report_step_limit_fallback(state)

    except Exception as e:
        handle_error(e, state)