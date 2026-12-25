"""服务器设置：安装时写在 env 里的初始值，加上在管理面板里改过的部分（settings.json）。

命令行（install.sh 使用，需要 root）：
  python3 settings.py code       显示服务器码
  python3 settings.py password   生成新的面板密码
  python3 settings.py has-password   有没有设过面板密码
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
import sys
import tempfile
from urllib.parse import urlsplit

import translate

ENV_FILE = "/etc/fanyiqi/env"
STATE = "/var/lib/fanyiqi"
SECRETS = ("azure_key", "llm_key")
MIN_PASSWORD = 10


class Invalid(Exception):
    """填写的内容有问题，文字直接显示在面板上。"""


class Settings:
    def __init__(self, env, folder: str):
        self._env, self._path = env, os.path.join(folder, "settings.json")
        try:
            with open(self._path, encoding="utf-8") as file:
                self._saved = json.load(file)
        except FileNotFoundError:
            self._saved = {}
        deepseek = env.get("TRANSLATE_SERVICE") == "deepseek"
        key = env.get("TRANSLATE_KEY", "")
        self._initial = {
            "service": "llm" if deepseek else "azure",
            "azure_key": "" if deepseek else key,
            "azure_region": env.get("TRANSLATE_REGION", ""),
            "llm_url": "https://api.deepseek.com" if deepseek else "",
            "llm_model": "deepseek-flash" if deepseek else "",
            "llm_key": key if deepseek else "",
            "llm_format": "chat" if deepseek else "responses",
            "no_thinking": True,
            "timeout": 6,
            "fallback": True,
            "prompt": "",  # 空的表示用默认提示词
        }

    def options(self) -> dict:
        return {name: self._saved.get(name, value) for name, value in self._initial.items()}

    def merged(self, form: dict) -> dict:
        """检查面板提交的翻译设置，返回合并后的完整设置，不保存。"""
        old = self.options()
        new = dict(old)
        for name, value in form.items():
            if name not in old:
                continue
            if type(value) is not type(old[name]):
                raise Invalid("提交的内容格式不对")
            value = value.strip() if isinstance(value, str) else value
            if name in SECRETS:
                if not value:
                    continue  # 留空表示不改
                if not (value.isascii() and value.isprintable()) or " " in value or len(value) > 500:
                    raise Invalid("密钥里有空格或特殊字符，请重新复制")
            new[name] = value
        if new["service"] not in ("azure", "llm") or new["llm_format"] not in ("responses", "chat"):
            raise Invalid("提交的内容格式不对")
        if not 2 <= new["timeout"] <= 30:
            raise Invalid("超时时间要在 2 到 30 秒之间")
        if not re.fullmatch("[A-Za-z0-9-]*", new["azure_region"]):
            raise Invalid("微软翻译的区域只能是字母和数字，例如 japaneast")
        if new["llm_url"]:
            new["llm_url"] = check_url(new["llm_url"])
        if new["service"] == "llm" and not (new["llm_url"] and new["llm_model"]):
            raise Invalid("请填写接口地址和模型名")
        if len(new["llm_model"]) > 200 or len(new["prompt"]) > 4000:
            raise Invalid("模型名或提示词太长")
        if new["prompt"] == translate.PROMPT:
            new["prompt"] = ""
        if new["prompt"] and "{译文语言}" not in new["prompt"]:
            raise Invalid("提示词里要保留 {译文语言}，不然模型不知道该翻译成哪种语言")
        moved = urlsplit(old["llm_url"])[:2] != urlsplit(new["llm_url"])[:2]
        if moved and old["llm_key"] and not (form.get("llm_key") or "").strip():
            raise Invalid("接口地址换了，请重新填写密钥。旧密钥不会发给新的地址")
        return new

    def save(self, options: dict) -> None:
        """只存和安装时不同的部分。"""
        saved = {k: v for k, v in self._saved.items() if k not in self._initial}
        saved.update({k: v for k, v in options.items() if v != self._initial[k]})
        self._write(saved)

    @property
    def token(self) -> str:
        return self._saved.get("token") or self._env["ROOM_TOKEN"]

    def replace_token(self) -> None:
        self._write({**self._saved, "token": secrets.token_hex(16)})

    def server_code(self) -> str:
        with open(self._env["ROOM_CERT"]) as file:
            finger = hashlib.sha256(ssl.PEM_cert_to_DER_cert(file.read())).hexdigest()
        data = json.dumps([self._env["ROOM_HOST"], int(self._env["ROOM_PORT"]), finger, self.token],
                          separators=(",", ":"))
        return "FY1-" + base64.urlsafe_b64encode(data.encode()).decode().rstrip("=")

    @property
    def has_password(self) -> bool:
        return "password" in self._saved

    def set_password(self, password: str) -> None:
        if not MIN_PASSWORD <= len(password) <= 200:
            raise Invalid(f"密码至少要 {MIN_PASSWORD} 个字符")
        salt = secrets.token_bytes(16)
        self._write({**self._saved, "password": [salt.hex(), _hash(password, salt).hex()]})

    def check_password(self, password: str) -> bool:
        if not self.has_password or len(password) > 200:
            return False
        salt, expected = map(bytes.fromhex, self._saved["password"])
        return hmac.compare_digest(_hash(password, salt), expected)

    def _write(self, saved: dict) -> None:
        folder = os.path.dirname(self._path)
        handle, temp = tempfile.mkstemp(dir=folder)  # 权限是 600
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(saved, file, ensure_ascii=False, indent=1)
                file.flush()
                os.fsync(file.fileno())
                if os.geteuid() == 0:  # 由 install.sh 运行时，文件要归服务的用户
                    owner = os.stat(folder)
                    os.fchown(file.fileno(), owner.st_uid, owner.st_gid)
            os.replace(temp, self._path)
        except BaseException:
            os.unlink(temp)
            raise
        self._saved = saved


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1)


def check_url(url: str) -> str:
    """整理接口地址。粘贴了完整的接口路径时，去掉最后一段。"""
    url = url.rstrip("/")
    for tail in ("/responses", "/chat/completions"):
        if url.endswith(tail):
            url = url[:-len(tail)]
    try:
        parts = urlsplit(url)
        parts.port  # 端口不是数字时会抛出 ValueError
    except ValueError:
        raise Invalid("接口地址不对") from None
    if not url.isascii() or not url.isprintable() or " " in url or "@" in parts.netloc or not parts.hostname:
        raise Invalid("接口地址不对，应该像 https://api.example.com/v1")
    if parts.query or parts.fragment:
        raise Invalid("接口地址里不要带 ? 或 # 后面的内容")
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")):
        raise Invalid("接口地址要用 https:// 开头，不然密钥会以明文传输")
    return url


def main() -> None:
    with open(ENV_FILE, encoding="utf-8") as file:
        env = dict(line.rstrip("\n").split("=", 1) for line in file if "=" in line)
    settings = Settings(env, STATE)
    if sys.argv[1:] == ["code"]:
        print(settings.server_code())
    elif sys.argv[1:] == ["password"]:
        password = "-".join(secrets.token_hex(3) for _ in range(3))
        settings.set_password(password)
        print(password)
    elif sys.argv[1:] == ["has-password"]:
        sys.exit(not settings.has_password)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
