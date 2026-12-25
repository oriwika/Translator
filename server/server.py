"""翻译聊天室服务器：转发文字、调用翻译、保存最近的聊天记录，附带网页管理面板。

只用 Python 标准库（3.8 以上）。连接用 TLS 加密，每行一条 JSON。
"""
import asyncio
import collections
import concurrent.futures
import hmac
import json
import logging
import os
import sqlite3
import ssl
import time

import panel
import settings
import translate

MAX_LINE = 8192
MAX_TEXT = 500
MAX_CLIENTS = 50
KEEP_PER_ROOM = 200
SEND_HISTORY = 50
IDLE_SECONDS = 45  # 客户端每 15 秒发一次 ping
log = logging.getLogger("room")


class Store:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, cid TEXT,"
            " name TEXT, lang TEXT, text TEXT, translation TEXT, at REAL, UNIQUE (room, cid))"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS usage (month TEXT, service TEXT, done INTEGER, failed INTEGER, chars INTEGER,"
            " tokens_in INTEGER, tokens_out INTEGER, ms INTEGER, PRIMARY KEY (month, service))"
        )

    def add(self, room: str, cid: str, name: str, lang: str, text: str):
        """返回新消息；同一条重发时返回 None。"""
        at = time.time()
        with self._db:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO messages (room, cid, name, lang, text, at) VALUES (?,?,?,?,?,?)",
                (room, cid, name, lang, text, at),
            )
            if not cur.rowcount:
                return None
            self._db.execute(
                "DELETE FROM messages WHERE room = ? AND id <= (SELECT id FROM messages WHERE room = ?"
                " ORDER BY id DESC LIMIT 1 OFFSET ?)", (room, room, KEEP_PER_ROOM),
            )
        return dict(id=cur.lastrowid, cid=cid, name=name, lang=lang, text=text, translation=None, at=at)

    def set_translation(self, message_id: int, text: str) -> None:
        with self._db:
            self._db.execute("UPDATE messages SET translation = ? WHERE id = ?", (text, message_id))

    def count(self, attempt: translate.Attempt) -> None:
        ok = attempt.error is None
        with self._db:
            key = (time.strftime("%Y-%m", time.gmtime()), attempt.service)
            self._db.execute("INSERT OR IGNORE INTO usage VALUES (?,?,0,0,0,0,0,0)", key)
            self._db.execute(
                "UPDATE usage SET done = done + ?, failed = failed + ?, chars = chars + ?, tokens_in = tokens_in + ?,"
                " tokens_out = tokens_out + ?, ms = ms + ? WHERE month = ? AND service = ?",
                (ok, not ok, attempt.chars if ok else 0, attempt.tokens_in, attempt.tokens_out,
                 attempt.ms if ok else 0, *key),
            )

    def usage(self) -> dict:
        """本月每个翻译服务的用量。"""
        names = ("done", "failed", "chars", "tokens_in", "tokens_out", "ms")
        rows = self._db.execute(f"SELECT service, {', '.join(names)} FROM usage WHERE month = ?",
                                (time.strftime("%Y-%m", time.gmtime()),))
        return {row[0]: dict(zip(names, row[1:])) for row in rows}

    def history(self, room: str) -> list:
        names = ("id", "cid", "name", "lang", "text", "translation", "at")
        rows = self._db.execute(
            f"SELECT {', '.join(names)} FROM messages WHERE room = ? ORDER BY id DESC LIMIT ?", (room, SEND_HISTORY)
        ).fetchall()
        return [dict(zip(names, row)) for row in reversed(rows)]


class Member:
    def __init__(self, writer: asyncio.StreamWriter, name: str, lang: str):
        self.writer, self.name, self.lang = writer, name, lang

    def send(self, message: dict) -> None:
        transport = self.writer.transport
        if transport.is_closing():
            return
        try:
            waiting = transport.get_write_buffer_size()
        except AttributeError:
            return  # 旧版 Python 里，对方刚断开时会这样
        if waiting > 1 << 20:
            transport.abort()  # 对方早就收不到了，别让数据一直堆在内存里
            return
        self.writer.write(encode(message))


def encode(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode() + b"\n"


def clean(value, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


class Server:
    def __init__(self, store: Store, options: settings.Settings):
        self.store, self.settings = store, options
        self.errors = collections.deque(maxlen=20)  # 最近的翻译错误，给管理面板看
        self._rooms = {}
        self._connections = 0
        self._tasks = set()
        self._pool = concurrent.futures.ThreadPoolExecutor(4)
        self.reload()

    def reload(self) -> None:
        """翻译设置改过之后调用。"""
        self._translator = translate.Translator(self.settings.options())

    def kick_all(self) -> None:
        for members in self._rooms.values():
            for member in members:
                member.writer.close()

    def people(self) -> dict:
        return {room: sorted(m.name for m in members) for room, members in sorted(self._rooms.items())}

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._connections += 1
        room = member = None
        try:
            if self._connections > MAX_CLIENTS:
                return
            hello = await self._read(reader, 10)
            if not hello or hello.get("type") != "join":
                return
            token = hello.get("token")
            if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self.settings.token.encode()):
                await asyncio.sleep(1)
                writer.write(encode({"type": "refused", "reason": "token"}))
                await writer.drain()
                return
            room, name = clean(hello.get("room"), 32), clean(hello.get("name"), 20)
            lang = hello.get("lang")
            if not room or not name or lang not in translate.NAMES:
                return
            member = Member(writer, name, lang)
            self._rooms.setdefault(room, set()).add(member)
            member.send({"type": "joined", "history": self.store.history(room)})
            self._announce(room)
            while True:
                message = await self._read(reader, IDLE_SECONDS)
                if message is None:
                    return
                if message.get("type") == "ping":
                    member.send({"type": "pong"})
                elif message.get("type") == "say":
                    self._say(room, member, message)
        except (asyncio.TimeoutError, OSError, ValueError):
            pass  # 断线、超时或乱发内容：直接断开
        finally:
            self._connections -= 1
            if member:
                members = self._rooms[room]
                members.discard(member)
                if members:
                    self._announce(room)
                else:
                    del self._rooms[room]
            writer.close()

    @staticmethod
    async def _read(reader: asyncio.StreamReader, timeout: float):
        line = await asyncio.wait_for(reader.readline(), timeout)
        if not line:
            return None
        message = json.loads(line)
        if not isinstance(message, dict):
            raise ValueError("not an object")
        return message

    def _broadcast(self, room: str, message: dict) -> None:
        for member in self._rooms.get(room, ()):
            member.send(message)

    def _announce(self, room: str) -> None:
        self._broadcast(room, {"type": "people", "names": sorted(m.name for m in self._rooms[room])})

    def _say(self, room: str, member: Member, message: dict) -> None:
        text, cid = clean(message.get("text"), MAX_TEXT), clean(message.get("cid"), 64)
        if not text or not cid:
            return
        saved = self.store.add(room, cid, member.name, member.lang, text)
        if not saved:
            return
        self._broadcast(room, {"type": "message", **saved})
        task = asyncio.ensure_future(self._finish(room, saved))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _finish(self, room: str, saved: dict) -> None:
        source = saved["lang"]
        target = "ja" if source == "zh" else "zh"
        reply = {"type": "translation", "id": saved["id"]}
        try:
            attempts = await asyncio.get_running_loop().run_in_executor(
                self._pool, self._translator.translate, saved["text"], source, target
            )
            for attempt in attempts:
                self.store.count(attempt)
                if attempt.error:
                    log.warning("translation failed: %s %s %s", attempt.service, attempt.error.code, attempt.error.detail)
                    self.errors.append({"at": time.time(), "service": attempt.service, "detail": attempt.error.detail})
            if attempts[-1].error:
                reply["error"] = attempts[0].error.code
            else:
                reply["text"] = attempts[-1].text
                self.store.set_translation(saved["id"], reply["text"])
        except Exception:
            log.exception("translation failed")
            reply["error"] = "service"
        self._broadcast(room, reply)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    env = os.environ
    data = env.get("STATE_DIRECTORY", ".")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(env["ROOM_CERT"], env["ROOM_CERT_KEY"])
    server = Server(Store(os.path.join(data, "messages.db")), settings.Settings(env, data))
    port = int(env.get("ROOM_PORT", "8765"))
    listener = await asyncio.start_server(server.handle, None, port, ssl=context, limit=MAX_LINE)
    log.info("listening on port %d", port)
    panel_port = int(env.get("PANEL_PORT", "8766"))
    try:
        await asyncio.start_server(panel.Panel(server).handle, None, panel_port, ssl=context, limit=panel.MAX_HEAD)
        log.info("panel on port %d", panel_port)
    except OSError as exc:
        log.error("panel cannot start: %s", exc)  # 面板打不开也不影响聊天
    async with listener:
        await listener.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
