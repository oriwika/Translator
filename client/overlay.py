"""游戏时显示的悬浮窗。

每条消息是一张半透明的玻璃卡片，从下往上排，新消息滑入，旧消息平滑让位、淡出。
平时鼠标可以穿透，没有新消息时什么都不显示。
自己说话时，左下角会亮起一个小光点，说完就淡出。积累着还没发送的话会一直显示在最下面。
"""
import math
import time
import tkinter as tk

from PIL import Image

import art
import windows

WIDTH = 0.29  # 卡片最宽占屏幕宽度多少（按 16:9 算）
MAX_HEIGHT = 0.36  # 所有卡片最高占屏幕高度多少
FONT = 0.025  # 主文字占屏幕高度
MAX_ITEMS = 4  # 最多同时显示几条
NOTICE_SECONDS = 3
CONTROL = 0x4  # Tk 事件里表示按着 Ctrl 的位
FADE_OUT = 0.45
WHITE, GREY, MINE, RED = "#ffffff", "#c3c9d6", "#cfe5ff", "#ff9b90"
THEIR_ACCENT, MY_ACCENT = (art.ORANGE, art.PINK), (art.CYAN, art.INDIGO)
MOVING_DOTS = ("hearing", "working")  # 这两种光点会动
NOTICE, DRAFT = math.inf, 1 << 60  # 提示和没发送的话的编号，比所有消息都大，所以排在最下面
# scale 是整体大小，font 是文字在卡片里的大小，back 是背景深浅，stay 是最短的一句停留几秒
DEFAULTS = {"x": 0.012, "bottom": 0.56, "scale": 1.0, "font": 1.0, "back": 0.45, "stay": 4,
            "one_language": False, "hide_mine": False}
LIMITS = {"scale": (0.6, 2.5), "font": (0.7, 2.0), "back": (0.1, 0.9), "stay": (2, 60)}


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
        self._drag = None
        self._timer = None
        self._dot = None  # 光点现在的状态，None 是没在说话
        self._dot_look = None  # 画出来的状态，淡出时还是之前的样子
        self._dot_opacity = 0.0
        self._dot_frame = 0
        self._dot_timer = None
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
                  self._reading_seconds(text if mine else translation or text, mine))

    def _reading_seconds(self, text: str, mine: bool) -> float:
        """停留时间：给够瞥一眼的时间，再按字数加。自己说的只要确认一下，所以短一些。"""
        stay = self.settings["stay"]
        return 0.75 * stay + min(5, 0.1 * len(text)) if mine else stay + min(16, 0.3 * len(text))

    def review(self, messages: list, seconds: float = 0) -> None:
        """重新显示几条消息。messages 里是 (编号, show 的其他参数)；不给 seconds 就停留到足够全部看完。"""
        shown = [m for m in messages if not (m[1]["mine"] and self.settings["hide_mine"])][-MAX_ITEMS:]
        seconds = seconds or min(self.settings["stay"] + 16, sum(
            self._reading_seconds(m["translation"] or m["text"], m["mine"]) for _, m in shown))
        for number, message in shown:
            self._put(number, message, seconds)

    def notice(self, text: str) -> None:
        self._put(NOTICE, dict(notice=text), NOTICE_SECONDS)

    def draft(self, title: str, text: str) -> None:
        """显示积累着还没发送的话，直到用空的 text 再调用一次。"""
        if text:
            self._put(DRAFT, dict(draft=text, title=title), math.inf)
        elif DRAFT in self._cards:
            self._expire(self._cards[DRAFT])
            self._wake()

    def _put(self, number, item: dict, seconds: float) -> None:
        now = time.monotonic()
        card = self._cards.get(number)
        if card:
            if card.item != item:
                card.item, card.image = item, None
            card.until = now + seconds
        else:
            self._cards[number] = _Card(item, now + seconds)
        messages = sorted(n for n, c in self._cards.items() if "text" in c.item)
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
        """state 是 art.orb 的状态名称，None 表示没在说话。"""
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
        if moving:
            self._panel.take_focus()
        else:
            self._panel.give_back_focus()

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
            soonest = min(card.until for card in order)
            if soonest == math.inf:
                return  # 只剩没发送的话，等内容变化
            delay = max(15, int((soonest - FADE_OUT - now) * 1000) + 1)
        self._timer = self._root.after(delay, self._step)

    def _arrange(self, order: list, now: float, near: float) -> bool:
        """更新每张卡片的位置和透明度，返回还有没有在动的。"""
        gap = round(self._unit() * 0.3)
        limit = self._screen[1] * min(0.9, MAX_HEIGHT * self.settings["scale"] * self.settings["font"])
        busy, y = False, 0
        for index, card in enumerate(reversed(order)):
            leaving = card.until - now <= FADE_OUT
            if index and y + card.height > limit and not leaving and not self.moving and "draft" not in card.item:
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
        accent = () if "notice" in item else MY_ACCENT if "draft" in item or item["mine"] else THEIR_ACCENT
        blocks = [(text, lang, size * self.settings["font"], color, bold)
                  for text, lang, size, color, bold in self._blocks(item)]
        return art.glass_card(blocks, width, self._unit(), self.settings["back"], accent, fit=True)

    def _blocks(self, item: dict) -> list:
        if "notice" in item:
            return [(item["notice"], self.lang, 0.75, GREY, False)]
        if "draft" in item:
            return [(item["title"], self.lang, 0.62, MY_ACCENT[0], True), (item["draft"], self.lang, 0.8, MINE, True)]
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
        self._dot_look = self._dot or self._dot_look
        target = 1.0 if self._dot and self.visible else 0.0
        self._dot_opacity += (target - self._dot_opacity) * 0.35
        if abs(target - self._dot_opacity) < 0.03:
            self._dot_opacity = target
        if not self._dot_opacity:
            self._orb.hide()
            return
        size = max(26, round(self._unit() * 1.4))
        x = round(self.settings["x"] * self._screen[0]) - size // 4
        y = round(self.settings["bottom"] * self._screen[1]) + round(self._unit() * 0.1)
        x, y = max(0, min(x, self._screen[0] - size)), min(y, self._screen[1] - size)
        image = art.orb(self._dot_look, size, self._dot_frame)
        if self._dot_opacity < 1:
            image = image.copy()
            image.putalpha(image.getchannel("A").point(lambda v: int(v * self._dot_opacity)))
        self._orb.show(image, x, y)
        if self._dot in MOVING_DOTS or self._dot_opacity != target:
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

    def _wheel(self, event) -> None:
        if self.moving:
            name = "font" if event.state & CONTROL else "scale"
            low, high = LIMITS[name]
            step = 0.05 if event.delta > 0 else -0.05
            self.settings[name] = round(min(high, max(low, self.settings[name] + step)), 2)
            self._redraw_all()
    