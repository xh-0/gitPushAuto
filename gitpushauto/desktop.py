"""把标题和正文写进 GitHub Desktop 的 Summary / Description。"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
SW_RESTORE = 9
SW_SHOW = 5
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


@dataclass
class FillResult:
    ok: bool
    message: str


@dataclass
class DesktopSelection:
    repo_name: str
    branch: str


@contextmanager
def _com_apartment():
    """UI Automation 要求当前线程先调用 CoInitialize。新线程不会继承主线程的初始化。"""
    import pythoncom

    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()


def read_desktop_selection() -> DesktopSelection:
    """读取 GitHub Desktop 工具栏上的当前仓库名和分支，不把窗口抢到前台。"""
    prepare_runtime()
    _bind_win32()
    hwnd = _find_main_window()
    if ctypes.windll.user32.IsIconic(hwnd):
        raise RuntimeError("GitHub Desktop 最小化了。先打开它，再同步当前仓库。")
    with _com_apartment():
        return _read_toolbar(hwnd)


def _read_toolbar(hwnd: int) -> DesktopSelection:
    from pywinauto import Application

    from gitpushauto.locate import parse_toolbar_name

    app = Application(backend="uia").connect(handle=hwnd)
    window = app.window(handle=hwnd)
    repo_name = ""
    branch = ""
    for _attempt in range(6):
        try:
            buttons = window.descendants(control_type="Button")
        except Exception as exc:
            raise RuntimeError(f"读取 GitHub Desktop 界面失败：{exc}") from exc
        for button in buttons:
            try:
                parsed = parse_toolbar_name(button.window_text() or "")
            except Exception:
                continue
            if not parsed:
                continue
            kind, value = parsed
            if kind == "repo":
                repo_name = value
            elif kind == "branch":
                branch = value
        if repo_name and branch:
            return DesktopSelection(repo_name, branch)
        time.sleep(0.35)
    if repo_name or branch:
        return DesktopSelection(repo_name, branch)
    raise RuntimeError("没有读到 GitHub Desktop 当前的仓库。请先打开它并停在要提交的项目。")


def classify_control(control_type: str, automation_id: str, name: str) -> str | None:
    """识别 GitHub Desktop 3.7 提交框。标签文本和输入框同名，只接收输入控件。"""
    if control_type == "Text":
        return None
    editable = {"ComboBox", "Edit", "Document"}
    if control_type not in editable:
        return None
    if automation_id == "commit-message-description" or name == "Commit description":
        return "description"
    if name in {"Commit summary", "Summary (required)", "Summary"}:
        return "summary"
    if name == "Description":
        return "description"
    return None


def prepare_runtime() -> None:
    if not getattr(sys, "frozen", False):
        return
    cache = os.path.join(os.environ.get("LOCALAPPDATA") or ".", "GitPushAuto", "comtypes_cache")
    os.makedirs(cache, exist_ok=True)
    import comtypes.client

    comtypes.client.gen_dir = cache


def fill_github_desktop(summary: str, description: str) -> FillResult:
    prepare_runtime()
    _bind_win32()
    previous = _read_clipboard()
    try:
        hwnd = _find_main_window()
        _bring_forward(hwnd)
        with _com_apartment():
            return _write_commit_form(hwnd, summary, description)
    except RuntimeError as exc:
        return FillResult(False, str(exc))
    finally:
        if previous is not None:
            try:
                time.sleep(0.1)
                _set_clipboard(previous)
            except RuntimeError:
                pass


def _write_commit_form(hwnd: int, summary: str, description: str) -> FillResult:
    summary_box, description_box = _find_fields(hwnd)
    _paste(summary_box, summary)
    time.sleep(0.15)
    _paste(description_box, description)
    written = _read_value(summary_box).strip()
    if written and written != summary.strip():
        return FillResult(False, "已尝试写入，但 Summary 里的内容和标题不一致，请看一眼 GitHub Desktop。")
    return FillResult(True, "已写入 GitHub Desktop。请确认 Summary 和 Description 后，再点 Commit。")


def _find_fields(hwnd: int):
    from pywinauto import Application

    app = Application(backend="uia").connect(handle=hwnd)
    window = app.window(handle=hwnd)
    last_error = "没有找到提交框。请打开 GitHub Desktop 的 Changes 页。"
    summary_box = None
    description_box = None
    for _attempt in range(6):
        try:
            groups = [
                item
                for item in window.descendants(control_type="Group")
                if (item.window_text() or "") == "Create commit"
            ]
        except Exception as exc:
            last_error = f"读取 GitHub Desktop 界面失败：{exc}"
            groups = []
        root = groups[0] if groups else window
        summary_box = None
        description_box = None
        controls = []
        try:
            controls = root.descendants()
        except Exception as exc:
            last_error = f"读取提交框失败：{exc}"
        for control in controls:
            try:
                kind = classify_control(
                    control.element_info.control_type or "",
                    control.element_info.automation_id or "",
                    control.window_text() or "",
                )
            except Exception:
                continue
            if kind == "summary" and summary_box is None:
                summary_box = control
            elif kind == "description" and description_box is None:
                description_box = control
        if summary_box is not None and description_box is not None:
            return summary_box, description_box
        # 第一次遍历会打开 Chromium 的无障碍树，控件要等下一次才出现。
        time.sleep(0.45)
    if summary_box is None:
        raise RuntimeError(last_error)
    raise RuntimeError("找到了 Summary，没有找到 Description。")


def _paste(control, text: str) -> None:
    from pywinauto.keyboard import send_keys

    target = _editable_child(control)
    target.click_input()
    time.sleep(0.08)
    _set_clipboard(text)
    send_keys("^a")
    time.sleep(0.05)
    if text:
        send_keys("^v")
    else:
        send_keys("{BACKSPACE}")


def _editable_child(control):
    try:
        edits = control.descendants(control_type="Edit")
        if edits:
            return edits[0]
    except Exception:
        pass
    return control


def _read_value(control) -> str:
    for target in (control, _editable_child(control)):
        try:
            return target.iface_value.GetCurrentValue() or ""
        except Exception:
            pass
        try:
            value = target.iface_value.CurrentValue
            if value:
                return value
        except Exception:
            pass
    return ""


def _find_main_window() -> int:
    user32 = ctypes.windll.user32
    found: list[int] = []

    @WNDENUMPROC
    def callback(hwnd, _lparam):
        if _class_name(hwnd) != "Chrome_WidgetWin_1":
            return True
        if _window_text(hwnd) != "GitHub Desktop":
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not _exe(pid.value).lower().endswith("githubdesktop.exe"):
            return True
        found.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    if not found:
        raise RuntimeError("没有找到 GitHub Desktop。请先打开它，并停在要提交的仓库。")
    return found[0]


def _bind_win32() -> None:
    user32 = ctypes.windll.user32
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _bring_forward(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    else:
        user32.ShowWindow(hwnd, SW_SHOW)
    for _ in range(3):
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.2)
        if _foreground_pid() == _window_pid(hwnd):
            return
    raise RuntimeError("无法把 GitHub Desktop 切到前台。可以点「复制」，再粘贴到 Summary。")


def _foreground_pid() -> int:
    user32 = ctypes.windll.user32
    return _window_pid(user32.GetForegroundWindow())


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _window_text(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _exe(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    buf = ctypes.create_unicode_buffer(1024)
    size = wintypes.DWORD(len(buf))
    try:
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _clipboard_ready() -> None:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.CloseClipboard.argtypes = []
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p


def _open_clipboard() -> None:
    _clipboard_ready()
    user32 = ctypes.windll.user32
    for _ in range(8):
        if user32.OpenClipboard(None):
            return
        time.sleep(0.05)
    raise RuntimeError("无法打开剪贴板。")


def _set_clipboard(text: str) -> None:
    _clipboard_ready()
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    _open_clipboard()
    try:
        user32.EmptyClipboard()
        data = text.encode("utf-16-le") + b"\x00\x00"
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise RuntimeError("无法写入剪贴板。")
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise RuntimeError("无法写入剪贴板。")
    finally:
        user32.CloseClipboard()


def _read_clipboard() -> str | None:
    try:
        _clipboard_ready()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        _open_clipboard()
    except RuntimeError:
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
