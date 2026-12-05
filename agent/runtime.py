import sys
import json
import os
import time

from .tools import TOOLS
from .calendar_tool import get_calendar
from .weather_tool import get_weather
from .connection_tool import get_connection
from .create_appointment_tool import create_appointment
from .config import MODEL, TODAY, client
from .event_logger import log_event
from .trigger import load_context, get_signal, is_quiet_hours, signal_to_task

MAX_STEPS = 10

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

def _show_plan(tool_calls):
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

# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
def main():
    
    # --------------------------------------------------
    # Parse command line
    # --------------------------------------------------
    is_triggered = (
        len(sys.argv) == 2 and
        sys.argv[1] == "--trigger"
    )

    is_direct_task = (
        len(sys.argv) == 2 and
        sys.argv[1] != "--trigger"
    )

    if not is_triggered and not is_direct_task:
        print(
            "Usage:\n"
            "python -m agent \"your question\"\n"
            "python -m agent --trigger"
        )
        sys.exit(1)

    # --------------------------------------------------
    # Validate CONDITION
    # --------------------------------------------------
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

    # --------------------------------------------------
    # DIRECT MODE
    # python -m agent "task"
    # --------------------------------------------------
    
    if is_direct_task:
        today = TODAY
        user_task = sys.argv[1]

        log_event(
            event="user_task",
            args={"task": user_task},
            ok=True,
        )

    # --------------------------------------------------
    # TRIGGER MODE
    # python -m agent --trigger
    # --------------------------------------------------
    else:
        try:
            context = load_context()
            now = os.environ.get("NOW") or context.get("now")
            quiet = is_quiet_hours(now, context.get("quiet_hours", ["00:00", "00:00"]))
            today = now[:10]
            home = context.get("home")
        except Exception as e:
            print(f"Nothing done: {e}")
            log_event(
                event="triggered_no_action",
                args={"reason": "context_error", "details": str(e)},
                ok=False,
            )
            sys.exit(1)
      
        if quiet:
            print(f"Nothing done: {now} is inside quiet hours.")
            log_event(
                event="triggered_no_action",
                args={"reason": "quiet_hours", "time": now,
                      "signals": context.get("signals", [])},
                ok=True,
            )
            return

        signal = get_signal(context)

        if signal is None:
            print(
                "Nothing to do: no signal."
            )

            log_event(
                event="triggered_no_action",
                args={
                    "reason": "no_signal",
                },
                ok=True,
            )

            return

        user_task = signal_to_task(signal, home, now)

        log_event(
            event="triggered_run",
            args={
                "signal": signal,
                "task": user_task,
            },
            ok=True,
        )


    # Initialize the conversation with system instructions.
    # These rules constrain the model to use only tool-provided
    # calendar information and prevent hallucinated appointments.
    messages = [
        {
            "role": "system",
            "content": (f"""
                You are an assistant with access to the following tools:
                - get_calendar
                - get_weather
                - get_connection
                - create_appointment
                Current date: {today}

                Tool rules:

                Calendar:
                - Appointment information may only come from get_calendar.
                - Never invent appointments, locations or participants. 

                Weather:
                - Weather information may only come from get_weather.
                - Never invent forecasts, temperatures, rain or sunshine.

                Train connections:
                - Connection information may only come from get_connection.
                - Never invent routes, departure times, arrival times or train services.
                - If a calendar appointment overlaps with a train journey, explicitly say so.

                General rules:
                - Always translate the citys for the weather and connection tools to German before calling the tools"
                 "but the final answer should be in the question language.
                - If data is unavailable, say so.
                - Do not infer missing information.
                - Do not extrapolate between dates.
                - Do not extrapolate between locations.
                - Resolve relative dates using the current date.
                - You may call multiple tools in sequence.
                - Continue gathering information until the user's question can be answered.

                - Compare calendar appointments with train departure and arrival times.
                - Check whether travel plans conflict with appointments.
                - Highlight scheduling conflicts explicitly.
                - Suggest practical alternatives when they can be derived from the available data.

                - Then provide a final answer in the same language as the user question.

                General knowledge questions may be answered normally.
                """
            ),
        },
        {
            "role": "user",
            "content": user_task
        }
    ]

    # Store successfully retrieved tool results.
    tool_results = []

    model_call_count = 0

    # Indicates that the next iteration should generate
    # a step-limit summary instead of continuing execution.
    limit_summary_pending = False

    def report_step_limit_fallback():
        """
        Fallback response used when the model-call limit has been
        reached and no model-generated summary is available.

        Returns the calendar information gathered so far and
        terminates the run with an error status.
        """

        answer = (
            "Execution stopped because the model-call limit was reached. "
            "Calendar results gathered so far: "
            f"{json.dumps(tool_results, ensure_ascii=False)}. "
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

    try:

        # Main agent loop.
        # Each loop iteration corresponds to exactly one model call.
        while model_call_count < MAX_STEPS:
            start = time.time()
            model_call_count += 1

            # Generate partial result before stopping
            # even when the maximum number of model calls is reached.
            if limit_summary_pending:
                limit_instruction = (
                    "The maximum number of model calls has been reached. "
                    "Generate a user-facing partial result in the language "
                    "of the original request using ONLY these calendar "
                    "results:\n"
                    f"{json.dumps(tool_results, ensure_ascii=False)}\n\n"
                    "List the retrieved appointments and their details. "
                    "Clearly explain that execution stopped because the "
                    "model-call limit was reached. Dates not listed were not "
                    "retrieved, so do not claim whether they have appointments. "
                    "Ask the user to submit a new request for those dates."
                )
                limit_messages = [
                    messages[0],
                    messages[1],
                    {"role": "user", "content": limit_instruction},
                ]
                final_response = client.chat.completions.create(
                    model=MODEL,
                    messages=limit_messages,
                    temperature=0,
                )
                duration_ms = int((time.time() - start) * 1000)
                answer = final_response.choices[0].message.content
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

            # Execute one model step.
            # The model decides whether additional tools are required
            # or whether a final answer can be produced.
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=MODEL_TOOLS,
                temperature=0,
            )
            duration_ms = int((time.time() - start) * 1000)
            assistant_message = response.choices[0].message

            if not assistant_message.tool_calls:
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
                return

            # Persist the assistant message and requested tool calls
            # so the conversation state can be reconstructed on the
            # next model invocation.
            tool_calls = assistant_message.tool_calls
            messages.append(
                {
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
                        for tool_call in tool_calls
                    ],
                }
            )

            if condition == "preview":
                _show_plan(tool_calls)

            # Execute all tool calls requested by the model.
            for tool_call in tool_calls:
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
                    is_irreversible = TOOL_IRREVERSIBLE[tool_name]
                    approved = (
                        condition != "preview"
                        or not is_irreversible
                        or _approve_irreversible_action(tool_name, args)
                    )

                    if not approved:
                        result = {
                            "approved": False,
                            "message": (
                                "The action was denied by the user."
                                "Continue planning without it."
                            ),
                        }
                    else:
                        result = handler(args)

                    tool_results.append(
                        {
                            "tool": tool_name,
                            "args": args,
                            "result": result,
                        }
                    )

                if condition == "direct":
                    print(
                        f"Report: {tool_name} -> "
                        f"{json.dumps(result, ensure_ascii=False)}",
                        file=sys.stderr,
                    )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

            if model_call_count >= MAX_STEPS - 1:
                limit_summary_pending = True

        if limit_summary_pending and model_call_count >= MAX_STEPS:
            report_step_limit_fallback()

    # Global error handling.
    except Exception as e:
        log_event(
            event="error",
            args={"message": str(e)},
            ok=False,
        )

        #step limit reached
        if limit_summary_pending and model_call_count >= MAX_STEPS:
            report_step_limit_fallback()

        error_message = str(e).lower()

        # Handle API quota and rate-limit errors 
        # Inform the user instead of exposing raw provider errors.
        if (
            "429" in error_message
            or "rate limit" in error_message.lower()
            or "tokens per day" in error_message.lower()
        ):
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

        # Handle parsing errors from the model response.
        if (
            "could not be parsed" in error_message
            or isinstance(e, json.JSONDecodeError)
        ):
            recovery_instruction = (
                "The previous model response could not be processed. "
                "Now generate the final answer in the language of the original request, without calling any tools. "
                "The original request and the tool calls that were actually executed, together with their results, are:\n"
                f"{json.dumps(tool_results, ensure_ascii=False)}\n"
                "Use only the information contained in those tool results.\n"
                "- Do not invent appointments, weather forecasts, temperatures, rain, sunshine, routes, departure times, arrival times, or train services.\n"
                "- If a requested date, city, departure, destination, or other information is not contained in the retrieved tool results, explicitly state that the information is unavailable.\n"
                "- Do not infer missing information.\n"
                "- Do not extrapolate between dates or locations.\n"
                "- If both weather and connection data are available, include both in the answer.\n"
                "- If calendar and connection data are available, mention any scheduling conflicts that can be directly derived from the retrieved data.\n"
                "- Explain that a processing issue occurred after the last successful tool call.\n"
                "- If important information could not be retrieved, ask the user to submit a new request."
            )
            recovery_messages = [
                messages[0],
                messages[1],
                {"role": "user", "content": recovery_instruction},
            ]
            try:
                if model_call_count >= MAX_STEPS:
                    raise ValueError(
                        "Model-call limit reached before parsing recovery"
                    )
                model_call_count += 1
                start = time.time()
                recovery_response = client.chat.completions.create(
                    model=MODEL,
                    messages=recovery_messages,
                    temperature=0,
                )
                duration_ms = int((time.time() - start) * 1000)
                answer = recovery_response.choices[0].message.content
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
                return
            except Exception as recovery_error:
                if model_call_count >= MAX_STEPS:
                    report_step_limit_fallback()
                log_event(
                    event="error",
                    args={"message": str(recovery_error)},
                    ok=False,
                )
                print(f"Error: {recovery_error}")
                sys.exit(1)

        print(f"Error: {e}")
        sys.exit(1)
