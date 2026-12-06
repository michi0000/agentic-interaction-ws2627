"""Entry point: decides what to do and starts the agent."""
from .startup import (
    check_command_line,
    read_condition,
    prepare_direct_task,
    prepare_triggered_task,
)
from .agent_loop import run_agent


def main():
    """ Entry point: read the call, prepare the task and run the agent."""
    is_triggered = check_command_line()
    condition = read_condition()

    if is_triggered:
        prepared = prepare_triggered_task()
    else:
        prepared = prepare_direct_task()

    if prepared is None:  # triggered run with nothing to do
        return

    user_task, today = prepared
    run_agent(user_task, today, condition)