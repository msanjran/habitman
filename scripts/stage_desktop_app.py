"""Put together the folder that `flet build` turns into the desktop app.

    python scripts/stage_desktop_app.py                      # → build/desktop-app/
    python scripts/stage_desktop_app.py OUT --expect-tag v1.2.0

Why a separate folder: `flet build` packages one folder as the app, runs `main.py` in it and serves
that folder's `assets/`. In the repo, the code is the `habitman` package and its assets live inside
it (so `uv tool install` users get them). This script lays the same files out the way Flet wants:

    build/desktop-app/
    ├── main.py          ← starts the GUI
    ├── pyproject.toml   ← version, dependencies (incl. the gui + ai extras), [tool.flet] settings
    ├── assets/          ← copy of habitman/assets (+ icon.png)
    └── habitman/        ← copy of the package (without assets), plus a VERSION file

Nothing here is committed: `build/` is in .gitignore.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "habitman"
sys.path.insert(0, str(ROOT))
from habitman.updates import same_version  # noqa: E402  (needs ROOT on the path first)

LAUNCHER = '''\
"""Entry point of the desktop app (made by scripts/stage_desktop_app.py; `habitman gui` doesn't use it)."""
import flet as ft

from habitman.gui import main

ft.run(main)
'''

EXTRAS_IN_APP = ("gui", "ai")                      # the app always has the GUI and the assistant
NOT_IN_APP = {"flet-cli", "flet-desktop", "flet-web"}   # build tools; the app brings its own window


def name_of(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return match.group(1).lower().replace("_", "-") if match else requirement


def app_dependencies(project: dict) -> list[str]:
    wanted = list(project.get("dependencies", []))
    for extra in EXTRAS_IN_APP:
        wanted += project.get("optional-dependencies", {}).get(extra, [])
    result: dict[str, str] = {}
    for requirement in wanted:
        name = name_of(requirement)
        if name in NOT_IN_APP:
            continue
        if name == "flet":
            requirement = "flet"   # drop [all] etc.; flet build pins it to its own version
        result.setdefault(name, requirement)
    return list(result.values())


def toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value)   # a JSON string is a valid TOML basic string
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    raise TypeError(f"can't write {value!r} to TOML")


def toml_table(name: str, table: dict) -> list[str]:
    lines = [f"[{name}]"]
    lines += [f"{key} = {toml_value(value)}" for key, value in table.items() if not isinstance(value, dict)]
    for key, value in table.items():
        if isinstance(value, dict):
            lines += ["", *toml_table(f"{name}.{key}", value)]
    return lines


def stage(out: Path, expect_tag: str | None) -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    version = project["version"]
    if expect_tag and not same_version(expect_tag, version):
        sys.exit(f"Tag {expect_tag} doesn't match version {version!r} in pyproject.toml. "
                 "Bump the version, commit, and tag that commit.")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    shutil.copytree(PACKAGE, out / "habitman", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "assets"))
    (out / "habitman" / "VERSION").write_text(version + "\n", encoding="utf-8")
    shutil.copytree(PACKAGE / "assets", out / "assets", ignore=shutil.ignore_patterns(".DS_Store"))
    if not (out / "assets" / "icon.png").exists():
        fallback = out / "assets" / "assistant" / "agent-icon.png"
        print("note: no habitman/assets/icon.png (1024×1024 recommended); using the assistant's icon")
        shutil.copyfile(fallback, out / "assets" / "icon.png")
    (out / "main.py").write_text(LAUNCHER, encoding="utf-8")

    app_project = {
        "name": project["name"],
        "version": version,
        "description": project.get("description", "habit tracker"),
        "requires-python": project.get("requires-python", ">=3.11"),
        "dependencies": app_dependencies(project),
    }
    lines = toml_table("project", app_project)
    flet_settings = pyproject.get("tool", {}).get("flet")
    if flet_settings:
        lines += ["", *toml_table("tool.flet", flet_settings)]
    (out / "pyproject.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"staged habitman {version} in {out}")
    print("dependencies:", ", ".join(app_project["dependencies"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", nargs="?", default=str(ROOT / "build" / "desktop-app"))
    parser.add_argument("--expect-tag", help="fail unless pyproject's version matches this tag (e.g. v1.2.0)")
    args = parser.parse_args()
    stage(Path(args.out).resolve(), args.expect_tag)


if __name__ == "__main__":
    main()