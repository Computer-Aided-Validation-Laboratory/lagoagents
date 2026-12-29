"""Composable engineering standards and coding agent instructions."""

from lagoagents.config import load_project_spec, load_repo_config
from lagoagents.loader import get_bundled_version, resolve_standards
from lagoagents.metrics import compute_render_stats, estimate_tokens
from lagoagents.models import (
    STANDARDS_VERSION,
    EMode,
    EModule,
    EPriority,
    EProfile,
    LagoagentsError,
)
from lagoagents.renderer import render_instructions

__version__: str = STANDARDS_VERSION

__all__ = [
    "__version__",
    "EMode",
    "EModule",
    "EPriority",
    "EProfile",
    "LagoagentsError",
    "compute_render_stats",
    "estimate_tokens",
    "get_bundled_version",
    "load_project_spec",
    "load_repo_config",
    "render_instructions",
    "resolve_standards",
]
