"""Bundled standards loading, composition, and conflict resolution."""

from __future__ import annotations

import importlib.resources as importlib_resources
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lagoagents.models import (
    ConfigError,
    EExceptionAction,
    EModule,
    EPriority,
    EProfile,
    GuideRef,
    ProjectSpec,
    RepoConfig,
    ResolvedStandards,
    Rule,
    RuleConflictError,
    RuleException,
    SectionDef,
    VersionMismatchError,
)


@dataclass(slots=True)
class StandardsManifest:
    """Parsed metadata from bundled standards/manifest.toml."""

    version: str
    styleguides_base_url: str
    guides: dict[str, GuideRef]
    profile_sources: dict[EProfile, tuple[str, ...]]
    profile_guides: dict[EProfile, tuple[str, ...]]
    module_sources: dict[EModule, str]
    module_guides: dict[EModule, tuple[str, ...]]
    sections: tuple[SectionDef, ...]


def get_bundled_version() -> str:
    """Return the version of the currently installed bundled standards."""
    return load_manifest().version


def get_bundled_guides_dir() -> Path:
    """Return the filesystem directory containing bundled style guides."""
    ref = importlib_resources.files("lagoagents").joinpath("guides")
    return Path(str(ref))


def load_manifest() -> StandardsManifest:
    """Load and parse bundled standards/manifest.toml."""
    data = _read_bundled_toml("manifest")
    version = str(data["version"])
    base_url = str(data["styleguides_base_url"]).rstrip("/")

    guides: dict[str, GuideRef] = {}
    for key, entry in data["guides"].items():
        filename = str(entry["filename"])
        guides[key] = GuideRef(
            key=key,
            title=str(entry["title"]),
            filename=filename,
            url=f"{base_url}/{filename}",
        )

    profile_sources: dict[EProfile, tuple[str, ...]] = {}
    profile_guides: dict[EProfile, tuple[str, ...]] = {}
    for key, entry in data["profiles"].items():
        prof = EProfile(key)
        profile_sources[prof] = tuple(str(src) for src in entry["sources"])
        profile_guides[prof] = tuple(str(g) for g in entry["guides"])

    module_sources: dict[EModule, str] = {}
    module_guides: dict[EModule, tuple[str, ...]] = {}
    for key, entry in data["modules"].items():
        mod = EModule(key)
        module_sources[mod] = str(entry["source"])
        module_guides[mod] = tuple(str(g) for g in entry["guides"])

    sections = tuple(
        SectionDef(section_id=str(s["id"]), title=str(s["title"]))
        for s in data["sections"]
    )

    return StandardsManifest(
        version=version,
        styleguides_base_url=base_url,
        guides=guides,
        profile_sources=profile_sources,
        profile_guides=profile_guides,
        module_sources=module_sources,
        module_guides=module_guides,
        sections=sections,
    )


def resolve_standards(
    config: RepoConfig,
    project: ProjectSpec | None = None,
) -> ResolvedStandards:
    """Compose shared and project rules, checking version and conflicts."""
    manifest = load_manifest()

    if config.version != manifest.version:
        raise VersionMismatchError(
            f"Pinned standards version '{config.version}' does not match "
            f"installed lagoagents standards version '{manifest.version}'. "
            "Run 'lagoagents update' to update the pin or install the "
            "matching lagoagents release."
        )

    valid_sections = {sec.section_id for sec in manifest.sections}
    sources: list[str] = list(manifest.profile_sources[config.profile])
    for mod in config.modules:
        mod_src = manifest.module_sources[mod]
        if mod_src not in sources:
            sources.append(mod_src)

    shared_rules: list[Rule] = []
    seen_ids: dict[str, Rule] = {}
    for src_name in sources:
        for rule in _load_rule_file(src_name, valid_sections):
            if rule.profiles and config.profile not in rule.profiles:
                continue
            existing = seen_ids.get(rule.rule_id)
            if existing is not None:
                if existing != rule:
                    raise RuleConflictError(
                        f"Conflicting definitions for shared rule "
                        f"'{rule.rule_id}' in source '{src_name}'"
                    )
                continue
            seen_ids[rule.rule_id] = rule
            shared_rules.append(rule)

    applied_exceptions: list[RuleException] = []
    resolved_rules = shared_rules
    if project is not None:
        resolved_rules, applied_exceptions = _apply_exceptions(
            shared_rules, project.exceptions
        )
        resolved_rules = _append_project_rules(
            resolved_rules, project.rules, valid_sections
        )

    guides = _collect_guides(manifest, config)

    return ResolvedStandards(
        version=manifest.version,
        profile=config.profile,
        modules=config.modules,
        sections=manifest.sections,
        rules=tuple(resolved_rules),
        applied_exceptions=tuple(applied_exceptions),
        guides=guides,
        project=project,
    )


def _read_bundled_toml(relative_stem: str) -> dict[str, Any]:
    rel_path = f"standards/{relative_stem}.toml"
    resource = importlib_resources.files("lagoagents").joinpath(rel_path)
    raw = resource.read_text(encoding="utf-8")
    return tomllib.loads(raw)


def _load_rule_file(relative_stem: str, valid_sections: set[str]) -> list[Rule]:
    data = _read_bundled_toml(relative_stem)
    raw_rules = data.get("rules", [])
    rules: list[Rule] = []
    for entry in raw_rules:
        section = str(entry["section"])
        if section not in valid_sections:
            raise ConfigError(
                f"Unknown section '{section}' in bundled '{relative_stem}'"
            )
        raw_profiles = entry.get("profiles", [])
        rule_profiles = tuple(EProfile(str(p)) for p in raw_profiles)
        rules.append(
            Rule(
                rule_id=str(entry["id"]),
                section=section,
                priority=EPriority(str(entry["priority"])),
                instruction=str(entry["instruction"]).strip(),
                compact=(
                    str(entry["compact"]).strip()
                    if "compact" in entry
                    else None
                ),
                guidance=(
                    str(entry["guidance"]).strip()
                    if "guidance" in entry
                    else None
                ),
                rationale=(
                    str(entry["rationale"]).strip()
                    if "rationale" in entry
                    else None
                ),
                source=(
                    str(entry["source"]).strip() if "source" in entry else None
                ),
                profiles=rule_profiles,
                is_project=False,
            )
        )
    return rules


def _apply_exceptions(
    shared_rules: list[Rule],
    exceptions: tuple[RuleException, ...],
) -> tuple[list[Rule], list[RuleException]]:
    if not exceptions:
        return list(shared_rules), []

    exc_by_id: dict[str, RuleException] = {}
    for exc in exceptions:
        if exc.rule_id in exc_by_id:
            raise RuleConflictError(
                f"Duplicate exception declared for rule '{exc.rule_id}'"
            )
        exc_by_id[exc.rule_id] = exc

    shared_ids = {rule.rule_id for rule in shared_rules}
    missing = sorted(set(exc_by_id.keys()) - shared_ids)
    if missing:
        raise ConfigError(
            "Exception references inactive or unknown rule ID(s): "
            f"{', '.join(missing)}"
        )

    output: list[Rule] = []
    applied: list[RuleException] = []
    for rule in shared_rules:
        exc = exc_by_id.get(rule.rule_id)
        if exc is None:
            output.append(rule)
            continue

        applied.append(exc)
        if exc.action == EExceptionAction.DISABLE:
            continue

        if exc.action == EExceptionAction.RELAX:
            output.append(
                Rule(
                    rule_id=rule.rule_id,
                    section=rule.section,
                    priority=EPriority.RECOMMENDED,
                    instruction=rule.instruction,
                    compact=rule.compact,
                    guidance=rule.guidance,
                    rationale=rule.rationale,
                    source=rule.source,
                    profiles=rule.profiles,
                    is_project=rule.is_project,
                )
            )
            continue

        if exc.action == EExceptionAction.REPLACE:
            assert exc.replacement is not None
            output.append(
                Rule(
                    rule_id=rule.rule_id,
                    section=rule.section,
                    priority=rule.priority,
                    instruction=exc.replacement,
                    guidance=None,
                    rationale=rule.rationale,
                    source=rule.source,
                    is_project=True,
                )
            )

    return output, applied


def _append_project_rules(
    base_rules: list[Rule],
    project_rules: tuple[Rule, ...],
    valid_sections: set[str],
) -> list[Rule]:
    combined = list(base_rules)
    seen_ids = {rule.rule_id for rule in combined}
    for rule in project_rules:
        if rule.rule_id in seen_ids:
            raise RuleConflictError(
                f"Project rule ID '{rule.rule_id}' collides with an existing "
                "rule. Use an explicit [[exceptions]] entry to modify shared "
                "rules."
            )
        if rule.section not in valid_sections:
            raise ConfigError(
                f"Project rule '{rule.rule_id}' references unknown section "
                f"'{rule.section}'"
            )
        seen_ids.add(rule.rule_id)
        combined.append(rule)
    return combined


def _collect_guides(
    manifest: StandardsManifest, config: RepoConfig
) -> tuple[GuideRef, ...]:
    keys: list[str] = []
    for key in manifest.profile_guides[config.profile]:
        if key not in keys:
            keys.append(key)
    for mod in config.modules:
        for key in manifest.module_guides[mod]:
            if key not in keys:
                keys.append(key)
    return tuple(manifest.guides[key] for key in keys)
