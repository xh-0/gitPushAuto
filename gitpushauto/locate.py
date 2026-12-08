"""把 GitHub Desktop 工具栏上的仓库名对到本地路径。"""

from __future__ import annotations

import os
import re

SKIP_DIRS = {
    "$recycle.bin",
    ".git",
    ".idea",
    ".pnpm-store",
    ".venv",
    ".vscode",
    "__pycache__",
    "build",
    "cache",
    "dist",
    "node_modules",
    "program files",
    "program files (x86)",
    "programdata",
    "system volume information",
    "target",
    "vendor",
    "venv",
    "windows",
}


def parse_toolbar_name(name: str) -> tuple[str, str] | None:
    text = name.replace("\xa0", " ").strip()
    for kind, prefix in (("repo", "Current repository "), ("branch", "Current branch ")):
        if text.startswith(prefix):
            value = text[len(prefix) :].strip()
            if value:
                return kind, value
    return None


def resolve_repository(
    name: str,
    remembered: list[str],
    roots: list[str],
    aliases: dict[str, str],
    branch: str = "",
    read_branch=None,
) -> tuple[str | None, list[str]]:
    """返回 (选定路径, 仍需用户挑选的路径)。

    只有一个同名仓库时直接用它。有多个时，优先用当前分支能对上的那一个。
    """
    key = name.strip().lower()
    found: list[str] = []
    alias = aliases.get(key, "")
    if alias and _basename_is(alias, key) and _is_git(alias):
        _add(found, alias)
    for path in remembered:
        if _basename_is(path, key) and _is_git(path):
            _add(found, path)
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        if _covered_by_earlier_root(root, roots):
            continue
        for path in _scan(root, key):
            _add(found, path)
    if len(found) == 1:
        return found[0], found
    if not found:
        return None, []

    pool = found
    if branch and read_branch is not None:
        hits = [path for path in found if read_branch(path) == branch]
        if len(hits) == 1:
            return hits[0], found
        if hits:
            pool = hits
    if alias and _same_as_any(alias, pool):
        return _norm(alias), pool
    if len(pool) == 1:
        return pool[0], found
    return None, pool


def default_roots(remembered: list[str]) -> list[str]:
    roots: list[str] = []
    if os.path.isdir("E:\\"):
        roots.append("E:\\")
    elif os.path.isdir(r"E:\code"):
        roots.append(r"E:\code")
    for path in [*remembered, *github_desktop_repo_paths()]:
        parent = os.path.dirname(path)
        if parent and os.path.isdir(parent) and not _inside_any(parent, roots):
            roots.append(parent)
    return _unique(roots)


def git_branch(path: str) -> str:
    from gitpushauto.gitutil import GitError, run_git

    try:
        code, out, _err = run_git(["rev-parse", "--abbrev-ref", "HEAD"], path, timeout=8)
    except GitError:
        return ""
    return out.strip() if code == 0 else ""


def github_desktop_repo_paths() -> list[str]:
    base = os.environ.get("APPDATA")
    if not base:
        return []
    log_dir = os.path.join(base, "GitHub Desktop", "logs")
    if not os.path.isdir(log_dir):
        return []
    found: list[str] = []
    pattern = re.compile(r"adding repository at (.+?) to store")
    try:
        names = os.listdir(log_dir)
    except OSError:
        return []
    for name in names:
        if not name.endswith(".log"):
            continue
        try:
            with open(os.path.join(log_dir, name), encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        for match in pattern.finditer(text):
            path = match.group(1).strip()
            if _is_git(path):
                _add(found, path)
    return found


def _scan(root: str, name_key: str) -> list[str]:
    matches: list[str] = []
    for dirpath, dirnames, _filenames in os.walk(root):
        if _is_git(dirpath):
            if os.path.basename(dirpath).lower() == name_key:
                matches.append(_norm(dirpath))
            dirnames[:] = []
            continue
        dirnames[:] = [item for item in dirnames if item.lower() not in SKIP_DIRS and not item.startswith(".")]
    return matches


def _is_git(path: str) -> bool:
    if not path or not os.path.isdir(path):
        return False
    git_path = os.path.join(path, ".git")
    return os.path.isdir(git_path) or os.path.isfile(git_path)


def _basename_is(path: str, name_key: str) -> bool:
    return os.path.basename(path.rstrip("\\/")).lower() == name_key


def _norm(path: str) -> str:
    return os.path.normpath(path).replace("\\", "/")


def _add(found: list[str], path: str) -> None:
    normal = _norm(path)
    if not _same_as_any(normal, found):
        found.append(normal)


def _same_as_any(path: str, others: list[str]) -> bool:
    target = os.path.normcase(_norm(path))
    return any(os.path.normcase(_norm(item)) == target for item in others)


def _covered_by_earlier_root(root: str, roots: list[str]) -> bool:
    normal = os.path.normcase(_norm(root)).rstrip("/")
    for earlier in roots:
        base = os.path.normcase(_norm(earlier)).rstrip("/")
        if base == normal:
            continue
        if normal.startswith(base + "/"):
            return True
    return False


def _inside_any(path: str, roots: list[str]) -> bool:
    normal = os.path.normcase(_norm(path))
    for root in roots:
        base = os.path.normcase(_norm(root)).rstrip("/")
        if normal == base or normal.startswith(base + "/"):
            return True
    return False


def _unique(paths: list[str]) -> list[str]:
    found: list[str] = []
    for path in paths:
        _add(found, path)
    return found
