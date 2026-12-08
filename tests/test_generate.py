import os
import subprocess
import tempfile
import unittest

from gitpushauto.desktop import classify_control
from gitpushauto.generate import suggest
from gitpushauto.gitutil import FileChange, GitRepo, parse_porcelain
from gitpushauto.spec import is_valid_header


def change(path: str, kind: str = "M") -> FileChange:
    xy = {"M": " M", "A": "A ", "D": "D ", "U": "??", "R": "R "}[kind]
    return FileChange(path=path, xy=xy, kind=kind, secret=False)


LAYOUT = """
-<view class="device-row">
+<view class="device-card">
+<view class="device-row__thumb">
+<image class="device-row__img">
+<view class="device-row__main">
"""


class MessageTests(unittest.TestCase):
    def test_device_layout(self) -> None:
        item = suggest([change("src/pages/device/list.vue")], LAYOUT, "ott-link-uni")
        self.assertEqual(item.summary, "refactor: 调整设备列表布局")
        self.assertNotIn("(", item.summary)
        self.assertIn("页面结构", item.body)
        self.assertIn("缩略图", item.body)
        self.assertTrue(is_valid_header(item.summary))
        self.assertLessEqual(len(item.summary), 50)

    def test_body_records_copy_change(self) -> None:
        diff = "- <text>设备列表</text>\n+ <text>我的设备</text>\n"
        item = suggest([change("src/pages/device/list.vue")], diff, "main")
        self.assertNotIn("(", item.summary)
        self.assertIn("「设备列表」", item.body)
        self.assertIn("「我的设备」", item.body)

    def test_new_login_page(self) -> None:
        item = suggest([change("src/pages/login/index.vue", "U")], "", "ott-link-uni")
        self.assertEqual(item.summary, "feat: 添加登录页")
        self.assertIn("登录页", item.body)

    def test_home_and_device_stay_without_scope(self) -> None:
        files = [change("src/pages/device/list.vue"), change("src/pages/index/index.vue")]
        item = suggest(files, LAYOUT, "main")
        self.assertTrue(item.summary.startswith("refactor: "))
        self.assertIn("设备列表与首页", item.summary)
        self.assertTrue(is_valid_header(item.summary))

    def test_readme_package_asset_and_ci(self) -> None:
        self.assertEqual(suggest([change("README.md")], "", "main").summary, "docs: 更新说明文档")
        self.assertEqual(suggest([change("package.json")], "", "main").summary, "build: 更新构建依赖")
        self.assertEqual(suggest([change("src/static/icon.png")], "", "main").summary, "chore: 更新静态资源")
        self.assertEqual(
            suggest([change(".github/workflows/build.yml")], "", "main").summary,
            "ci: 更新持续集成配置",
        )

    def test_login_spec_and_whitespace(self) -> None:
        item = suggest([change("src/auth/login.spec.ts")], "", "main")
        self.assertEqual(item.summary, "test: 补充登录测试")
        self.assertIn("登录测试", item.body)
        diff = "--- a/src/utils/format.js\n+++ b/src/utils/format.js\n-const a=1;\n+const a = 1;\n"
        styled = suggest([change("src/utils/format.js")], diff, "main")
        self.assertTrue(styled.summary.startswith("style"))
        self.assertIn("格式", styled.summary)

    def test_branch_hint_and_secret_ignored_by_caller(self) -> None:
        item = suggest([change("src/api/user.ts")], " export function load() {}\n", "feat/login")
        self.assertTrue(item.summary.startswith("feat"))

    def test_porcelain_rename(self) -> None:
        blob = "R  src/old.vue\0src/pages/device/list.vue\0?? README.md\0"
        parsed = parse_porcelain(blob)
        self.assertEqual(parsed[0].path, "src/pages/device/list.vue")
        self.assertEqual(parsed[0].kind, "R")
        self.assertEqual(parsed[1].kind, "U")


class DesktopMatchTests(unittest.TestCase):
    def test_worker_thread_initializes_com(self) -> None:
        import threading

        import comtypes.client

        from gitpushauto.desktop import _com_apartment

        errors: list[BaseException] = []

        def run() -> None:
            try:
                with _com_apartment():
                    comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}")
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
        self.assertEqual(errors, [])

    def test_commit_fields(self) -> None:
        self.assertEqual(classify_control("ComboBox", "__autocompleting-text-input", "Commit summary"), "summary")
        self.assertEqual(classify_control("ComboBox", "commit-message-description", "Commit description"), "description")
        self.assertIsNone(classify_control("Text", "", "Commit summary"))
        self.assertIsNone(classify_control("Edit", "", "Filter"))


class GitRepoTests(unittest.TestCase):
    def test_commit_selected_file_only(self) -> None:
        keys = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
        saved = {key: os.environ.get(key) for key in keys}
        os.environ["GIT_AUTHOR_NAME"] = "GitPushAuto Test"
        os.environ["GIT_AUTHOR_EMAIL"] = "test@example.com"
        os.environ["GIT_COMMITTER_NAME"] = "GitPushAuto Test"
        os.environ["GIT_COMMITTER_EMAIL"] = "test@example.com"
        try:
            with tempfile.TemporaryDirectory() as folder:
                self._git(folder, ["init"])
                page = os.path.join(folder, "src", "pages", "login")
                os.makedirs(page)
                with open(os.path.join(page, "index.vue"), "w", encoding="utf-8") as handle:
                    handle.write("<view>登录</view>\n")
                with open(os.path.join(folder, "keep.txt"), "w", encoding="utf-8") as handle:
                    handle.write("stay\n")
                repo = GitRepo(folder)
                files = repo.changes()
                self.assertEqual({item.path for item in files}, {"src/pages/login/index.vue", "keep.txt"})
                repo.commit(["src/pages/login/index.vue"], "feat(login): 添加登录页", "")
                left = {item.path for item in repo.changes()}
                self.assertEqual(left, {"keep.txt"})
                code = subprocess.run(
                    ["git", "log", "-1", "--pretty=%s"],
                    cwd=folder,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self.assertEqual(code.stdout.strip(), "feat(login): 添加登录页")
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    @staticmethod
    def _git(folder: str, args: list[str]) -> None:
        subprocess.run(
            ["git", *args],
            cwd=folder,
            check=True,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


if __name__ == "__main__":
    unittest.main()
