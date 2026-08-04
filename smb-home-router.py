#!/usr/bin/env python3
"""
Watch an SMB-mounted inbox and move new files to configured home folders.

Designed for Proxmox / Debian LXC: mount the share separately (fstab or
mount-smb.sh), point watch_dir at the mount, and define routes in config.yaml.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import logging
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except ImportError as exc:
    raise SystemExit(
        "PyYAML is required. On Debian/Proxmox: apt install python3-yaml"
    ) from exc


DEFAULT_CONFIG = Path("/etc/smb-home-router/config.yaml")


@dataclass
class Route:
    name: str
    home: Path
    extensions: set[str] = field(default_factory=set)
    globs: list[str] = field(default_factory=list)
    regex: re.Pattern[str] | None = None


@dataclass
class Config:
    watch_dir: Path
    poll_seconds: int = 10
    settle_seconds: int = 30
    settle_checks: int = 3
    action: str = "move"
    log_file: Path | None = None
    state_file: Path = Path("/var/lib/smb-home-router/state.json")
    include_hidden: bool = False
    delete_empty_dirs: bool = False
    routes: list[Route] = field(default_factory=list)


def load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Config root must be a mapping: {path}")
    return data


def parse_config(path: Path) -> Config:
    raw = load_yaml(path)
    watch_dir = Path(raw["watch_dir"]).expanduser()
    routes: list[Route] = []
    for item in raw.get("routes") or []:
        if not isinstance(item, dict):
            raise ValueError("Each route must be a mapping")
        name = str(item.get("name") or "route")
        home = Path(str(item["home"]).expanduser())
        extensions = {
            ext.lower().lstrip(".")
            for ext in (item.get("extensions") or [])
        }
        globs = [str(g) for g in (item.get("globs") or [])]
        regex_raw = item.get("regex")
        regex = re.compile(str(regex_raw), re.IGNORECASE) if regex_raw else None
        routes.append(
            Route(
                name=name,
                home=home,
                extensions=extensions,
                globs=globs,
                regex=regex,
            )
        )
    if not routes:
        raise ValueError("At least one route is required (use a default route last)")

    return Config(
        watch_dir=watch_dir,
        poll_seconds=int(raw.get("poll_seconds", 10)),
        settle_seconds=int(raw.get("settle_seconds", 30)),
        settle_checks=int(raw.get("settle_checks", 3)),
        action=str(raw.get("action", "move")).lower(),
        log_file=Path(raw["log_file"]).expanduser() if raw.get("log_file") else None,
        state_file=Path(raw.get("state_file", "/var/lib/smb-home-router/state.json")).expanduser(),
        include_hidden=bool(raw.get("include_hidden", False)),
        delete_empty_dirs=bool(raw.get("delete_empty_dirs", False)),
        routes=routes,
    )


def setup_logging(log_file: Path | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )


def load_state(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return {str(x) for x in data}
    except (OSError, json.JSONDecodeError):
        logging.warning("Could not read state file %s; starting fresh", path)
    return set()


def save_state(path: Path, seen: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(seen), indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def iter_files(root: Path, include_hidden: bool) -> list[Path]:
    files: list[Path] = []
    if not root.exists():
        return files
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if not include_hidden and any(part.startswith(".") for part in rel.parts):
            continue
        files.append(path)
    return files


def file_is_stable(path: Path, settle_seconds: int, settle_checks: int) -> bool:
    if settle_seconds <= 0:
        return True
    last_size = -1
    stable_reads = 0
    deadline = time.monotonic() + settle_seconds
    while time.monotonic() < deadline:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False
        if size == last_size and size >= 0:
            stable_reads += 1
            if stable_reads >= settle_checks:
                return True
        else:
            stable_reads = 0
            last_size = size
        time.sleep(max(settle_seconds / max(settle_checks * 2, 1), 1))
    return False


def choose_route(path: Path, routes: list[Route]) -> Route:
    name = path.name
    ext = path.suffix.lower().lstrip(".")
    for route in routes:
        if route.extensions and ext in route.extensions:
            return route
        if any(fnmatch.fnmatch(name, pattern) for pattern in route.globs):
            return route
        if route.regex and route.regex.search(name):
            return route
    return routes[-1]


def unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def transfer_file(src: Path, dest: Path, action: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    final_dest = unique_destination(dest)
    if action == "copy":
        shutil.copy2(src, final_dest)
    elif action == "move":
        shutil.move(str(src), str(final_dest))
    else:
        raise ValueError(f"Unsupported action: {action}")
    logging.info("%s -> %s (%s)", src, final_dest, action)


def prune_empty_dirs(root: Path, watch_dir: Path) -> None:
    if root == watch_dir:
        return
    try:
        root.rmdir()
    except OSError:
        return
    prune_empty_dirs(root.parent, watch_dir)


def process_once(cfg: Config, seen: set[str]) -> set[str]:
    if not cfg.watch_dir.is_dir():
        logging.error("Watch dir missing or not a directory: %s", cfg.watch_dir)
        return seen

    for src in iter_files(cfg.watch_dir, cfg.include_hidden):
        key = str(src.resolve())
        if key in seen:
            continue
        if not file_is_stable(src, cfg.settle_seconds, cfg.settle_checks):
            logging.info("Still uploading, will retry: %s", src)
            continue

        route = choose_route(src, cfg.routes)
        dest = route.home / src.name
        try:
            transfer_file(src, dest, cfg.action)
            seen.add(key)
            if cfg.delete_empty_dirs:
                prune_empty_dirs(src.parent, cfg.watch_dir)
        except Exception:
            logging.exception("Failed to route %s to %s", src, dest)

    return seen


def run_daemon(cfg: Config) -> int:
    seen = load_state(cfg.state_file)
    logging.info(
        "Watching %s every %ss (action=%s, routes=%s)",
        cfg.watch_dir,
        cfg.poll_seconds,
        cfg.action,
        ", ".join(r.name for r in cfg.routes),
    )
    while True:
        seen = process_once(cfg, seen)
        save_state(cfg.state_file, seen)
        time.sleep(cfg.poll_seconds)


def run_once(cfg: Config) -> int:
    seen = load_state(cfg.state_file)
    seen = process_once(cfg, seen)
    save_state(cfg.state_file, seen)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Route new SMB inbox files to home folders")
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help=f"Config file (default: {DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process existing files once and exit",
    )
    args = parser.parse_args()

    if not args.config.exists():
        logging.error("Config not found: %s", args.config)
        return 1

    cfg = parse_config(args.config)
    setup_logging(cfg.log_file)

    if args.once:
        return run_once(cfg)
    return run_daemon(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
