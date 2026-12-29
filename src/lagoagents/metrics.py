"""Instruction size metrics, token estimation, and budget warnings."""

from __future__ import annotations

from lagoagents.models import (
    EMode,
    EPriority,
    RenderStats,
    ResolvedStandards,
)

STANDARD_MAX_EST_TOKENS: int = 3500
LOCAL_MAX_EST_TOKENS: int = 1500


def estimate_tokens(text: str) -> int:
    """Estimate token count using a deterministic ~4 chars/token heuristic."""
    if not text:
        return 0
    return max(1, round(len(text) / 4))


def compute_render_stats(
    rendered: str,
    resolved: ResolvedStandards,
    mode: EMode,
) -> RenderStats:
    """Compute rule counts, size metrics, and budget warnings for output."""
    included_rules = [
        rule
        for rule in resolved.rules
        if mode == EMode.STANDARD or rule.priority == EPriority.MANDATORY
    ]
    mandatory_count = sum(
        1 for rule in included_rules if rule.priority == EPriority.MANDATORY
    )
    recommended_count = sum(
        1 for rule in included_rules if rule.priority == EPriority.RECOMMENDED
    )
    project_count = sum(1 for rule in included_rules if rule.is_project)

    lines = rendered.count("\n") + (
        1 if rendered and not rendered.endswith("\n") else 0
    )
    words = len(rendered.split())
    bytes_count = len(rendered.encode("utf-8"))
    est_tokens = estimate_tokens(rendered)

    warnings: list[str] = []
    if mode == EMode.LOCAL and est_tokens > LOCAL_MAX_EST_TOKENS:
        warnings.append(
            f"Local mode estimated size ({est_tokens} est. tokens) exceeds "
            f"the {LOCAL_MAX_EST_TOKENS} est. token guideline; mandatory rules "
            "were preserved without truncation."
        )
    elif mode == EMode.STANDARD and est_tokens > STANDARD_MAX_EST_TOKENS:
        warnings.append(
            f"Standard mode estimated size ({est_tokens} est. tokens) exceeds "
            f"the {STANDARD_MAX_EST_TOKENS} est. token guideline."
        )

    return RenderStats(
        mode=mode,
        profile=resolved.profile,
        modules=resolved.modules,
        version=resolved.version,
        total_rules=len(included_rules),
        mandatory_rules=mandatory_count,
        recommended_rules=recommended_count,
        project_rules=project_count,
        lines=lines,
        words=words,
        bytes_count=bytes_count,
        est_tokens=est_tokens,
        warnings=warnings,
    )
