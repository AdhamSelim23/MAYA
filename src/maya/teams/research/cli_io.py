"""
CLI helpers: JSON files, interrupts, and terminal prompts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def print_json(data: Any, *, title: str | None = None) -> None:
    """Pretty-print JSON to stdout."""

    if title:
        print(f"\n=== {title} ===")
    print(json.dumps(data, indent=2, ensure_ascii=False))


def load_json_file(path: str | Path) -> Any:
    """Read and parse a JSON file."""

    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def save_json_file(path: str | Path, data: Any) -> None:
    """Write data as indented JSON."""

    Path(path).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def extract_interrupt_value(result: dict[str, Any]) -> dict[str, Any] | None:
    """
    Pull the human-gate payload from a graph ``invoke`` result.

    LangGraph stores interrupts under ``__interrupt__`` as a list of ``Interrupt``
    objects with a ``.value`` dict.
    """

    if "__interrupt__" not in result:
        return None
    interrupts = result["__interrupt__"]
    if not interrupts:
        return None
    first = interrupts[0]
    value = getattr(first, "value", None)
    if isinstance(value, dict):
        return value
    return None


def prompt_line(message: str, *, default: str = "") -> str:
    """Read one line from the user."""

    suffix = f" [{default}]" if default else ""
    line = input(f"{message}{suffix}: ").strip()
    return line or default


def prompt_yes_no(message: str, *, default_yes: bool = True) -> bool:
    """Ask a yes/no question."""

    default = "Y/n" if default_yes else "y/N"
    answer = prompt_line(f"{message} ({default})", default="")
    if not answer:
        return default_yes
    return answer.lower() in ("y", "yes", "1", "true")
