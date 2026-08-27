from database.database import create_chat, add_message, get_history
from database.db_setup import setup

setup()

def build_error_prompt() -> str:
    """
    Build the prompt for the error agent.
    """
    return (
        "Analyze the error on screen and perform the necessary actions to fix it. "
        "Use logs/latest, error.jpg, and the manually provided protocol source "
        "(prefer .py in root) to diagnose, then recover via playwright-cli / "
        "protocol edits as needed."
    )


def build_input(chat_id: str | None, prompt: str):
    """
    Build the input for the agent.
    """
    if not chat_id:
        chat_id = create_chat(title="Error analysis")
    history = get_history(chat_id)
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": prompt})
    add_message(chat_id, "user", prompt)
    return chat_id, messages


def build_summary_prompt() -> str:
    """
    Build the prompt for the summary agent.
    """
    return (
        "Analyze the run logs and protocol intent to provide a summary of the run. "
        "Use logs/latest, protocol_intent.json, and the manually provided protocol source "
        "(prefer .py in root) to diagnose, then recover via playwright-cli / "
        "protocol edits as needed. The summary should be in markdown format."
    )