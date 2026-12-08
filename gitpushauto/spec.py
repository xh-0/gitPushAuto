"""提交说明格式。规则与仓库根目录的《推送规范》一致。"""

from __future__ import annotations

import re
from dataclasses import dataclass

TYPES: tuple[str, ...] = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)

TYPE_PATTERN = "|".join(TYPES)
PARSE_RE = re.compile(
    rf"^(?P<type>{TYPE_PATTERN})"
    rf"(?:\((?P<scope>[^)]*)\))?(?P<breaking>!)?:\s*(?P<subject>.*)$",
    re.DOTALL,
)
SCOPE_RE = re.compile(r"^[a-z0-9.\-\u4e00-\u9fff]+$")
HEADER_LIMIT = 50

SYSTEM_PROMPT = """你是 Git 提交说明生成器。只输出一个 JSON 对象，不要 Markdown。
{"type":"feat","scope":"","subject":"添加用户登录","body":"新增登录页，提交账号后进入首页。","breaking":false}

type 只能是 feat、fix、docs、style、refactor、perf、test、build、ci、chore、revert。
scope 必须是空字符串。标题不要带括号，也不要写模块名。
subject 用中文祈使句、现在时，不加句号，不要带 type 前缀。
body 用一两句中文写清这次具体改了什么，例如改了哪块界面、哪段逻辑或哪句文案。不要只写「调整页面结构与样式」。不要罗列文件路径，不要编造工单号。
普通界面和布局调整用 refactor，不要用 perf。
perf 只用于性能。style 只用于不改变行为的格式。
build 用于依赖和构建配置。ci 用于流水线。chore 用于其他杂项。
只有明确的不兼容变更才把 breaking 设为 true。
一次改动只概括成一件事。"""


@dataclass
class Header:
    type: str
    scope: str
    subject: str
    breaking: bool


def sanitize_scope(scope: str) -> str:
    scope = scope.strip()
    scope = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", scope)
    scope = scope.replace("_", "-").replace(" ", "-").replace("/", "-").lower()
    scope = {"index": "home", "pages": "page"}.get(scope, scope)
    scope = re.sub(r"[^a-z0-9.\-\u4e00-\u9fff]", "", scope)
    return scope[:24]


def clean_subject(subject: str) -> str:
    subject = " ".join(subject.replace("\r", " ").replace("\n", " ").split())
    subject = re.sub(
        rf"^(?:{TYPE_PATTERN})(?:\([^)]*\))?!?:\s*",
        "",
        subject,
        flags=re.IGNORECASE,
    )
    return subject.strip().rstrip("。.")


def parse_header(text: str) -> Header | None:
    match = PARSE_RE.match(text.strip())
    if not match:
        return None
    scope = (match.group("scope") or "").strip()
    return Header(
        type=match.group("type"),
        scope=scope,
        subject=clean_subject(match.group("subject") or ""),
        breaking=bool(match.group("breaking")),
    )


def format_header(type_: str, scope: str, subject: str, breaking: bool = False, limit: int = HEADER_LIMIT) -> str:
    if type_ not in TYPES:
        type_ = "chore"
    subject = clean_subject(subject)
    scope = sanitize_scope(scope)
    bang = "!" if breaking else ""

    def assemble(current_scope: str, current_subject: str) -> str:
        if current_scope:
            return f"{type_}({current_scope}){bang}: {current_subject}"
        return f"{type_}{bang}: {current_subject}"

    if not subject:
        return assemble(scope, "")
    if len(assemble(scope, subject)) <= limit:
        return assemble(scope, subject)
    if scope and len(assemble("", subject)) <= limit:
        return assemble("", subject)

    prefix = assemble(scope, "")
    if limit - len(prefix) >= 4:
        trimmed = subject[: limit - len(prefix)].rstrip("，、 ")
        return assemble(scope, trimmed)
    bare = assemble("", "")
    trimmed = subject[: max(limit - len(bare), 1)].rstrip("，、 ")
    return assemble("", trimmed)


def is_valid_header(text: str) -> bool:
    parsed = parse_header(text.strip())
    if parsed is None or parsed.type not in TYPES or not parsed.subject:
        return False
    if parsed.subject.endswith((".", "。", "!", "！", "…")):
        return False
    if parsed.scope and not SCOPE_RE.match(parsed.scope):
        return False
    return "\n" not in text.strip()
