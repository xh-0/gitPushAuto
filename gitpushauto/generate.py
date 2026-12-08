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
        return _plain("chore", "更新仓库文件", "更新了仓库里的文件。")

    roles = [file_role(item.path) for item in usable]
    if _same(roles, "doc"):
        return _single_kind("docs", usable, "更新说明文档")
    if _same(roles, "test"):
        _scope, noun = _scope_noun(usable)
        return _plain("test", _subject("test", noun))
    if _same(roles, "ci"):
        return _plain("ci", "更新持续集成配置", "更新了持续集成配置。")
    if _same(roles, "build"):
        names = {item.path.rsplit("/", 1)[-1].lower() for item in usable}
        if names & {"vite.config.ts", "vite.config.js", "vite.config.mjs", "vue.config.js", "webpack.config.js", "tsconfig.json"}:
            subject = "更新构建配置"
            body = "更新了构建配置。"
        else:
            subject = "更新构建依赖"
            body = "更新了构建依赖。"
        return _plain("build", subject, body)
    if _same(roles, "asset"):
        return _plain("chore", "更新静态资源", "更新了图片或其他静态资源。")
    if _same(roles, "config"):
        names = {item.path.rsplit("/", 1)[-1].lower() for item in usable}
        subject = "更新页面配置" if names == {"pages.json"} else "更新应用配置"
        return _plain("chore", subject)

    source = [item for item in usable if file_role(item.path) == "source"]
    primary = source or usable
    _scope, noun = _scope_noun(primary)
    layout = _layout(diff)
    css_only = bool(source) and all(_ext(item.path) in {"css", "scss", "less", "sass"} for item in source)
    deleted = bool(source) and all(item.kind == "D" for item in source)
    whitespace = _whitespace_only(diff)
    chosen = _choose_type(usable, source, diff, branch, whitespace, deleted)
    subject = _subject(chosen, noun, layout=layout, css_only=css_only, deleted=deleted)
    body = _describe(diff, noun, chosen, layout=layout, css_only=css_only, deleted=deleted, whitespace=whitespace)
    return Suggestion(chosen, "", subject, body)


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


def _plain(type_: str, subject: str, body: str = "") -> Suggestion:
    return Suggestion(type_, "", subject, body or f"{subject}。")


def _single_kind(type_: str, files: list[FileChange], fallback: str) -> Suggestion:
    _scope, noun = _scope_noun(files)
    if len(files) == 1 and files[0].path.lower().rsplit("/", 1)[-1] in {"readme.md", "readme"}:
        noun = "说明文档"
    subject = _subject(type_, noun) if noun else fallback
    return _plain(type_, subject, f"{subject}。")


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


CLASS_BITS = {
    "button": "按钮",
    "card": "卡片",
    "chart": "图表",
    "content": "内容区",
    "dialog": "弹窗",
    "empty": "空状态",
    "filter": "筛选",
    "footer": "底部",
    "form": "表单",
    "header": "头部",
    "icon": "图标",
    "image": "图片",
    "img": "图片",
    "item": "条目",
    "list": "列表",
    "main": "主内容",
    "menu": "菜单",
    "modal": "弹窗",
    "nav": "导航",
    "panel": "面板",
    "search": "搜索",
    "status": "状态",
    "tab": "标签页",
    "table": "表格",
    "thumb": "缩略图",
    "title": "标题",
    "toolbar": "工具栏",
}


def _describe(
    diff: str,
    noun: str,
    type_: str,
    layout: bool,
    css_only: bool,
    deleted: bool,
    whitespace: bool,
) -> str:
    noun = noun or "相关代码"
    if whitespace:
        return "只调整了空格和格式，功能没有变化。"
    added, removed = _diff_lines(diff)
    if deleted:
        lead = f"移除了{noun}。"
    elif type_ == "feat":
        lead = f"新增了{noun}。"
    elif type_ == "fix":
        lead = f"修复了{noun}相关的问题。"
    elif type_ == "perf":
        lead = f"优化了{noun}的性能。"
    elif layout:
        lead = f"调整了{noun}的页面结构。"
    elif css_only:
        lead = f"调整了{noun}的样式。"
    elif type_ == "style":
        lead = "只调整了代码格式，行为没有变化。"
    else:
        lead = f"调整了{noun}。"

    details: list[str] = []
    added_bits = _class_bits(added)
    removed_bits = _class_bits(removed)
    fresh = [item for item in added_bits if item not in removed_bits]
    if "缩略图" in fresh and "图片" in fresh:
        fresh = [item for item in fresh if item != "图片"]
    if fresh and (layout or css_only or type_ == "feat"):
        details.append(f"补充了{_join_cn(fresh[:4])}。")
    added_text = [item for item in _chinese_bits(added) if item not in _chinese_bits(removed)]
    removed_text = [item for item in _chinese_bits(removed) if item not in _chinese_bits(added)]
    if removed_text and added_text:
        details.append(f"文案由「{removed_text[0]}」改为「{added_text[0]}」。")
    elif added_text:
        details.append("补充了文案" + "、".join(f"「{item}」" for item in added_text[:3]) + "。")
    elif removed_text:
        details.append("去掉了文案" + "、".join(f"「{item}」" for item in removed_text[:3]) + "。")
    new_funcs = [item for item in _func_names(added) if item not in _func_names(removed)]
    if new_funcs and not layout:
        details.append("新增了 " + "、".join(new_funcs[:3]) + "。")
    if css_only:
        props = _style_props(added)
        if props:
            details.append("改动包括 " + "、".join(props[:4]) + "。")
    if not added and not removed and not details:
        return lead
    return lead + "".join(details)


def _diff_lines(diff: str) -> tuple[list[str], list[str]]:
    added: list[str] = []
    removed: list[str] = []
    for line in diff.splitlines():
        if line.startswith(("+++", "---", "@@", "diff ", "index ")):
            continue
        if line.startswith("+"):
            added.append(line[1:].strip())
        elif line.startswith("-"):
            removed.append(line[1:].strip())
    return added, removed


def _class_bits(lines: list[str]) -> list[str]:
    found: list[str] = []
    for line in lines:
        for raw in re.findall(r'class="([^"]+)"', line):
            for bit in re.split(r"[^A-Za-z]+", raw):
                label = CLASS_BITS.get(bit.lower())
                if label and label not in found:
                    found.append(label)
    return found


def _chinese_bits(lines: list[str]) -> list[str]:
    found: list[str] = []
    for line in lines:
        for match in re.findall(r"[\u4e00-\u9fff]{2,12}", line):
            if match not in found:
                found.append(match)
    return found


def _func_names(lines: list[str]) -> list[str]:
    found: list[str] = []
    pattern = re.compile(r"\b(?:function|const|let)\s+([A-Za-z][A-Za-z0-9_]{2,})")
    for line in lines:
        for name in pattern.findall(line):
            if name not in found:
                found.append(name)
    return found


def _style_props(lines: list[str]) -> list[str]:
    names = {
        "background": "背景",
        "color": "颜色",
        "display": "布局方式",
        "font-size": "字号",
        "height": "高度",
        "margin": "外边距",
        "padding": "内边距",
        "width": "宽度",
    }
    found: list[str] = []
    for line in lines:
        for key, label in names.items():
            if re.search(rf"\b{key}\b", line, re.I) and label not in found:
                found.append(label)
    return found


def _join_cn(items: list[str]) -> str:
    if len(items) <= 1:
        return items[0] if items else ""
    if len(items) == 2:
        return f"{items[0]}和{items[1]}"
    return "、".join(items[:-1]) + "和" + items[-1]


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
