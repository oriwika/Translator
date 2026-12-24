"""把自己说的话发到 VRChat 的聊天框（OSC 接口）。

官方限制：一次最多 144 个字、9 行（含自动换行）。https://docs.vrchat.com/docs/osc-as-input-controller
发得太快会被 VRChat 当成刷屏禁言，官方没有公布具体数字，所以两次之间至少隔 MIN_GAP 秒。
"""
import ipaddress
import math
import socket
import time
import unicodedata
from collections import deque

DEFAULT = {"on": False, "address": "127.0.0.1:9000"}
MAX_TEXT, MAX_LINES = 144, 9
LINE_WIDTH = 32  # 估计的一行宽度，按半角字算，一个中日文字算两个
MIN_GAP = 2.0
_SENTENCE_END, _PAUSE = "。！？!?…", "，、,；;：: "


def parse_address(text: str) -> tuple:
    """"IP:端口" -> (IP, 端口)；格式不对时抛 ValueError。"""
    host, _, port = text.strip().rpartition(":")
    host = "127.0.0.1" if host == "localhost" else str(ipaddress.IPv4Address(host))
    if not 0 < int(port) < 65536:
        raise ValueError("port")
    return host, int(port)


def encode(address: str, *values) -> bytes:
    """OSC 消息，只支持这里用到的字符串和布尔值。"""
    def text(value: str) -> bytes:
        data = value.encode() + b"\0"
        return data + b"\0" * (-len(data) % 4)

    kinds = "".join("s" if isinstance(value, str) else "T" if value else "F" for value in values)
    return text(address) + text("," + kinds) + b"".join(text(value) for value in values if isinstance(value, str))


def _length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2  # VRChat 里一个表情算两个字


def _fits(text: str) -> bool:
    lines = 0
    for line in text.split("\n"):
        width = sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in line)
        lines += max(1, math.ceil(width / LINE_WIDTH))
    return _length(text) <= MAX_TEXT and lines <= MAX_LINES


def _split(text: str, count: int) -> list:
    """分成长度差不多的 count 段，尽量在标点后面断开。"""
    parts = []
    for left in range(count, 1, -1):
        ideal = len(text) / left
        first = max(1, round(ideal * 0.6))
        spots = range(first, max(first, round(ideal * 1.4)) + 1)

        def cost(spot: int) -> float:
            before = text[spot - 1: spot]
            return abs(spot - ideal) / max(1, ideal) + (0 if before in _SENTENCE_END else 0.2 if before in _PAUSE else 1)

        spot = min(spots, key=cost)
        parts.append(text[:spot].strip())
        text = text[spot:]
    return [*parts, text.strip()]


def pages(text: str, translation: str) -> list:
    """原文在上、译文在下。一次放不下就分成几页，每页都是对应的原文和译文。"""
    count = 1
    while True:
        both = zip(_split(text, count), _split(translation, count))
        result = ["\n".join(line for line in pair if line) for pair in both]
        if all(map(_fits, result)):
            return [page for page in result if page]
        count += 1


class Chatbox:
    """要定时调用 tick()，排队的内容在里面按间隔发出。"""

    def __init__(self, address: str):
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setblocking(False)
        self.target = parse_address(address)
        self._waiting = deque()
        self._next = 0.0  # 最早什么时候可以再发
        self._typing = False

    def say(self, text: str, translation: str) -> None:
        self._waiting.extend(pages(text, translation))

    def set_typing(self, typing: bool) -> None:
        """头顶显示“正在输入”。"""
        if typing != self._typing:
            self._typing = typing
            self._send("/chatbox/typing", typing)

    def clear(self) -> None:
        self._waiting.clear()
        self.set_typing(False)

    def tick(self) -> None:
        now = time.monotonic()
        if self._waiting and now >= self._next:
            page = self._waiting.popleft()
            self._send("/chatbox/input", page, True, False)  # 直接发送，不响提示音
            # 后一条会顶掉前一条，所以留出看完的时间
            self._next = now + min(6.0, max(MIN_GAP, 0.05 * len(page)))

    def _send(self, address: str, *values) -> None:
        try:
            self._socket.sendto(encode(address, *values), self.target)
        except OSError:
            pass  # VRChat 没开着
