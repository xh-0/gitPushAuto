"""可选的 OpenAI 兼容接口。没配密钥时工具只用本地规则。"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from gitpushauto.generate import Suggestion
from gitpushauto.gitutil import FileChange
from gitpushauto.spec import SYSTEM_PROMPT, TYPES, clean_subject, sanitize_scope


def generate_with_ai(
    base_url: str,
    api_key: str,
    model: str,
    files: list[FileChange],
    diff: str,
    branch: str,
    recent: list[str],
) -> Suggestion:
    user = _user_prompt(branch, files, diff, recent)
    content = _chat(base_url, api_key, model, SYSTEM_PROMPT, user)
    return _parse(content)


def _user_prompt(branch: str, files: list[FileChange], diff: str, recent: list[str]) -> str:
    lines = [f"分支: {branch or '未知'}", "改动文件:"]
    lines.extend(f"- {item.kind} {item.path}" for item in files)
    if recent:
        lines.append("近期标题只供参考，不符合规范的不要模仿:")
        lines.extend(f"- {item}" for item in recent[:8])
    lines.append("差异:")
    lines.append(diff[:12000] or "（没有文本差异）")
    return "\n".join(lines)


def _chat(base_url: str, api_key: str, model: str, system: str, user: str) -> str:
    url = _chat_url(base_url)
    payload = {
        "model": model or "deepseek-chat",
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
    }
    try:
        return _post(url, api_key, payload)
    except RuntimeError as exc:
        if " 400" not in str(exc):
            raise
        payload.pop("response_format", None)
        return _post(url, api_key, payload)


def _post(url: str, api_key: str, payload: dict) -> str:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"AI 接口返回 {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"连不上 AI 接口：{exc.reason}") from exc
    try:
        return body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("AI 接口没有返回说明。") from exc


def _chat_url(base_url: str) -> str:
    base = (base_url or "https://api.deepseek.com").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _parse(content: str) -> Suggestion:
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise RuntimeError("AI 没有返回 JSON。")
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise RuntimeError("AI 返回的 JSON 无法解析。") from exc
    type_ = str(obj.get("type", "")).strip().lower()
    if type_ not in TYPES:
        raise RuntimeError(f"AI 返回了未知类型：{type_ or '空'}")
    subject = clean_subject(str(obj.get("subject") or ""))
    if not subject:
        raise RuntimeError("AI 没有写出标题。")
    scope = sanitize_scope(str(obj.get("scope") or ""))
    body = str(obj.get("body") or "").strip()
    breaking = bool(obj.get("breaking"))
    return Suggestion(type_, scope, subject, body, breaking)
