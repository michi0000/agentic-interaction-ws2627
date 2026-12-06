"""Everything about tools: definitions, approval and execution."""
import sys
import json
import os

from .calendar_tool import get_calendar, CALENDAR_TOOL
from .weather_tool import get_weather, WEATHER_TOOL
from .connection_tool import get_connection, CONNECTION_TOOL
from .create_appointment_tool import create_appointment, CREATE_APPOINTMENT_TOOL
from ..event_logger import log_event

# all tools available to the model
TOOLS = [
    CALENDAR_TOOL,
    WEATHER_TOOL,
    CONNECTION_TOOL,
    CREATE_APPOINTMENT_TOOL
]

# Map each tool name to a boolean indicating if it is irreversible or not.
TOOL_IRREVERSIBLE = {
    tool["function"]["name"]: tool["isirreversible"]
    for tool in TOOLS
}

# Remove the "isirreversible" field from the tool definitions before passing them to the model.
MODEL_TOOLS = [
    {
        key: value
        for key, value in tool.items()
        if key != "isirreversible"
    }
    for tool in TOOLS
]

# Maps tool names returned by the model to the
# corresponding Python callables that execute them.
TOOL_HANDLERS = {
    "get_calendar": lambda args: get_calendar(
        date=args.get("date")
    ),
    "get_weather": lambda args: get_weather(
        date=args.get("date"),
        city=args.get("city")
    ),
    "get_connection": lambda args: get_connection(
        date=args.get("date"),
        departure=args.get("departure"),
        destination=args.get("destination")
    ),
    "create_appointment": lambda args: create_appointment(
        date=args.get("date"),
        start=args.get("start"),
        end=args.get("end"),
        title=args.get("title"),
        location=args.get("location", ""),
        all_day=args.get("all_day", False)
    )
}

# show planned tool calls 
def show_plan(tool_calls):
    """Print the planned tool calls to stderr."""
    print("Plan:", file=sys.stderr)
    for tool_call in tool_calls:
        name = tool_call.function.name
        args = json.loads(tool_call.function.arguments)
        marker = " [irreversible]" if TOOL_IRREVERSIBLE.get(name, False) else ""
        print(
            f"- {name}({json.dumps(args, ensure_ascii=False)}){marker}\n",
            file=sys.stderr,
        )

def _approve_irreversible_action(tool_name, args):
    """Ask for approval of an irreversible action and log the decision."""
    log_event(
        event="approval_request",
        tool=tool_name,
        args=args,
        ok=True,
    )

    if os.environ.get("AUTO_APPROVE") == "1":
        approved = True
    else:
        print(
            "Approve irreversible action \n"
            
            f"- {tool_name}\n"
            f"{json.dumps(args, ensure_ascii=False, indent=2)}\n"
            f"[y/N]: ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        answer = sys.stdin.readline()
        approved = answer.strip().casefold() in {"y", "yes", "j", "ja"}

    log_event(
        event="approval_granted" if approved else "approval_denied",
        tool=tool_name,
        args=args,
        ok=approved,
    )
    return approved


def _run_if_allowed(tool_name, args, handler, condition):
    """Run the tool if no approval is needed or it was granted, otherwise return a denial."""
    is_irreversible = TOOL_IRREVERSIBLE[tool_name]
    approved = (
        condition != "preview"
        or not is_irreversible
        or _approve_irreversible_action(tool_name, args)
    )

    if not approved:
        return {
            "approved": False,
            "message": (
                "The action was denied by the user."
                "Continue planning without it."
            ),
        }
    return handler(args)


def execute_tool_call(tool_call, condition, duration_ms, tool_results):
    """Execute one tool call, log it and return its result."""
    tool_name = tool_call.function.name
    args = json.loads(tool_call.function.arguments)

    log_event(
        event="tool_call",
        tool=tool_name,
        args=args,
        ok=True,
        duration_ms=duration_ms,
    )
    handler = TOOL_HANDLERS.get(tool_name)

    if handler is None:
        result = {"error": f"Unknown tool: {tool_name}"}
    else:
        result = _run_if_allowed(tool_name, args, handler, condition)
        tool_results.append(
            {
                "tool": tool_name,
                "args": args,
                "result": result,
            }
        )
    # if condition == "direct":
    #     print(
    #         f"Report: {tool_name} -> "
    #         f"{json.dumps(result, ensure_ascii=False)}",
    #         file=sys.stderr,
    #     )

    return result