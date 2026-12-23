"""游戏时显示的悬浮窗。

每条消息是一张半透明的玻璃卡片，从下往上排，新消息滑入，旧消息平滑让位、淡出。
左下角另有一个显示麦克风状态的小光点。平时鼠标可以穿透，没有新消息时只剩小光点。
"""
import math
import time
import tkinter as tk

from PIL import Image

import art
import windows

WIDTH = 0.21  # 卡片最宽占屏幕宽度多少（按 16:9 算）
MAX_HEIGHT = 0.26  # 所有卡片最高占屏幕高度多少
FONT = 0.0185  # 主文字占屏幕高度
MAX_ITEMS = 4  # 最多同时显示几条
NOTICE_SECONDS = 3
FADE_OUT = 0.45
WHITE, GREY, MINE, RED = "#ffffff", "#c3c9d6", "#cfe5ff", "#ff9b90"
THEIR_ACCENT, MY_ACCENT = (art.ORANGE, art.PINK), (art.CYAN, art.INDIGO)
MOVING_DOTS = ("hearing", "working")  # 这两种光点会动
DEFAULTS = {"x": 0.012, "bottom": 0.56, "scale": 1.0, "back": 0.45, "one_language": False, "hide_mine": False}


def reading_seconds(text: str, mine: bool) -> float:
    """停留时间：给够瞥一眼的时间，再按字数加。"""
    if mine:
        return min(8.0, 3 + 0.1 * len(text))
    return min(20.0, 4 + 0.3 * len(text))


class _Card:
    """屏幕上的一张卡片：内容、画好的图，以及正在变化的位置和透明度。"""

    def __init__(self, item: dict, until: float):
        self.item, self.until = item, until
        self.image = None
        self.edge = 0
        self.y = None  # 卡片底边到窗口底边的距离；None 表示刚加进来
        self.shift = 1.0  # 1 是还在左边没滑进来，0 是就位
        self.opacity = 0.0

    @property
    def height(self) -> int:
        return self.image.height - 2 * self.edge


class Overlay:
    def __init__(self, root: tk.Tk, lang: str, settings: dict, on_changed):
        self._root, self._on_changed = root, on_changed
        self.lang = lang  # 看悬浮窗的人的语言
        self._screen = root.winfo_screenwidth(), root.winfo_screenheight()
        # 默认放在左侧中间：小地图、血条、字幕和准星通常都不在这里
        self.settings = {**DEFAULTS, **settings}
        self.visible, self.moving = True, False
        self._cards = {}  # 编号 -> _Card
        self._sample = {}  # 调整位置时显示的示例
        self._dot = None
        self._dot_frame = 0
        self._drag = None
        self._timer = self._dot_timer = None
        self._last = 0.0
        self._panel, self._orb = windows.ImageWindow(root), windows.ImageWindow(root)
        self._panel.window.bind("<ButtonPress-1>", self._grab)
        self._panel.window.bind("<B1-Motion>", self._move)
        self._panel.window.bind("<MouseWheel>", self._wheel)
        self._stay_on_top()

    # ---- 内容 ----
    def show(self, number: int, mine: bool, name: str, text: str, translation, error: bool = False) -> None:
        """显示或更新一条消息。translation 为 None 表示还在翻译。"""
        if mine and self.settings["hide_mine"]:
            return
        self._put(number, dict(mine=mine, name=name, text=text, translation=translation, error=error),
                  reading_seconds(text if mine else translation or text, mine))

    def review(self, messages: list) -> None:
        """重新显示几条消息，停留到足够全部看完。messages 里是 (编号, show 的其他参数)。"""
        shown = [m for m in messages if not (m[1]["mine"] and self.settings["hide_mine"])][-MAX_ITEMS:]
        seconds = min(20.0, sum(reading_seconds(m["translation"] or m["text"], m["mine"]) for _, m in shown))
        for number, message in shown:
            self._put(number, message, seconds)

    def notice(self, text: str) -> None:
        self._put(math.inf, dict(notice=text), NOTICE_SECONDS)

    def _put(self, number, item: dict, seconds: float) -> None:
        now = time.monotonic()
        card = self._cards.get(number)
        if card:
            if card.item != item:
                card.item, card.image = item, None
            card.until = now + seconds
        else:
            self._cards[number] = _Card(item, now + seconds)
        messages = sorted(n for n, c in self._cards.items() if "notice" not in c.item)
        for extra in messages[:-MAX_ITEMS]:
            self._expire(self._cards[extra])
        self._wake()

    @staticmethod
    def _expire(card: _Card) -> None:
        card.until = min(card.until, time.monotonic() + FADE_OUT)

    def clear(self) -> None:
        self._cards.clear()
        self.set_dot(None)
        self._wake()

    def set_dot(self, state) -> None:
        """state 是 art.orb 的状态名称，None 表示不显示。"""
        if state != self._dot:
            self._dot, self._dot_frame = state, 0
            self._draw_dot()

    def set_visible(self, visible: bool) -> None:
        self.visible = visible
        self._wake()
        self._draw_dot()

    def change(self, **settings) -> None:
        self.settings.update(settings)
        self._on_changed(self.settings)
        self._redraw_all()

    def set_moving(self, moving: bool, help_text: str = "", sample=()) -> None:
        """调整模式：显示示例，可以拖动和缩放。"""
        self.moving = moving
        items = [*sample, dict(notice=help_text)] if moving else []
        self._sample = {number: _Card(item, math.inf) for number, item in enumerate(items)}
        if not moving:
            self._on_changed(self.settings)
        self._raise()
        self._wake()
        self._draw_dot()

    # ---- 动画 ----
    def _wake(self) -> None:
        """内容变了，立刻开始画。"""
        if self._timer:
            self._root.after_cancel(self._timer)
        self._last = time.monotonic()
        self._step()

    def _redraw_all(self) -> None:
        for card in (*self._cards.values(), *self._sample.values()):
            card.image = None
        self._wake()

    def _step(self) -> None:
        self._timer = None
        now = time.monotonic()
        # 和帧率无关的缓动：每过一段时间走完剩余距离的固定比例
        near = 1 - math.exp(-(now - self._last) * 13)
        self._last = now
        for number in [n for n, card in self._cards.items() if card.until <= now]:
            del self._cards[number]
        cards = self._sample if self.moving else self._cards if self.visible else {}
        order = [card for _, card in sorted(cards.items())]
        if not order:
            self._panel.hide()
            return
        for card in order:
            if card.image is None:
                card.image, card.edge = self._render(card.item)
        busy = self._arrange(order, now, near)
        self._compose(order)
        if busy:
            delay = 15
        elif self.moving:
            return
        else:
            delay = max(15, int((min(card.until for card in order) - FADE_OUT - now) * 1000) + 1)
        self._timer = self._root.after(delay, self._step)

    def _arrange(self, order: list, now: float, near: float) -> bool:
        """更新每张卡片的位置和透明度，返回还有没有在动的。"""
        gap, limit = round(self._unit() * 0.3), self._screen[1] * MAX_HEIGHT * self.settings["scale"]
        busy, y = False, 0
        for index, card in enumerate(reversed(order)):
            leaving = card.until - now <= FADE_OUT
            if index and y + card.height > limit and not leaving and not self.moving:
                self._expire(card)  # 放不下了，旧的先走
                leaving = True
            if card.y is None:
                card.y = y
            card.y += (y - card.y) * near
            card.shift -= card.shift * near
            target = max(0.0, (card.until - now) / FADE_OUT) if leaving else 1.0
            card.opacity = min(target, card.opacity + (1 - card.opacity) * near)
            if abs(card.y - y) < 0.5 and card.shift < 0.01 and not leaving:
                card.y, card.shift, card.opacity = y, 0.0, 1.0
            else:
                busy = True
            y += card.height + gap
        return busy

    def _compose(self, order: list) -> None:
        slide = self._unit() * 1.2
        edge = max(card.edge for card in order)
        width = max(card.image.width for card in order)
        height = math.ceil(max(card.y + card.height for card in order)) + 2 * edge
        frame = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        for card in order:
            image = card.image
            if card.opacity < 1:
                image = image.copy()
                image.putalpha(image.getchannel("A").point(lambda v, o=card.opacity: int(v * o)))
            top = height - edge - round(card.y) - card.height - card.edge
            left = edge - card.edge - round(card.shift * slide)
            frame.alpha_composite(image, (max(0, left), max(0, top)), (max(0, -left), max(0, -top)))
        x = max(0, min(round(self.settings["x"] * self._screen[0]), self._screen[0] - width + 2 * edge))
        bottom = max(height - 2 * edge, min(round(self.settings["bottom"] * self._screen[1]), self._screen[1]))
        self._panel.show(frame, x - edge, bottom - height + edge)

    # ---- 绘制 ----
    def _unit(self) -> float:
        return self._screen[1] * FONT * self.settings["scale"]

    def _render(self, item: dict) -> tuple:
        width = round(self._screen[1] * 16 / 9 * WIDTH * self.settings["scale"])
        accent = () if "notice" in item else MY_ACCENT if item["mine"] else THEIR_ACCENT
        return art.glass_card(self._blocks(item), width, self._unit(), self.settings["back"], accent, fit=True)

    def _blocks(self, item: dict) -> list:
        if "notice" in item:
            return [(item["notice"], self.lang, 0.75, GREY, False)]
        other_lang = "ja" if self.lang == "zh" else "zh"
        translation = "…" if item["translation"] is None else item["translation"]
        if item["mine"]:  # 自己说的只用来确认有没有听错，所以小而淡
            own = (item["text"], self.lang, 0.8, MINE, True)
            other = (translation, other_lang, 0.68, GREY, False)
        else:
            own = (translation, self.lang, 1.0, WHITE, True)
            other = (item["text"], other_lang, 0.7, GREY, False)
        if item["error"]:
            text = (item["text"], self.lang if item["mine"] else other_lang, 0.8, WHITE, True)
            lines = [text, (translation, self.lang, 0.68, RED, False)]
        else:
            lines = [own] if self.settings["one_language"] else [own, other]
        name = (item["name"], self.lang, 0.62, MY_ACCENT[0] if item["mine"] else THEIR_ACCENT[0], True)
        return [name, *lines]

    def _draw_dot(self) -> None:
        if self._dot_timer:
            self._root.after_cancel(self._dot_timer)
            self._dot_timer = None
        if self._dot is None or not (self.visible or self.moving):
            self._orb.hide()
            return
        size = max(26, round(self._unit() * 1.7))
        x = round(self.settings["x"] * self._screen[0]) - size // 4
        y = round(self.settings["bottom"] * self._screen[1]) + round(self._unit() * 0.1)
        x, y = max(0, min(x, self._screen[0] - size)), min(y, self._screen[1] - size)
        self._orb.show(art.orb(self._dot, size, self._dot_frame), x, y)
        if self._dot in MOVING_DOTS:
            self._dot_frame = (self._dot_frame + 1) % art.ORB_FRAMES
            self._dot_timer = self._root.after(45, self._draw_dot)

    # ---- 窗口 ----
    def _raise(self) -> None:
        self._panel.keep_on_top(click_through=not self.moving)
        self._orb.keep_on_top(click_through=True)

    def _stay_on_top(self) -> None:
        self._raise()  # 有些游戏会把自己重新盖到最上面
        self._root.after(1000, self._stay_on_top)

    # ---- 调整位置和大小 ----
    def _grab(self, event) -> None:
        self._drag = event.x_root, event.y_root, self.settings["x"], self.settings["bottom"]

    def _move(self, event) -> None:
        if not self.moving or not self._drag:
            return
        x, y, start_x, start_bottom = self._drag
        self.settings["x"] = min(0.95, max(0.0, start_x + (event.x_root - x) / self._screen[0]))
        self.settings["bottom"] = min(0.98, max(0.05, start_bottom + (event.y_root - y) / self._screen[1]))
        self._wake()
        self._draw_dot()

    def _wheel(self, event) -> None:
        if self.moving:
            step = 0.05 if event.delta > 0 else -0.05
            self.settings["scale"] = min(2.0, max(0.6, self.settings["scale"] + step))
            self._redraw_all()
            self._draw_dot()
