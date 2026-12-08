"""只读和提交用的 git 调用。不改 git 配置，不使用 --force，不跳过钩子。"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

SECRET_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "credentials.json",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
}
SECRET_SUFFIXES = (".pem", ".p12", ".pfx", ".key", ".keystore", ".jks")


class GitError(RuntimeError):
    pass


@dataclass
class FileChange:
    path: str
    xy: str
    kind: str
    secret: bool


def is_secret(path: str) -> bool:
    name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name.startswith(".env"):
        return True
    if name in SECRET_NAMES or name.endswith(SECRET_SUFFIXES):
        return True
    return False


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def run_git(args: list[str], cwd: str, timeout: int = 30) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError as exc:
        raise GitError("没有找到 git。请先安装 Git for Windows。") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError("git 超时。如果正在等待登录，请先在 GitHub Desktop 里完成登录。") from exc
    return proc.returncode, _decode(proc.stdout), _decode(proc.stderr)


def parse_porcelain(blob: str) -> list[FileChange]:
    parts = blob.split("\0")
    changes: list[FileChange] = []
    index = 0
    while index < len(parts):
        entry = parts[index]
        if not entry:
            index += 1
            continue
        if len(entry) < 4:
            index += 1
            continue
        xy = entry[:2]
        path = entry[3:].replace("\\", "/")
        if "R" in xy or "C" in xy:
            index += 1
            if index < len(parts) and parts[index]:
                path = parts[index].replace("\\", "/")
        changes.append(FileChange(path=path, xy=xy, kind=_kind(xy), secret=is_secret(path)))
        index += 1
    return changes


def _kind(xy: str) -> str:
    if xy == "??":
        return "U"
    if "U" in xy:
        return "C"
    if "A" in xy:
        return "A"
    if "D" in xy:
        return "D"
    if "R" in xy or "C" in xy:
        return "R"
    return "M"


class GitRepo:
    def __init__(self, path: str):
        code, out, err = run_git(["rev-parse", "--show-toplevel"], path)
        if code != 0:
            raise GitError("这个目录不是 Git 仓库。")
        self.path = out.strip().replace("\\", "/")

    def changes(self) -> list[FileChange]:
        code, out, err = run_git(["status", "--porcelain=v1", "-z", "-uall"], self.path)
        if code != 0:
            raise GitError((err or out or "无法读取改动").strip())
        return parse_porcelain(out)

    def overview(self) -> tuple[str, str]:
        code, out, _err = run_git(["status", "-sb"], self.path)
        first = out.splitlines()[0] if code == 0 and out.splitlines() else ""
        if not first.startswith("## "):
            return self.branch(), ""
        rest = first[3:]
        branch = rest.split("...")[0].strip()
        note = ""
        if "[" in rest and "]" in rest:
            note = rest[rest.find("[") + 1 : rest.find("]")]
            note = note.replace("ahead", "领先").replace("behind", "落后")
        return branch, note

    def branch(self) -> str:
        code, out, _err = run_git(["rev-parse", "--abbrev-ref", "HEAD"], self.path)
        if code != 0:
            return ""
        return out.strip()

    def recent_subjects(self, limit: int = 8) -> list[str]:
        code, out, _err = run_git(["log", f"-{limit}", "--pretty=%s"], self.path)
        if code != 0:
            return []
        return [line.strip() for line in out.splitlines() if line.strip()]

    def diff_for(self, files: list[FileChange]) -> str:
        parts: list[str] = []
        tracked = [item.path for item in files if item.kind != "U"]
        if tracked:
            for args in (
                ["diff", "--unified=3", "--", *tracked],
                ["diff", "--cached", "--unified=3", "--", *tracked],
            ):
                code, out, _err = run_git(args, self.path)
                if code == 0 and out.strip():
                    parts.append(out)
        for item in files:
            if item.kind == "U":
                parts.append(self._preview_untracked(item.path))
        text = "\n".join(parts)
        if len(text) > 400_000:
            return text[:400_000] + "\n…diff 已截断"
        return text

    def _preview_untracked(self, path: str) -> str:
        full = os.path.join(self.path, path.replace("/", os.sep))
        try:
            size = os.path.getsize(full)
        except OSError:
            return f"新文件 {path}\n"
        if size > 100_000:
            return f"新文件 {path}（内容较长，未放入说明素材）\n"
        try:
            data = open(full, "rb").read()
        except OSError:
            return f"新文件 {path}\n"
        if b"\0" in data[:1024]:
            return f"新文件 {path}（二进制）\n"
        text = _decode(data)
        lines = text.splitlines()[:200]
        body = "\n".join("+" + line for line in lines)
        return f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n{body}\n"

    def commit(self, paths: list[str], summary: str, body: str) -> str:
        if not paths:
            raise GitError("没有选择文件。")
        code, out, err = run_git(["add", "--", *paths], self.path)
        if code != 0:
            raise GitError((err or out or "git add 失败").strip())
        args = ["commit", "--only", "-m", summary]
        if body.strip():
            args += ["-m", body.strip()]
        args += ["--", *paths]
        code, out, err = run_git(args, self.path, timeout=180)
        if code != 0:
            detail = (err or out or "提交失败").strip()
            raise GitError(detail)
        code, rev, _err = run_git(["rev-parse", "--short", "HEAD"], self.path)
        return rev.strip() if code == 0 else ""

    def push(self) -> str:
        code, _out, _err = run_git(
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
            self.path,
        )
        if code != 0:
            args = ["push", "-u", "origin", "HEAD"]
        else:
            args = ["push"]
        code, out, err = run_git(args, self.path, timeout=120)
        if code != 0:
            raise GitError((err or out or "推送失败").strip())
        return (out or err).strip() or "已推送"
