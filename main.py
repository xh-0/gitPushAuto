import sys


def main() -> int:
    if "--check" in sys.argv:
        from gitpushauto.desktop import classify_control, prepare_runtime

        prepare_runtime()
        import pywinauto  # noqa: F401

        from gitpushauto.config import config_dir
        from gitpushauto.generate import suggest
        from gitpushauto.gitutil import FileChange
        import os

        files = [FileChange(path="src/pages/device/list.vue", xy=" M", kind="M", secret=False)]
        diff = '<view class="a">\n' * 4
        item = suggest(files, diff, "ott-link-uni")
        if classify_control("ComboBox", "", "Commit summary") != "summary":
            return 2
        path = os.path.join(config_dir(), "check.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(item.summary + "\n")
        return 0

    from gitpushauto.desktop import prepare_runtime
    from gitpushauto.app import run

    prepare_runtime()
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
