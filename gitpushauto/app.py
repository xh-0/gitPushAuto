"""Git 提交助手窗口。"""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from gitpushauto import __version__
from gitpushauto.ai import generate_with_ai
from gitpushauto.config import Config, write_log
from gitpushauto.desktop import fill_github_desktop, read_desktop_selection
from gitpushauto.generate import suggest
from gitpushauto.gitutil import FileChange, GitError, GitRepo
from gitpushauto.locate import default_roots, git_branch, github_desktop_repo_paths, resolve_repository
from gitpushauto.spec import TYPES, format_header, is_valid_header, parse_header

BG = "#f6f8fa"
CARD = "#ffffff"
LINE = "#d0d7de"
TEXT = "#1f2328"
MUTED = "#656d76"
ACCENT = "#0969da"
ACCENT_DARK = "#0550ae"
ACCENT_SOFT = "#ddf4ff"
GREEN_BG = "#dafbe1"
GREEN = "#1a7f37"
DANGER = "#cf222e"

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
        self.tracking_note = ""
        self.desktop_repo_name = ""
        self.desktop_branch = ""
        self.recent: list[str] = []
        self.busy = False
        self._updating = False
        self.mode_var = tk.StringVar(value="desktop" if self.cfg.follow_desktop else "manual")

        self.title(f"Git 提交助手 {__version__}")
        self.minsize(920, 680)
        self.configure(bg=BG)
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
        self._apply_mode_chrome()
        if self.mode_var.get() == "desktop":
            self.after(200, lambda: self.sync_desktop(False))
        elif self.cfg.last_repo and os.path.isdir(self.cfg.last_repo):
            self.repo_var.set(self.cfg.last_repo)
            self.after(200, self._load_repo)

    def _apply_geometry(self) -> None:
        if self.cfg.geometry:
            try:
                self.geometry(self.cfg.geometry)
                return
            except tk.TclError:
                pass
        self.geometry("1080x780")

    def _styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("TButton", padding=(12, 7), background="#f6f8fa", foreground=TEXT, borderwidth=0)
        style.map("TButton", background=[("active", "#eaeef2"), ("disabled", "#eaeef2")])
        style.configure("Accent.TButton", background=ACCENT, foreground="white", borderwidth=0, padding=(14, 7))
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_DARK), ("disabled", "#8c959f")],
            foreground=[("disabled", "white")],
        )
        style.configure("Treeview", rowheight=28, font=("Microsoft YaHei UI", 10), background=CARD, fieldbackground=CARD, borderwidth=0)
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9), background=BG, foreground=MUTED, relief="flat")
        style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])
        style.configure("TPanedwindow", background=BG)
        style.configure("TEntry", padding=6)
        style.configure("TCombobox", padding=4)
        style.configure("TCheckbutton", background=CARD, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", CARD)])
        style.configure("Card.TFrame", background=CARD)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT)
        style.configure("Hint.TLabel", background=CARD, foreground=MUTED, font=("Microsoft YaHei UI", 9))

    def _build(self) -> None:
        self._menu()
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill="both", expand=True)

        header = tk.Frame(shell, bg=CARD)
        header.pack(fill="x")
        tk.Frame(shell, bg=LINE, height=1).pack(fill="x")

        top = tk.Frame(header, bg=CARD)
        top.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(top, text="Git 提交助手", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 18, "bold")).pack(side="left")
        tk.Label(top, text="生成说明，写入 GitHub Desktop", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 10)).pack(side="left", padx=(12, 0), pady=(6, 0))

        switch = tk.Frame(top, bg="#eef1f4", padx=3, pady=3)
        switch.pack(side="right")
        self.mode_desktop_btn = self._mode_button(switch, "跟随 Desktop", "desktop")
        self.mode_manual_btn = self._mode_button(switch, "手动选择", "manual")
        self.mode_desktop_btn.pack(side="left")
        self.mode_manual_btn.pack(side="left")

        context = tk.Frame(header, bg=CARD)
        context.pack(fill="x", padx=18, pady=(0, 6))
        self.repo_chip = tk.Label(context, text="读取中…", bg=ACCENT_SOFT, fg=ACCENT, font=("Microsoft YaHei UI", 10), padx=10, pady=3)
        self.repo_chip.pack(side="left")
        self.branch_chip = tk.Label(context, text="分支", bg=GREEN_BG, fg=GREEN, font=("Microsoft YaHei UI", 10), padx=10, pady=3)
        self.branch_chip.pack(side="left", padx=(8, 0))
        self.path_label = tk.Label(context, text="", bg=CARD, fg=MUTED, anchor="w", font=("Microsoft YaHei UI", 9))
        self.path_label.pack(side="left", fill="x", expand=True, padx=12)
        self.sync_btn = tk.Button(
            context,
            text="同步",
            command=lambda: self.sync_desktop(False),
            bg=CARD,
            fg=ACCENT,
            activebackground=ACCENT_SOFT,
            activeforeground=ACCENT,
            relief="flat",
            bd=0,
            padx=10,
            pady=3,
            cursor="hand2",
            font=("Microsoft YaHei UI", 10),
        )
        self.sync_btn.pack(side="right")

        self.manual_row = tk.Frame(header, bg=CARD)
        tk.Label(self.manual_row, text="仓库", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 10)).pack(side="left")
        self.repo_var = tk.StringVar()
        self.repo_box = ttk.Combobox(self.manual_row, textvariable=self.repo_var, values=self.cfg.repos)
        self.repo_box.pack(side="left", fill="x", expand=True, padx=8)
        self.repo_box.bind("<Return>", lambda _event: self._load_repo())
        self.repo_box.bind("<<ComboboxSelected>>", lambda _event: self._load_repo())
        ttk.Button(self.manual_row, text="浏览", command=self.browse).pack(side="left")
        ttk.Button(self.manual_row, text="刷新", command=self._load_repo).pack(side="left", padx=(8, 0))

        body = tk.Frame(shell, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        paned = ttk.Panedwindow(body, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left_card, left = self._card(paned)
        right_card, right = self._card(paned)
        paned.add(left_card, weight=2)
        paned.add(right_card, weight=3)

        left_pad = tk.Frame(left, bg=CARD)
        left_pad.pack(fill="both", expand=True, padx=12, pady=12)
        head = tk.Frame(left_pad, bg=CARD)
        head.pack(fill="x")
        tk.Label(head, text="改动", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 12, "bold")).pack(side="left")
        self.count_label = tk.Label(head, text="", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9))
        self.count_label.pack(side="left", padx=(8, 0))
        self._link_button(head, "全不选", lambda: self._set_all(False)).pack(side="right")
        self._link_button(head, "全选", lambda: self._set_all(True)).pack(side="right", padx=(0, 8))

        tree_wrap = tk.Frame(left_pad, bg=CARD)
        tree_wrap.pack(fill="both", expand=True, pady=(8, 0))
        self.tree = ttk.Treeview(tree_wrap, columns=("check", "status", "path"), show="headings", selectmode="browse")
        self.tree.heading("check", text="")
        self.tree.heading("status", text="状态")
        self.tree.heading("path", text="文件")
        self.tree.column("check", width=36, stretch=False, anchor="center")
        self.tree.column("status", width=72, stretch=False)
        self.tree.column("path", width=280, stretch=True)
        self.tree.tag_configure("secret", foreground=DANGER)
        scroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._show_selected_diff())

        tk.Label(left_pad, text="最近提交", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(10, 4))
        self.history = tk.Listbox(
            left_pad,
            height=4,
            font=("Microsoft YaHei UI", 9),
            activestyle="none",
            bg=BG,
            fg=TEXT,
            relief="flat",
            highlightthickness=0,
            selectbackground=ACCENT_SOFT,
            selectforeground=TEXT,
            bd=0,
        )
        self.history.pack(fill="x")

        right_pad = tk.Frame(right, bg=CARD)
        right_pad.pack(fill="both", expand=True, padx=12, pady=12)
        tk.Label(right_pad, text="差异", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 12, "bold")).pack(anchor="w")
        diff_wrap = tk.Frame(right_pad, bg=CARD)
        diff_wrap.pack(fill="both", expand=True, pady=(8, 0))
        self.diff = tk.Text(
            diff_wrap,
            wrap="none",
            font=("Consolas", 10),
            undo=False,
            background=CARD,
            foreground=TEXT,
            relief="flat",
            padx=4,
            pady=4,
            highlightthickness=0,
        )
        self.diff.tag_configure("add", foreground=GREEN)
        self.diff.tag_configure("del", foreground=DANGER)
        self.diff.tag_configure("meta", foreground=MUTED)
        diff_y = ttk.Scrollbar(diff_wrap, orient="vertical", command=self.diff.yview)
        diff_x = ttk.Scrollbar(diff_wrap, orient="horizontal", command=self.diff.xview)
        self.diff.configure(yscrollcommand=diff_y.set, xscrollcommand=diff_x.set)
        self.diff.grid(row=0, column=0, sticky="nsew")
        diff_y.grid(row=0, column=1, sticky="ns")
        diff_x.grid(row=1, column=0, sticky="ew")
        diff_wrap.rowconfigure(0, weight=1)
        diff_wrap.columnconfigure(0, weight=1)
        self.diff.configure(state="disabled")

        form_card, form = self._card(shell)
        form_card.pack(fill="x", padx=16, pady=(0, 8))
        form_pad = tk.Frame(form, bg=CARD)
        form_pad.pack(fill="x", padx=14, pady=12)
        meta = tk.Frame(form_pad, bg=CARD)
        meta.pack(fill="x")
        self._form_label(meta, "类型").pack(side="left")
        self.type_var = tk.StringVar(value="feat")
        type_box = ttk.Combobox(meta, textvariable=self.type_var, values=TYPES, width=12, state="readonly")
        type_box.pack(side="left", padx=(6, 14))
        type_box.bind("<<ComboboxSelected>>", lambda _event: self._rewrite_from_parts())
        self._form_label(meta, "范围").pack(side="left")
        self.scope_var = tk.StringVar()
        scope_entry = ttk.Entry(meta, textvariable=self.scope_var, width=18)
        scope_entry.pack(side="left", padx=(6, 14))
        scope_entry.bind("<KeyRelease>", lambda _event: self._rewrite_from_parts())
        self.breaking_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(meta, text="不兼容变更", variable=self.breaking_var, command=self._on_breaking).pack(side="left")

        self._form_label(form_pad, "标题").pack(anchor="w", pady=(10, 4))
        self.summary_var = tk.StringVar()
        summary = ttk.Entry(form_pad, textvariable=self.summary_var)
        summary.pack(fill="x")
        self.summary_var.trace_add("write", lambda *_args: self._on_summary_edited())
        tk.Label(form_pad, text="类型(范围): 描述，祈使句，不加句号", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(3, 0))

        self._form_label(form_pad, "正文").pack(anchor="w", pady=(10, 4))
        self.body = tk.Text(
            form_pad,
            height=4,
            font=("Microsoft YaHei UI", 10),
            wrap="word",
            relief="solid",
            bd=1,
            highlightthickness=0,
            padx=8,
            pady=6,
        )
        self.body.pack(fill="x")

        actions = tk.Frame(form_pad, bg=CARD)
        actions.pack(fill="x", pady=(12, 0))
        self.action_buttons: list[ttk.Button] = []
        self._button(actions, "生成说明", self.on_generate, "Accent.TButton").pack(side="left")
        self._button(actions, "填入 GitHub Desktop", self.on_fill, "normal").pack(side="left", padx=8)
        self._button(actions, "复制", self.on_copy, "normal").pack(side="left")
        self._button(actions, "提交并推送", lambda: self.on_commit(True), "Accent.TButton").pack(side="right")
        self._button(actions, "提交", lambda: self.on_commit(False), "normal").pack(side="right", padx=(0, 8))

        self.status_var = tk.StringVar(value="默认跟随 GitHub Desktop 当前仓库。F5 同步，Ctrl+G 生成，Ctrl+D 填入。")
        tk.Label(shell, textvariable=self.status_var, bg=BG, fg=MUTED, anchor="w", font=("Microsoft YaHei UI", 9), padx=18, pady=8).pack(fill="x")

    def _card(self, parent: tk.Misc) -> tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(parent, bg=LINE)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        return outer, inner

    def _mode_button(self, parent: tk.Frame, text: str, mode: str) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=lambda: self._set_mode(mode),
            relief="flat",
            bd=0,
            padx=14,
            pady=5,
            cursor="hand2",
            font=("Microsoft YaHei UI", 10),
        )

    def _link_button(self, parent: tk.Frame, text: str, command) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=CARD,
            fg=ACCENT,
            activebackground=CARD,
            activeforeground=ACCENT_DARK,
            relief="flat",
            bd=0,
            padx=4,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9),
        )

    def _form_label(self, parent: tk.Frame, text: str) -> tk.Label:
        return tk.Label(parent, text=text, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9))

    def _apply_mode_chrome(self) -> None:
        desktop = self.mode_var.get() == "desktop"
        self.mode_desktop_btn.configure(
            bg=ACCENT if desktop else "#eef1f4",
            fg="white" if desktop else TEXT,
            activebackground=ACCENT if desktop else "#eef1f4",
            activeforeground="white" if desktop else TEXT,
        )
        self.mode_manual_btn.configure(
            bg=ACCENT if not desktop else "#eef1f4",
            fg="white" if not desktop else TEXT,
            activebackground=ACCENT if not desktop else "#eef1f4",
            activeforeground="white" if not desktop else TEXT,
        )
        if desktop:
            self.manual_row.pack_forget()
            self.sync_btn.pack(side="right")
        else:
            self.sync_btn.pack_forget()
            self.manual_row.pack(fill="x", padx=18, pady=(0, 14))
        self.cfg.follow_desktop = desktop

    def _set_mode(self, mode: str) -> None:
        if self.busy:
            return
        self.mode_var.set(mode)
        self._apply_mode_chrome()
        self.cfg.save()
        if mode == "desktop":
            self.sync_desktop(False)
        elif self.repo_var.get().strip():
            self._load_repo()
        else:
            self._show_context()

    def _button(self, parent, text: str, command, style: str) -> ttk.Button:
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
        if self.mode_var.get() != "manual":
            self.mode_var.set("manual")
            self._apply_mode_chrome()
            self.cfg.save()
        self.repo_var.set(path)
        self._load_repo()

    def refresh(self) -> str | None:
        if self.busy:
            return "break"
        if self.mode_var.get() == "desktop":
            self.sync_desktop(False)
            return "break"
        self._load_repo()
        return "break"

    def sync_desktop(self, then_generate: bool) -> None:
        if self.busy:
            return
        self._set_busy(True, "正在读取 GitHub Desktop 当前仓库…")
        threading.Thread(target=self._sync_worker, args=(then_generate,), daemon=True).start()

    def _sync_worker(self, then_generate: bool) -> None:
        selection = None
        path = None
        matches: list[str] = []
        error = ""
        try:
            selection = read_desktop_selection()
            known = [*self.cfg.repos, *github_desktop_repo_paths()]
            path, matches = resolve_repository(
                selection.repo_name,
                known,
                default_roots(known),
                self.cfg.name_paths,
                selection.branch,
                git_branch,
            )
        except Exception as exc:
            error = str(exc)
        self.after(0, lambda: self._finish_sync(selection, path, matches, error, then_generate))

    def _finish_sync(self, selection, path: str | None, matches: list[str], error: str, then_generate: bool) -> None:
        self._set_busy(False)
        if error or selection is None:
            message = error or "没有读到 GitHub Desktop。"
            if self.repo is None and self.cfg.last_repo and os.path.isdir(self.cfg.last_repo):
                self.repo_var.set(self.cfg.last_repo)
                self._load_repo(announce=False)
                message = f"{message} 已暂时显示上次的仓库。"
            self.set_status(message)
            return
        self.desktop_repo_name = selection.repo_name
        self.desktop_branch = selection.branch
        if path is None and len(matches) > 1:
            path = self._ask_match(selection.repo_name, matches)
        if not path:
            self._show_context()
            detail = "有多个同名目录，还没有选定。" if matches else f"找不到名为 {selection.repo_name} 的本地仓库。"
            self.set_status(f"{detail} 可以改用手动选择。")
            return
        self.cfg.name_paths[selection.repo_name.strip().lower()] = path
        self.repo_var.set(path)
        if not self._load_repo(announce=False):
            return
        note = ""
        if self.branch_name and selection.branch and self.branch_name != selection.branch:
            note = f" Desktop 分支是 {selection.branch}，本地当前是 {self.branch_name}。"
        count = len(self.files)
        summary = "没有未提交的改动。" if count == 0 else f"共 {count} 个改动。"
        self.set_status(f"已跟随 {selection.repo_name} · {selection.branch}。{summary}{note}")
        if then_generate:
            self._generate_current()

    def _ask_match(self, name: str, paths: list[str]) -> str | None:
        dialog = self._popup("选择仓库", modal=True)
        chosen = {"path": None}
        frame = tk.Frame(dialog, bg=CARD, padx=16, pady=14)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=f"GitHub Desktop 当前是 {name}，本机有多个同名仓库。", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 10), wraplength=520, justify="left").pack(anchor="w")
        box = tk.Listbox(frame, width=72, height=min(8, len(paths)), font=("Microsoft YaHei UI", 9), activestyle="none", relief="flat", highlightthickness=1, highlightbackground=LINE)
        for path in paths:
            box.insert("end", path)
        box.selection_set(0)
        box.pack(fill="both", expand=True, pady=(10, 12))

        def use(_event=None) -> None:
            selected = box.curselection()
            if not selected:
                return
            chosen["path"] = paths[selected[0]]
            dialog.destroy()

        box.bind("<Double-Button-1>", use)
        ttk.Button(frame, text="使用这个仓库", command=use, style="Accent.TButton").pack(anchor="e")
        self._place_popup(dialog, 680, 320)
        dialog.wait_window()
        return chosen["path"]

    def _show_context(self) -> None:
        desktop = self.mode_var.get() == "desktop"
        if desktop and self.desktop_repo_name:
            repo_text = self.desktop_repo_name
            branch_text = self.desktop_branch or self.branch_name or "分支"
        elif self.repo is not None:
            repo_text = os.path.basename(self.repo.path.rstrip("/"))
            branch_text = self.branch_name or "分支"
        else:
            repo_text = "未选择仓库"
            branch_text = "分支"
        self.repo_chip.configure(text=repo_text)
        self.branch_chip.configure(text=branch_text)
        if self.repo is not None:
            path_text = self.repo.path
            if self.tracking_note:
                path_text = f"{path_text}    {self.tracking_note}"
        else:
            path_text = "在 GitHub Desktop 打开仓库后点同步，或切换到手动选择"
        self.path_label.configure(text=path_text)

    def _load_repo(self, announce: bool = True) -> bool:
        if self.busy:
            return False
        path = self.repo_var.get().strip().strip('"')
        if not path:
            self.set_status("选择一个 Git 仓库。")
            self._show_context()
            return False
        try:
            self.repo = GitRepo(path)
        except GitError as exc:
            self.repo = None
            self._clear_files()
            self.set_status(str(exc))
            return False
        self.repo_var.set(self.repo.path)
        self.cfg.remember_repo(self.repo.path)
        self.repo_box.configure(values=self.cfg.repos)
        try:
            self.files = self.repo.changes()
            branch, note = self.repo.overview()
            self.branch_name = branch
            self.tracking_note = note
            self.recent = self.repo.recent_subjects()
        except GitError as exc:
            self.set_status(str(exc))
            return False
        self._show_context()
        self._fill_files()
        self._fill_history()
        count = len(self.files)
        self.count_label.configure(text="没有改动" if count == 0 else f"{count} 个文件")
        if announce:
            self.set_status("没有未提交的改动。" if count == 0 else f"共 {count} 个改动。")
        return True

    def _clear_files(self) -> None:
        self.files = []
        self.checks = {}
        self.tree.delete(*self.tree.get_children())
        self.count_label.configure(text="")
        self._set_diff("没有差异。")
        self._show_context()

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
        if self.mode_var.get() == "desktop":
            self.sync_desktop(True)
            return "break"
        self._generate_current()
        return "break"

    def _generate_current(self) -> None:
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
            self._alert("没能写进 GitHub Desktop", result.message)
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
            self._alert("还不能提交", str(exc))
            return "break"
        if not is_valid_header(summary):
            allowed = self._confirm("标题不符合推送规范", f"{summary}\n\n仍然提交？", ok="仍然提交", cancel="返回修改")
            if not allowed:
                return "break"
        note = "随后会推送到远程。" if push else "这次只提交，不推送。"
        preview = summary if not body else f"{summary}\n\n{body}"
        agreed = self._confirm(
            "确认提交",
            f"提交到分支 {self.branch_name or '当前分支'}？\n\n{preview}\n\n共 {len(paths)} 个文件。{note}",
            ok="提交并推送" if push else "提交",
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
        self._alert("提交或推送失败", str(exc))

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
        dialog = self._popup("AI 设置", modal=True)
        frame = ttk.Frame(dialog, padding=18, style="Card.TFrame")
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        frame.columnconfigure(0, weight=1)
        enabled = tk.BooleanVar(value=self.cfg.ai_enabled)
        ttk.Checkbutton(frame, text="生成说明时优先使用 AI", variable=enabled).grid(row=0, column=0, sticky="w")
        ttk.Label(frame, text="接口地址", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(14, 4))
        base = ttk.Entry(frame)
        base.insert(0, self.cfg.ai_base_url)
        base.grid(row=2, column=0, sticky="we")
        ttk.Label(frame, text="模型", style="Card.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 4))
        model = ttk.Entry(frame)
        model.insert(0, self.cfg.ai_model)
        model.grid(row=4, column=0, sticky="we")
        ttk.Label(frame, text="API Key", style="Card.TLabel").grid(row=5, column=0, sticky="w", pady=(12, 4))
        key = ttk.Entry(frame, show="*")
        key.insert(0, self.cfg.ai_api_key)
        key.grid(row=6, column=0, sticky="we")
        hint = ttk.Label(
            frame,
            text="兼容 OpenAI 接口，例如 DeepSeek。密钥只保存在本机用户目录。",
            style="Hint.TLabel",
            wraplength=460,
            justify="left",
        )
        hint.grid(row=7, column=0, sticky="we", pady=(12, 0))

        def save() -> None:
            self.cfg.ai_enabled = enabled.get()
            self.cfg.ai_base_url = base.get().strip() or "https://api.deepseek.com"
            self.cfg.ai_model = model.get().strip() or "deepseek-chat"
            self.cfg.ai_api_key = key.get().strip()
            self.cfg.save()
            dialog.destroy()
            self.set_status("AI 设置已保存。没填密钥时仍用本地规则。")

        actions = ttk.Frame(frame, style="Card.TFrame")
        actions.grid(row=8, column=0, sticky="e", pady=(16, 0))
        ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="left")
        ttk.Button(actions, text="保存", command=save, style="Accent.TButton").pack(side="left", padx=(8, 0))
        frame.bind("<Configure>", lambda event: hint.configure(wraplength=max(240, event.width - 36)))
        self._place_popup(dialog, 560, 420)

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
        window = self._popup(title)
        box = tk.Text(window, wrap="word", font=("Microsoft YaHei UI", 10), padx=12, pady=12, relief="flat", bg=CARD, fg=TEXT)
        scroll = ttk.Scrollbar(window, command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        box.insert("1.0", text)
        box.configure(state="disabled")
        self._place_popup(window, 720, 560)

    def _alert(self, title: str, message: str) -> None:
        self._confirm(title, message, ok="知道了", cancel="")

    def _confirm(self, title: str, message: str, ok: str = "确定", cancel: str = "取消") -> bool:
        window = self._popup(title, modal=True)
        chosen = {"ok": False}
        body = tk.Frame(window, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=16)
        box = tk.Text(
            body,
            wrap="word",
            height=8,
            font=("Microsoft YaHei UI", 10),
            relief="flat",
            bg=BG,
            fg=TEXT,
            highlightthickness=0,
        )
        box.pack(fill="both", expand=True)
        box.insert("1.0", message)
        box.configure(state="disabled")
        actions = tk.Frame(body, bg=BG)
        actions.pack(fill="x", pady=(12, 0))

        def accept() -> None:
            chosen["ok"] = True
            window.destroy()

        if cancel:
            ttk.Button(actions, text=cancel, command=window.destroy).pack(side="right")
        ttk.Button(actions, text=ok, command=accept, style="Accent.TButton").pack(side="right", padx=(0, 8) if cancel else 0)
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        self._place_popup(window, 520, 280)
        window.wait_window()
        return chosen["ok"]

    def _popup(self, title: str, modal: bool = False) -> tk.Toplevel:
        window = tk.Toplevel(self)
        window.title(title)
        window.transient(self)
        window.configure(bg=BG)
        window.resizable(True, True)
        window.minsize(420, 240)
        if modal:
            window.grab_set()
        return window

    def _place_popup(self, window: tk.Toplevel, width: int, height: int) -> None:
        window.update_idletasks()
        width = max(width, window.winfo_reqwidth())
        height = max(height, window.winfo_reqheight())
        screen_w = max(window.winfo_screenwidth(), width)
        screen_h = max(window.winfo_screenheight(), height)
        width = min(width, screen_w - 48)
        height = min(height, screen_h - 72)
        window.minsize(min(420, width), min(max(240, window.winfo_reqheight()), height))
        x = self.winfo_rootx() + max(0, (self.winfo_width() - width) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - height) // 2)
        x = min(max(0, x), max(0, screen_w - width))
        y = min(max(0, y), max(0, screen_h - height))
        window.geometry(f"{width}x{height}+{x}+{y}")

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
