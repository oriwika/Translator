"""按键：名称、检查和录入。按键用 Windows 的虚拟键码表示，组合键写成 [修饰键..., 主键]。"""
import windows

CTRL, SHIFT, ALT, ENTER, BACKSPACE = 0x11, 0x10, 0x12, 0x0D, 0x08
MODIFIERS = {CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift"}
ESCAPE = 0x1B
_LEFT_RIGHT = {0xA0: "左 Shift", 0xA1: "右 Shift", 0xA2: "左 Ctrl", 0xA3: "右 Ctrl", 0xA4: "左 Alt", 0xA5: "右 Alt"}
_NAMES = {
    0x04: "鼠标中键", 0x05: "鼠标侧键 1", 0x06: "鼠标侧键 2", 0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter",
    0x14: "CapsLock", 0x20: "Space", 0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home", 0x25: "←",
    0x26: "↑", 0x27: "→", 0x28: "↓", 0x2D: "Insert", 0x2E: "Delete", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-",
    0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'", **_LEFT_RIGHT,
    **{code: chr(code) for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
    **{0x60 + n: f"Num {n}" for n in range(10)}, 0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num .",
    0x6F: "Num /", **{0x6F + n: f"F{n}" for n in range(1, 25)},
}
_JAPANESE = {"鼠标中键": "マウス中ボタン", "鼠标侧键 1": "マウスサイドボタン 1", "鼠标侧键 2": "マウスサイドボタン 2"}
DEFAULT = {"talk": [0x05], "mic": [CTRL, ALT, 0x4D], "show": [CTRL, ALT, 0x48], "move": [CTRL, ALT, 0x4A],
           "review": [CTRL, ALT, 0x4B], "send": [CTRL, ALT, ENTER], "undo": [CTRL, ALT, BACKSPACE]}
MANUAL_ONLY = ("send", "undo")  # 只在“按快捷键发送”时有用，平时不占用这些键


def describe(combo: list, lang: str) -> str:
    names = [MODIFIERS.get(code) or _NAMES.get(code, f"0x{code:02X}") for code in combo]
    return "+".join(_JAPANESE.get(name, name) if lang == "ja" else name for name in names)


def is_mouse(code: int) -> bool:
    return code < 0x08


class Recorder:
    """等用户按键。反复调用 poll()，按下后返回组合键，按 Esc 返回 []，还没按返回 None。"""

    def __init__(self, single: bool):
        self._single = single  # 按住说话只用一个键，也可以是左右 Ctrl、Shift、Alt
        self._ready = False  # 要先等之前按着的键都松开

    def poll(self):
        down = [code for code in _NAMES if windows.is_down(code)]
        if windows.is_down(ESCAPE):
            return []
        if not self._ready:
            self._ready = not down
            return None
        if self._single:
            return down[:1] or None
        if down and is_mouse(down[0]):
            return down[:1]
        main = [code for code in down if code not in _LEFT_RIGHT]
        if not main:
            return None
        return [code for code in MODIFIERS if windows.is_down(code)] + main[:1]


def allowed(combo: list) -> bool:
    """全局快捷键会抢走键盘按键，所以除了 F1-F24 都要带 Ctrl 或 Alt。鼠标键不会被抢走。"""
    return is_mouse(combo[0]) or 0x70 <= combo[-1] <= 0x87 or CTRL in combo or ALT in combo
