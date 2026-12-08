"""Git 提交助手窗口。"""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from gitpushauto import __version__
from gitpushauto.ai import generate_with_ai
from gitpushauto.config import Config, write_log
from gitpushauto.desktop import fill_github_desktop
from gitpushauto.generate import suggest
from gitpushauto.gitutil import FileChange, GitError, GitRepo
from gitpushauto.spec import TYPES, format_header, is_valid_header, parse_header

STATUS_LABEL = {
    "M": "修改",
    "A": "新增",
    "D": "删除",
    "R": "重命名",
    "U": "未跟踪",
    "C": "冲突",
}


def _enable_dpi() -> None:
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def spec_path() -> str:
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", ""), "推送规范.md")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "推送规范.md")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = Config.load()
        self.repo: GitRepo | None = None
        self.files: list[FileChange] = []
        self.checks: dict[str, bool] = {}
        self.branch_name = ""
        self.recent: list[str] = []
        self.busy = False
        self._updating = False

        self.title(f"Git 提交助手 {__version__}")
        self.minsize(880, 640)
        self._apply_geometry()
        self._styles()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<F5>", lambda _event: self.refresh())
        self.bind("<Control-g>", lambda _event: self.on_generate())
        self.bind("<Control-G>", lambda _event: self.on_generate())
        self.bind("<Control-d>", lambda _event: self.on_fill())
        self.bind("<Control-D>", lambda _event: self.on_fill())
        self.bind("<Control-Return>", lambda _event: self.on_commit(True))
        if self.cfg.last_repo and os.path.isdir(self.cfg.last_repo):
            self.repo_var.set(self.cfg.last_repo)
            self.after(200, self.refresh)

    def _apply_geometry(self) -> None:
        if self.cfg.geometry:
            try:
                self.geometry(self.cfg.geometry)
                return
            except tk.TclError:
                pass
        self.geometry("1040x760")

    def _styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("TButton", padding=(10, 6))
        style.configure("Accent.TButton", background="#0969da", foreground="white", borderwidth=0, padding=(12, 6))
        style.map(
            "Accent.TButton",
            background=[("active", "#0860ca"), ("disabled", "#8c959f")],
            foreground=[("disabled", "white")],
        )
        style.configure("Hint.TLabel", foreground="#57606a")
        style.configure("Treeview", rowheight=26, font=("Microsoft YaHei UI", 10))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10))

    def _build(self) -> None:
        self._menu()
        bar = ttk.Frame(self, padding=(12, 10, 12, 0))
        bar.pack(fill="x")
        ttk.Label(bar, text="仓库").pack(side="left")
        self.repo_var = tk.StringVar()
        self.repo_box = ttk.Combobox(bar, textvariable=self.repo_var, values=self.cfg.repos)
        self.repo_box.pack(side="left", fill="x", expand=True, padx=8)
        self.repo_box.bind("<Return>", lambda _event: self.refresh())
        self.repo_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(bar, text="浏览", command=self.browse).pack(side="left")
        ttk.Button(bar, text="刷新", command=self.refresh).pack(side="left", padx=(8, 0))
        self.branch_label = ttk.Label(bar, text="", style="Hint.TLabel")
        self.branch_label.pack(side="left", padx=(12, 0))

        paned = ttk.Panedwindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=12, pady=10)
        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=2)
        paned.add(right, weight=3)

        head = ttk.Frame(left)
        head.pack(fill="x")
        ttk.Label(head, text="改动").pack(side="left")
        ttk.Button(head, text="全选", command=lambda: self._set_all(True)).pack(side="right")
        ttk.Button(head, text="全不选", command=lambda: self._set_all(False)).pack(side="right", padx=(0, 6))

        tree_wrap = ttk.Frame(left)
        tree_wrap.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = ttk.Treeview(tree_wrap, columns=("check", "status", "path"), show="headings", selectmode="browse")
        self.tree.heading("check", text="")
        self.tree.heading("status", text="状态")
        self.tree.heading("path", text="文件")
        self.tree.column("check", width=36, stretch=False, anchor="center")
        self.tree.column("status", width=72, stretch=False)
        self.tree.column("path", width=280, stretch=True)
        self.tree.tag_configure("secret", foreground="#cf222e")
        scroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._show_selected_diff())

        ttk.Label(left, text="最近提交，只作参考", style="Hint.TLabel").pack(anchor="w", pady=(8, 2))
        self.history = tk.Listbox(left, height=5, font=("Microsoft YaHei UI", 9), activestyle="none")
        self.history.pack(fill="x")

        ttk.Label(right, text="差异").pack(anchor="w")
        diff_wrap = ttk.Frame(right)
        diff_wrap.pack(fill="both", expand=True, pady=(6, 0))
        self.diff = tk.Text(diff_wrap, wrap="none", font=("Consolas", 10), undo=False, background="#ffffff")
        self.diff.tag_configure("add", foreground="#1a7f37")
        self.diff.tag_configure("del", foreground="#cf222e")
        self.diff.tag_configure("meta", foreground="#57606a")
        diff_y = ttk.Scrollbar(diff_wrap, orient="vertical", command=self.diff.yview)
        diff_x = ttk.Scrollbar(diff_wrap, orient="horizontal", command=self.diff.xview)
        self.diff.configure(yscrollcommand=diff_y.set, xscrollcommand=diff_x.set)
        self.diff.grid(row=0, column=0, sticky="nsew")
        diff_y.grid(row=0, column=1, sticky="ns")
        diff_x.grid(row=1, column=0, sticky="ew")
        diff_wrap.rowconfigure(0, weight=1)
        diff_wrap.columnconfigure(0, weight=1)
        self.diff.configure(state="disabled")

        form = ttk.Frame(self, padding=(12, 0, 12, 8))
        form.pack(fill="x")
        meta = ttk.Frame(form)
        meta.pack(fill="x")
        ttk.Label(meta, text="类型").pack(side="left")
        self.type_var = tk.StringVar(value="feat")
        type_box = ttk.Combobox(meta, textvariable=self.type_var, values=TYPES, width=12, state="readonly")
        type_box.pack(side="left", padx=(6, 12))
        type_box.bind("<<ComboboxSelected>>", lambda _event: self._rewrite_from_parts())
        ttk.Label(meta, text="范围").pack(side="left")
        self.scope_var = tk.StringVar()
        scope_entry = ttk.Entry(meta, textvariable=self.scope_var, width=18)
        scope_entry.pack(side="left", padx=(6, 12))
        scope_entry.bind("<KeyRelease>", lambda _event: self._rewrite_from_parts())
        self.breaking_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(meta, text="不兼容变更", variable=self.breaking_var, command=self._on_breaking).pack(side="left")

        ttk.Label(form, text="标题（Summary）").pack(anchor="w", pady=(8, 2))
        self.summary_var = tk.StringVar()
        summary = ttk.Entry(form, textvariable=self.summary_var)
        summary.pack(fill="x")
        self.summary_var.trace_add("write", lambda *_args: self._on_summary_edited())
        ttk.Label(form, text="类型(范围): 描述。描述用祈使句，不加句号。", style="Hint.TLabel").pack(anchor="w", pady=(2, 0))

        ttk.Label(form, text="正文（Description，可空）").pack(anchor="w", pady=(8, 2))
        self.body = tk.Text(form, height=4, font=("Microsoft YaHei UI", 10), wrap="word")
        self.body.pack(fill="x")

        actions = ttk.Frame(form)
        actions.pack(fill="x", pady=(10, 0))
        self.action_buttons: list[ttk.Button] = []
        self._button(actions, "生成说明", self.on_generate, "normal").pack(side="left")
        self._button(actions, "填入 GitHub Desktop", self.on_fill, "Accent.TButton").pack(side="left", padx=8)
        self._button(actions, "复制", self.on_copy, "normal").pack(side="left")
        self._button(actions, "提交", lambda: self.on_commit(False), "normal").pack(side="right")
        self._button(actions, "提交并推送", lambda: self.on_commit(True), "Accent.TButton").pack(side="right", padx=(0, 8))

        self.status_var = tk.StringVar(value="选择一个 Git 仓库。F5 刷新，Ctrl+G 生成，Ctrl+D 填入，Ctrl+Enter 提交并推送。")
        ttk.Label(self, textvariable=self.status_var, style="Hint.TLabel", padding=(12, 0, 12, 10)).pack(fill="x")

    def _button(self, parent: ttk.Frame, text: str, command, style: str) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command, style=style if style != "normal" else "TButton")
        self.action_buttons.append(button)
        return button

    def _menu(self) -> None:
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=0)
        file_menu.add_command(label="打开仓库", command=self.browse)
        file_menu.add_command(label="刷新", command=self.refresh)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self._close)
        menu.add_cascade(label="文件", menu=file_menu)
        settings = tk.Menu(menu, tearoff=0)
        settings.add_command(label="AI 设置", command=self.open_settings)
        menu.add_cascade(label="设置", menu=settings)
        help_menu = tk.Menu(menu, tearoff=0)
        help_menu.add_command(label="推送规范", command=self.show_spec)
        help_menu.add_command(label="打包成 exe", command=self.show_pack_help)
        menu.add_cascade(label="帮助", menu=help_menu)
        self.configure(menu=menu)

    def browse(self) -> None:
        path = filedialog.askdirectory(title="选择 Git 仓库")
        if not path:
            return
        self.repo_var.set(path)
        self.refresh()

    def refresh(self) -> str | None:
        if self.busy:
            return "break"
        path = self.repo_var.get().strip().strip('"')
        if not path:
            self.set_status("选择一个 Git 仓库。")
            return "break"
        try:
            self.repo = GitRepo(path)
        except GitError as exc:
            self.repo = None
            self._clear_files()
            self.set_status(str(exc))
            return "break"
        self.repo_var.set(self.repo.path)
        self.cfg.remember_repo(self.repo.path)
        self.repo_box.configure(values=self.cfg.repos)
        try:
            self.files = self.repo.changes()
            branch, note = self.repo.overview()
            self.branch_name = branch
            self.recent = self.repo.recent_subjects()
        except GitError as exc:
            self.set_status(str(exc))
            return "break"
        label = branch or "未知分支"
        if note:
            label = f"{label} · {note}"
        self.branch_label.configure(text=label)
        self._fill_files()
        self._fill_history()
        count = len(self.files)
        self.set_status("没有未提交的改动。" if count == 0 else f"共 {count} 个改动。")
        return "break"

    def _clear_files(self) -> None:
        self.files = []
        self.checks = {}
        self.tree.delete(*self.tree.get_children())
        self._set_diff("没有差异。")

    def _fill_files(self) -> None:
        previous = dict(self.checks)
        self.checks = {}
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(self.files):
            checked = previous.get(item.path, not item.secret and item.kind != "C")
            if item.secret or item.kind == "C":
                checked = False
            self.checks[item.path] = checked
            tags = ("secret",) if item.secret else ()
            status = "敏感" if item.secret else STATUS_LABEL.get(item.kind, item.kind)
            self.tree.insert("", "end", iid=str(index), values=(self._mark(checked), status, item.path), tags=tags)
        self._show_selected_diff()

    def _fill_history(self) -> None:
        self.history.delete(0, "end")
        for subject in self.recent:
            self.history.insert("end", subject)

    def _on_tree_click(self, event) -> None:
        row = self.tree.identify_row(event.y)
        if row and self.tree.identify_column(event.x) == "#1":
            self._toggle(row)

    def _on_space(self, _event) -> str:
        selected = self.tree.selection()
        if selected:
            self._toggle(selected[0])
        return "break"

    def _toggle(self, row: str) -> None:
        index = int(row)
        item = self.files[index]
        if item.secret:
            self.set_status("敏感文件默认不提交。")
            return
        if item.kind == "C":
            self.set_status("这个文件有冲突，请先在 GitHub Desktop 里解决。")
            return
        self.checks[item.path] = not self.checks.get(item.path, False)
        values = list(self.tree.item(row, "values"))
        values[0] = self._mark(self.checks[item.path])
        self.tree.item(row, values=values)

    def _set_all(self, checked: bool) -> None:
        for index, item in enumerate(self.files):
            if item.secret or item.kind == "C":
                self.checks[item.path] = False
            else:
                self.checks[item.path] = checked
            values = list(self.tree.item(str(index), "values"))
            values[0] = self._mark(self.checks[item.path])
            self.tree.item(str(index), values=values)

    def _show_selected_diff(self) -> None:
        if self.repo is None:
            return
        selected = self.tree.selection()
        if not selected:
            chosen = [item for item in self.files if self.checks.get(item.path)]
            target = chosen[:1]
        else:
            target = [self.files[int(selected[0])]]
        if not target:
            self._set_diff("没有差异。")
            return
        try:
            text = self.repo.diff_for(target) or "没有文本差异。"
        except GitError as exc:
            text = str(exc)
        self._set_diff(text)

    def _set_diff(self, text: str) -> None:
        self.diff.configure(state="normal")
        self.diff.delete("1.0", "end")
        for line in text.splitlines(True):
            tag = None
            if line.startswith("+") and not line.startswith("+++"):
                tag = "add"
            elif line.startswith("-") and not line.startswith("---"):
                tag = "del"
            elif line.startswith(("diff ", "index ", "@@", "+++", "---")):
                tag = "meta"
            self.diff.insert("end", line, tag)
        self.diff.configure(state="disabled")

    def on_generate(self) -> str:
        if self.busy:
            return "break"
        chosen = self._checked()
        if not chosen or self.repo is None:
            self.set_status("先勾选要提交的文件。")
            return "break"
        try:
            diff = self.repo.diff_for(chosen)
        except GitError as exc:
            self.set_status(str(exc))
            return "break"
        if self.cfg.ai_enabled and self.cfg.ai_api_key.strip():
            self._set_busy(True, "正在生成说明…")
            threading.Thread(target=self._ai_worker, args=(chosen, diff), daemon=True).start()
            return "break"
        self._apply(suggest(chosen, diff, self.branch_name))
        if self.cfg.ai_enabled:
            self.set_status("没有填写 API Key，已按本地规则生成。")
        else:
            self.set_status("已按推送规范生成，可以直接改字。")
        return "break"

    def _ai_worker(self, files: list[FileChange], diff: str) -> None:
        try:
            item = generate_with_ai(
                self.cfg.ai_base_url,
                self.cfg.ai_api_key,
                self.cfg.ai_model,
                files,
                diff,
                self.branch_name,
                self.recent,
            )
            self.after(0, lambda: self._finish_generate(item, "已用 AI 生成，请再看一眼。"))
        except Exception as exc:
            write_log(f"AI 生成失败：{exc}")
            fallback = suggest(files, diff, self.branch_name)
            self.after(0, lambda: self._finish_generate(fallback, f"AI 不可用，已改用本地规则。{exc}"))

    def _finish_generate(self, item, status: str) -> None:
        self._apply(item)
        self._set_busy(False, status)

    def _apply(self, item) -> None:
        self._updating = True
        self.type_var.set(item.type)
        self.scope_var.set(item.scope)
        self.breaking_var.set(item.breaking)
        self.summary_var.set(item.summary)
        self.body.delete("1.0", "end")
        if item.body:
            self.body.insert("1.0", item.body)
        if item.breaking and "BREAKING CHANGE:" not in item.body:
            if item.body:
                self.body.insert("end", "\n\nBREAKING CHANGE: ")
            else:
                self.body.insert("1.0", "BREAKING CHANGE: ")
        self._updating = False
        self._warn_length()

    def _rewrite_from_parts(self) -> None:
        if self._updating:
            return
        current = self.summary_var.get()
        parsed = parse_header(current)
        if current.strip() and parsed is None:
            self.set_status("当前标题不是「类型(范围): 描述」，切换类型不会改它。")
            return
        subject = parsed.subject if parsed else ""
        self._set_summary(
            format_header(self.type_var.get(), self.scope_var.get(), subject, self.breaking_var.get())
        )

    def _on_summary_edited(self) -> None:
        if self._updating:
            return
        parsed = parse_header(self.summary_var.get())
        if parsed is None:
            return
        self._updating = True
        if parsed.type in TYPES:
            self.type_var.set(parsed.type)
        self.scope_var.set(parsed.scope)
        self.breaking_var.set(parsed.breaking)
        self._updating = False
        self._warn_length()

    def _on_breaking(self) -> None:
        self._rewrite_from_parts()
        if not self.breaking_var.get() or "BREAKING CHANGE:" in self._body():
            return
        if self._body():
            self.body.insert("end", "\n\nBREAKING CHANGE: ")
        else:
            self.body.insert("1.0", "BREAKING CHANGE: ")

    def _set_summary(self, text: str) -> None:
        self._updating = True
        self.summary_var.set(text)
        self._updating = False
        self._warn_length()

    def _warn_length(self) -> None:
        summary = self.summary_var.get().strip()
        if summary and len(summary) > 50:
            self.set_status(f"标题有 {len(summary)} 个字符。建议压到 50 以内，GitHub Desktop 超长会提示。")

    def on_fill(self) -> str:
        if self.busy:
            return "break"
        summary = self.summary_var.get().strip()
        if not summary:
            self.set_status("先生成或写上标题。")
            return "break"
        self._set_busy(True, "正在写入 GitHub Desktop，请先不要动鼠标。")
        self.update()
        result = fill_github_desktop(summary, self._body())
        write_log(result.message)
        self._set_busy(False, result.message)
        if not result.ok:
            messagebox.showwarning("没能写进 GitHub Desktop", result.message)
        return "break"

    def on_copy(self) -> None:
        summary = self.summary_var.get().strip()
        body = self._body()
        text = summary if not body else f"{summary}\n\n{body}"
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self.set_status("已复制标题和正文。")

    def on_commit(self, push: bool) -> str:
        if self.busy:
            return "break"
        try:
            summary, body, paths = self._collect_commit()
        except ValueError as exc:
            messagebox.showwarning("还不能提交", str(exc))
            return "break"
        if not is_valid_header(summary):
            allowed = messagebox.askyesno("标题不符合推送规范", f"{summary}\n\n仍然提交？")
            if not allowed:
                return "break"
        note = "随后会推送到远程。" if push else "这次只提交，不推送。"
        preview = summary if not body else f"{summary}\n\n{body}"
        agreed = messagebox.askyesno(
            "确认提交",
            f"提交到分支 {self.branch_name or '当前分支'}？\n\n{preview}\n\n共 {len(paths)} 个文件。{note}",
        )
        if not agreed:
            return "break"
        self._set_busy(True, "正在提交…")
        threading.Thread(target=self._commit_worker, args=(paths, summary, body, push), daemon=True).start()
        return "break"

    def _commit_worker(self, paths: list[str], summary: str, body: str, push: bool) -> None:
        repo = self.repo
        assert repo is not None
        try:
            rev = repo.commit(paths, summary, body)
            status = f"已提交 {rev}。" if rev else "已提交。"
            if push:
                self.after(0, lambda: self.set_status("正在推送…"))
                remote = repo.push()
                status = f"{status} {remote or '已推送。'}"
            self.after(0, lambda: self._after_commit(status))
        except Exception as exc:
            write_log(str(exc))
            self.after(0, lambda: self._after_commit_failed(exc))

    def _after_commit(self, status: str) -> None:
        self._set_busy(False, status)
        self.refresh()

    def _after_commit_failed(self, exc: Exception) -> None:
        self._set_busy(False, "提交或推送失败。")
        messagebox.showerror("提交或推送失败", str(exc))

    def _collect_commit(self) -> tuple[str, str, list[str]]:
        if self.repo is None:
            raise ValueError("先选择仓库。")
        if self.branch_name == "HEAD":
            raise ValueError("当前不在分支上，请先在 GitHub Desktop 里选一个分支。")
        chosen = self._checked()
        if not chosen:
            raise ValueError("先勾选要提交的文件。")
        if any(item.kind == "C" for item in chosen):
            raise ValueError("有冲突还没解决。")
        if any(item.secret for item in chosen):
            raise ValueError("选中了敏感文件，已阻止提交。")
        summary = self.summary_var.get().strip()
        if not summary:
            raise ValueError("标题是空的。")
        return summary, self._body(), [item.path for item in chosen]

    def _checked(self) -> list[FileChange]:
        return [item for item in self.files if self.checks.get(item.path) and not item.secret]

    def _body(self) -> str:
        return self.body.get("1.0", "end").strip()

    def open_settings(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("AI 设置")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.geometry("520x280")
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        enabled = tk.BooleanVar(value=self.cfg.ai_enabled)
        ttk.Checkbutton(frame, text="生成说明时优先使用 AI", variable=enabled).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="接口地址").grid(row=1, column=0, sticky="w", pady=(12, 0))
        base = ttk.Entry(frame, width=48)
        base.insert(0, self.cfg.ai_base_url)
        base.grid(row=2, column=0, columnspan=2, sticky="we")
        ttk.Label(frame, text="模型").grid(row=3, column=0, sticky="w", pady=(8, 0))
        model = ttk.Entry(frame, width=48)
        model.insert(0, self.cfg.ai_model)
        model.grid(row=4, column=0, columnspan=2, sticky="we")
        ttk.Label(frame, text="API Key").grid(row=5, column=0, sticky="w", pady=(8, 0))
        key = ttk.Entry(frame, width=48, show="*")
        key.insert(0, self.cfg.ai_api_key)
        key.grid(row=6, column=0, columnspan=2, sticky="we")
        ttk.Label(
            frame,
            text="兼容 OpenAI 接口，例如 DeepSeek。密钥只保存在本机用户目录。",
            style="Hint.TLabel",
            wraplength=460,
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(8, 0))

        def save() -> None:
            self.cfg.ai_enabled = enabled.get()
            self.cfg.ai_base_url = base.get().strip() or "https://api.deepseek.com"
            self.cfg.ai_model = model.get().strip() or "deepseek-chat"
            self.cfg.ai_api_key = key.get().strip()
            self.cfg.save()
            dialog.destroy()
            self.set_status("AI 设置已保存。没填密钥时仍用本地规则。")

        ttk.Button(frame, text="保存", command=save).grid(row=8, column=1, sticky="e", pady=(14, 0))

    def show_spec(self) -> None:
        try:
            text = open(spec_path(), encoding="utf-8").read()
        except OSError:
            text = "没有找到推送规范.md。"
        self._text_window("推送规范", text)

    def show_pack_help(self) -> None:
        self._text_window(
            "打包成 exe",
            "双击「打包.bat」，完成后打开 dist\\GitPushAuto.exe。\n\n"
            "这个 exe 可以单独拷到别的电脑用，不需要再装 Python。\n"
            "想先试源码，双击「启动.bat」。\n\n"
            "填入 GitHub Desktop 时，请先打开对应仓库的 Changes 页。\n"
            "工具会把标题写入 Summary，正文写入 Description。提交按钮仍由你来点，"
            "也可以直接用这里的「提交」或「提交并推送」。",
        )

    def _text_window(self, title: str, text: str) -> None:
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry("720x560")
        box = tk.Text(window, wrap="word", font=("Microsoft YaHei UI", 10), padx=12, pady=12)
        scroll = ttk.Scrollbar(window, command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        box.insert("1.0", text)
        box.configure(state="disabled")

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def _set_busy(self, busy: bool, status: str = "") -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for button in self.action_buttons:
            button.configure(state=state)
        self.configure(cursor="watch" if busy else "")
        if status:
            self.set_status(status)
        self.update_idletasks()

    def _close(self) -> None:
        self.cfg.geometry = self.geometry()
        current = self.repo_var.get().strip()
        if current:
            self.cfg.last_repo = current
        self.cfg.save()
        self.destroy()

    @staticmethod
    def _mark(checked: bool) -> str:
        return "☑" if checked else "☐"


def run() -> None:
    _enable_dpi()
    app = App()
    app.mainloop()
