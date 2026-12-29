"""Safe filesystem operations, generated-file detection, and atomic writes."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from lagoagents.models import FileProtectionError
from lagoagents.renderer import GENERATED_HEADER_PREFIX


def is_generated_file(path: Path) -> bool:
    """Return True if path exists and starts with the lagoagents marker."""
    if not path.is_file():
        return False
    try:
        with path.open("r", encoding="utf-8") as handle:
            first_line = handle.readline()
    except (OSError, UnicodeDecodeError):
        return False
    return first_line.startswith(GENERATED_HEADER_PREFIX)


def write_text_atomic(path: Path, content: str) -> None:
    """Write UTF-8 text to path atomically via a temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def assert_safe_to_overwrite(path: Path, *, force: bool) -> None:
    """Raise FileProtectionError if path is a manual file and force is False."""
    if not path.exists():
        return
    if force or is_generated_file(path):
        return
    raise FileProtectionError(
        f"Refusing to overwrite manually authored file '{path}'. "
        "Inspect it first or pass --force to replace it."
    )


def ensure_gitignore_entry(repo_root: Path, entry: str) -> bool:
    """Add entry to .gitignore if not already present; return True if edited."""
    gitignore_path = repo_root / ".gitignore"
    if gitignore_path.exists():
        existing_text = gitignore_path.read_text(encoding="utf-8")
        existing_lines = {line.strip() for line in existing_text.splitlines()}
        if entry in existing_lines or f"/{entry}" in existing_lines:
            return False
        separator = (
            "" if (not existing_text or existing_text.endswith("\n")) else "\n"
        )
        updated = f"{existing_text}{separator}{entry}\n"
        write_text_atomic(gitignore_path, updated)
        return True

    write_text_atomic(gitignore_path, f"{entry}\n")
    return True
