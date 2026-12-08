"""本机配置，保存在用户目录，不进仓库。"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field


def config_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "GitPushAuto")
    os.makedirs(path, exist_ok=True)
    return path


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


def write_log(text: str) -> None:
    try:
        with open(os.path.join(config_dir(), "app.log"), "a", encoding="utf-8") as handle:
            handle.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
    except OSError:
        pass


@dataclass
class Config:
    last_repo: str = ""
    repos: list[str] = field(default_factory=list)
    geometry: str = ""
    follow_desktop: bool = True
    name_paths: dict[str, str] = field(default_factory=dict)
    ai_enabled: bool = False
    ai_base_url: str = "https://api.deepseek.com"
    ai_model: str = "deepseek-chat"
    ai_api_key: str = ""

    @classmethod
    def load(cls) -> Config:
        try:
            with open(config_path(), encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return cls()
        repos = raw.get("repos") if isinstance(raw.get("repos"), list) else []
        aliases = raw.get("name_paths") if isinstance(raw.get("name_paths"), dict) else {}
        follow = raw.get("follow_desktop")
        return cls(
            last_repo=str(raw.get("last_repo") or ""),
            repos=[str(item) for item in repos if item][:10],
            geometry=str(raw.get("geometry") or ""),
            follow_desktop=True if follow is None else bool(follow),
            name_paths={str(key).lower(): str(value) for key, value in aliases.items() if key and value},
            ai_enabled=bool(raw.get("ai_enabled")),
            ai_base_url=str(raw.get("ai_base_url") or "https://api.deepseek.com"),
            ai_model=str(raw.get("ai_model") or "deepseek-chat"),
            ai_api_key=str(raw.get("ai_api_key") or ""),
        )

    def remember_repo(self, path: str) -> None:
        self.last_repo = path
        others = [item for item in self.repos if os.path.normcase(item) != os.path.normcase(path)]
        self.repos = [path, *others][:10]
        self.save()

    def save(self) -> None:
        data = {
            "last_repo": self.last_repo,
            "repos": self.repos,
            "geometry": self.geometry,
            "follow_desktop": self.follow_desktop,
            "name_paths": self.name_paths,
            "ai_enabled": self.ai_enabled,
            "ai_base_url": self.ai_base_url,
            "ai_model": self.ai_model,
            "ai_api_key": self.ai_api_key,
        }
        with open(config_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
