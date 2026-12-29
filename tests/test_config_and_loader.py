"""Tests for configuration validation, standards loading, and exceptions."""

from __future__ import annotations

from pathlib import Path

import pytest

from lagoagents.config import (
    load_project_spec,
    load_repo_config,
    render_repo_config_toml,
)
from lagoagents.loader import (
    get_bundled_guides_dir,
    get_bundled_version,
    load_manifest,
    resolve_standards,
)
from lagoagents.models import (
    STANDARDS_VERSION,
    ConfigError,
    EModule,
    EPriority,
    EProfile,
    RepoConfig,
    RuleConflictError,
    VersionMismatchError,
)


def test_bundled_manifest_and_guides_exist() -> None:
    manifest = load_manifest()
    assert manifest.version == STANDARDS_VERSION
    assert get_bundled_version() == STANDARDS_VERSION

    guides_dir = get_bundled_guides_dir()
    assert guides_dir.is_dir()
    for guide in manifest.guides.values():
        assert (guides_dir / guide.filename).is_file()
        assert guide.url.startswith(
            "https://github.com/Computer-Aided-Validation-Laboratory/"
            "styleguides/blob/main/guides/"
        )


def test_load_repo_config_roundtrip(tmp_path: Path) -> None:
    cfg = RepoConfig(
        version=STANDARDS_VERSION,
        profile=EProfile.PYTHON_ZIG,
        modules=(EModule.SCIENTIFIC, EModule.PERFORMANCE, EModule.CYTHON),
        project_rules_path=Path("dev/agents/project.toml"),
    )
    (tmp_path / "lagoagents.toml").write_text(
        render_repo_config_toml(cfg), encoding="utf-8"
    )

    loaded = load_repo_config(tmp_path)
    assert loaded == cfg


@pytest.mark.parametrize(
    "toml_text",
    [
        '[lagoagents]\nversion = "2026.12.0"\nprofile = "rust"\n',
        '[lagoagents]\nversion = "2026.12.0"\nprofile = "python"\n'
        "[modules]\nunknown_mod = true\n",
        '[lagoagents]\nversion = "2026.12.0"\nprofile = "python"\n'
        '[modules]\nscientific = "yes"\n',
        '[lagoagents]\nversion = "2026.12.0"\nprofile = "python"\n'
        "[unexpected]\nfoo = 1\n",
        "not valid toml = = =",
    ],
)
def test_invalid_repo_config_raises(tmp_path: Path, toml_text: str) -> None:
    (tmp_path / "lagoagents.toml").write_text(toml_text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_repo_config(tmp_path)


def test_version_mismatch_fails_clearly() -> None:
    cfg = RepoConfig(
        version="2025.01.0",
        profile=EProfile.ZIG,
        modules=(),
    )
    with pytest.raises(VersionMismatchError, match="2025.01.0"):
        resolve_standards(cfg)


def test_profile_composition_and_deduplication() -> None:
    cfg = RepoConfig(
        version=STANDARDS_VERSION,
        profile=EProfile.PYTHON_ZIG,
        modules=(
            EModule.SCIENTIFIC,
            EModule.PERFORMANCE,
            EModule.VERIFICATION,
            EModule.BENCHMARKING,
            EModule.CYTHON,
            EModule.LAGOBIND,
            EModule.HIP,
        ),
    )
    resolved = resolve_standards(cfg)
    ids = [rule.rule_id for rule in resolved.rules]
    assert len(ids) == len(set(ids))
    assert "CORE-001" in ids
    assert "ZIG-001" in ids
    assert "PY-001" in ids
    assert "PYZIG-001" in ids
    assert "SCI-001" in ids
    assert "PERF-001" in ids
    assert "VERIF-001" in ids
    assert "BENCH-001" in ids
    assert "CYTH-001" in ids
    assert "LBIND-001" in ids
    assert "HIP-001" in ids


def test_project_rule_collision_rejected(tmp_path: Path) -> None:
    proj_path = tmp_path / "project.toml"
    proj_path.write_text(
        '[project]\nname = "Demo"\nsummary = "Demo project."\n'
        '[[rules]]\nid = "CORE-001"\npriority = "mandatory"\n'
        'instruction = "Attempt to silently overwrite."\n',
        encoding="utf-8",
    )
    spec = load_project_spec(proj_path)
    cfg = RepoConfig(version=STANDARDS_VERSION, profile=EProfile.PYTHON)

    with pytest.raises(RuleConflictError, match="CORE-001"):
        resolve_standards(cfg, spec)


def test_explicit_exceptions_apply_and_validate(tmp_path: Path) -> None:
    proj_path = tmp_path / "project.toml"
    proj_path.write_text(
        '[project]\nname = "Demo"\nsummary = "Demo project."\n'
        '[[exceptions]]\nrule_id = "PY-008"\naction = "disable"\n'
        'reason = "Project uses custom formatting limits."\n'
        '[[exceptions]]\nrule_id = "CORE-002"\naction = "relax"\n'
        'reason = "Docs are updated continuously in this repo."\n'
        '[[exceptions]]\nrule_id = "CORE-009"\naction = "replace"\n'
        'reason = "Require property-based regression tests."\n'
        'replacement = "Add a focused or property-based regression test '
        'for every bug fix."\n',
        encoding="utf-8",
    )
    spec = load_project_spec(proj_path)
    cfg = RepoConfig(version=STANDARDS_VERSION, profile=EProfile.PYTHON)

    resolved = resolve_standards(cfg, spec)
    by_id = {rule.rule_id: rule for rule in resolved.rules}

    assert "PY-008" not in by_id
    assert by_id["CORE-002"].priority == EPriority.RECOMMENDED
    assert "property-based" in by_id["CORE-009"].instruction
    assert by_id["CORE-009"].priority == EPriority.MANDATORY
    assert len(resolved.applied_exceptions) == 3


def test_unknown_exception_target_rejected(tmp_path: Path) -> None:
    proj_path = tmp_path / "project.toml"
    proj_path.write_text(
        '[project]\nname = "Demo"\nsummary = "Demo project."\n'
        '[[exceptions]]\nrule_id = "HIP-001"\naction = "disable"\n'
        'reason = "Not enabled in this profile."\n',
        encoding="utf-8",
    )
    spec = load_project_spec(proj_path)
    cfg = RepoConfig(version=STANDARDS_VERSION, profile=EProfile.PYTHON)

    with pytest.raises(ConfigError, match="HIP-001"):
        resolve_standards(cfg, spec)
