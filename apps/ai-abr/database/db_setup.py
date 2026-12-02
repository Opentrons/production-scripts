"""Agent-run chats live in ``<ABR_STATE_DIR>/orchestrator.db`` with everything else.

The schema is owned by ``abr_orchestrator.store``; ``setup()`` just makes sure
it is created and current.
"""

from abr_orchestrator import store
from abr_runner.runner import _state


def setup():
    store.open_store(_state())


if __name__ == "__main__":
    setup()
