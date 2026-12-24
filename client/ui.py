"""界面的颜色、字体、动效，以及聊天列表和流动光晕。"""
import math
import time
import tkinter as tk
from tkinter import font as tkfont

import customtkinter as ctk
from PIL import Image, ImageTk

import art

BG, PANEL, FIELD, HOVER, LINE = "#f5f5f7", "#ffffff", "#e8e8ed", "#dcdce2", "#d2d2d7"
TEXT, MUTED = "#1d1d1f", "#6e6e73"
ACCENT, ACCENT_HOVER = "#0071e3", "#0a84ff"
GOOD, WAIT, BAD = "#1f8a3b", "#a85400", "#d70015"
FAMILY = {"zh": "Microsoft YaHei UI", "ja": "Yu Gothic UI"}
MAX_BUBBLES = 150


def mix(start: str, end: str, amount: float) -> str:
    pairs = ((int(start[i:i + 2], 16), int(end[i:i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * amount):02x}" for a, b in pairs)


def animate(widget, milliseconds: int, step) -> None:
    """用先快后慢的节奏调用 step(0..1)。窗口最小化时（多半在打游戏）直接到终点，不占处理器。"""
    started = time.monotonic()

    def tick() -> None:
        if not widget.winfo_exists():
            return
        progress = min(1.0, (time.monotonic() - started) * 1000 / milliseconds)
        if not widget.winfo_viewable():
            progress = 1.0
        step(1 - (1 - progress) ** 3)
        if progress < 1:
            widget.after(16, tick)

    step(0.0)
    widget.after(16, tick)


def breathe(seconds: float = 1.6) -> float:
    """在 0 和 1 之间平缓来回的数，用来做呼吸效果。"""
    return 0.5 - 0.5 * math.cos(time.monotonic() * 2 * math.pi / seconds)


def font(lang: str, size: int, bold: bool = False) -> ctk.CTkFont:
    return ctk.CTkFont(FAMILY[lang], size, "bold" if bold else "normal")


def button(parent, text: str, command, lang: str, primary: bool = False, **options) -> ctk.CTkButton:
    colors = (dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff") if primary
              else dict(fg_color=FIELD, hover_color=HOVER, text_color=TEXT))
    return ctk.CTkButton(parent, text=text, command=command,
                         font=font(lang, 14, primary), **{"height": 38, "corner_radius": 19, **colors, **options})


def entry(parent, lang: str, **options) -> ctk.CTkEntry:
    return ctk.CTkEntry(parent, height=40, corner_radius=12, border_width=1, border_color=LINE,
                        fg_color=PANEL, text_color=TEXT, font=font(lang, 14), **options)


def choice(parent, values: list, lang: str, command=None) -> ctk.CTkSegmentedButton:
    return ctk.CTkSegmentedButton(
        parent, values=values, command=command, width=360, height=38, corner_radius=10, font=font(lang, 14),
        fg_color=FIELD, unselected_color=FIELD, unselected_hover_color=HOVER, text_color=TEXT,
        selected_color=PANEL, selected_hover_color=PANEL, dynamic_resizing=False)


class Switch(tk.Canvas):
    """苹果式开关：滑块带阴影，切换时平滑移动。"""

    def __init__(self, parent, text: str, variable: tk.BooleanVar, lang: str, command):
        scale = self._scale = scaling(parent)
        face = tkfont.Font(family=FAMILY[lang], size=-round(14 * scale))
        width, height = round(52 * scale) + face.measure(text), round(28 * scale)
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, width=width, height=height, cursor="hand2")
        self._variable, self._command = variable, command
        self._track = self.create_image(0, round(2 * scale), anchor="nw")
        self.create_text(round(50 * scale), height // 2, anchor="w", text=text, fill=TEXT, font=face)
        self.bind("<Button-1>", self._toggle)
        self._draw(float(variable.get()))

    def _draw(self, amount: float) -> None:
        scale = self._scale
        size, knob = (round(42 * scale), round(24 * scale)), round(20 * scale)
        color = (*art.rgb(mix(LINE, ACCENT, amount)), 255)
        image, _ = art.plate(size, size[1] // 2, color, color)
        white = (255, 255, 255, 255)
        thumb, edge = art.plate((knob, knob), knob // 2, white, white, blur=max(1, round(scale)), shadow=90)
        gap = (size[1] - knob) // 2
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        layer.paste(thumb, (gap - edge + round((size[0] - knob - 2 * gap) * amount), gap - edge))
        image.alpha_composite(layer)
        self._photo = ImageTk.PhotoImage(image, master=self)
        self.itemconfigure(self._track, image=self._photo)

    def _toggle(self, _event) -> None:
        on = not self._variable.get()
        self._variable.set(on)
        animate(self, 200, lambda amount: self._draw(amount if on else 1 - amount))
        self._command()


class Pill:
    """画在光晕画布上的胶囊按钮。普通的是半透明玻璃，primary 是蓝紫渐变。"""

    def __init__(self, canvas: tk.Canvas, box: tuple, text: str, command, lang: str, primary: bool = False, tag: str = ""):
        x, y, width, height = box
        self._canvas = canvas
        looks = ((("#0a7cf5", 255), ("#5a4be8", 255)), (("#2b90ff", 255), ("#7264f5", 255))) if primary else (
            (("#ffffff", 185), ("#ffffff", 120)), (("#ffffff", 250), ("#ffffff", 215)))
        blur = max(2, round(height * 0.12))
        self._photos = []
        for top, bottom in looks:
            image, edge = art.plate((width, height), height // 2, (*art.rgb(top[0]), top[1]),
                                    (*art.rgb(bottom[0]), bottom[1]), 0 if primary else 255, blur, 60 if primary else 36)
            self._photos.append(ImageTk.PhotoImage(image, master=canvas))
        self.tag = tag or f"pill{id(self)}"
        self._image = canvas.create_image(x - edge, y - edge, anchor="nw", image=self._photos[0], tags=self.tag)
        label = canvas.create_text(x + width // 2, y + height // 2, text=text, fill="#ffffff" if primary else TEXT,
                                   font=(FAMILY[lang], -round(height * 0.37), "bold" if primary else "normal"),
                                   tags=self.tag)
        for item in (self._image, label):
            canvas.tag_bind(item, "<Enter>", lambda _event: self._hover(True))
            canvas.tag_bind(item, "<Leave>", lambda _event: self._hover(False))
            canvas.tag_bind(item, "<ButtonRelease-1>", lambda _event: command())

    def _hover(self, on: bool) -> None:
        self._canvas.itemconfigure(self._image, image=self._photos[on])
        self._canvas.configure(cursor="hand2" if on else "")


def menu(parent, values: list, lang: str, **options) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(parent, values=values, **{
        "height": 36, "corner_radius": 12, "dynamic_resizing": False, "font": font(lang, 14),
        "dropdown_font": font(lang, 13), "fg_color": PANEL, "button_color": PANEL, "button_hover_color": PANEL,
        "text_color": TEXT, "dropdown_fg_color": PANEL, "dropdown_hover_color": FIELD, "dropdown_text_color": TEXT,
        **options})


def slider(parent, low: float, high: float, command) -> ctk.CTkSlider:
    return ctk.CTkSlider(parent, from_=low, to=high, command=command, fg_color=LINE, progress_color=ACCENT,
                         button_color=ACCENT, button_hover_color=ACCENT_HOVER)


def scroll_page(parent) -> ctk.CTkScrollableFrame:
    return ctk.CTkScrollableFrame(parent, fg_color="transparent", scrollbar_button_color=LINE,
                                  scrollbar_button_hover_color=MUTED)


def scaling(widget) -> float:
    """系统的显示缩放，比如 150% 是 1.5。"""
    return ctk.ScalingTracker.get_window_scaling(widget.winfo_toplevel())


class Aurora(tk.Canvas):
    """背景是缓慢流动光晕的画布。energy 是浓度，会平滑地变到新值。

    给了 behind(大小) 时，画布是一块毛玻璃，透出 behind 返回的画面。
    """

    def __init__(self, parent, energy: float, behind=None, **options):
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, **options)
        self.energy = energy
        self._now = energy
        self._behind = behind
        self._waiting = False
        self._photo = None
        self._item = self.create_image(0, 0, anchor="nw")
        self.after(10, self._flow)

    def _flow(self) -> None:
        if self.winfo_viewable():  # 最小化时停下，不占处理器
            self._now += (self.energy - self._now) * 0.2
            self._draw()
        self.after(80, self._flow)

    def refresh(self) -> None:
        """后面的画面动了，尽快重画一次。"""
        if not self._waiting:
            self._waiting = True
            self.after_idle(self._draw)

    def _draw(self) -> None:
        self._waiting = False
        size = self.winfo_width(), self.winfo_height()
        image = art.aurora(size, time.monotonic(), BG, self._now)
        if self._behind:
            image = art.frost(self._behind(size), image, size[1] * 0.11)
            image.paste(art.rgb(LINE), (0, size[1] - 1, size[0], size[1]))
        if self._photo and (self._photo.width(), self._photo.height()) == size:
            self._photo.paste(image)
        else:
            self._photo = ImageTk.PhotoImage(image, master=self)
            self.itemconfigure(self._item, image=self._photo)


DOTS = ("●  ·  ·", "·  ●  ·", "·  ·  ●")


class _Message:
    """聊天列表里的一条：名字、气泡图片和它们在画布上的编号。"""

    def __init__(self, mine: bool, name_item: int, image_item: int):
        self.mine, self.name_item, self.image_item = mine, name_item, image_item
        self.name = self.big = self.small = self.failed = ""
        self.picture = self.photo = None
        self.edge = self.limit = 0
        self.x = self.y = 0  # 图片在画布上的位置
        self.drop = 0.0  # 出现时还要往上移多少

    @property
    def waiting(self) -> bool:
        return not self.failed and not (self.big and self.small)


class Chat(ctk.CTkFrame):
    """聊天气泡列表：自己的在右边，对方的在左边。气泡是画好的图片，所以能有渐变和阴影。"""

    def __init__(self, parent, lang: str, on_copy, top: int, on_moved):
        """top 是顶上被标题栏盖住的高度；内容滚动或变化时调用 on_moved()。"""
        super().__init__(parent, fg_color="transparent")
        self._lang, self._on_copy, self._top, self._on_moved = lang, on_copy, top, on_moved
        self._messages = {}
        self._scale = scaling(self)
        self._scrolling = False
        self._resize_timer = None
        self._bar = ctk.CTkScrollbar(self, button_color=LINE, button_hover_color=MUTED, fg_color="transparent")
        self._bar.pack(side="right", fill="y", pady=(top / self._scale, 0))
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0, yscrollcommand=self._scrolled, width=100)
        self.canvas.pack(side="left", fill="both", expand=True)
        self._bar.configure(command=self.canvas.yview)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Configure>", self._resized)
        self._turn = 0
        self.after(350, self._next_dots)

    def show(self, key, mine: bool, name: str, big: str, small: str, failed: str = "", animated: bool = True) -> None:
        """显示或更新一条消息。big 是看的人自己的语言；还在翻译的那一行传空字符串。"""
        follow = self._at_end()
        message = self._messages.get(key)
        fresh = message is None
        if fresh:
            message = self._messages[key] = _Message(
                mine, self.canvas.create_text(0, 0, anchor="ne" if mine else "nw", fill=MUTED,
                                              font=(FAMILY[self._lang], -round(12 * self._scale))),
                self.canvas.create_image(0, 0, anchor="nw"))
            self.canvas.tag_bind(message.image_item, "<Button-3>", lambda _event: self._on_copy(
                "\n".join(line for line in (message.big, message.small) if line)))
        message.name, message.big, message.small, message.failed = name, big, small, failed
        self.canvas.itemconfigure(message.name_item, text=name)
        self._render(message)
        if len(self._messages) > MAX_BUBBLES:
            self.remove(next(iter(self._messages)))
        self._layout()
        if fresh and animated:
            self._appear(message)
        if follow:
            self._to_end(animated)

    def remove(self, key) -> None:
        message = self._messages.pop(key, None)
        if message:
            self.canvas.delete(message.name_item, message.image_item)
            self._layout()

    # ---- 绘制 ----
    def _limit(self) -> int:
        return max(160, round(self.canvas.winfo_width() * 0.74))

    def _render(self, message: _Message) -> None:
        other = "ja" if self._lang == "zh" else "zh"
        dots = DOTS[self._turn]
        message.limit = self._limit()
        message.picture, message.edge = art.bubble(
            message.big or dots, message.failed or message.small or dots,
            (self._lang, self._lang if message.failed else other), message.mine,
            ("#ffffff", "#ffd9d6" if message.failed else "#e3ecff") if message.mine
            else (TEXT, BAD if message.failed else MUTED), self._scale, message.limit)
        self._use(message, message.picture)

    def _use(self, message: _Message, picture) -> None:
        message.photo = ImageTk.PhotoImage(picture, master=self)
        self.canvas.itemconfigure(message.image_item, image=message.photo)

    def _layout(self) -> None:
        side, y = round(16 * self._scale), self._top + round(8 * self._scale)
        width = self.canvas.winfo_width()
        for message in self._messages.values():
            edge, drop = message.edge, round(message.drop)
            name_x = width - side - round(10 * self._scale) if message.mine else side + round(10 * self._scale)
            self.canvas.coords(message.name_item, name_x, y + drop)
            y += round(19 * self._scale)
            message.x = width - side - message.picture.width + edge if message.mine else side - edge
            message.y = y - edge + drop
            self.canvas.coords(message.image_item, message.x, message.y)
            y += message.picture.height - 2 * edge + round(11 * self._scale)
        self.canvas.configure(scrollregion=(0, 0, width, max(y, self.canvas.winfo_height())))
        self._on_moved()

    def picture(self, size: tuple) -> Image.Image:
        """现在显示在最上面 size 大小范围里的气泡，给标题栏的毛玻璃用。"""
        image, top = Image.new("RGB", size, BG), round(self.canvas.canvasy(0))
        for message in self._messages.values():
            if top - message.picture.height < message.y < top + size[1]:
                image.paste(message.picture, (message.x, message.y - top), message.picture)
        return image

    def _appear(self, message: _Message) -> None:
        """从下方浮上来，同时由淡变浓。"""
        def step(amount: float) -> None:
            if message.photo is None or message.image_item not in self.canvas.find_all():
                return
            message.drop = 22 * self._scale * (1 - amount)
            picture = message.picture
            if amount < 1:
                picture = picture.copy()
                picture.putalpha(picture.getchannel("A").point(lambda v: int(v * amount)))
            self._use(message, picture)
            self.canvas.itemconfigure(message.name_item, fill=mix(BG, MUTED, amount))
            self._layout()

        animate(self, 280, step)

    def _next_dots(self) -> None:
        """翻译还没回来时，三个点轮流亮。"""
        self._turn = (self._turn + 1) % len(DOTS)
        if self.winfo_viewable():
            for message in self._messages.values():
                if message.waiting and not message.drop:
                    self._render(message)
        self.after(350, self._next_dots)

    # ---- 滚动 ----
    def _scrolled(self, top: str, bottom: str) -> None:
        self._bar.set(top, bottom)
        self._on_moved()
        everything = float(bottom) - float(top) >= 1  # 全都看得见时不用显示滑块
        self._bar.configure(button_color=BG if everything else LINE, button_hover_color=BG if everything else MUTED)

    def _at_end(self) -> bool:
        return self._scrolling or self.canvas.yview()[1] > 0.98

    def _to_end(self, animated: bool) -> None:
        """平滑滚到最新一条。滚动途中又来了新消息，就接着滚到新的末尾。"""
        if self._scrolling:
            return
        self._scrolling = True
        start = self.canvas.yview()[0]

        def step(amount: float) -> None:
            top, bottom = self.canvas.yview()
            self.canvas.yview_moveto(start + (max(0.0, 1 - (bottom - top)) - start) * amount)
            if amount == 1:
                self.after(60, settle)

        def settle() -> None:
            self._scrolling = False
            self.canvas.yview_moveto(1.0)

        animate(self, 280 if animated else 1, step)

    def _wheel(self, event) -> None:
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(round(-event.delta / 40), "units")

    def _resized(self, _event) -> None:
        if self._resize_timer:
            self.after_cancel(self._resize_timer)
        self._resize_timer = self.after(60, self._after_resize)

    def _after_resize(self) -> None:
        self._resize_timer = None
        follow, limit = self._at_end(), self._limit()
        for message in self._messages.values():
            # 宽度变了才重画，而且只重画本来就换行或者现在放不下的
            natural = message.picture.width - 2 * message.edge
            if limit != message.limit and natural > min(limit, message.limit) * 0.9:
                self._render(message)
        self._layout()
        if follow:
            self.canvas.yview_moveto(1.0)
