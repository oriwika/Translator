"""聊天记录页：搜索、按房间和时间筛选、导出。"""
import os
import sqlite3
import tkinter as tk
from datetime import datetime, time, timedelta
from tkinter import filedialog

import customtkinter as ctk

import records
import ui

PAGE = 300  # 一次显示多少条
PERIODS = {"any_time": None, "today": 1, "days_7": 7, "days_30": 30}


class HistoryPage(ctk.CTkFrame):
    def __init__(self, parent, lang: str, t, store: records.Records, room, on_close):
        """t 是取界面文字的函数，room 是一开始只看的房间，None 表示全部。"""
        super().__init__(parent, fg_color=ui.BG, corner_radius=0)
        self._lang, self._t, self._store = lang, t, store
        self._limit = PAGE
        self._day = None  # 从搜索结果跳到某一天时，只看这一天
        self._rows = []
        self._timer = None

        ctk.CTkLabel(self, text=t("history"), font=ui.font(lang, 20, True), text_color=ui.TEXT, anchor="w").pack(
            fill="x", padx=28, pady=(18, 10))
        self._search = ui.entry(self, lang, placeholder_text=t("search"))
        self._search.configure(corner_radius=20)
        self._search.pack(fill="x", padx=20)
        self._search.bind("<KeyRelease>", self._typed)

        filters = ctk.CTkFrame(self, fg_color="transparent")
        filters.pack(fill="x", padx=20, pady=10)
        rooms = store.rooms()
        self._rooms = {t("all_rooms"): None, **{f"{t('room')} {name}": name for name in rooms}}
        self._periods = {t(name): days for name, days in PERIODS.items()}
        self._room = ui.menu(filters, list(self._rooms), lang, width=190, command=self._filtered)
        self._room.set(f"{t('room')} {room}" if room in rooms else t("all_rooms"))
        self._room.pack(side="left")
        self._period = ui.menu(filters, list(self._periods), lang, width=150, command=self._period_chosen)
        self._period.pack(side="left", padx=8)

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=20, pady=16)
        ui.button(bottom, t("done"), on_close, lang, primary=True, width=110).pack(side="right")
        ui.button(bottom, t("export"), self._export, lang, width=110).pack(side="left")
        self._status = ctk.CTkLabel(bottom, text="", font=ui.font(lang, 12), text_color=ui.MUTED)
        self._status.pack(side="left", padx=12)

        card = ctk.CTkFrame(self, fg_color=ui.PANEL, corner_radius=16)
        card.pack(fill="both", expand=True, padx=20)
        bar = ctk.CTkScrollbar(card, button_color=ui.LINE, button_hover_color=ui.MUTED, fg_color="transparent")
        bar.pack(side="right", fill="y", padx=(0, 4), pady=10)
        self._text = self._make_text(card)
        self._text.configure(yscrollcommand=bar.set)
        self._text.pack(side="left", fill="both", expand=True, padx=(16, 4), pady=12)
        bar.configure(command=self._text.yview)
        self._reload()

    def _make_text(self, parent) -> tk.Text:
        scale, family = ui.scaling(parent), ui.FAMILY[self._lang]

        def px(value: float) -> int:
            return round(value * scale)

        text = tk.Text(parent, wrap="word", bd=0, highlightthickness=0, bg=ui.PANEL, fg=ui.TEXT, cursor="arrow", width=10,
                       height=5, selectbackground="#b8d7ff", selectforeground=ui.TEXT, font=(family, -px(15)))
        text.tag_configure("day", font=(family, -px(12), "bold"), foreground=ui.MUTED, spacing1=px(14), spacing3=px(4))
        text.tag_configure("mine", font=(family, -px(12), "bold"), foreground=ui.ACCENT, spacing1=px(8))
        text.tag_configure("theirs", font=(family, -px(12), "bold"), foreground="#b8501a", spacing1=px(8))
        text.tag_configure("time", font=(family, -px(12)), foreground=ui.MUTED)
        text.tag_configure("small", font=(family, -px(13)), foreground=ui.MUTED)
        text.tag_configure("bad", font=(family, -px(13)), foreground=ui.BAD)
        text.tag_configure("empty", foreground=ui.MUTED, justify="center", spacing1=px(60))
        text.tag_configure("older", foreground=ui.ACCENT, justify="center", font=(family, -px(13)))
        text.tag_configure("found", background="#e8f2ff")
        text.tag_configure("hit", background="#ffe58a")
        text.tag_raise("sel")
        text.tag_bind("older", "<ButtonRelease-1>", lambda _event: self._older())
        text.bind("<ButtonRelease-1>", self._clicked, add="+")
        # 可以选中和复制，但不能改
        text.bind("<Key>", lambda event: None if event.state & 0x4 and event.keysym.lower() in ("c", "a") else "break")
        text.bind("<<Cut>>", lambda _event: "break")
        text.bind("<<Paste>>", lambda _event: "break")
        return text

    # ---- 查询 ----
    def _words(self) -> list:
        return self._search.get().split()

    def _wanted(self) -> dict:
        since = until = None
        if self._day:
            since, until = (datetime.combine(self._day + timedelta(days=n), time()).timestamp() for n in (0, 1))
        elif days := self._periods[self._period.get()]:
            since = datetime.combine(datetime.now().date() - timedelta(days=days - 1), time()).timestamp()
        return dict(words=self._words(), room=self._rooms[self._room.get()], since=since, until=until)

    def _typed(self, _event) -> None:
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(200, self._filtered)

    def _period_chosen(self, _value) -> None:
        self._day = None
        self._filtered()

    def _filtered(self, _value=None) -> None:
        self._timer = None
        self._limit = PAGE
        self._reload()

    def _older(self) -> None:
        first = self._rows[0]["cid"]
        self._limit += PAGE
        self._reload(first)

    def _clicked(self, event) -> None:
        """点搜索结果：跳到那一天，看前后说了什么。"""
        if not self._words() or self._text.tag_ranges("sel"):
            return
        index = self._text.index(f"@{event.x},{event.y}")
        for tag in self._text.tag_names(index):
            if tag.startswith("row"):
                row = self._rows[int(tag[3:])]
                self._day = datetime.fromtimestamp(row["at"]).date()
                self._limit = -1
                self._search.delete(0, "end")
                self._room.set(f"{self._t('room')} {row['room']}")
                self._period.set(f"{self._day:%Y-%m-%d}")
                self._reload(row["cid"], mark=True)
                return

    def _reload(self, focus=None, mark: bool = False) -> None:
        """重新查询并显示。focus 是要滚动到的消息的 cid，不给就到最新一条。"""
        wanted = self._wanted()
        try:
            total, self._rows = self._store.count(**wanted), self._store.find(self._limit, **wanted)
        except sqlite3.Error as exc:
            self._status.configure(text=self._t("history_failed", error=exc))
            return
        self._status.configure(text=self._t("history_count", count=total))
        text = self._text
        text.configure(cursor="hand2" if wanted["words"] else "arrow")
        text.delete("1.0", "end")
        if not self._rows:
            text.insert("end", self._t("not_found" if wanted["words"] else "nothing"), "empty")
        if total > len(self._rows):
            text.insert("end", self._t("older") + "\n", "older")
        last = None
        for number, row in enumerate(self._rows):
            at, tag = datetime.fromtimestamp(row["at"]), f"row{number}"
            title = self._day_title(at, row["room"])
            if title != last:
                text.insert("end", title + "\n", "day")
                last = title
            if row["cid"] == focus:
                text.mark_set("focus", "end-1c")
                text.mark_gravity("focus", "left")
            found = ("found",) if mark and row["cid"] == focus else ()
            big, small = row["text"], row["translation"]
            if row["lang"] != self._lang and small:
                big, small = small, big
            text.insert("end", row["name"], ("mine" if row["mine"] else "theirs", tag, *found),
                        f"  {at:%H:%M}\n", ("time", tag, *found), big + "\n", (tag, *found))
            if small:
                text.insert("end", small + "\n", ("small", tag, *found))
            elif row["error"]:
                text.insert("end", self._t("error_" + row["error"]) + "\n", ("bad", tag, *found))
        self._highlight(wanted["words"])
        if focus:
            text.yview("focus")
            text.yview_scroll(-3, "units")
        else:
            text.see("end")

    def _highlight(self, words: list) -> None:
        length = tk.IntVar(self)
        for word in words:
            at = "1.0"
            while at := self._text.search(word, at, "end", nocase=True, count=length):
                end = f"{at}+{length.get()}c"
                self._text.tag_add("hit", at, end)
                at = end

    def _day_title(self, at: datetime, room: str) -> str:
        weekday = self._t("weekdays")[at.weekday()]
        return self._t("day_title", year=at.year, month=at.month, day=at.day, weekday=weekday, room=room)

    # ---- 导出 ----
    def _export(self) -> None:
        """导出现在筛选出来的全部记录，不只是显示出来的那些。"""
        folder = os.getcwd()
        try:
            path = filedialog.asksaveasfilename(
                parent=self, title=self._t("export"), defaultextension=".txt",
                initialfile=f"{self._t('history')} {datetime.now():%Y-%m-%d}",
                filetypes=[(self._t("export_text"), "*.txt"), (self._t("export_table"), "*.csv")])
        finally:
            os.chdir(folder)  # 系统的保存对话框可能会改当前目录
        if not path:
            return
        try:
            rows = self._store.find(**self._wanted())
            if path.lower().endswith(".csv"):
                records.write_table(path, rows, self._t("export_header").split("|"))
            else:
                records.write_text(path, rows, self._day_title)
        except (OSError, sqlite3.Error) as exc:
            self._status.configure(text=self._t("export_failed", error=exc))
            return
        self._status.configure(text=self._t("exported", count=len(rows)))
