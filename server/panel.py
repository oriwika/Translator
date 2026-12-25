"""网页管理面板：只处理面板自己的几个请求，和聊天共用证书。"""
import asyncio
import concurrent.futures
import json
import logging
import os
import secrets
import time

import settings
import translate

MAX_HEAD, MAX_BODY = 16384, 65536
MAX_CLIENTS = 30
SESSION_SECONDS = 12 * 3600
MAX_FAILURES, LOCK_SECONDS = 5, 600
COOKIE = "__Host-panel"
STATUS = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found", 429: "Too Many Requests",
          500: "Internal Server Error"}
log = logging.getLogger("panel")


class Refused(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


class Panel:
    def __init__(self, server):
        self._server, self._settings = server, server.settings
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.html"), encoding="utf-8") as file:
            self._page = file.read()
        self._sessions = {}  # 登录凭证 → 到期时间
        self._failures = {}  # IP → (连续输错次数, 最后一次的时间)
        self._clients = 0
        self._started = time.time()
        self._hashing = concurrent.futures.ThreadPoolExecutor(1)  # 密码一个一个地验证
        self._testing = concurrent.futures.ThreadPoolExecutor(2)
        self._actions = {"state": self._state, "save": self._save, "test": self._test, "code": self._code,
                         "replace-code": self._replace_code, "password": self._password, "logout": self._logout}

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients += 1
        try:
            if self._clients <= MAX_CLIENTS:
                method, path, headers, body = await asyncio.wait_for(self._read(reader), 10)
                writer.write(await self._respond(method, path, headers, body, writer.get_extra_info("peername")[0]))
                await asyncio.wait_for(writer.drain(), 10)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError, ValueError):
            pass  # 断线、超时或者不是正常的 HTTP 请求
        finally:
            self._clients -= 1
            writer.close()

    @staticmethod
    async def _read(reader: asyncio.StreamReader):
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        method, path, _ = head[0].split(" ")
        headers = {}
        for line in head[1:]:
            name, _, value = line.partition(":")
            headers[name.lower()] = value.strip()
        length = int(headers.get("content-length") or 0)
        if not 0 <= length <= MAX_BODY:
            raise ValueError("body too large")
        return method, path, headers, await reader.readexactly(length)

    async def _respond(self, method: str, path: str, headers: dict, body: bytes, ip: str) -> bytes:
        if method == "GET" and path == "/":
            nonce = secrets.token_urlsafe(16)
            policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self';"
                      " img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            page = self._page.replace("{{nonce}}", nonce)
            return http(200, "text/html; charset=utf-8", page.encode(), {"Content-Security-Policy": policy})
        cookie = {}
        try:
            # 只收 JSON：别的网站发不出带这个类型的跨站请求
            if method != "POST" or not path.startswith("/api/"):
                raise Refused(404, "没有这个页面")
            if headers.get("content-type") != "application/json":
                raise Refused(400, "请求格式不对")
            form = json.loads(body)
            if not isinstance(form, dict):
                raise Refused(400, "请求格式不对")
            name = path[len("/api/"):]
            if name == "login":
                session = await self._login(form, ip)
                cookie = {"Set-Cookie": f"{COOKIE}={session}; Path=/; Secure; HttpOnly; SameSite=Strict"}
                reply = {}
            else:
                session = self._session(headers)
                if name not in self._actions:
                    raise Refused(404, "没有这个功能")
                reply = await self._actions[name](form, session)
            status = 200
        except Refused as exc:
            status, reply = exc.status, {"error": str(exc)}
        except settings.Invalid as exc:
            status, reply = 400, {"error": str(exc)}
        except ValueError:
            status, reply = 400, {"error": "请求格式不对"}
        except Exception:
            log.exception("panel request failed")
            status, reply = 500, {"error": "服务器内部出错，详情在服务器日志里"}
        return http(status, "application/json", json.dumps(reply, ensure_ascii=False).encode(), cookie)

    # 登录

    async def _login(self, form: dict, ip: str) -> str:
        now = time.time()
        self._failures = {k: v for k, v in self._failures.items() if now - v[1] < LOCK_SECONDS}
        count = self._failures.get(ip, (0, 0))[0]
        if count >= MAX_FAILURES:
            raise Refused(429, "输错太多次了，请过 10 分钟再试")
        self._failures[ip] = (count + 1, now)  # 先记上，同时发来的多个请求也逃不过次数限制
        if not await self._check(form.get("password")):
            log.warning("panel login failed from %s", ip)
            raise Refused(401, "密码不对")
        del self._failures[ip]
        self._sessions = {k: v for k, v in self._sessions.items() if v > now}
        session = secrets.token_urlsafe(32)
        self._sessions[session] = now + SESSION_SECONDS
        return session

    async def _check(self, password) -> bool:
        if not isinstance(password, str):
            return False
        return await asyncio.get_running_loop().run_in_executor(
            self._hashing, self._settings.check_password, password)

    def _session(self, headers: dict) -> str:
        for part in headers.get("cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and self._sessions.get(value, 0) > time.time():
                return value
        raise Refused(401, "请先登录")

    # 面板上的功能

    async def _state(self, form: dict, session: str) -> dict:
        options = self._settings.options()
        for name in settings.SECRETS:
            options[name] = mask(options[name])
        return {"options": options, "default_prompt": translate.PROMPT, "rooms": self._server.people(),
                "usage": self._server.store.usage(), "errors": list(self._server.errors)[::-1],
                "started": self._started}

    async def _save(self, form: dict, session: str) -> dict:
        self._settings.save(self._settings.merged(form))
        self._server.reload()
        return {}

    async def _test(self, form: dict, session: str) -> dict:
        """用还没保存的设置试翻译一句，不走备用翻译。"""
        text = " ".join(str(form.pop("text", "")).split())[:200]
        source = "ja" if form.pop("source", "zh") == "ja" else "zh"
        if not text:
            raise Refused(400, "先填一句要翻译的话")
        translator = translate.Translator({**self._settings.merged(form), "fallback": False})
        attempt = (await asyncio.get_running_loop().run_in_executor(
            self._testing, translator.translate, text, source, "zh" if source == "ja" else "ja"))[-1]
        self._server.store.count(attempt)
        if attempt.error:
            return {"failed": attempt.error.detail, "code": attempt.error.code, "status": attempt.error.status,
                    "ms": attempt.ms}
        return {"text": attempt.text, "ms": attempt.ms}

    async def _code(self, form: dict, session: str) -> dict:
        return {"code": self._settings.server_code()}

    async def _replace_code(self, form: dict, session: str) -> dict:
        self._settings.replace_token()
        self._server.kick_all()
        return {"code": self._settings.server_code()}

    async def _password(self, form: dict, session: str) -> dict:
        if not await self._check(form.get("old")):
            raise Refused(400, "现在的密码不对")
        if not isinstance(form.get("new"), str):
            raise Refused(400, "请求格式不对")
        self._settings.set_password(form["new"])
        self._sessions = {session: self._sessions[session]}  # 其他地方的登录全部失效
        return {}

    async def _logout(self, form: dict, session: str) -> dict:
        del self._sessions[session]
        return {}


def mask(key: str) -> str:
    return "" if not key else "••••" + (key[-4:] if len(key) >= 16 else "")


def http(status: int, kind: str, body: bytes, extra: dict) -> bytes:
    headers = {"Content-Type": kind, "Content-Length": len(body), "Connection": "close", "Cache-Control": "no-store",
               "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **extra}
    head = f"HTTP/1.1 {status} {STATUS[status]}\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    return head.encode("latin-1") + b"\r\n" + body
