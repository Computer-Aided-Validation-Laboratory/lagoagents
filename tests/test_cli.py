"""End-to-end CLI tests for lagoagents."""

from __future__ import annotations

from pathlib import Path

import pytest

from lagoagents.cli import main
from lagoagents.models import (
    DEFAULT_CONFIG_FILENAME,
    DEFAULT_OUTPUT_FILENAME,
    DEFAULT_OVERRIDE_FILENAME,
    STANDARDS_VERSION,
)


def test_cli_full_lifecycle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. init
    rc = main(
        [
            "--repo",
            str(tmp_path),
            "init",
            "--profile",
            "zig",
            "--module",
            "scientific",
            "--module",
            "performance",
            "--name",
            "LagomathFixture",
        ]
    )
    assert rc == 0
    assert (tmp_path / DEFAULT_CONFIG_FILENAME).is_file()
    assert (tmp_path / "dev/agents/project.toml").is_file()
    assert DEFAULT_OVERRIDE_FILENAME in (tmp_path / ".gitignore").read_text(
        encoding="utf-8"
    )

    # 2. init refuses to clobber existing config without --force
    rc_dup = main(["--repo", str(tmp_path), "init", "--profile", "zig"])
    assert rc_dup == 1

    # 3. check fails before sync
    assert main(["--repo", str(tmp_path), "check"]) == 1

    # 4. sync generates AGENTS.md deterministically
    assert main(["--repo", str(tmp_path), "sync"]) == 0
    agents_path = tmp_path / DEFAULT_OUTPUT_FILENAME
    first_content = agents_path.read_text(encoding="utf-8")
    assert main(["--repo", str(tmp_path), "sync"]) == 0
    assert agents_path.read_text(encoding="utf-8") == first_content

    # 5. check passes after sync
    assert main(["--repo", str(tmp_path), "check"]) == 0

    # 6. override local writes AGENTS.override.md and leaves AGENTS.md untouched
    assert main(["--repo", str(tmp_path), "override", "local"]) == 0
    override_path = tmp_path / DEFAULT_OVERRIDE_FILENAME
    assert override_path.is_file()
    assert agents_path.read_text(encoding="utf-8") == first_content

    # 7. stats reports both modes with token estimate label
    capsys.readouterr()
    assert main(["--repo", str(tmp_path), "stats"]) == 0
    stats_out = capsys.readouterr().out
    assert "[standard]" in stats_out
    assert "[local]" in stats_out
    assert "est_tokens=" in stats_out

    # 8. reset removes generated override
    assert main(["--repo", str(tmp_path), "reset"]) == 0
    assert not override_path.exists()
    assert agents_path.read_text(encoding="utf-8") == first_content


def test_cli_protects_manual_files(tmp_path: Path) -> None:
    assert main(["--repo", str(tmp_path), "init", "--profile", "python"]) == 0

    agents_path = tmp_path / DEFAULT_OUTPUT_FILENAME
    agents_path.write_text("# Hand-written AGENTS\n", encoding="utf-8")

    # sync refuses to overwrite manual AGENTS.md without --force
    assert main(["--repo", str(tmp_path), "sync"]) == 1
    assert agents_path.read_text(encoding="utf-8") == "# Hand-written AGENTS\n"

    # sync --force replaces it
    assert main(["--repo", str(tmp_path), "sync", "--force"]) == 0
    assert "lagoagents:generated" in agents_path.read_text(encoding="utf-8")

    # reset refuses to delete a manually authored AGENTS.override.md
    override_path = tmp_path / DEFAULT_OVERRIDE_FILENAME
    override_path.write_text("# My custom local notes\n", encoding="utf-8")
    assert main(["--repo", str(tmp_path), "reset"]) == 1
    assert override_path.exists()

    # reset --force removes it
    assert main(["--repo", str(tmp_path), "reset", "--force"]) == 0
    assert not override_path.exists()


def test_cli_check_detects_drift_and_version_update(tmp_path: Path) -> None:
    assert main(["--repo", str(tmp_path), "init", "--profile", "python"]) == 0
    assert main(["--repo", str(tmp_path), "sync"]) == 0

    agents_path = tmp_path / DEFAULT_OUTPUT_FILENAME
    agents_path.write_text(
        agents_path.read_text(encoding="utf-8") + "\nManual edit.\n",
        encoding="utf-8",
    )
    assert main(["--repo", str(tmp_path), "check"]) == 1

    # Simulate an older version pin in lagoagents.toml
    cfg_path = tmp_path / DEFAULT_CONFIG_FILENAME
    cfg_text = cfg_path.read_text(encoding="utf-8").replace(
        STANDARDS_VERSION, "2025.01.0"
    )
    cfg_path.write_text(cfg_text, encoding="utf-8")

    assert main(["--repo", str(tmp_path), "sync"]) == 1
    assert main(["--repo", str(tmp_path), "update"]) == 0
    assert STANDARDS_VERSION in cfg_path.read_text(encoding="utf-8")
    assert main(["--repo", str(tmp_path), "check"]) == 0


def test_cli_guides_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["guides"]) == 0
    out = capsys.readouterr().out
    assert "CAVL Python Style Guide" in out
    assert "CAVL Zig Style Guide" in out
    assert "bundled" in out
