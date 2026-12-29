"""Core data models, enums, and exception types for lagoagents."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

STANDARDS_VERSION: str = "2026.12.0"
DEFAULT_CONFIG_FILENAME: str = "lagoagents.toml"
DEFAULT_OUTPUT_FILENAME: str = "AGENTS.md"
DEFAULT_OVERRIDE_FILENAME: str = "AGENTS.override.md"
DEFAULT_PROJECT_RULES_RELPATH: str = "dev/agents/project.toml"


class EProfile(StrEnum):
    """Supported base language profiles."""

    PYTHON = "python"
    ZIG = "zig"
    PYTHON_ZIG = "python-zig"


class EModule(StrEnum):
    """Independently selectable specialist rule modules."""

    SCIENTIFIC = "scientific"
    PERFORMANCE = "performance"
    VERIFICATION = "verification"
    BENCHMARKING = "benchmarking"
    CYTHON = "cython"
    LAGOBIND = "lagobind"
    HIP = "hip"


class EMode(StrEnum):
    """Instruction generation density modes."""

    STANDARD = "standard"
    LOCAL = "local"


class EPriority(StrEnum):
    """Rule enforcement priority."""

    MANDATORY = "mandatory"
    RECOMMENDED = "recommended"


class EExceptionAction(StrEnum):
    """Explicit actions allowed for project-level rule exceptions."""

    RELAX = "relax"
    REPLACE = "replace"
    DISABLE = "disable"


class LagoagentsError(Exception):
    """Base error for all lagoagents failures."""


class ConfigError(LagoagentsError):
    """Raised when repository or project configuration is invalid."""


class VersionMismatchError(LagoagentsError):
    """Raised when pinned standards version does not match installed version."""


class RuleConflictError(LagoagentsError):
    """Raised when duplicate or conflicting rules/exceptions are detected."""


class FileProtectionError(LagoagentsError):
    """Raised when an operation would alter a manually authored file."""


@dataclass(slots=True)
class Rule:
    """Single canonical engineering or project rule."""

    rule_id: str
    section: str
    priority: EPriority
    instruction: str
    compact: str | None = None
    guidance: str | None = None
    rationale: str | None = None
    source: str | None = None
    profiles: tuple[EProfile, ...] = ()
    is_project: bool = False


@dataclass(slots=True)
class RuleException:
    """Explicit project-level exception modifying or disabling a shared rule."""

    rule_id: str
    action: EExceptionAction
    reason: str
    replacement: str | None = None


@dataclass(slots=True)
class GuideRef:
    """Reference to a detailed CAV style guide."""

    key: str
    title: str
    filename: str
    url: str


@dataclass(slots=True)
class SectionDef:
    """Ordered output section metadata."""

    section_id: str
    title: str


@dataclass(slots=True)
class WorkflowStage:
    """Stage-gate workflow entry defined by a project."""

    name: str
    summary: str
    bullets: tuple[str, ...] = ()
    commands: tuple[str, ...] = ()


@dataclass(slots=True)
class CommandGroup:
    """Named group of verified project build/test commands."""

    title: str
    commands: tuple[str, ...] = ()


@dataclass(slots=True)
class ProjectSpec:
    """Project-specific instructions, commands, rules, and exceptions."""

    name: str
    summary: str
    docs: tuple[str, ...] = ()
    workflow_note: str | None = None
    stages: tuple[WorkflowStage, ...] = ()
    command_groups: tuple[CommandGroup, ...] = ()
    rules: tuple[Rule, ...] = ()
    exceptions: tuple[RuleException, ...] = ()


@dataclass(slots=True)
class RepoConfig:
    """Parsed repository configuration from lagoagents.toml."""

    version: str
    profile: EProfile
    modules: tuple[EModule, ...] = ()
    project_rules_path: Path | None = None


@dataclass(slots=True)
class ResolvedStandards:
    """Fully composed, validated standards ready for rendering."""

    version: str
    profile: EProfile
    modules: tuple[EModule, ...]
    sections: tuple[SectionDef, ...]
    rules: tuple[Rule, ...]
    applied_exceptions: tuple[RuleException, ...]
    guides: tuple[GuideRef, ...]
    project: ProjectSpec | None = None


@dataclass(slots=True)
class RenderStats:
    """Quantitative metrics and warnings for a rendered instruction file."""

    mode: EMode
    profile: EProfile
    modules: tuple[EModule, ...]
    version: str
    total_rules: int
    mandatory_rules: int
    recommended_rules: int
    project_rules: int
    lines: int
    words: int
    bytes_count: int
    est_tokens: int
    warnings: list[str] = field(default_factory=list)
