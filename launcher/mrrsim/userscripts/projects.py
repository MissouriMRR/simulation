"""Project folders: a student's existing codebase, run from the window without copying anything.

In the window the student chooses a project's root folder, ticks the files of it to run and names each one; they are
listed under a group of the project's own, which the student can rename. The files offered are the ones with an
`if __name__ == "__main__":` block, at any depth, plus every file in the project's top folder (a project with neither
offers all of its files). When one is run, the whole project folder is what the script container sees (read-only,
as /work, and on the import path), so `import mylib` finds the project's own modules and packages
wherever the entry file sits. Nothing is run or imported here; files are only parsed.

The groups are remembered in Documents\\MRRSimulator\\scripts.json. The project folders of earlier versions
(projects.json) become groups while there is no scripts.json yet.
"""
from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from ..core import paths
from . import scripts

MAX_FILES = 3000            # a folder with more Python files than this is not a flight codebase (probably a virtual environment)
MAX_FILE_BYTES = 1_000_000  # bigger files are not parsed
SKIP_DIRS = {"venv", "env", "site-packages", "node_modules", "build", "dist", "htmlcov"}
NOT_ENTRIES = {"setup.py", "conftest.py"}


@dataclass
class Picked:
    """A file of a group's project, under the name the student gave it."""

    name: str
    file: str  # relative to the project's root folder, with forward slashes


@dataclass
class Group:
    """A project's root folder and the files picked from it."""

    name: str
    root: Path
    scripts: list[Picked]


def list_file() -> Path:
    """The file the groups are remembered in (MRRSIM_SCRIPT_LIST_FILE changes it, for tests)."""
    override = os.environ.get("MRRSIM_SCRIPT_LIST_FILE")
    return Path(override) if override else paths.work_dir() / "scripts.json"


def store_file() -> Path:
    """The file earlier versions remembered the project folders in (MRRSIM_PROJECTS_FILE changes it, for tests)."""
    override = os.environ.get("MRRSIM_PROJECTS_FILE")
    return Path(override) if override else paths.work_dir() / "projects.json"


def _old_folders() -> list[Path]:
    """The project folders of projects.json, in the order they were added. A file that is missing or is not what is
    expected counts as empty."""
    try:
        data = json.loads(store_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    items = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [Path(p) for p in items if isinstance(p, str) and p.strip()]


def default_names(files: list[str]) -> list[str]:
    """The name each file starts with: its name without .py, or its path in the project when another file of the list
    has the same name."""
    stems = [Path(f).stem for f in files]
    return [stem if stems.count(stem) == 1 else f.removesuffix(".py") for stem, f in zip(stems, files)]


def _converted() -> list[Group]:
    """projects.json as groups: each folder that is still there, with the files it offered to run."""
    groups = []
    for folder in _old_folders():
        files = [info.name for info in scan(folder).entries] if folder.is_dir() else []
        if files:
            groups.append(Group(folder.name, folder, [Picked(n, f) for n, f in zip(default_names(files), files)]))
    return groups


def load() -> list[Group]:
    """The groups, in the order they were added. Without a scripts.json, projects.json is converted (and saved). A
    damaged file counts as empty, and so do the entries of it that are not what is expected."""
    try:
        data = json.loads(list_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        groups = _converted()
        if groups:
            try:
                save(groups)
            except OSError:
                pass  # converted again next time
        return groups
    except (OSError, ValueError):
        return []
    items = data.get("groups") if isinstance(data, dict) and data.get("version") == 1 else None
    groups = []
    for item in items if isinstance(items, list) else []:
        if not (isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("root"), str)
                and isinstance(item.get("scripts"), list)):
            continue
        picked = [Picked(s["name"], s["file"]) for s in item["scripts"]
                  if isinstance(s, dict) and isinstance(s.get("name"), str) and isinstance(s.get("file"), str)]
        if picked:
            groups.append(Group(item["name"], Path(item["root"]), picked))
    return groups


def save(groups: list[Group]) -> None:
    """Remember the groups (a group with no scripts is left out)."""
    target = list_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "groups": [{"name": g.name, "root": str(g.root),
                                      "scripts": [{"name": p.name, "file": p.file} for p in g.scripts]}
                                     for g in groups if g.scripts]}
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def same_folder(a: Path, b: Path) -> bool:
    """Do the two paths name the same folder (ignoring how they are written: case on Windows, `..`, a trailing slash)?"""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def contains(root: Path, path: Path) -> bool:
    """Is `path` inside `root`?"""
    try:
        Path(os.path.abspath(path)).relative_to(os.path.abspath(root))
    except ValueError:
        return False
    return True


@dataclass
class Scan:
    """What `scan` found in a project folder."""

    root: Path
    entries: list[scripts.ScriptInfo]    # the files worth offering to run
    needs_airsim: bool = False           # any file in the project imports projectairsim
    full_image_for: frozenset[str] = frozenset()  # imports of the project (not its own modules) that only the full image has
    files: int = 0                       # Python files looked at
    truncated: bool = False              # stopped at MAX_FILES


def _skipped(name: str, folder: Path) -> bool:
    return (name.startswith(".") or name.startswith("__") or name.lower() in SKIP_DIRS
            or name.endswith(".egg-info") or (folder / name / "pyvenv.cfg").is_file())


def relative_name(root: Path, path: Path) -> str:
    """`path` as it is listed for the project at `root`: relative to it, with forward slashes."""
    return Path(os.path.relpath(path, root)).as_posix()


def _python_files(root: Path, own: set[str]) -> Iterator[Path]:
    """Every .py file under `root`, folder by folder in name order, leaving out folders that are not code (virtual
    environments, caches, ...). The names of the folders it walks are added to `own`. A caller that stops asking
    stops the walk."""
    for folder, dirs, files in os.walk(root):
        here = Path(folder)
        kept = [d for d in dirs if not _skipped(d, here)]
        own.update(kept)
        dirs[:] = sorted(kept, key=str.lower)
        for name in sorted(files, key=str.lower):
            if name.endswith(".py"):
                yield here / name


def scan(root: Path) -> Scan:
    """Look through a project folder. Entry files are the ones with an `if __name__ == "__main__":` block,
    plus every top-level file (a script that just runs from top to bottom); when a project has neither,
    all of its files are offered, so something can always be picked."""
    root = Path(os.path.abspath(root))
    result = Scan(root, [])
    everything: list[scripts.ScriptInfo] = []
    imports: set[str] = set()
    own: set[str] = set()  # names the project's own files can import from each other
    for path in _python_files(root, own):
        if result.files >= MAX_FILES:
            result.truncated = True
            break
        result.files += 1
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        info = scripts.describe(path, scripts.PROJECT)
        result.needs_airsim = result.needs_airsim or info.needs_airsim
        imports |= info.imports
        own.add(path.stem)
        everything.append(dataclasses.replace(info, name=relative_name(root, path), project=root))
    result.full_image_for = scripts.needs_full_image(frozenset(imports), frozenset(own))
    candidates = [i for i in everything if not Path(i.name).name.startswith("_") and Path(i.name).name not in NOT_ENTRIES]
    entries = [i for i in candidates if i.has_main or "/" not in i.name]
    result.entries = entries or candidates
    # every entry runs in the image its project needs: one file importing projectairsim (or cv2, numpy ...) is enough
    result.entries = [dataclasses.replace(i, needs_airsim=result.needs_airsim) for i in result.entries]
    return result
