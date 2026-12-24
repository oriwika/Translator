"""和服务器的连接：进房间、发消息、断线自动重连。"""
import asyncio
import base64
import hashlib
import json
import ssl
import threading
import uuid

RETRY_SECONDS = (1, 2, 5, 10)
PING_SECONDS = 15
MAX_TEXT = 500  # 服务器一条消息最多收多少字


class WrongServer(Exception):
    pass


def parse_code(code: str):
    """服务器码 -> (地址, 端口, 证书指纹, 口令)；格式不对时抛 ValueError。"""
    code = "".join(code.split())
    if not code.startswith("FY1-"):
        raise ValueError("prefix")
    body = code[4:]
    host, port, finger, token = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if not (isinstance(host, str) and isinstance(port, int) and isinstance(finger, str) and isinstance(token, str)):
        raise ValueError("fields")
    return host, port, finger, token


def split_text(text: str) -> list:
    """太长的话分成几条，尽量在句子结尾处断开。"""
    parts = []
    while len(text) > MAX_TEXT:
        head = text[:MAX_TEXT]
        cut = max(head.rfind(mark) for mark in "。！？!?") + 1 or max(head.rfind(mark) for mark in "，、, ") + 1 or MAX_TEXT
        parts.append(text[:cut])
        text = text[cut:]
    return [*parts, text]


class RoomClient:
    """在自己的线程里运行，通过 on_event(自己, 名称, 数据) 报告：

    state: connecting / offline / refused / wrong_server；joined；people；message；translation
    """

    def __init__(self, code: str, room: str, name: str, lang: str, on_event):
        self._host, self._port, self._finger, self._token = parse_code(code)
        self._hello = {"type": "join", "token": self._token, "room": room, "name": name, "lang": lang}
        self._on_event = on_event
        self._pending = {}  # 还没得到服务器确认的消息：cid -> 文字
        self._writer = None
        self._loop = asyncio.new_event_loop()
        self._task = self._loop.create_task(self._run())
        threading.Thread(target=self._thread, daemon=True).start()

    def say(self, text: str) -> str:
        cid = uuid.uuid4().hex
        self._loop.call_soon_threadsafe(self._say, cid, text)
        return cid

    def close(self) -> None:
        self._loop.call_soon_threadsafe(self._task.cancel)

    def _thread(self) -> None:
        try:
            self._loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass

    def _say(self, cid: str, text: str) -> None:
        self._pending[cid] = text
        if self._writer:
            self._send({"type": "say", "cid": cid, "text": text})

    def _send(self, message: dict) -> None:
        self._writer.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")

    async def _run(self) -> None:
        failures = 0
        self._on_event(self, "state", "connecting")
        while True:
            try:
                await self._session()
                failures = 0
            except WrongServer:
                self._on_event(self, "state", "wrong_server")
                return
            except PermissionError:
                self._on_event(self, "state", "refused")
                return
            except (OSError, ValueError, asyncio.TimeoutError):
                pass
            if self._joined:
                failures = 0
            self._on_event(self, "state", "offline")
            await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
            failures += 1

    async def _session(self) -> None:
        self._joined = False
        # 服务器用自签证书，所以不查证书机构，而是核对服务器码里的指纹
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self._host, self._port, ssl=context, limit=1 << 20), 10
        )
        pinger = None
        try:
            cert = writer.get_extra_info("ssl_object").getpeercert(True)
            if hashlib.sha256(cert).hexdigest() != self._finger:
                raise WrongServer
            writer.write(json.dumps(self._hello, ensure_ascii=False).encode() + b"\n")
            while True:
                line = await asyncio.wait_for(reader.readline(), PING_SECONDS * 3)
                if not line:
                    return
                message = json.loads(line)
                kind = message.pop("type")
                if kind == "refused":
                    raise PermissionError
                if kind == "joined":
                    self._joined = True
                    self._writer = writer
                    for old in message["history"]:
                        self._pending.pop(old["cid"], None)
                    pinger = asyncio.ensure_future(self._ping())
                    for cid, text in self._pending.items():
                        self._send({"type": "say", "cid": cid, "text": text})
                elif kind == "message":
                    self._pending.pop(message["cid"], None)
                if kind != "pong":
                    self._on_event(self, kind, message)
        finally:
            self._writer = None
            if pinger:
                pinger.cancel()
            writer.close()

    async def _ping(self) -> None:
        while True:
            await asyncio.sleep(PING_SECONDS)
            self._send({"type": "ping"})
