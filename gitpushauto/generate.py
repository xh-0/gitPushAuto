"""根据改动文件和 diff 生成符合《推送规范》的说明。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from gitpushauto.gitutil import FileChange
from gitpushauto.spec import format_header

KNOWN = {
    "device": "设备",
    "devices": "设备",
    "login": "登录",
    "signin": "登录",
    "sign-in": "登录",
    "index": "首页",
    "home": "首页",
    "user": "用户",
    "users": "用户",
    "order": "订单",
    "orders": "订单",
    "list": "列表",
    "detail": "详情",
    "search": "搜索",
    "setting": "设置",
    "settings": "设置",
    "mine": "我的",
    "profile": "个人资料",
    "cart": "购物车",
    "pay": "支付",
    "payment": "支付",
    "repair": "维修",
    "message": "消息",
    "msg": "消息",
    "notice": "通知",
    "auth": "登录认证",
    "api": "接口",
    "cache": "缓存",
    "readme": "说明文档",
    "static": "静态资源",
    "assets": "静态资源",
    "components": "组件",
    "component": "组件",
    "card": "卡片",
    "store": "状态",
    "router": "路由",
    "utils": "工具",
    "util": "工具",
    "common": "公共",
    "work-order": "工单",
    "workorder": "工单",
    "create": "新建",
    "add": "新增",
    "edit": "编辑",
    "update": "更新",
    "manage": "管理",
    "my": "我的",
    "info": "信息",
    "form": "表单",
    "item": "条目",
}

IGNORE_DIRS = {
    "src",
    "source",
    "pages",
    "page",
    "views",
    "view",
    "app",
    "static",
    "assets",
    "public",
    "dist",
    "lib",
    "main",
    ".github",
    "workflows",
}
BUILD_NAMES = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "npm-shrinkwrap.json",
    "vite.config.ts",
    "vite.config.js",
    "vite.config.mjs",
    "vue.config.js",
    "webpack.config.js",
    "tsconfig.json",
    "jsconfig.json",
    "babel.config.js",
    "babel.config.cjs",
    "pom.xml",
    "build.gradle",
    "settings.gradle",
    "cargo.toml",
    "go.mod",
    "go.sum",
    "dockerfile",
    "makefile",
    "cmakelists.txt",
}
ASSET_EXT = {"png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "bmp", "woff", "woff2", "ttf", "otf", "mp3", "mp4"}
SOURCE_EXT = {
    "vue",
    "nvue",
    "uvue",
    "js",
    "jsx",
    "ts",
    "tsx",
    "uts",
    "css",
    "scss",
    "less",
    "sass",
    "wxml",
    "axml",
    "html",
    "py",
    "java",
    "kt",
    "go",
    "rs",
    "php",
    "cs",
}
PERF_RE = re.compile(r"虚拟列表|防抖|节流|缓存|debounce|throttle|memoize|usememo|requestanimationframe", re.I)
FIX_RE = re.compile(r"修复|hotfix|bugfix", re.I)


@dataclass
class Suggestion:
    type: str
    scope: str
    subject: str
    body: str
    breaking: bool = False

    @property
    def summary(self) -> str:
        return format_header(self.type, self.scope, self.subject, self.breaking)


def file_role(path: str) -> str:
    normalized = "/" + path.replace("\\", "/").lower()
    name = normalized.rsplit("/", 1)[-1]
    if name.startswith(".env"):
        return "secret"
    if "/.github/workflows/" in normalized or name in {"jenkinsfile", ".gitlab-ci.yml", "azure-pipelines.yml"}:
        return "ci"
    if name in BUILD_NAMES:
        return "build"
    if re.search(r"(\.spec|\.test)\.[a-z0-9]+$", name) or "/__tests__/" in normalized or "/tests/" in normalized:
        return "test"
    if "/test/" in normalized and not normalized.startswith("/src/pages/") and not normalized.startswith("/pages/"):
        return "test"
    if name in {"readme", "readme.md", "changelog.md"} or name.endswith((".md", ".rst", ".adoc")):
        return "doc"
    if name in {"pages.json", "manifest.json"}:
        return "config"
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext in ASSET_EXT:
        return "asset"
    if ext in SOURCE_EXT or (ext == "json" and "/src/" in normalized):
        return "source"
    return "other"


def suggest(files: list[FileChange], diff: str, branch: str) -> Suggestion:
    usable = [item for item in files if file_role(item.path) != "secret"]
    if not usable:
        return Suggestion("chore", "", "更新仓库文件", "")

    roles = [file_role(item.path) for item in usable]
    if _same(roles, "doc"):
        return _single_kind("docs", usable, "更新说明文档", "readme")
    if _same(roles, "test"):
        scope, noun = _scope_noun(usable)
        return Suggestion("test", scope, _subject("test", noun), "")
    if _same(roles, "ci"):
        return Suggestion("ci", "", "更新持续集成配置", "")
    if _same(roles, "build"):
        names = {item.path.rsplit("/", 1)[-1].lower() for item in usable}
        if names & {"vite.config.ts", "vite.config.js", "vite.config.mjs", "vue.config.js", "webpack.config.js", "tsconfig.json"}:
            subject = "更新构建配置"
        else:
            subject = "更新构建依赖"
        return Suggestion("build", "", subject, "")
    if _same(roles, "asset"):
        return Suggestion("chore", "", "更新静态资源", "")
    if _same(roles, "config"):
        names = {item.path.rsplit("/", 1)[-1].lower() for item in usable}
        subject = "更新页面配置" if names == {"pages.json"} else "更新应用配置"
        return Suggestion("chore", "", subject, "")

    source = [item for item in usable if file_role(item.path) == "source"]
    primary = source or usable
    scope, noun = _scope_noun(primary)
    layout = _layout(diff)
    css_only = bool(source) and all(_ext(item.path) in {"css", "scss", "less", "sass"} for item in source)
    deleted = bool(source) and all(item.kind == "D" for item in source)
    whitespace = _whitespace_only(diff)
    chosen = _choose_type(usable, source, diff, branch, whitespace, deleted)
    subject = _subject(chosen, noun, layout=layout, css_only=css_only, deleted=deleted)
    body = ""
    if chosen == "style" or whitespace:
        body = "仅调整格式，不改变行为。"
    elif chosen == "refactor" and layout:
        body = "调整页面结构与样式。"
    elif chosen == "refactor" and css_only:
        body = "调整样式表现。"
    return Suggestion(chosen, "" if len(_scopes(primary)) != 1 else scope, subject, body)


def _choose_type(files: list[FileChange], source: list[FileChange], diff: str, branch: str, whitespace: bool, deleted: bool) -> str:
    if whitespace and source:
        return "style"
    hinted = _branch_type(branch)
    if hinted and source and hinted not in {"docs", "ci", "build"}:
        return hinted
    if _added_matches(diff, PERF_RE) and not any(item.kind in {"A", "U"} for item in source):
        return "perf"
    if _added_matches(diff, FIX_RE):
        return "fix"
    if any(item.kind in {"A", "U"} and file_role(item.path) == "source" for item in files):
        return "feat"
    if deleted:
        return "refactor"
    if source:
        return "refactor"
    return "chore"


def _branch_type(branch: str) -> str | None:
    parts = [part for part in branch.lower().replace("\\", "/").split("/") if part]
    if not parts:
        return None
    names = [parts[-1]]
    if parts[0] not in names:
        names.append(parts[0])
    prefixes = (
        ("bugfix", "fix"),
        ("hotfix", "fix"),
        ("feature", "feat"),
        ("revert", "revert"),
        ("refactor", "refactor"),
        ("feat", "feat"),
        ("fix", "fix"),
        ("perf", "perf"),
        ("docs", "docs"),
        ("test", "test"),
        ("build", "build"),
        ("chore", "chore"),
        ("style", "style"),
        ("ci", "ci"),
    )
    for name in names:
        for prefix, type_ in prefixes:
            if name == prefix or name.startswith(prefix + "-"):
                return type_
    return None


def _subject(type_: str, noun: str, layout: bool = False, css_only: bool = False, deleted: bool = False) -> str:
    noun = noun or "相关代码"
    if deleted:
        return f"移除{noun}"
    if type_ == "feat":
        if noun.endswith(("页", "列表", "详情", "功能")):
            return f"添加{noun}"
        return f"添加{noun}功能"
    if type_ == "fix":
        base = noun[:-2] if noun.endswith("问题") else noun
        return f"修复{base}问题"
    if type_ == "docs":
        if "文档" in noun or noun.endswith("说明"):
            return f"更新{noun}"
        return f"更新{noun}文档"
    if type_ == "style":
        return "整理代码格式" if noun in {"代码", "相关代码"} else f"整理{noun}代码格式"
    if type_ == "perf":
        return f"优化{noun}" if "性能" in noun else f"优化{noun}性能"
    if type_ == "test":
        return f"补充{noun}" if "测试" in noun else f"补充{noun}测试"
    if type_ == "build":
        return "更新构建配置"
    if type_ == "ci":
        return "更新持续集成配置"
    if type_ == "chore":
        if noun in {"图片资源", "静态资源"}:
            return "更新静态资源"
        return f"更新{noun}"
    if type_ == "revert":
        return f"回退{noun}"
    if css_only:
        return f"调整{noun}样式"
    if layout:
        return f"调整{noun}布局" if "布局" not in noun else f"调整{noun}"
    return f"调整{noun}"


def _single_kind(type_: str, files: list[FileChange], fallback: str, fallback_scope: str) -> Suggestion:
    scope, noun = _scope_noun(files)
    if len(files) == 1 and files[0].path.lower().rsplit("/", 1)[-1] in {"readme.md", "readme"}:
        scope = scope or fallback_scope
        noun = "说明文档"
    return Suggestion(type_, scope, _subject(type_, noun) if noun else fallback, "")


def _scope_noun(files: list[FileChange]) -> tuple[str, str]:
    scopes: list[str] = []
    nouns: list[str] = []
    for item in files:
        scope, noun = scope_and_noun(item.path)
        if scope and scope not in scopes:
            scopes.append(scope)
        if noun and noun not in nouns:
            nouns.append(noun)
    scope = scopes[0] if len(scopes) == 1 else ""
    return scope, _join(nouns)


def _scopes(files: list[FileChange]) -> list[str]:
    found: list[str] = []
    for item in files:
        scope, _noun = scope_and_noun(item.path)
        if scope and scope not in found:
            found.append(scope)
    return found


def _join(nouns: list[str]) -> str:
    if not nouns:
        return "相关代码"
    if len(nouns) == 1:
        return nouns[0]
    if len(nouns) == 2:
        return f"{nouns[0]}与{nouns[1]}"
    return f"{nouns[0]}等{len(nouns)}处"


def scope_and_noun(path: str) -> tuple[str, str]:
    from gitpushauto.spec import sanitize_scope

    parts = [part for part in path.replace("\\", "/").split("/") if part]
    stem = _stem(path)
    dirs = parts[:-1]
    lowered = [item.lower() for item in dirs]
    scope_src = ""
    for key in ("pages", "views", "components", "api", "apis", "store", "stores", "services"):
        if key in lowered:
            position = lowered.index(key)
            scope_src = dirs[position + 1] if position + 1 < len(dirs) else key
            break
    if not scope_src:
        for directory in reversed(dirs):
            if directory.lower() not in IGNORE_DIRS:
                scope_src = directory
                break
    if stem.lower() in {"readme", "readme.md"}:
        return "readme", "说明文档"
    if scope_src.lower() in {"components", "component"} and stem.lower() not in {"index", "main"}:
        return sanitize_scope(stem), human_segment(stem)
    in_pages = "pages" in lowered or "views" in lowered
    return sanitize_scope(scope_src), noun_from(scope_src, stem, in_pages)


def noun_from(parent: str, stem: str, in_pages: bool) -> str:
    parent_key = parent.lower()
    stem_key = stem.lower()
    parent_h = human_segment(parent) if parent else ""
    stem_h = human_segment(stem)
    if stem_key in {"index", "main"}:
        if parent_key in {"index", "home", ""}:
            return "首页"
        if in_pages and parent_h and not parent_h.endswith("页"):
            return parent_h + "页"
        return parent_h or "首页"
    if stem_key == "list" and parent_h:
        return parent_h + "列表"
    if stem_key == "detail" and parent_h:
        return parent_h + "详情"
    if parent_h and stem_h and parent_key not in IGNORE_DIRS:
        if stem_key in {"list", "detail", "form", "card", "item", "edit", "create", "add", "info"}:
            return parent_h + stem_h
        if stem_h != stem:
            return stem_h
        if parent_h != parent:
            return parent_h
        return stem_h
    return stem_h or parent_h or "代码"


def human_segment(segment: str) -> str:
    if not segment:
        return ""
    kebab = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", segment).replace("_", "-").lower()
    if kebab in KNOWN:
        return KNOWN[kebab]
    tokens = kebab.split("-")
    translated: list[str] = []
    index = 0
    while index < len(tokens):
        matched = ""
        end = index
        for stop in range(len(tokens), index, -1):
            piece = "-".join(tokens[index:stop])
            if piece in KNOWN:
                matched = KNOWN[piece]
                end = stop
                break
        if not matched:
            return segment
        translated.append(matched)
        index = end
    return "".join(translated)


def _stem(path: str) -> str:
    name = path.replace("\\", "/").split("/")[-1]
    if "." in name:
        name = name.rsplit(".", 1)[0]
    return re.sub(r"\.(spec|test)$", "", name, flags=re.IGNORECASE)


def _ext(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _same(roles: list[str], role: str) -> bool:
    return bool(roles) and all(item == role for item in roles)


def _added_matches(diff: str, pattern: re.Pattern[str]) -> bool:
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++") and pattern.search(line):
            return True
    return False


def _layout(diff: str) -> bool:
    template = len(re.findall(r"<view|<text|<image|<div|<template|class=", diff))
    script = len(re.findall(r"\b(function|const|let|import|return|async|export)\b", diff))
    return template >= 3 and template > script * 2


def _whitespace_only(diff: str) -> bool:
    added: list[str] = []
    removed: list[str] = []
    for line in diff.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("+"):
            added.append(re.sub(r"\s+", "", line[1:]))
        elif line.startswith("-"):
            removed.append(re.sub(r"\s+", "", line[1:]))
    return bool(added or removed) and added == removed
