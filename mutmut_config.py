"""Lines mutmut 2.x leaves alone, with the reason (docs/testing/metrics.md).

Read by mutmut from the working directory. Every rule here is an equivalence class
of mutants decided once, not a list of survivors hidden one by one.
"""

from typing import Any


def pre_mutation(context: Any) -> None:
    line = context.current_source_line.strip()
    # Texts of exceptions: not part of the contract — the answer of the API takes its
    # title from the table in adapters/http/problems.py, never from the message
    message = line.startswith(("raise ", "super().__init__(")) and '"' in line
    continued_message = line.startswith(('f"', '"'))
    # The name given to NewType shows only in repr and in the messages of mypy
    type_name = "= NewType(" in line
    if message or continued_message or type_name:
        context.skip = True
