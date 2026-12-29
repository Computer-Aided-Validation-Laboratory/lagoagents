"""Tests for deterministic rendering, mandatory preservation, and fixtures."""

from __future__ import annotations

import pytest

from lagoagents.loader import resolve_standards
from lagoagents.metrics import LOCAL_MAX_EST_TOKENS, compute_render_stats
from lagoagents.models import (
    STANDARDS_VERSION,
    CommandGroup,
    EMode,
    EModule,
    EPriority,
    EProfile,
    ProjectSpec,
    RepoConfig,
    Rule,
)
from lagoagents.renderer import GENERATED_HEADER_PREFIX, render_instructions


@pytest.mark.parametrize(
    ("fixture_name", "profile", "modules", "project_rules"),
    [
        ("pure_python", EProfile.PYTHON, (), ()),
        ("pure_zig", EProfile.ZIG, (), ()),
        (
            "python_zig",
            EProfile.PYTHON_ZIG,
            (EModule.CYTHON,),
            (),
        ),
        (
            "scientific_perf",
            EProfile.PYTHON_ZIG,
            (
                EModule.SCIENTIFIC,
                EModule.PERFORMANCE,
                EModule.VERIFICATION,
                EModule.BENCHMARKING,
            ),
            (
                Rule(
                    rule_id="RILEY-001",
                    section="project",
                    priority=EPriority.MANDATORY,
                    instruction="Maintain 1e-4 px subpixel rendering accuracy.",
                    is_project=True,
                ),
            ),
        ),
        (
            "gpu_hip",
            EProfile.PYTHON_ZIG,
            (EModule.SCIENTIFIC, EModule.PERFORMANCE, EModule.HIP),
            (),
        ),
        (
            "native_binding_robustness",
            EProfile.PYTHON,
            (EModule.CYTHON,),
            (
                Rule(
                    rule_id="BIND-001",
                    section="project",
                    priority=EPriority.MANDATORY,
                    instruction=(
                        "Prioritise robustness, generality, and ABI "
                        "correctness over kernel micro-optimisation."
                    ),
                    is_project=True,
                ),
            ),
        ),
    ],
)
def test_fixture_profiles_preserve_mandatory_rules(
    fixture_name: str,
    profile: EProfile,
    modules: tuple[EModule, ...],
    project_rules: tuple[Rule, ...],
) -> None:
    project = ProjectSpec(
        name=fixture_name,
        summary=f"Fixture project for {fixture_name}.",
        docs=("README.md",),
        command_groups=(CommandGroup(title="Tests", commands=("pytest",)),),
        rules=project_rules,
    )
    cfg = RepoConfig(
        version=STANDARDS_VERSION,
        profile=profile,
        modules=modules,
    )
    resolved = resolve_standards(cfg, project)

    std_text = render_instructions(resolved, EMode.STANDARD)
    loc_text = render_instructions(resolved, EMode.LOCAL)

    assert std_text.startswith(GENERATED_HEADER_PREFIX)
    assert loc_text.startswith(GENERATED_HEADER_PREFIX)
    assert std_text == render_instructions(resolved, EMode.STANDARD)
    assert loc_text == render_instructions(resolved, EMode.LOCAL)

    # Local mode must be strictly smaller than standard mode.
    assert len(loc_text) < len(std_text)

    # Every mandatory rule must survive in both standard and local modes.
    for rule in resolved.rules:
        assert rule.rule_id in std_text
        expected_local = rule.compact or rule.instruction
        if rule.priority == EPriority.MANDATORY:
            assert expected_local in loc_text
        else:
            assert expected_local not in loc_text

    # Pure Zig must not pull in Python-only performance rules.
    if fixture_name == "pure_zig":
        assert "PERF-005" not in std_text

    # Binding robustness fixture must NOT pull in scientific/perf rules.
    if fixture_name == "native_binding_robustness":
        assert "PERF-001" not in std_text
        assert "SCI-001" not in std_text
        assert "CYTH-002" in std_text
        assert "Prioritise robustness, generality" in loc_text


def test_local_mode_warns_without_truncating_mandatory_rules() -> None:
    many_rules = tuple(
        Rule(
            rule_id=f"PROJ-{ii:03d}",
            section="project",
            priority=EPriority.MANDATORY,
            instruction=(
                f"Mandatory project invariant number {ii}: verify all "
                "scientific boundaries, coordinate frames, tolerances, and "
                "ownership contracts explicitly before executing kernels."
            ),
            is_project=True,
        )
        for ii in range(45)
    )
    project = ProjectSpec(
        name="LargeMandatory",
        summary="Project with many mandatory rules.",
        rules=many_rules,
    )
    cfg = RepoConfig(
        version=STANDARDS_VERSION,
        profile=EProfile.PYTHON_ZIG,
        modules=(EModule.SCIENTIFIC, EModule.PERFORMANCE),
    )
    resolved = resolve_standards(cfg, project)
    loc_text = render_instructions(resolved, EMode.LOCAL)
    stats = compute_render_stats(loc_text, resolved, EMode.LOCAL)

    assert stats.est_tokens > LOCAL_MAX_EST_TOKENS
    assert len(stats.warnings) == 1
    assert "without truncation" in stats.warnings[0]
    for rule in many_rules:
        assert rule.instruction in loc_text
