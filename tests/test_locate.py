import os
import tempfile
import unittest

from gitpushauto.locate import parse_toolbar_name, resolve_repository


class ToolbarTests(unittest.TestCase):
    def test_parse_repository_and_branch(self) -> None:
        self.assertEqual(parse_toolbar_name("Current repository OTT-APPS"), ("repo", "OTT-APPS"))
        self.assertEqual(parse_toolbar_name("Current branch OTT-APPS-VIB"), ("branch", "OTT-APPS-VIB"))
        self.assertIsNone(parse_toolbar_name("Commit to ott-link-uni"))

    def test_unique_folder_under_root(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            repo = os.path.join(root, "OTT-APPS")
            os.makedirs(os.path.join(repo, ".git"))
            os.makedirs(os.path.join(root, "other", "node_modules", "OTT-APPS", ".git"))
            chosen, matches = resolve_repository("OTT-APPS", [], [root], {})
            self.assertEqual(len(matches), 1)
            self.assertTrue(chosen.endswith("OTT-APPS"))

    def test_duplicate_names_need_a_choice_until_alias(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            first = os.path.join(root, "a", "demo")
            second = os.path.join(root, "b", "demo")
            os.makedirs(os.path.join(first, ".git"))
            os.makedirs(os.path.join(second, ".git"))
            chosen, matches = resolve_repository("demo", [], [root], {})
            self.assertIsNone(chosen)
            self.assertEqual(len(matches), 2)
            chosen, matches = resolve_repository("demo", [], [root], {"demo": first})
            self.assertTrue(chosen.endswith("/a/demo"))

    def test_branch_selects_the_matching_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            first = os.path.join(root, "a", "demo")
            second = os.path.join(root, "b", "demo")
            os.makedirs(os.path.join(first, ".git"))
            os.makedirs(os.path.join(second, ".git"))

            def read_branch(path: str) -> str:
                return "dev" if path.endswith("/a/demo") else "main"

            chosen, matches = resolve_repository("demo", [], [root], {}, "dev", read_branch)
            self.assertTrue(chosen.endswith("/a/demo"))
            self.assertEqual(len(matches), 2)


if __name__ == "__main__":
    unittest.main()