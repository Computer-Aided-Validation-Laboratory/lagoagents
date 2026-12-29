"""Command-line interface for lagoagents."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from lagoagents.config import (
    load_project_spec,
    load_repo_config,
    parse_module,
    parse_profile,
    render_repo_config_toml,
    render_starter_project_toml,
)
from lagoagents.files import (
    assert_safe_to_overwrite,
    ensure_gitignore_entry,
    is_generated_file,
    write_text_atomic,
)
from lagoagents.loader import (
    get_bundled_guides_dir,
    get_bundled_version,
    load_manifest,
    resolve_standards,
)
from lagoagents.metrics import compute_render_stats
from lagoagents.models import (
    DEFAULT_CONFIG_FILENAME,
    DEFAULT_OUTPUT_FILENAME,
    DEFAULT_OVERRIDE_FILENAME,
    DEFAULT_PROJECT_RULES_RELPATH,
    ConfigError,
    EMode,
    EModule,
    FileProtectionError,
    LagoagentsError,
    ProjectSpec,
    RenderStats,
    RepoConfig,
    ResolvedStandards,
)
from lagoagents.renderer import render_instructions


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argparse CLI parser."""
    parser = argparse.ArgumentParser(
        prog="lagoagents",
        description=(
            "Composable engineering standards and coding agent instructions."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"lagoagents {get_bundled_version()}",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Target repository root (defaults to current working directory).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser(
        "init", help="Initialise lagoagents.toml and starter project rules."
    )
    init_p.add_argument(
        "--profile",
        required=True,
        choices=["python", "zig", "python-zig"],
        help="Base language profile.",
    )
    init_p.add_argument(
        "--module",
        action="append",
        default=[],
        help="Enable an optional module (repeatable).",
    )
    init_p.add_argument(
        "--name",
        default=None,
        help="Project display name (defaults to directory name).",
    )
    init_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing lagoagents.toml / starter project.toml.",
    )

    sync_p = sub.add_parser(
        "sync", help="Generate committed standard AGENTS.md."
    )
    sync_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing manually authored AGENTS.md.",
    )

    override_p = sub.add_parser(
        "override",
        help="Generate gitignored AGENTS.override.md (leaves AGENTS.md).",
    )
    override_p.add_argument(
        "mode",
        choices=[EMode.LOCAL.value],
        help="Override density mode to generate.",
    )
    override_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing manually authored AGENTS.override.md.",
    )
    override_p.add_argument(
        "--no-gitignore",
        action="store_true",
        help="Do not automatically add AGENTS.override.md to .gitignore.",
    )

    reset_p = sub.add_parser(
        "reset", help="Remove generated AGENTS.override.md."
    )
    reset_p.add_argument(
        "--force",
        action="store_true",
        help="Remove AGENTS.override.md even if manually authored.",
    )

    sub.add_parser(
        "check",
        help="Verify committed AGENTS.md matches canonical config (CI mode).",
    )
    sub.add_parser(
        "stats",
        help="Report rule counts, sizes, and estimated tokens for all modes.",
    )

    update_p = sub.add_parser(
        "update",
        help="Update pinned version in lagoagents.toml to installed standards.",
    )
    update_p.add_argument(
        "--no-sync",
        action="store_true",
        help="Only update lagoagents.toml without regenerating AGENTS.md.",
    )
    update_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing manually authored AGENTS.md when syncing.",
    )

    sub.add_parser(
        "guides",
        help="Show canonical GitHub URLs and local bundled style guide paths.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a POSIX exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    repo_root = (args.repo or Path.cwd()).resolve()

    try:
        return _dispatch(args, repo_root)
    except LagoagentsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace, repo_root: Path) -> int:
    cmd = str(args.command)
    if cmd == "init":
        return _cmd_init(args, repo_root)
    if cmd == "sync":
        return _cmd_sync(repo_root, force=bool(args.force))
    if cmd == "override":
        return _cmd_override(
            repo_root,
            mode=EMode(args.mode),
            force=bool(args.force),
            update_gitignore=not bool(args.no_gitignore),
        )
    if cmd == "reset":
        return _cmd_reset(repo_root, force=bool(args.force))
    if cmd == "check":
        return _cmd_check(repo_root)
    if cmd == "stats":
        return _cmd_stats(repo_root)
    if cmd == "update":
        return _cmd_update(
            repo_root,
            sync_after=not bool(args.no_sync),
            force=bool(args.force),
        )
    if cmd == "guides":
        return _cmd_guides()
    raise ConfigError(f"Unknown command: {cmd}")


def _load_resolved(repo_root: Path) -> tuple[RepoConfig, ResolvedStandards]:
    config = load_repo_config(repo_root)
    project: ProjectSpec | None = None
    if config.project_rules_path is not None:
        proj_path = (repo_root / config.project_rules_path).resolve()
        project = load_project_spec(proj_path)
    resolved = resolve_standards(config, project)
    return config, resolved


def _cmd_init(args: argparse.Namespace, repo_root: Path) -> int:
    config_path = repo_root / DEFAULT_CONFIG_FILENAME
    project_path = repo_root / DEFAULT_PROJECT_RULES_RELPATH
    force = bool(args.force)

    if config_path.exists() and not force:
        raise FileProtectionError(
            f"{config_path} already exists. Pass --force to overwrite."
        )
    if project_path.exists() and not force:
        raise FileProtectionError(
            f"{project_path} already exists. Pass --force to overwrite."
        )

    profile = parse_profile(str(args.profile))
    modules: tuple[EModule, ...] = tuple(
        parse_module(str(item)) for item in args.module
    )
    version = get_bundled_version()
    project_name = str(args.name) if args.name else repo_root.name

    config = RepoConfig(
        version=version,
        profile=profile,
        modules=modules,
        project_rules_path=Path(DEFAULT_PROJECT_RULES_RELPATH),
    )
    write_text_atomic(config_path, render_repo_config_toml(config))
    write_text_atomic(
        project_path, render_starter_project_toml(project_name, profile)
    )
    gitignore_changed = ensure_gitignore_entry(
        repo_root, DEFAULT_OVERRIDE_FILENAME
    )

    print(
        f"Initialised {config_path} "
        f"(version {version}, profile {profile.value})"
    )
    print(f"Created starter project rules at {project_path}")
    if gitignore_changed:
        print(f"Added {DEFAULT_OVERRIDE_FILENAME} to .gitignore")
    print("Next: edit project rules and run `lagoagents sync`.")
    return 0


def _cmd_sync(repo_root: Path, *, force: bool) -> int:
    _, resolved = _load_resolved(repo_root)
    output_path = repo_root / DEFAULT_OUTPUT_FILENAME
    assert_safe_to_overwrite(output_path, force=force)

    rendered = render_instructions(resolved, EMode.STANDARD)
    stats = compute_render_stats(rendered, resolved, EMode.STANDARD)
    write_text_atomic(output_path, rendered)

    print(
        f"Wrote {output_path} ({stats.lines} lines, "
        f"~{stats.est_tokens} est. tokens, {stats.total_rules} rules)"
    )
    _print_warnings(stats)
    return 0


def _cmd_override(
    repo_root: Path,
    *,
    mode: EMode,
    force: bool,
    update_gitignore: bool,
) -> int:
    _, resolved = _load_resolved(repo_root)
    override_path = repo_root / DEFAULT_OVERRIDE_FILENAME
    assert_safe_to_overwrite(override_path, force=force)

    rendered = render_instructions(resolved, mode)
    stats = compute_render_stats(rendered, resolved, mode)
    write_text_atomic(override_path, rendered)

    if update_gitignore:
        ensure_gitignore_entry(repo_root, DEFAULT_OVERRIDE_FILENAME)

    print(
        f"Wrote {override_path} (mode={mode.value}, {stats.lines} lines, "
        f"~{stats.est_tokens} est. tokens, {stats.mandatory_rules} mandatory)"
    )
    _print_warnings(stats)
    return 0


def _cmd_reset(repo_root: Path, *, force: bool) -> int:
    override_path = repo_root / DEFAULT_OVERRIDE_FILENAME
    if not override_path.exists():
        print(f"No {DEFAULT_OVERRIDE_FILENAME} present; nothing to remove.")
        return 0
    if not force and not is_generated_file(override_path):
        raise FileProtectionError(
            f"Refusing to remove manually authored '{override_path}'. "
            "Pass --force to delete it."
        )
    override_path.unlink()
    print(f"Removed {override_path}")
    return 0


def _cmd_check(repo_root: Path) -> int:
    _, resolved = _load_resolved(repo_root)
    output_path = repo_root / DEFAULT_OUTPUT_FILENAME
    if not output_path.exists():
        print(
            f"check failed: {output_path} does not exist. "
            "Run `lagoagents sync`.",
            file=sys.stderr,
        )
        return 1

    expected = render_instructions(resolved, EMode.STANDARD)
    actual = output_path.read_text(encoding="utf-8")
    if actual != expected:
        print(
            f"check failed: {output_path} is out of date with canonical "
            "standards/config. Run `lagoagents sync`.",
            file=sys.stderr,
        )
        return 1

    print(
        f"check passed: {output_path} matches lagoagents {resolved.version} "
        f"({resolved.profile.value})"
    )
    return 0


def _cmd_stats(repo_root: Path) -> int:
    _, resolved = _load_resolved(repo_root)
    modules_str = (
        ", ".join(mod.value for mod in resolved.modules)
        if resolved.modules
        else "none"
    )
    print(f"Version : {resolved.version}")
    print(f"Profile : {resolved.profile.value}")
    print(f"Modules : {modules_str}")
    print("")
    for mode in (EMode.STANDARD, EMode.LOCAL):
        rendered = render_instructions(resolved, mode)
        stats = compute_render_stats(rendered, resolved, mode)
        print(
            f"[{mode.value}] rules={stats.total_rules} "
            f"(mandatory={stats.mandatory_rules}, "
            f"recommended={stats.recommended_rules}, "
            f"project={stats.project_rules}) | "
            f"lines={stats.lines} words={stats.words} "
            f"bytes={stats.bytes_count} "
            f"est_tokens={stats.est_tokens} (heuristic ~4 chars/token)"
        )
        _print_warnings(stats)
    return 0


def _cmd_update(repo_root: Path, *, sync_after: bool, force: bool) -> int:
    config = load_repo_config(repo_root)
    latest = get_bundled_version()
    old_version = config.version

    updated = RepoConfig(
        version=latest,
        profile=config.profile,
        modules=config.modules,
        project_rules_path=config.project_rules_path,
    )
    config_path = repo_root / DEFAULT_CONFIG_FILENAME
    write_text_atomic(config_path, render_repo_config_toml(updated))
    print(f"Updated {config_path}: {old_version} -> {latest}")

    if sync_after:
        return _cmd_sync(repo_root, force=force)
    return 0


def _cmd_guides() -> int:
    manifest = load_manifest()
    guides_dir = get_bundled_guides_dir()
    print(f"Standards version : {manifest.version}")
    print(f"Bundled directory : {guides_dir}")
    print("")
    for guide in manifest.guides.values():
        local_path = guides_dir / guide.filename
        status = "bundled" if local_path.is_file() else "missing"
        print(f"- {guide.title}")
        print(f"  url   : {guide.url}")
        print(f"  local : {local_path} ({status})")
    return 0


def _print_warnings(stats: RenderStats) -> None:
    for warn in stats.warnings:
        print(f"warning: {warn}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
