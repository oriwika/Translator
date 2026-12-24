"""聊天记录：保存在本机的 data/history.db 里，可以搜索和导出。"""
import csv
import sqlite3
import time
from datetime import datetime
from pathlib import Path

_COLUMNS = ("cid", "room", "at", "mine", "name", "lang", "text", "translation", "error")


class Records:
    def __init__(self, path: Path):
        self._db = sqlite3.connect(path, timeout=1)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")  # 每条消息都存，不能让界面等硬盘
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS messages (cid TEXT PRIMARY KEY, room TEXT, at REAL, mine INTEGER, name TEXT,"
            " lang TEXT, text TEXT, translation TEXT, error TEXT)")
        self._db.execute("CREATE INDEX IF NOT EXISTS by_time ON messages (at)")

    def save(self, room: str, messages: list) -> None:
        """messages 里是 (服务器发来的消息, 是不是自己说的)。已经存过的只更新译文。"""
        with self._db:
            self._db.executemany(
                f"INSERT INTO messages ({', '.join(_COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (cid) DO UPDATE SET translation = COALESCE(excluded.translation, translation),"
                " error = excluded.error",
                [(m["cid"], room, m.get("at") or time.time(), mine, m["name"], m["lang"], m["text"], m["translation"],
                  m.get("error")) for m, mine in messages])

    def close(self) -> None:
        self._db.close()

    def rooms(self) -> list:
        """有记录的房间，最近用过的在前。"""
        return [row[0] for row in self._db.execute("SELECT room FROM messages GROUP BY room ORDER BY MAX(at) DESC")]

    def count(self, **wanted) -> int:
        where, values = self._where(**wanted)
        return self._db.execute(f"SELECT COUNT(*) FROM messages{where}", values).fetchone()[0]

    def find(self, limit: int = -1, **wanted) -> list:
        """符合条件的最新 limit 条，按时间从早到晚。limit 为 -1 表示全部。"""
        where, values = self._where(**wanted)
        rows = self._db.execute(f"SELECT * FROM messages{where} ORDER BY at DESC, rowid DESC LIMIT ?", (*values, limit))
        return rows.fetchall()[::-1]

    @staticmethod
    def _where(words=(), room=None, since=None, until=None) -> tuple:
        """words 里的每个词都要出现在原文、译文或名字里。"""
        parts, values = [], []
        for word in words:
            for special in "\\%_":
                word = word.replace(special, "\\" + special)
            parts.append("(text || char(10) || COALESCE(translation, '') || char(10) || name) LIKE ? ESCAPE '\\'")
            values.append(f"%{word}%")
        for condition, value in (("room = ?", room), ("at >= ?", since), ("at < ?", until)):
            if value is not None:
                parts.append(condition)
                values.append(value)
        return (" WHERE " + " AND ".join(parts) if parts else ""), values


def write_text(path: str, rows: list, day_title) -> None:
    """导出成方便阅读的文本，按天和房间分段。day_title(时间, 房间) 返回每段的标题。"""
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as out:
        last = None
        for row in rows:
            at = datetime.fromtimestamp(row["at"])
            title = day_title(at, row["room"])
            if title != last:
                out.write(("\n" if last else "") + f"==== {title} ====\n\n")
                last = title
            out.write(f"[{at:%H:%M:%S}] {row['name']}\n  {row['text']}\n")
            if row["translation"]:
                out.write(f"  {row['translation']}\n")


def write_table(path: str, rows: list, header: list) -> None:
    """导出成 Excel 能直接打开的 CSV。"""
    def cell(value) -> str:
        value = value or ""
        return "'" + value if value[:1] in ("=", "+", "-", "@") else value  # 免得 Excel 当成公式执行

    with open(path, "w", encoding="utf-8-sig", newline="") as out:
        table = csv.writer(out)
        table.writerow(header)
        for row in rows:
            table.writerow([f"{datetime.fromtimestamp(row['at']):%Y-%m-%d %H:%M:%S}",
                            *(cell(row[name]) for name in ("room", "name", "text", "translation"))])
