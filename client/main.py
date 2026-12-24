"""语音翻译聊天室客户端：主窗口，负责把麦克风、服务器和悬浮窗连起来。"""
import json
import os
import queue
import shutil
import sqlite3
import threading
import time
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import sounddevice as sd
from PIL import Image, ImageTk

import art
import history
import keys
import room
import speech
import ui
import vrchat
import windows
from overlay import DEFAULTS, LIMITS, Overlay
from records import Records
from strings import TEXT, system_language
from version import VERSION

DATA = Path(__file__).resolve().parent.parent / "data"  # 所有数据都留在程序自己的文件夹里
CONFIG = Path("room.json")
VAD = "silero_vad.onnx"
PREVIEW_SECONDS = 5  # 改悬浮窗设置时，示例显示多久
CHATBOX_SECONDS = 20  # 断线后补发的旧消息超过这么久，就不再发到 VRChat
DRAFT_SHOWN = 120  # 悬浮窗里最多显示没发送的话的最后多少字
LANGUAGES = {"中文": "zh", "日本語": "ja"}


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def microphones() -> dict:
    """默认声音接口下的麦克风：名称 -> 设备编号。"""
    try:
        host = sd.default.hostapi
        return {d["name"]: i for i, d in enumerate(sd.query_devices())
                if d["max_input_channels"] and d["hostapi"] == host}
    except sd.PortAudioError:
        return {}


class App:
    def __init__(self, root: ctk.CTk):
        self.root = root
        self.config = load_config()
        self.lang = self.config.get("lang", system_language())
        self.events = queue.Queue()  # 后台线程只通过它更新界面
        self.client = self.stream = self.listener = self.recognizer = None
        self.recognizer_lang = None
        self.mic_wanted = False
        self.hold_to_talk = self.config.get("hold_to_talk", True)
        self.manual_send = self.config.get("manual_send", False)  # 说的话先积累，按快捷键才发送
        self.timing = {**speech.TIMING, **self.config.get("timing", {})}
        self.vrchat = {**vrchat.DEFAULT, **self.config.get("vrchat", {})}
        self.chatbox = vrchat.Chatbox(self.vrchat["address"])
        self.said_at = {}  # 等译文的自己的消息：cid -> 说的时间，译文到了才发到 VRChat
        self.keys = {**keys.DEFAULT, **self.config.get("keys", {})}
        self.talking = False
        self.voice = "idle"  # speech.Listener 报告的状态
        self.release_timer = self.timing_timer = None
        self.mouse_held = set()  # 按着还没松开的鼠标快捷键
        self.draft_parts = []  # 输入框里由说话积累起来的每一句
        self.send_waiting = False  # 等正在说的这句识别完就发送
        self.recording = None  # 设置页里正在录入的按键：(名称, Recorder)
        self.page = None  # 盖在上面的设置页或聊天记录页
        self.settings = None  # 设置页开着时和 page 相同
        self.mine = set()  # 自己发出的消息的 cid
        self.messages = {}  # 编号 -> 消息
        self.unsent = {}  # cid -> 文字
        self.mics = microphones()
        self.records = self._open_records()
        self.overlay = Overlay(root, self.lang, self.config.get("overlay", {}), lambda value: self._save(overlay=value))
        self.frame = None
        self.frame_count = 0
        self._show_join()
        self.hotkeys = windows.Hotkeys(lambda name: self.events.put(("hotkey", name)),
                                       lambda name: self.events.put(("hotkey_failed", name)))
        self._apply_keys()
        root.protocol("WM_DELETE_WINDOW", self._quit)
        root.after(50, self._pump)

    @staticmethod
    def _open_records():
        try:
            return Records(Path("history.db"))
        except sqlite3.Error:
            return None  # 存不了记录也不影响聊天

    def t(self, name: str, **values) -> str:
        return TEXT[self.lang][name].format(**values)

    def _save(self, **values) -> None:
        self.config.update(values)
        try:
            CONFIG.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), "utf-8")
        except OSError:
            pass  # 存不了只是下次要重填

    def _new_frame(self) -> ctk.CTkFrame:
        if self.frame:
            self.frame.destroy()
        self.root.title(self.t("title"))
        self.frame_count += 1
        self.frame = ctk.CTkFrame(self.root, fg_color=ui.BG, corner_radius=0)
        self.frame.pack(fill="both", expand=True)
        return self.frame

    def _label(self, parent, size: int, color: str = ui.MUTED, bold: bool = False, **options) -> ctk.CTkLabel:
        return ctk.CTkLabel(parent, font=ui.font(self.lang, size, bold), text_color=color, justify="left",
                            anchor="w", **options)

    # ---- 进房间之前 ----
    def _show_join(self, status: str = "") -> None:
        """毛玻璃卡片浮在光晕上。文字和按钮直接画在画布上，光晕才能透过来。"""
        scene = ui.Aurora(self._new_frame(), energy=0.9)
        scene.pack(fill="both", expand=True)
        scale, family = ui.scaling(self.root), ui.FAMILY[self.lang]
        white = (255, 255, 255, 255)
        pictures = scene.pictures = []  # 要留着引用，否则图片会消失

        def px(value: float) -> int:
            return round(value * scale)

        def picture(x: int, y: int, image: Image.Image, **options) -> int:
            pictures.append(ImageTk.PhotoImage(image, master=scene))
            return scene.create_image(x, y, anchor="nw", image=pictures[-1], tags="card", **options)

        def plate(x: float, y: float, width: float, height: float, radius: float, top: tuple, bottom: tuple,
                  edge: int = 0, blur: float = 0, shadow: int = 0) -> int:
            image, margin = art.plate((px(width), px(height)), px(radius), top, bottom, edge, px(blur), shadow)
            return picture(px(x) - margin, px(y) - margin, image)

        def write(x: float, y: float, text: str, size: int, color: str = ui.TEXT, weight: str = "normal", **options) -> int:
            return scene.create_text(px(x), px(y), text=text, fill=color, font=(family, -px(size), weight),
                                     tags="card", **{"anchor": "w", **options})

        width, height, left, inner = 420, 612, 30, 360
        plate(0, 0, width, height, 28, (255, 255, 255, 178), (255, 255, 255, 96), 255, 20, 60)
        icon = Image.open(Path(__file__).resolve().with_name("icon.ico")).convert("RGBA")
        picture(px(left), px(28), icon.resize((px(44), px(44)), Image.LANCZOS))
        write(left + 58, 50, self.t("title"), 22, weight="bold")

        link = write(width - left, 50, self.t("history"), 13, ui.ACCENT, anchor="e")
        scene.tag_bind(link, "<Button-1>", lambda _event: self._show_history())
        scene.tag_bind(link, "<Enter>", lambda _event: scene.configure(cursor="hand2"))
        scene.tag_bind(link, "<Leave>", lambda _event: scene.configure(cursor=""))

        write(left, 100, self.t("language"), 13)
        plate(left, 114, inner, 38, 12, (60, 60, 80, 30), (60, 60, 80, 30))
        for index, (name, code) in enumerate(LANGUAGES.items()):
            half = inner / 2
            chosen = code == self.lang
            hit = plate(left + index * half + 3, 117, half - 6, 32, 9.5, *([white] * 2 if chosen else [(0, 0, 0, 0)] * 2),
                        blur=2 if chosen else 0, shadow=50)
            label = write(left + (index + 0.5) * half, 133, name, 14, anchor="center")
            for item in (hit, label):
                scene.tag_bind(item, "<Button-1>", lambda _event, code=code: self._switch_language(code))

        def field(y: float, name: str, widget) -> None:
            write(left, y, self.t(name), 13)
            plate(left, y + 14, inner, 42, 13, white, white, blur=2, shadow=30)
            ring, _ = art.plate((px(inner), px(42)), px(13), *[(*art.rgb(ui.ACCENT), 255)] * 2)
            middle, _ = art.plate((px(inner) - 2 * px(2), px(42) - 2 * px(2)), px(11), white, white)
            ring.alpha_composite(middle, (px(2), px(2)))
            focus = picture(px(left), px(y + 14), ring, state="hidden")
            widget.bind("<FocusIn>", lambda _event: scene.itemconfigure(focus, state="normal"))
            widget.bind("<FocusOut>", lambda _event: scene.itemconfigure(focus, state="hidden"))
            scene.create_window(px(left + inner / 2), px(y + 35), window=widget, tags="card")

        self.fields = {}
        for index, name in enumerate(("code", "room", "name")):
            entry = self.fields[name] = ui.entry(scene, self.lang, width=inner - 16, show="•" if name == "code" else "")
            entry.configure(height=30, corner_radius=0, border_width=0, bg_color=ui.PANEL)
            entry.insert(0, self.config.get(name, ""))
            entry.bind("<Return>", lambda _event: self._join())
            field(174 + index * 78, name, entry)

        default = self.t("default_mic")
        self.mic = ui.menu(scene, [default, *self.mics], self.lang, width=inner - 16, height=30, corner_radius=0,
                           bg_color=ui.PANEL)
        saved = self.config.get("mic")
        self.mic.set(saved if saved in self.mics else default)
        field(408, "mic", self.mic)

        ui.Pill(scene, (px(left), px(490), px(inner), px(44)), self.t("join"), self._join, self.lang, True, "card")
        self.status = tk.StringVar(value=status)
        message = write(left, 546, status, 13, ui.BAD, anchor="nw", width=px(inner))
        self.status.trace_add("write", lambda *_: scene.itemconfigure(message, text=self.status.get()))
        self._float(scene, px(width), px(height), px(46))

    def _switch_language(self, lang: str) -> None:
        if lang != self.lang:
            typed = {name: entry.get() for name, entry in self.fields.items()}
            self.lang = self.overlay.lang = lang
            self._save(lang=lang, **typed)
            self._show_join()

    def _float(self, scene: ui.Aurora, width: int, height: int, rise: int) -> None:
        """让标签为 card 的东西一起保持居中，刚打开程序时从下方浮上来。"""
        x = y = offset = 0

        def place(_event=None) -> None:
            nonlocal x, y
            new_x, new_y = (scene.winfo_width() - width) // 2, (scene.winfo_height() - height) // 2 + offset
            scene.move("card", new_x - x, new_y - y)
            x, y = new_x, new_y

        def step(amount: float) -> None:
            nonlocal offset
            offset = round(rise * (1 - amount))
            place()

        scene.bind("<Configure>", place)
        # 只在刚打开时浮现，切换语言时不重复
        ui.animate(scene, 520 if self.frame_count == 1 else 1, step)

    def _join(self) -> None:
        values = {name: entry.get().strip() for name, entry in self.fields.items()}
        if not all(values.values()):
            self.status.set(self.t("fill"))
            return
        try:
            self.client = room.RoomClient(values["code"], values["room"], values["name"], self.lang,
                                          lambda client, name, data: self.events.put((name, data, client)))
        except ValueError:
            self.status.set(self.t("bad_code"))
            return
        self._save(mic=self.mic.get(), **values)
        self.device = self.mics.get(self.mic.get())
        self.messages, self.unsent = {}, {}
        self._show_room()
        self._set_mic(True)

    # ---- 房间 ----
    def _show_room(self) -> None:
        frame = self._new_frame()
        scale = ui.scaling(self.root)
        top = round(80 * scale)
        self.header = header = ui.Aurora(frame, energy=0.5, behind=lambda size: self.chat.picture(size), height=top)
        family = ui.FAMILY[self.lang]
        header.create_text(18 * scale, 28 * scale, anchor="w", fill=ui.TEXT, font=(family, -round(19 * scale), "bold"),
                           text=f"{self.t('room')} {self.config['room']}")
        self.people_text = header.create_text(18 * scale, 54 * scale, anchor="w", fill="#46464c",
                                              font=(family, -round(13 * scale)))
        self._set_people(self.t("connecting"))
        size = round(74 * scale), round(36 * scale)
        for index, (name, command) in enumerate((
                ("leave", self._leave), ("settings", self._show_settings), ("history_short", self._show_history))):
            pill = ui.Pill(header, (-(index + 1) * (size[0] + round(10 * scale)), (top - size[1]) // 2, *size),
                           self.t(name), command, self.lang)
            header.addtag_withtag("right", pill.tag)
        self.header_width = 0
        header.bind("<Configure>", self._header_resized)

        self.status = tk.StringVar()
        self.hint = self._label(frame, 12, wraplength=490)
        self.hint.pack(side="bottom", fill="x", padx=18, pady=(0, 12))
        tools = ctk.CTkFrame(frame, fg_color="transparent")
        tools.pack(side="bottom", fill="x", padx=16, pady=(0, 8))
        self.mic_button = ui.button(tools, "", lambda: self._set_mic(not self.mic_wanted), self.lang, width=170)
        self.mic_button.pack(side="left")
        self.move_button = ui.button(tools, self.t("overlay_move"), self._toggle_moving, self.lang, width=110)
        self.move_button.pack(side="right")
        self.show_overlay = tk.BooleanVar(value=self.overlay.visible)
        ui.Switch(tools, self.t("overlay_show"), self.show_overlay, self.lang,
                  lambda: self.overlay.set_visible(self.show_overlay.get())).pack(side="right", padx=14)

        typing = ctk.CTkFrame(frame, fg_color="transparent")
        typing.pack(side="bottom", fill="x", padx=16, pady=10)
        entry = self.entry = ui.entry(typing, self.lang, placeholder_text=self.t("type_here"))
        entry.configure(corner_radius=20)

        entry.bind("<Return>", lambda _event: self._send_entry())
        entry.bind("<KeyRelease>", lambda _event: self._draw_draft())
        ui.button(typing, "↑", self._send_entry, self.lang, primary=True, width=40, height=40, corner_radius=20).pack(
            side="right", padx=(8, 0))
        entry.pack(side="left", fill="x", expand=True)
        self._label(frame, 13, ui.WAIT, height=20, textvariable=self.status, wraplength=480).pack(
            side="bottom", fill="x", padx=18, pady=(6, 0))

        self.chat = ui.Chat(frame, self.lang, self._copy, top, header.refresh)
        self.chat.pack(fill="both", expand=True)
        # 标题栏盖在聊天内容上面，内容滚到它后面时会透出来
        header.place(x=0, y=0, relwidth=1)
        tk.Misc.lift(header)
        self._draw_mic()

    def _header_resized(self, event) -> None:
        """右边的按钮跟着窗口宽度走。"""
        self.header.move("right", event.width - self.header_width, 0)
        self.header_width = event.width

    # ---- 盖在上面的页面 ----
    def _open_page(self, page) -> None:
        self.page = page
        ui.animate(page, 260, lambda t: page.place(relx=1 - t, rely=0, relwidth=1, relheight=1))

    def _close_page(self) -> None:
        self.recording = self.settings = None
        if self.page:
            page, self.page = self.page, None

            def slide(amount: float) -> None:
                page.place(relx=amount, rely=0, relwidth=1, relheight=1)
                if amount == 1:
                    page.after_idle(page.destroy)

            ui.animate(page, 220, slide)

    def _show_history(self) -> None:
        self._close_page()
        if self.records:
            self._open_page(history.HistoryPage(self.frame, self.lang, self.t, self.records,
                                                self.config["room"] if self.client else None, self._close_page))
        else:
            self.status.set(self.t("history_failed", error="history.db"))

    # ---- 设置 ----
    def _show_settings(self) -> None:
        """改动立刻生效。"""
        self._close_page()
        page = self.settings = ctk.CTkFrame(self.frame, fg_color=ui.BG, corner_radius=0)
        self._label(page, 20, ui.TEXT, True, text=self.t("settings")).pack(fill="x", padx=28, pady=(18, 10))
        bottom = ctk.CTkFrame(page, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=28, pady=16)
        ui.button(bottom, self.t("done"), self._close_page, self.lang, primary=True, width=110).pack(side="right")
        ui.button(bottom, self.t("keys_reset"), self._reset_keys, self.lang, width=170).pack(side="left")
        body = ui.scroll_page(page)
        body.pack(fill="both", expand=True, padx=(18, 8))

        for title, yes, no, now, change in (
                ("talk_mode", "hold", "always", self.hold_to_talk, self._set_hold_to_talk),
                ("send_mode", "send_auto", "send_manual", not self.manual_send,
                 lambda auto: self._set_manual_send(not auto))):
            names = {self.t(yes): True, self.t(no): False}
            self._label(body, 13, text=self.t(title)).pack(fill="x")
            mode = ui.choice(body, list(names), self.lang, lambda name, names=names, change=change: change(names[name]))
            mode.set(self.t(yes if now else no))
            mode.pack(fill="x", pady=(2, 14))
        self._label(body, 12, text=self.t("send_help"), wraplength=440).pack(fill="x", pady=(0, 10))
        for name, limits in speech.TIMING_LIMITS.items():
            self._slider(body, name, limits, self.timing[name], self._change_timing)
            self._label(body, 12, text=self.t(name + "_help"), wraplength=440).pack(fill="x", pady=(0, 10))

        fillers = tk.BooleanVar(value=self.config.get("drop_fillers", True))
        ui.Switch(body, self.t("drop_fillers"), fillers, self.lang,
                  lambda: self._save(drop_fillers=fillers.get())).pack(fill="x")
        self._label(body, 12, text=self.t("drop_fillers_help"), wraplength=440).pack(fill="x", pady=(0, 14))

        self._label(body, 13, text=self.t("overlay_show")).pack(fill="x")
        sliders = {name: self._slider(body, name, limits, self.overlay.settings[name], self._change_overlay)
                   for name, limits in LIMITS.items()}
        for name in ("one_language", "hide_mine"):
            value = tk.BooleanVar(value=self.overlay.settings[name])
            ui.Switch(body, self.t(name), value, self.lang,
                      lambda name=name, value=value: self._change_overlay(**{name: value.get()})).pack(fill="x", pady=4)

        def reset_overlay() -> None:
            """大小、深浅、停留时间和位置回到默认，两个开关不变。"""
            self._change_overlay(**{name: DEFAULTS[name] for name in ("x", "bottom", *LIMITS)})
            for name, show in sliders.items():
                show(DEFAULTS[name])

        ui.button(body, self.t("overlay_reset"), reset_overlay, self.lang).pack(anchor="w", pady=(8, 4))

        self._vrchat_settings(body)

        self._label(body, 13, text=self.t("keys")).pack(fill="x", pady=(10, 0))
        self.key_buttons = {}
        for name in keys.DEFAULT:
            row = ctk.CTkFrame(body, fg_color=ui.PANEL, corner_radius=12)
            row.pack(fill="x", pady=3)
            self._label(row, 14, ui.TEXT, text=self.t("key_" + name)).pack(side="left", padx=14, pady=8)
            self.key_buttons[name] = ui.button(row, "", lambda name=name: self._record(name), self.lang, width=190)
            self.key_buttons[name].pack(side="right", padx=8, pady=8)
        self.key_message = tk.StringVar(value=self.t("keys_help"))
        self._label(body, 12, textvariable=self.key_message, wraplength=440).pack(fill="x", pady=(6, 10))
        self._label(body, 12, text=f"Translator {VERSION}").pack(fill="x", pady=(6, 10))
        self._draw_keys()
        self._open_page(page)

    def _vrchat_settings(self, parent) -> None:
        self._label(parent, 13, text="VRChat").pack(fill="x", pady=(10, 4))
        on = tk.BooleanVar(value=self.vrchat["on"])

        def switched() -> None:
            self.vrchat["on"] = on.get()
            self._save(vrchat=self.vrchat)
            if not on.get():
                self.chatbox.clear()

        ui.Switch(parent, self.t("vrchat_on"), on, self.lang, switched).pack(fill="x")
        self._label(parent, 12, text=self.t("vrchat_help"), wraplength=440).pack(fill="x", pady=(0, 6))
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x")
        self._label(row, 14, ui.TEXT, text=self.t("vrchat_address")).pack(side="left")
        address = ui.entry(row, self.lang, width=170)
        address.insert(0, self.vrchat["address"])
        address.pack(side="left", padx=10)
        message = self._label(parent, 12, text="", wraplength=440)

        def changed(_event=None) -> bool:
            try:
                self.chatbox.target = vrchat.parse_address(address.get())
            except ValueError:
                message.configure(text=self.t("vrchat_bad_address"), text_color=ui.BAD)
                return False
            self.vrchat["address"] = address.get().strip()
            self._save(vrchat=self.vrchat)
            message.configure(text="")
            return True

        def test() -> None:
            if changed():
                self.chatbox.say(self.t("vrchat_sample"), self.t("vrchat_sample_t"))
                message.configure(text=self.t("vrchat_tested"), text_color=ui.MUTED)

        address.bind("<KeyRelease>", changed)
        ui.button(row, self.t("vrchat_test"), test, self.lang, width=110).pack(side="left")
        message.pack(fill="x", pady=(4, 0))

    def _slider(self, parent, name: str, limits: tuple, value: float, change):
        """一行带数值的滑块，拖动时调用 change(名称=数值)。返回一个函数，用来改滑块显示的值。"""
        text = tk.StringVar()

        def write(value: float) -> None:
            text.set(self.t(name, percent=round(value * 100), seconds=f"{value:g}"))

        def moved(value: float) -> None:
            # 范围大的（几十秒）按整数走，小的按 0.05 走
            value = round(value) if limits[1] > 10 else round(round(value * 20) / 20, 2)
            write(value)
            change(**{name: value})

        self._label(parent, 14, ui.TEXT, textvariable=text).pack(fill="x", pady=(4, 0))
        slider = ui.slider(parent, *limits, moved)
        slider.pack(fill="x", pady=(2, 8))

        def show(value: float) -> None:
            slider.set(value)
            write(value)

        show(value)
        return show

    def _change_overlay(self, **values) -> None:
        """改悬浮窗设置，同时用示例预览一下。"""
        self.overlay.change(**values)
        self.overlay.review(list(enumerate(self._sample(), -2)), PREVIEW_SECONDS)

    def _set_hold_to_talk(self, hold: bool) -> None:
        self.hold_to_talk = hold
        self._save(hold_to_talk=hold)
        self._restart_mic()

    def _set_manual_send(self, manual: bool) -> None:
        self.manual_send = manual
        self.send_waiting = False
        self._save(manual_send=manual)
        self._apply_keys()
        self._draw_mic()
        self._draw_draft()

    def _change_timing(self, **values) -> None:
        self.timing.update(values)
        self._save(timing=self.timing)
        if self.timing_timer:
            self.root.after_cancel(self.timing_timer)
        self.timing_timer = self.root.after(400, self._restart_mic)  # 等滑块停下来

    def _restart_mic(self) -> None:
        """让新的说话设置生效。"""
        self.timing_timer = None
        if self.stream:
            self._close_mic()
            self._open_mic()
        if self.client:
            self._draw_mic()

    def _record(self, name: str) -> None:
        self.recording = name, keys.Recorder(single=name == "talk")
        self.key_message.set(self.t("press_key"))
        self._draw_keys()

    def _recorded(self, name: str, combo: list) -> None:
        """combo 为空表示取消。"""
        self.recording = None
        message = self.t("keys_help")
        if combo and name != "talk" and not keys.allowed(combo):
            message = self.t("key_needs_modifier")
        elif combo and any(combo == other for key, other in self.keys.items() if key != name):
            message = self.t("key_taken")
        elif combo:
            self.keys[name] = combo
            self._apply_keys()
        self.key_message.set(message)
        self._draw_keys()

    def _reset_keys(self) -> None:
        self.recording = None
        self.keys = dict(keys.DEFAULT)
        self._apply_keys()
        self.key_message.set(self.t("keys_help"))
        self._draw_keys()

    def _apply_keys(self) -> None:
        self._save(keys=self.keys)
        used = {name: combo for name, combo in self.keys.items()
                if name != "talk" and (self.manual_send or name not in keys.MANUAL_ONLY)}
        self.mouse_keys = {name: combo[0] for name, combo in used.items() if keys.is_mouse(combo[0])}
        self.mouse_held = set(self.mouse_keys.values())  # 刚录入的键多半还按着，松开以后才算
        self.hotkeys.set({name: combo for name, combo in used.items() if name not in self.mouse_keys})

    def _key(self, name: str) -> str:
        return keys.describe(self.keys[name], self.lang)

    def _draw_keys(self) -> None:
        for name, button in self.key_buttons.items() if self.settings else ():
            waiting = self.recording and self.recording[0] == name
            button.configure(text=self.t("press_key_short") if waiting else self._key(name),
                             text_color=ui.WAIT if waiting else ui.TEXT)
        self._draw_mic()

    def _set_people(self, text: str) -> None:
        self.people = text
        self.header.itemconfigure(self.people_text, text=text)

    def _copy(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status.set(self.t("copied"))

    def _leave(self, status: str = "") -> None:
        self._close_page()
        self._set_mic(False)
        if self.overlay.moving:
            self.overlay.set_moving(False)
        self.overlay.clear()
        self.send_waiting = False
        self.draft_parts.clear()
        self.said_at.clear()
        self.chatbox.clear()
        self.client.close()
        self.client = None
        self._show_join(status)

    def _quit(self) -> None:
        self._close_mic()
        self.chatbox.clear()
        if self.client:
            self.client.close()
        if self.records:
            self.records.close()
        self.root.destroy()

    def _say(self, text: str) -> None:
        for part in room.split_text(text):
            cid = self.client.say(part)
            self.mine.add(cid)
            self.unsent[cid] = part
            self.said_at[cid] = time.monotonic()
            self._show_unsent(cid)

    # ---- 输入框和积累着还没发送的话 ----
    def _send_entry(self) -> None:
        text = self.entry.get().strip()
        self._clear_entry()
        if text:
            self._say(text)

    def _clear_entry(self) -> None:
        self.entry.delete(0, "end")
        self.draft_parts.clear()
        self.send_waiting = False
        self._draw_draft()

    def _add_draft(self, text: str) -> None:
        before = self.entry.get()
        part = speech.join_sentences(before, text, self.lang)[len(before):]
        self.entry.insert("end", part)
        self.entry.xview_moveto(1)
        self.draft_parts.append(part)
        self._draw_draft()

    def _send_draft(self) -> None:
        """正在说或正在识别时，等这一句出来再一起发送。"""
        if self.talking or self.voice != "idle":
            self.send_waiting = True
            self._draw_draft()
        elif self.entry.get().strip():
            self._send_entry()
        else:
            self.send_waiting = False
            self.overlay.notice(self.t("draft_empty"))

    def _undo_draft(self) -> None:
        """撤掉最后说的一句。手动改过的内容分不出句子，就整个清空。"""
        text = self.entry.get()
        part = self.draft_parts.pop() if self.draft_parts else ""
        if part and text.endswith(part):
            self.entry.delete(len(text) - len(part), "end")
            self.send_waiting = False
            self._draw_draft()
        else:
            self._clear_entry()

    def _draw_draft(self) -> None:
        """在悬浮窗里显示还没发送的话。"""
        text = self.entry.get().strip() if self.manual_send else ""
        if len(text) > DRAFT_SHOWN:
            text = "…" + text[-DRAFT_SHOWN:]
        title = self.t("draft_waiting") if self.send_waiting else self.t("draft", key=self._key("send"))
        self.overlay.draft(title, text)

    def _show_unsent(self, cid: str) -> None:
        self.chat.show(cid, True, self.config["name"], self.unsent[cid], self.t("unsent"))

    def _is_mine(self, message: dict) -> bool:
        # 上次进房间时说的话没有 cid 记录，按名字和语言认
        return message["cid"] in self.mine or (message["name"], message["lang"]) == (self.config["name"], self.lang)

    def _show_message(self, message: dict, animated: bool = True) -> None:
        """在聊天列表里显示一条服务器确认过的消息。"""
        self.unsent.pop(message["cid"], None)
        translation = message["translation"] or ""  # 空的表示还在翻译
        # 自己看得懂的那种语言总是大字、放在前面
        if message["lang"] == self.lang:
            big, small = message["text"], translation
        else:
            big, small = translation, message["text"]
        failed = self.t("error_" + message["error"]) if message.get("error") else ""
        if failed and message["lang"] != self.lang:
            big = message["text"]  # 没有译文，至少让原文清楚一点
        self.chat.show(message["cid"], self._is_mine(message), message["name"], big, small, failed,
                       animated)

    def _sample(self) -> list:
        return [
            dict(mine=False, name=self.t("friend"), text=self.t("sample_theirs"),
                 translation=self.t("sample_theirs_t"), error=False),
            dict(mine=True, name=self.config.get("name") or self.t("me"), text=self.t("sample_mine"),
                 translation=self.t("sample_mine_t"), error=False),
        ]

    def _toggle_moving(self) -> None:
        moving = not self.overlay.moving
        self.overlay.set_moving(moving, self.t("move_help", key=self._key("move")), self._sample())
        if self.client:
            self.move_button.configure(text=self.t("overlay_done" if moving else "overlay_move"))

    # ---- 麦克风 ----
    def _set_mic(self, on: bool) -> None:
        self.mic_wanted = on
        if not on:
            self._close_mic()
        elif self.recognizer and self.recognizer_lang == self.lang:
            self._open_mic()
        else:
            self.recognizer, self.recognizer_lang = None, self.lang
            threading.Thread(target=self._load_model, args=(self.lang,), daemon=True).start()
        self._draw_mic()

    def _load_model(self, lang: str) -> None:
        try:
            folder = speech.ensure_model(speech.MODELS[lang], Path("models"),
                                         lambda name, **values: self.events.put(("progress", name, values)))
            self.events.put(("progress", "loading", {}))
            self.events.put(("model", lang, speech.load_recognizer(lang, folder)))
        except Exception as exc:
            self.events.put(("model_failed", lang, exc))

    def _open_mic(self) -> None:
        self.listener = listener = speech.Listener(
            self.recognizer, self.hold_to_talk, self.timing, VAD, lambda text: self.events.put(("heard", text)),
            lambda state: self.events.put(("voice", state, listener)),
            lambda exc: self.events.put(("speech_failed", exc)),
        )
        try:
            self.stream = sd.InputStream(
                samplerate=speech.SAMPLE_RATE, channels=1, dtype="float32", device=self.device,
                callback=lambda data, frames, when, flags: listener.feed(data[:, 0].copy()),
            )
            self.stream.start()
        except sd.PortAudioError as exc:
            self.mic_wanted = False
            self._close_mic()
            self.status.set(self.t("mic_failed", error=exc))

    def _close_mic(self) -> None:
        self._stop_talking()
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.listener:
            self.listener.close()
            self.listener = None
        self.voice = "idle"

    def _check_talk_key(self) -> None:
        if not (self.stream and self.hold_to_talk) or self.recording:
            return
        code = self.keys["talk"][0]
        down = windows.is_down(code)
        if down and not self.talking and not keys.is_mouse(code) and isinstance(self.root.focus_get(), tk.Entry):
            return  # 正在本程序里打字
        if down and self.release_timer:
            self.root.after_cancel(self.release_timer)
            self.release_timer = None
        elif down and not self.talking:
            self.talking = True
            self.listener.press()
            self._draw_mic()
        elif not down and self.talking and not self.release_timer:
            # 多录一小会儿，免得最后一个字被切掉
            self.release_timer = self.root.after(200, self._stop_talking)

    def _check_mouse_keys(self) -> None:
        """鼠标键不能注册成全局快捷键，所以和按住说话一样自己查询。"""
        for name, code in self.mouse_keys.items():
            down, tapped = windows.is_down(code), windows.was_tapped(code)
            if (down or tapped) and code not in self.mouse_held:
                self._on_hotkey(name)
            (self.mouse_held.add if down else self.mouse_held.discard)(code)

    def _stop_talking(self) -> None:
        if self.release_timer:
            self.root.after_cancel(self.release_timer)
            self.release_timer = None
        if self.talking:
            self.talking = False
            self.listener.release()
            self._draw_mic()

    def _mic_state(self) -> str:
        return "mic_on" if self.stream else "mic_wait" if self.mic_wanted else "mic_off"

    def _draw_mic(self) -> None:
        state = self._mic_state()
        color = {"mic_on": ui.GOOD, "mic_wait": ui.WAIT, "mic_off": ui.MUTED}[state]
        self.mic_button.configure(text="●  " + self.t("talking" if self.talking else state), text_color=color)
        self._draw_dot()
        hint = ("hint_hold" if self.hold_to_talk else "hint_always") + ("_manual" if self.manual_send else "")
        hint = self.t(hint, key=self._key("talk"), send=self._key("send"), undo=self._key("undo"))
        self.hint.configure(text=hint + "\n" + self.t(
            "hint", mic=self._key("mic"), show=self._key("show"), review=self._key("review")))

    def _draw_dot(self) -> None:
        """悬浮窗的小光点只在说话时出现。"""
        self.overlay.set_dot(self.voice if self.stream and self.voice != "idle" else None)

    # ---- 后台事件 ----
    def _pump(self) -> None:
        while True:
            try:
                name, *args = self.events.get_nowait()
            except queue.Empty:
                break
            if name in ("state", "joined", "people", "message", "translation"):
                data, client = args
                if client is not self.client:
                    continue  # 已经离开的房间
                args = [data]
            getattr(self, "_on_" + name)(*args)
        if self.recording:
            combo = self.recording[1].poll()
            if combo is not None:
                self._recorded(self.recording[0], combo)
        self._check_talk_key()
        self._check_mouse_keys()
        if self.send_waiting and not self.talking and self.voice == "idle":
            self._send_draft()
        speaking = self.voice == "hearing" or self.talking
        self.chatbox.set_typing(self.vrchat["on"] and self.voice in ("hearing", "working"))
        self.chatbox.tick()
        if self.client:
            self.header.energy = 1.0 if speaking else 0.5  # 说话时标题后面的光晕变浓
        if self.client and speaking:
            self.mic_button.configure(text_color=ui.mix("#5cb574", ui.GOOD, ui.breathe()))
        self.root.after(30, self._pump)

    def _on_state(self, state: str) -> None:
        if state in ("refused", "wrong_server"):
            self._leave(self.t(state))
            return
        self._set_people(self.t(state))
        if state == "offline":
            self.overlay.notice(self.t("offline"))

    def _on_joined(self, data: dict) -> None:
        for cid in self.unsent:  # 断线期间错过的消息要排在没发出去的前面
            self.chat.remove(cid)
        for message in data["history"]:
            self.messages[message["id"]] = message
            self._show_message(message, animated=False)
        self._record_messages(data["history"])
        for cid in self.unsent:
            self._show_unsent(cid)

    def _on_people(self, data: dict) -> None:
        text = self.t("people", names="、".join(data["names"]))
        if text != self.people:
            self._set_people(text)
            self.overlay.notice(text)

    def _on_message(self, message: dict) -> None:
        self.messages[message["id"]] = message
        self._show_message(message)
        self._draw_overlay(message)
        self._record_messages([message])

    def _on_translation(self, data: dict) -> None:
        message = self.messages.get(data["id"])
        if message:
            message["translation"], message["error"] = data.get("text"), data.get("error")
            self._show_message(message)
            self._draw_overlay(message)
            self._record_messages([message])
            self._to_vrchat(message)

    def _to_vrchat(self, message: dict) -> None:
        """自己刚说的话有译文了，发到 VRChat 聊天框。翻译失败就只发原文。"""
        said_at = self.said_at.pop(message["cid"], None)
        if self.vrchat["on"] and said_at and time.monotonic() - said_at < CHATBOX_SECONDS:
            self.chatbox.say(message["text"], message["translation"] or "")

    def _record_messages(self, messages: list) -> None:
        """存到本机的聊天记录里。"""
        if self.records:
            try:
                self.records.save(self.config["room"], [(message, self._is_mine(message)) for message in messages])
            except sqlite3.Error as exc:
                self.status.set(self.t("history_failed", error=exc))

    def _overlay_item(self, message: dict) -> dict:
        error = message.get("error")
        return dict(mine=self._is_mine(message), name=message["name"], text=message["text"], error=bool(error),
                    translation=self.t("error_" + error) if error else message["translation"])

    def _draw_overlay(self, message: dict) -> None:
        self.overlay.show(message["id"], **self._overlay_item(message))

    def _review(self) -> None:
        """重新显示最近几条消息。"""
        if not self.overlay.visible:
            self.overlay.set_visible(True)
            self.show_overlay.set(True)
        if self.messages:
            self.overlay.review([(n, self._overlay_item(self.messages[n])) for n in sorted(self.messages)])
        else:
            self.overlay.notice(self.t("nothing"))

    def _on_progress(self, name: str, values: dict) -> None:
        if self.client:
            self.status.set(self.t(name, **values))

    def _on_model(self, lang: str, recognizer) -> None:
        if lang != self.recognizer_lang:
            return
        self.recognizer = recognizer
        if self.client:
            self.status.set("")
            if self.mic_wanted and not self.stream:
                self._open_mic()
            self._draw_mic()

    def _on_model_failed(self, lang: str, exc: Exception) -> None:
        if lang == self.recognizer_lang:
            self.recognizer_lang = None
            self._mic_broken("model_failed", exc)

    def _on_speech_failed(self, exc: Exception) -> None:
        self._mic_broken("speech_failed", exc)

    def _mic_broken(self, name: str, exc: Exception) -> None:
        self.mic_wanted = False
        self._close_mic()
        if self.client:
            self.status.set(self.t(name, error=exc))
            self._draw_mic()

    def _on_voice(self, state: str, listener) -> None:
        if listener is self.listener and self.client:
            self.voice = state
            self._draw_dot()

    def _on_heard(self, text: str) -> None:
        if self.client and self.config.get("drop_fillers", True):
            text = speech.drop_fillers(text, self.lang)
        if self.client and text:
            if self.manual_send:
                self._add_draft(text)
            else:
                self._say(text)

    def _on_hotkey(self, name: str) -> None:
        if not self.client or self.recording:
            return
        if name == "mic":
            self._set_mic(not self.mic_wanted)
            self.overlay.notice(self.t(self._mic_state()))
        elif name == "show":
            self.overlay.set_visible(not self.overlay.visible)
            self.show_overlay.set(self.overlay.visible)
        elif name == "move":
            self._toggle_moving()
        elif name == "review":
            self._review()
        elif name == "send":
            self._send_draft()
        elif name == "undo":
            self._undo_draft()

    def _on_hotkey_failed(self, name: str) -> None:
        text = self.t("hotkey_failed", key=self._key(name))
        self.status.set(text)
        if self.settings:
            self.key_message.set(text)


def run() -> None:
    # 语音库在 Windows 上不一定能打开含中文的路径，所以切到数据目录后只用相对路径
    DATA.mkdir(parents=True, exist_ok=True)
    os.chdir(DATA)
    shutil.copyfile(Path(__file__).resolve().with_name(VAD), VAD)
    ctk.set_appearance_mode("light")
    root = ctk.CTk(fg_color=ui.BG)
    root.geometry("540x720")
    root.minsize(500, 600)
    windows.set_icon(root, Path(__file__).resolve().with_name("icon.ico"))
    App(root)
    root.mainloop()
