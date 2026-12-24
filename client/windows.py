"""需要直接调用 Windows 的部分：半透明悬浮窗口、全局快捷键。"""
import ctypes
import sys
import threading
import tkinter as tk
from ctypes import wintypes

import numpy as np
from PIL import Image

WINDOWS = sys.platform == "win32"
if WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = (wintypes.HWND,)
    user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    user32.UpdateLayeredWindow.argtypes = (
        wintypes.HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.HDC, ctypes.c_void_p,
        wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = (
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.HANDLE, wintypes.DWORD)
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    gdi32.DeleteDC.argtypes = (wintypes.HDC,)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
    user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND) + (ctypes.c_int,) * 4 + (wintypes.UINT,)

_GWL_EXSTYLE = -20
_TRANSPARENT, _TOOLWINDOW, _LAYERED, _NOACTIVATE = 0x20, 0x80, 0x80000, 0x08000000
_TOPMOST = wintypes.HWND(-1)
_NOSIZE_NOMOVE_NOACTIVATE = 0x1 | 0x2 | 0x10
_NOZORDER_NOACTIVATE = 0x4 | 0x10
_MOD_NOREPEAT = 0x4000
_MOD_FLAGS = {0x12: 0x1, 0x11: 0x2, 0x10: 0x4}  # Alt、Ctrl、Shift 的键码 -> 注册用的标志
_WM_HOTKEY, _WM_APP = 0x0312, 0x8000


def set_icon(window, path) -> None:
    if WINDOWS:
        window.iconbitmap(str(path))


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("image_size", wintypes.DWORD), ("x_ppm", wintypes.LONG), ("y_ppm", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD)]


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class ImageWindow:
    """没有边框、置顶、不抢焦点的窗口，内容是一张带透明度的图片（每个像素单独透明）。"""

    _AWAY = -20000  # 藏起来时移到屏幕外：重新显示隐藏的窗口会抢走游戏焦点

    def __init__(self, root):
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.geometry(f"10x10+{self._AWAY}+{self._AWAY}")
        self._hidden = True
        self._before = None
        if WINDOWS:
            self.window.update_idletasks()
            self._handle = user32.GetAncestor(self.window.winfo_id(), 2)
            self.keep_on_top(click_through=True)

    def keep_on_top(self, click_through: bool) -> None:
        """click_through 时鼠标直接点到下面的游戏。"""
        if not WINDOWS:
            return
        old = user32.GetWindowLongPtrW(self._handle, _GWL_EXSTYLE)
        new = old | _TOOLWINDOW | _LAYERED | _NOACTIVATE
        new = new | _TRANSPARENT if click_through else new & ~_TRANSPARENT
        if new != old:
            user32.SetWindowLongPtrW(self._handle, _GWL_EXSTYLE, new)
        user32.SetWindowPos(self._handle, _TOPMOST, 0, 0, 0, 0, _NOSIZE_NOMOVE_NOACTIVATE)

    def take_focus(self) -> None:
        """临时拿到焦点：没有焦点的窗口不一定收得到滚轮。"""
        if WINDOWS:
            self._before = user32.GetForegroundWindow()
            self.window.focus_force()

    def give_back_focus(self) -> None:
        """把焦点还给 take_focus 之前的窗口，通常是游戏。"""
        if WINDOWS and self._before:
            user32.SetForegroundWindow(self._before)
            self._before = None

    def hide(self) -> None:
        if not self._hidden:
            self.show(Image.new("RGBA", (1, 1)), self._AWAY, self._AWAY)
            self._hidden = True

    def show(self, image: Image.Image, x: int, y: int) -> None:
        self._hidden = False
        if not WINDOWS:
            return
        # Windows 要的格式：蓝绿红透明，并且颜色已经乘过透明度
        pixels = np.asarray(image, dtype=np.uint16)
        alpha = pixels[..., 3:]
        data = np.concatenate([pixels[..., 2::-1] * alpha // 255, alpha], axis=2).astype(np.uint8).tobytes()
        width, height = image.size
        info = _BitmapInfo(ctypes.sizeof(_BitmapInfo), width, -height, 1, 32)
        bits = ctypes.c_void_p()
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        try:
            if not bitmap:
                raise ctypes.WinError(ctypes.get_last_error())
            ctypes.memmove(bits, data, len(data))
            previous = gdi32.SelectObject(memory, bitmap)
            done = user32.UpdateLayeredWindow(
                self._handle, screen, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(width, height)),
                memory, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(_Blend(0, 0, 255, 1)), 2)
            error = ctypes.get_last_error()
            gdi32.SelectObject(memory, previous)
            if not done:
                raise ctypes.WinError(error)
            # Tk 只认自己那层内窗口上的滚轮，所以内窗口要和图片一样大
            user32.SetWindowPos(self.window.winfo_id(), None, 0, 0, width, height, _NOZORDER_NOACTIVATE)
        finally:
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)


def is_down(code: int) -> bool:
    """按键或鼠标键现在是不是按着，不管哪个窗口在前面。"""
    return WINDOWS and bool(user32.GetAsyncKeyState(code) & 0x8000)


def was_tapped(code: int) -> bool:
    """上次查询以后有没有按过，用来补上两次查询之间很快的点击。"""
    return WINDOWS and bool(user32.GetAsyncKeyState(code) & 1)


class Hotkeys:
    """全局快捷键。on_press(名称) 和 on_failed(名称) 在后台线程里执行。"""

    def __init__(self, on_press, on_failed):
        self._on_press, self._on_failed = on_press, on_failed
        self._wanted = {}
        self._thread_id = None
        if WINDOWS:
            ready = threading.Event()
            threading.Thread(target=self._loop, args=(ready,), daemon=True).start()
            ready.wait()

    def set(self, combos: dict) -> None:
        """combos: 名称 -> [修饰键..., 主键]，替换之前的全部快捷键。"""
        self._wanted = dict(combos)
        if WINDOWS:
            user32.PostThreadMessageW(self._thread_id, _WM_APP, 0, 0)

    def _loop(self, ready) -> None:
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # 建立这个线程的消息队列
        self._thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        ready.set()
        active = []
        # 快捷键必须由收消息的线程注册，所以 set() 只发个消息过来
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_HOTKEY and message.wParam <= len(active):
                self._on_press(active[message.wParam - 1])
            elif message.message == _WM_APP:
                for number in range(1, len(active) + 1):
                    user32.UnregisterHotKey(None, number)
                active = list(self._wanted)
                for number, name in enumerate(active, 1):
                    *modifiers, key = self._wanted[name]
                    flags = _MOD_NOREPEAT | sum(_MOD_FLAGS[code] for code in modifiers)
                    if not user32.RegisterHotKey(None, number, flags, key):
                        self._on_failed(name)
