"""画图：文字排版、玻璃卡片、聊天气泡、流动的光晕。悬浮窗和聊天窗口共用。"""
import math
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

_FONT_FOLDER = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
_FONT_FILES = {
    ("zh", True): ("msyhbd.ttc", "msyh.ttc", "simhei.ttf"),
    ("zh", False): ("msyh.ttc", "simhei.ttf"),
    ("ja", True): ("YuGothB.ttc", "meiryob.ttc", "msyhbd.ttc", "msyh.ttc"),
    ("ja", False): ("YuGothM.ttc", "meiryo.ttc", "msyh.ttc"),
}
_NO_LINE_START = set("。，、．！？；：）」』】…ー〜っゃゅょッャュョ,.!?;:)")

ORANGE, PINK, BLUE, INDIGO, CYAN = "#ffb45e", "#ff6f91", "#2f8dff", "#6a5cff", "#4fd3ff"


def rgb(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


# ---- 文字 ----
@lru_cache(maxsize=64)
def _font(lang: str, bold: bool, size: int) -> ImageFont.FreeTypeFont:
    for name in _FONT_FILES[lang, bold]:
        try:
            return ImageFont.truetype(str(_FONT_FOLDER / name), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=16)
def _emoji_font(size: int):
    try:
        return ImageFont.truetype(str(_FONT_FOLDER / "seguiemj.ttf"), size)
    except OSError:
        return None


def _font_for(char: str, lang: str, bold: bool, size: int):
    return (ord(char) >= 0x1F000 and _emoji_font(size)) or _font(lang, bold, size)


@lru_cache(maxsize=8192)
def _advance(char: str, lang: str, bold: bool, size: int) -> float:
    return _font_for(char, lang, bold, size).getlength(char)


def _words(text: str) -> list:
    """拆成不能断开的小段：英文按单词，中日文按字，标点跟着前一个字。"""
    words = []
    for char in text:
        latin = char.isascii() and not char.isspace()
        if words and (char in _NO_LINE_START or (latin and words[-1][-1].isascii() and not words[-1][-1].isspace())):
            words[-1] += char
        else:
            words.append(char)
    return words


class Text:
    """排好版的一段文字。"""

    def __init__(self, text: str, lang: str, size: int, width: int, bold: bool = False):
        self._style = lang, bold, size
        self._size = size
        self.lines, line, used = [], "", 0.0
        for word in _words(text):
            pieces = [word]
            if self._measure(word) > width:
                pieces = list(word)  # 比一整行还长的单词只好拆开
            for piece in pieces:
                length = self._measure(piece)
                if line and used + length > width:
                    self.lines.append(line.rstrip())
                    line, used = "", 0.0
                    if piece.isspace():
                        continue
                line += piece
                used += length
        self.lines.append(line)
        self.line_height = round(size * 1.38)
        self.width = math.ceil(max(self._measure(line) for line in self.lines))
        self.height = self.line_height * len(self.lines)

    def _measure(self, text: str) -> float:
        return sum(_advance(char, *self._style) for char in text)

    def draw(self, image: Image.Image, x: int, y: int, color: tuple) -> None:
        pen = ImageDraw.Draw(image)
        for number, line in enumerate(self.lines):
            left = x
            # 基线对齐，这样换了字体（比如表情）也在一条线上
            base = y + number * self.line_height + round(self._size * 1.06)
            run, font = "", None
            for char in line + "\0":
                this = None if char == "\0" else _font_for(char, *self._style)
                if this is not font and run:
                    pen.text((left, base), run, font=font, fill=color, anchor="ls")
                    left += sum(_advance(c, *self._style) for c in run)
                    run = ""
                font = this
                run += char


# ---- 形状 ----
def vertical(size: tuple, top: tuple, bottom: tuple) -> Image.Image:
    strip = Image.new("RGBA", (1, 2))
    strip.putpixel((0, 0), top)
    strip.putpixel((0, 1), bottom)
    return strip.resize(size, Image.BILINEAR)


def diagonal(size: tuple, start: tuple, end: tuple) -> Image.Image:
    middle = tuple((a + b) // 2 for a, b in zip(start, end))
    square = Image.new("RGBA", (2, 2))
    for spot, color in (((0, 0), start), ((1, 0), middle), ((0, 1), middle), ((1, 1), end)):
        square.putpixel(spot, color)
    return square.resize(size, Image.BILINEAR)


def rounded(size: tuple, radius: int) -> Image.Image:
    """圆角遮罩，放大 4 倍画再缩小，边缘平滑。"""
    big = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 4, fill=255)
    return big.resize(size, Image.LANCZOS)


def _with_mask(image: Image.Image, mask: Image.Image) -> Image.Image:
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def _edge(size: tuple, radius: int, strength: int) -> Image.Image:
    """玻璃边缘的一圈高光，上亮下暗。"""
    outer = rounded(size, radius)
    inner = Image.new("L", size)
    inner.paste(rounded((size[0] - 2, size[1] - 2), radius - 1), (1, 1))
    light = vertical(size, (255, 255, 255, strength), (255, 255, 255, strength // 5))
    return _with_mask(light, ImageChops.subtract(outer, inner))


def _shadow(size: tuple, radius: int, blur: int, strength: int) -> Image.Image:
    """比 size 每边大 2*blur 的柔和阴影。"""
    pad = 2 * blur
    mask = Image.new("L", (size[0] + 2 * pad, size[1] + 2 * pad))
    mask.paste(rounded(size, radius).point(lambda v: v * strength // 255), (pad, pad))
    shadow = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)))
    return shadow


# ---- 悬浮窗 ----
def glass_card(blocks: list, width: int, unit: float, back: float, accent: tuple, fit: bool) -> tuple:
    """悬浮窗的一条消息。blocks 是 [(文字, 语言, 相对大小, 颜色, 是否粗体)]，accent 是色条的上下两色或空。

    返回 (图片, 边距)：图片四周包含阴影用的边距。fit 为真时卡片宽度跟着文字走。
    """
    pad, bar = round(unit * 0.55), round(unit * 0.62) if accent else 0
    room = width - 2 * pad - bar
    texts = [(Text(text, lang, max(11, round(unit * size)), room, bold), color)
             for text, lang, size, color, bold in blocks]
    if fit:
        width = max(text.width for text, _ in texts) + 2 * pad + bar
    height = sum(text.height for text, _ in texts) + round(pad * 1.3)
    size, radius, blur = (width, height), min(round(unit * 0.62), height // 2), max(3, round(unit * 0.35))
    edge = 2 * blur
    image = _shadow(size, radius, blur, round(200 * back))
    glass = vertical(size, (38, 41, 52, round(255 * min(1, back * 0.92))), (12, 13, 18, round(255 * min(1, back * 1.12))))
    glass = _with_mask(glass, rounded(size, radius))
    glass.alpha_composite(_edge(size, radius, 70))
    image.paste(glass, (edge, edge), rounded(size, radius))
    if accent:
        thick, long = max(3, round(unit * 0.16)), height - round(pad * 1.5)
        left, top = edge + round(pad * 0.75), edge + (height - long) // 2
        line = _with_mask(vertical((thick, long), (*rgb(accent[0]), 255), (*rgb(accent[1]), 255)),
                          rounded((thick, long), thick // 2))
        glow = Image.new("RGBA", image.size, (*rgb(accent[0]), 0))
        mask = Image.new("L", image.size)
        mask.paste(150, (left, top, left + thick, top + long))
        glow.putalpha(mask.filter(ImageFilter.GaussianBlur(unit * 0.28)))
        image.alpha_composite(glow)
        image.alpha_composite(line, (left, top))
    # 先画一层模糊的黑字当阴影，再画文字，亮的画面上也看得清
    ink = Image.new("RGBA", image.size, (0, 0, 0, 0))
    y = edge + round(pad * 0.6)
    places = []
    for text, color in texts:
        places.append((text, y, color))
        text.draw(ink, edge + pad + bar, y, (0, 0, 0, 255))
        y += text.height
    soft = ink.filter(ImageFilter.GaussianBlur(max(1.0, unit * 0.09)))
    image.alpha_composite(soft)
    image.alpha_composite(soft)
    for text, y, color in places:
        layer = Image.new("RGBA", image.size, (*rgb(color), 0))
        text.draw(layer, edge + pad + bar, y, (*rgb(color), 255))
        image.alpha_composite(layer)
    return image, edge


ORB_FRAMES = 24


@lru_cache(maxsize=256)
def orb(state: str, size: int, frame: int) -> Image.Image:
    """麦克风状态的小光点。size 是整张图的边长，光点本身约占三分之一。"""
    scale = 4
    side = size * scale
    middle, radius = side / 2, side * 0.15
    turn = frame / ORB_FRAMES
    pulse = 0.5 - 0.5 * math.cos(2 * math.pi * turn)
    color = {"off": (150, 152, 160), "idle": (165, 168, 178), "ready": (255, 255, 255),
             "hearing": (60, 224, 110), "working": (255, 196, 70)}[state]
    image = Image.new("RGBA", (side, side), (0, 0, 0, 0))

    def circle(r: float, **options) -> None:
        ImageDraw.Draw(image).ellipse((middle - r, middle - r, middle + r, middle + r), **options)

    glow = {"hearing": 0.45 + 0.55 * pulse, "working": 0.5, "ready": 0.55}.get(state, 0)
    mask = Image.new("L", (side, side))
    reach = radius * (1.5 + 0.7 * glow)
    ImageDraw.Draw(mask).ellipse((middle - reach, middle - reach, middle + reach, middle + reach),
                                 fill=round(210 * glow) if glow else 110)
    halo = Image.new("RGBA", (side, side), (*(color if glow else (0, 0, 0)), 0))
    halo.putalpha(mask.filter(ImageFilter.GaussianBlur(radius * 0.7)))
    image.alpha_composite(halo)
    if state == "off":
        circle(radius, outline=(*color, 230), width=round(scale * 1.4))
    elif state == "working":  # 转动的弧线
        circle(radius * 0.62, fill=(*color, 255))
        r = radius * 1.35
        ImageDraw.Draw(image).arc((middle - r, middle - r, middle + r, middle + r), 360 * turn, 360 * turn + 110,
                                  fill=(*color, 255), width=round(scale * 1.5))
    else:
        circle(radius * (0.85 + 0.2 * pulse if state == "hearing" else 0.85), fill=(*color, 190 if state == "idle" else 255))
    return image.resize((size, size), Image.LANCZOS)


# ---- 主窗口 ----
def bubble(big: str, small: str, langs: tuple, mine: bool, colors: tuple, scale: float, width: int) -> tuple:
    """聊天气泡，返回 (图片, 阴影边距)。colors 是两行文字的颜色。"""
    pad_x, pad_y = round(15 * scale), round(9 * scale)
    first = Text(big, langs[0], round(16 * scale), width - 2 * pad_x)
    second = Text(small, langs[1], round(13 * scale), width - 2 * pad_x)
    gap = round(2 * scale)
    size = max(first.width, second.width) + 2 * pad_x, first.height + second.height + gap + 2 * pad_y
    radius, blur = min(round(19 * scale), size[1] // 2), round(5 * scale)
    edge = 2 * blur
    image = _shadow(size, radius, blur, 70 if mine else 34)
    if mine:
        body = diagonal(size, (*rgb("#0a7cf5"), 255), (*rgb("#5a4be8"), 255))
    else:
        body = Image.new("RGBA", size, (255, 255, 255, 255))
    image.paste(body, (edge, edge), rounded(size, radius))
    first.draw(image, edge + pad_x, edge + pad_y, (*rgb(colors[0]), 255))
    second.draw(image, edge + pad_x, edge + pad_y + first.height + gap, (*rgb(colors[1]), 255))
    return image, edge


def plate(size: tuple, radius: int, top: tuple, bottom: tuple, edge: int = 0, blur: int = 0, shadow: int = 0) -> tuple:
    """圆角板，用来画毛玻璃卡片、按钮和输入框。top、bottom 是带透明度的颜色，edge 是边缘高光的强度。

    返回 (图片, 边距)。阴影只留在板子外面，所以半透明的板子不会发灰。
    """
    margin, shape = 2 * blur, rounded(size, radius)
    image = _shadow(size, radius, blur, shadow) if blur else Image.new("RGBA", size, (0, 0, 0, 0))
    body = _with_mask(diagonal(size, top, bottom), shape)
    if edge:
        body.alpha_composite(_edge(size, radius, edge))
    hole = Image.new("L", image.size, 255)
    hole.paste(ImageChops.invert(shape), (margin, margin))
    _with_mask(image, hole)
    image.alpha_composite(body, (margin, margin))
    return image, margin


def frost(behind: Image.Image, light: Image.Image, blur: float) -> Image.Image:
    """毛玻璃：把后面的画面模糊，再盖上一层半透明的光。缩小后再模糊，省处理器。"""
    small = behind.resize((max(1, behind.width // 4), max(1, behind.height // 4)), Image.BOX)
    soft = small.filter(ImageFilter.GaussianBlur(blur / 4)).resize(behind.size, Image.BICUBIC)
    return Image.blend(soft, light, 0.66)


def aurora(size: tuple, seconds: float, base: str, energy: float) -> Image.Image:
    """缓慢流动的光晕。在很小的图上画再放大，自然就是模糊的，也很省处理器。"""
    small = max(20, size[0] // 24), max(14, size[1] // 24)
    image = Image.new("RGB", small, rgb(base))
    pixels = image.load()
    blobs = (
        (0.20 + 0.10 * math.sin(seconds * 0.31), 0.18 + 0.12 * math.cos(seconds * 0.27), 0.42, rgb("#62a5ff")),
        (0.78 + 0.10 * math.cos(seconds * 0.23), 0.30 + 0.14 * math.sin(seconds * 0.35), 0.38, rgb("#b390ff")),
        (0.55 + 0.16 * math.sin(seconds * 0.19 + 2), 0.86 + 0.08 * math.cos(seconds * 0.29), 0.40, rgb("#ff9f86")),
    )
    ground = rgb(base)
    for y in range(small[1]):
        for x in range(small[0]):
            u, v = x / (small[0] - 1), y / (small[1] - 1)
            color = list(ground)
            for cx, cy, reach, tint in blobs:
                near = max(0.0, 1 - ((u - cx) ** 2 + (v - cy) ** 2) / (reach * reach))
                weight = near * near * energy
                color = [c + (t - c) * weight for c, t in zip(color, tint)]
            pixels[x, y] = tuple(round(c) for c in color)
    return image.filter(ImageFilter.GaussianBlur(1)).resize(size, Image.BICUBIC)
