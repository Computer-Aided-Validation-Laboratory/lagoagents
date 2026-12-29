"""Configuration loading, validation, and starter-file generation."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from lagoagents.models import (
    DEFAULT_CONFIG_FILENAME,
    DEFAULT_PROJECT_RULES_RELPATH,
    CommandGroup,
    ConfigError,
    EExceptionAction,
    EModule,
    EPriority,
    EProfile,
    ProjectSpec,
    RepoConfig,
    Rule,
    RuleException,
    WorkflowStage,
)

MODULE_ORDER: tuple[EModule, ...] = (
    EModule.SCIENTIFIC,
    EModule.PERFORMANCE,
    EModule.VERIFICATION,
    EModule.BENCHMARKING,
    EModule.CYTHON,
    EModule.LAGOBIND,
    EModule.HIP,
)


def load_toml_file(path: Path) -> dict[str, Any]:
    """Load and parse a TOML file, raising ConfigError on failure."""
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")
    if not path.is_file():
        raise ConfigError(f"Configuration path is not a file: {path}")

    try:
        raw_bytes = path.read_bytes()
        data = tomllib.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Failed to parse TOML file {path}: {exc}") from exc

    return data


def load_repo_config(repo_root: Path) -> RepoConfig:
    """Load and validate lagoagents.toml from the given repository root."""
    config_path = repo_root / DEFAULT_CONFIG_FILENAME
    data = load_toml_file(config_path)

    allowed_top = {"lagoagents", "modules", "project"}
    unknown_top = sorted(set(data.keys()) - allowed_top)
    if unknown_top:
        raise ConfigError(
            f"Unknown top-level section(s) in {config_path}: "
            f"{', '.join(unknown_top)}"
        )

    lago_section = data.get("lagoagents")
    if not isinstance(lago_section, dict):
        raise ConfigError(
            f"Missing required [lagoagents] table in {config_path}"
        )

    version = _require_non_empty_str(
        lago_section, "version", f"{config_path} [lagoagents]"
    )
    profile_raw = _require_non_empty_str(
        lago_section, "profile", f"{config_path} [lagoagents]"
    )
    profile = parse_profile(profile_raw)

    unknown_lago = sorted(set(lago_section.keys()) - {"version", "profile"})
    if unknown_lago:
        raise ConfigError(
            f"Unknown key(s) in [lagoagents]: {', '.join(unknown_lago)}"
        )

    modules = _parse_modules_table(data.get("modules"), config_path)
    project_rules_path = _parse_project_table(
        data.get("project"), repo_root, config_path
    )

    return RepoConfig(
        version=version,
        profile=profile,
        modules=modules,
        project_rules_path=project_rules_path,
    )


def parse_profile(value: str) -> EProfile:
    """Parse a profile string into EProfile or raise ConfigError."""
    try:
        return EProfile(value)
    except ValueError as exc:
        valid = ", ".join(item.value for item in EProfile)
        raise ConfigError(
            f"Invalid profile '{value}'. Expected one of: {valid}"
        ) from exc


def parse_module(value: str) -> EModule:
    """Parse a module name into EModule or raise ConfigError."""
    try:
        return EModule(value)
    except ValueError as exc:
        valid = ", ".join(item.value for item in EModule)
        raise ConfigError(
            f"Invalid module '{value}'. Expected one of: {valid}"
        ) from exc


def load_project_spec(path: Path) -> ProjectSpec:
    """Load and validate a project-specific TOML specification."""
    data = load_toml_file(path)

    allowed_top = {"project", "workflow", "commands", "rules", "exceptions"}
    unknown_top = sorted(set(data.keys()) - allowed_top)
    if unknown_top:
        raise ConfigError(
            f"Unknown top-level key(s) in {path}: {', '.join(unknown_top)}"
        )

    proj_table = data.get("project")
    if not isinstance(proj_table, dict):
        raise ConfigError(f"Missing required [project] table in {path}")

    name = _require_non_empty_str(proj_table, "name", f"{path} [project]")
    summary = _require_non_empty_str(proj_table, "summary", f"{path} [project]")
    docs = _parse_str_tuple(proj_table.get("docs", []), f"{path} project.docs")

    unknown_proj = sorted(set(proj_table.keys()) - {"name", "summary", "docs"})
    if unknown_proj:
        raise ConfigError(
            f"Unknown key(s) in [project] of {path}: {', '.join(unknown_proj)}"
        )

    workflow_note, stages = _parse_workflow(data.get("workflow"), path)
    command_groups = _parse_command_groups(data.get("commands"), path)
    rules = _parse_project_rules(data.get("rules", []), path)
    exceptions = _parse_exceptions(data.get("exceptions", []), path)

    return ProjectSpec(
        name=name,
        summary=summary,
        docs=docs,
        workflow_note=workflow_note,
        stages=stages,
        command_groups=command_groups,
        rules=rules,
        exceptions=exceptions,
    )


def render_repo_config_toml(config: RepoConfig) -> str:
    """Serialise RepoConfig to deterministic, human-readable TOML."""
    lines: list[str] = [
        "[lagoagents]",
        f'version = "{config.version}"',
        f'profile = "{config.profile.value}"',
        "",
        "[modules]",
    ]
    enabled = set(config.modules)
    for mod in MODULE_ORDER:
        flag = "true" if mod in enabled else "false"
        lines.append(f"{mod.value} = {flag}")

    if config.project_rules_path is not None:
        rel_posix = config.project_rules_path.as_posix()
        lines.extend(
            [
                "",
                "[project]",
                f'rules = "{rel_posix}"',
            ]
        )

    lines.append("")
    return "\n".join(lines)


def render_starter_project_toml(project_name: str, profile: EProfile) -> str:
    """Create a starter dev/agents/project.toml template."""
    cmd_hint = (
        '["pytest"]'
        if profile == EProfile.PYTHON
        else '["zig fmt --check .", "zig build test"]'
    )
    return (
        "[project]\n"
        f'name = "{project_name}"\n'
        'summary = "Short description of the project and its primary goal."\n'
        'docs = ["README.md"]\n'
        "\n"
        "[[commands]]\n"
        'title = "Verification"\n'
        f"commands = {cmd_hint}\n"
        "\n"
        "# Add project-specific rules below:\n"
        "# [[rules]]\n"
        '# id = "PROJ-001"\n'
        '# priority = "mandatory"\n'
        '# instruction = "Project-specific requirement."\n'
    )


def _parse_modules_table(
    raw_modules: Any, config_path: Path
) -> tuple[EModule, ...]:
    if raw_modules is None:
        return ()
    if not isinstance(raw_modules, dict):
        raise ConfigError(f"[modules] in {config_path} must be a table")

    enabled: set[EModule] = set()
    for key, val in raw_modules.items():
        mod = parse_module(str(key))
        if not isinstance(val, bool):
            raise ConfigError(
                f"[modules].{key} in {config_path} must be a boolean"
            )
        if val:
            enabled.add(mod)

    return tuple(mod for mod in MODULE_ORDER if mod in enabled)


def _parse_project_table(
    raw_project: Any, repo_root: Path, config_path: Path
) -> Path | None:
    if raw_project is None:
        default_path = repo_root / DEFAULT_PROJECT_RULES_RELPATH
        if default_path.exists():
            return Path(DEFAULT_PROJECT_RULES_RELPATH)
        return None

    if not isinstance(raw_project, dict):
        raise ConfigError(f"[project] in {config_path} must be a table")

    unknown = sorted(set(raw_project.keys()) - {"rules"})
    if unknown:
        raise ConfigError(
            f"Unknown key(s) in [project] of {config_path}: "
            f"{', '.join(unknown)}"
        )

    rules_val = raw_project.get("rules")
    if rules_val is None:
        return None
    if not isinstance(rules_val, str) or not rules_val.strip():
        raise ConfigError(
            f"[project].rules in {config_path} must be a non-empty path string"
        )
    return Path(rules_val)


def _parse_workflow(
    raw_workflow: Any, path: Path
) -> tuple[str | None, tuple[WorkflowStage, ...]]:
    if raw_workflow is None:
        return None, ()
    if not isinstance(raw_workflow, dict):
        raise ConfigError(f"[workflow] in {path} must be a table")

    note_raw = raw_workflow.get("note")
    note: str | None = None
    if note_raw is not None:
        if not isinstance(note_raw, str) or not note_raw.strip():
            raise ConfigError(f"[workflow].note in {path} must be a string")
        note = note_raw.strip()

    raw_stages = raw_workflow.get("stages", [])
    if not isinstance(raw_stages, list):
        raise ConfigError(f"[workflow].stages in {path} must be a list")

    stages: list[WorkflowStage] = []
    for idx, item in enumerate(raw_stages):
        if not isinstance(item, dict):
            raise ConfigError(
                f"workflow.stages[{idx}] in {path} must be a table"
            )
        ctx = f"{path} workflow.stages[{idx}]"
        stage_name = _require_non_empty_str(item, "name", ctx)
        stage_summary = _require_non_empty_str(item, "summary", ctx)
        bullets = _parse_str_tuple(item.get("bullets", []), f"{ctx}.bullets")
        commands = _parse_str_tuple(item.get("commands", []), f"{ctx}.commands")
        stages.append(
            WorkflowStage(
                name=stage_name,
                summary=stage_summary,
                bullets=bullets,
                commands=commands,
            )
        )

    return note, tuple(stages)


def _parse_command_groups(
    raw_commands: Any, path: Path
) -> tuple[CommandGroup, ...]:
    if raw_commands is None:
        return ()
    if not isinstance(raw_commands, list):
        raise ConfigError(f"[[commands]] in {path} must be a list of tables")

    groups: list[CommandGroup] = []
    for idx, item in enumerate(raw_commands):
        if not isinstance(item, dict):
            raise ConfigError(f"commands[{idx}] in {path} must be a table")
        ctx = f"{path} commands[{idx}]"
        title = _require_non_empty_str(item, "title", ctx)
        cmds = _parse_str_tuple(item.get("commands", []), f"{ctx}.commands")
        if not cmds:
            raise ConfigError(f"{ctx}.commands must contain at least 1 command")
        groups.append(CommandGroup(title=title, commands=cmds))

    return tuple(groups)


def _parse_project_rules(raw_rules: Any, path: Path) -> tuple[Rule, ...]:
    if not isinstance(raw_rules, list):
        raise ConfigError(f"[[rules]] in {path} must be a list of tables")

    parsed: list[Rule] = []
    for idx, item in enumerate(raw_rules):
        if not isinstance(item, dict):
            raise ConfigError(f"rules[{idx}] in {path} must be a table")
        ctx = f"{path} rules[{idx}]"
        rule_id = _require_non_empty_str(item, "id", ctx)
        priority_raw = _require_non_empty_str(item, "priority", ctx)
        priority = _parse_priority(priority_raw, ctx)
        instruction = _require_non_empty_str(item, "instruction", ctx)
        compact = _optional_str(item.get("compact"), f"{ctx}.compact")
        section = _optional_str(item.get("section"), f"{ctx}.section")
        guidance = _optional_str(item.get("guidance"), f"{ctx}.guidance")
        rationale = _optional_str(item.get("rationale"), f"{ctx}.rationale")
        source = _optional_str(item.get("source"), f"{ctx}.source")
        parsed.append(
            Rule(
                rule_id=rule_id,
                section=section or "project",
                priority=priority,
                instruction=instruction,
                compact=compact,
                guidance=guidance,
                rationale=rationale,
                source=source,
                is_project=True,
            )
        )

    return tuple(parsed)


def _parse_exceptions(
    raw_exceptions: Any, path: Path
) -> tuple[RuleException, ...]:
    if not isinstance(raw_exceptions, list):
        raise ConfigError(f"[[exceptions]] in {path} must be a list of tables")

    parsed: list[RuleException] = []
    for idx, item in enumerate(raw_exceptions):
        if not isinstance(item, dict):
            raise ConfigError(f"exceptions[{idx}] in {path} must be a table")
        ctx = f"{path} exceptions[{idx}]"
        rule_id = _require_non_empty_str(item, "rule_id", ctx)
        action_raw = _require_non_empty_str(item, "action", ctx)
        try:
            action = EExceptionAction(action_raw)
        except ValueError as exc:
            valid = ", ".join(val.value for val in EExceptionAction)
            raise ConfigError(
                f"Invalid action '{action_raw}' in {ctx}. Expected: {valid}"
            ) from exc
        reason = _require_non_empty_str(item, "reason", ctx)
        replacement = _optional_str(
            item.get("replacement"), f"{ctx}.replacement"
        )
        if action == EExceptionAction.REPLACE and replacement is None:
            raise ConfigError(
                f"{ctx}: action='replace' requires a non-empty 'replacement'"
            )
        parsed.append(
            RuleException(
                rule_id=rule_id,
                action=action,
                reason=reason,
                replacement=replacement,
            )
        )

    return tuple(parsed)


def _parse_priority(value: str, context: str) -> EPriority:
    try:
        return EPriority(value)
    except ValueError as exc:
        valid = ", ".join(item.value for item in EPriority)
        raise ConfigError(
            f"Invalid priority '{value}' in {context}. Expected: {valid}"
        ) from exc


def _require_non_empty_str(
    table: dict[str, Any], key: str, context: str
) -> str:
    val = table.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ConfigError(f"Missing or empty string '{key}' in {context}")
    return val.strip()


def _optional_str(val: Any, context: str) -> str | None:
    if val is None:
        return None
    if not isinstance(val, str) or not val.strip():
        raise ConfigError(f"Optional field {context} must be a non-empty str")
    return val.strip()


def _parse_str_tuple(raw: Any, context: str) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise ConfigError(f"{context} must be a list of strings")
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(
                f"All entries in {context} must be non-empty strings"
            )
        result.append(item.strip())
    return tuple(result)
