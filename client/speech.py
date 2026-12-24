"""麦克风 -> 断句 -> 本地语音识别。"""
import hashlib
import os
import queue
import re
import shutil
import tarfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sherpa_onnx

SAMPLE_RATE = 16000
# 可以在设置里改：pause 是停顿多少秒算一句说完，shortest 是短于多少秒的声音不算说话
TIMING = {"pause": 0.7, "shortest": 0.25}
TIMING_LIMITS = {"pause": (0.3, 3.0), "shortest": (0.1, 1.5)}
PRE_ROLL = int(0.3 * SAMPLE_RATE)  # 断句会切掉句首一点声音，往前补回来

_RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"


@dataclass(frozen=True)
class Model:
    folder: str
    sha256: str


SENSEVOICE = Model(
    "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17",
    "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
)
PARAKEET_JA = Model(
    "sherpa-onnx-nemo-parakeet-tdt_ctc-0.6b-ja-35000-int8", "4b0a800ef29f4f4c8667339bf6f60d5bfdc2852ddc9dc5741aea65b6f8d1306b"
)

MODELS = {"zh": SENSEVOICE, "ja": PARAKEET_JA}


def ensure_model(model: Model, root: Path, progress=lambda name, **values: None) -> Path:
    """返回模型目录，没有就下载。校验通过并完整解压后才放到最终位置。"""
    target = root / model.folder
    if target.is_dir():
        return target
    root.mkdir(parents=True, exist_ok=True)
    archive = root / (model.folder + ".download")
    staging = root / (model.folder + ".tmp")
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(_RELEASE + model.folder + ".tar.bz2", timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(archive, "wb") as out:
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if total:
                        progress("downloading", percent=done * 100 // total, size=total >> 20)
        if digest.hexdigest() != model.sha256:
            raise OSError("checksum mismatch")
        progress("unpacking")
        shutil.rmtree(staging, ignore_errors=True)
        with tarfile.open(archive, "r:bz2") as tar:
            tar.extractall(staging, filter="data")
        os.replace(staging / model.folder, target)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    return target


def load_recognizer(language: str, folder: Path):
    files = dict(model=str(folder / "model.int8.onnx"), tokens=str(folder / "tokens.txt"))
    threads = 2  # 别和游戏抢太多处理器
    if language == "ja":
        return sherpa_onnx.OfflineRecognizer.from_nemo_ctc(num_threads=threads, **files)
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        num_threads=threads, language=language, use_itn=True, **files
    )


_CJK = r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]"


def tidy(text: str) -> str:
    """去掉中日文字之间多余的空格，保留英文单词间的空格。"""
    return re.sub(rf"(?<={_CJK})\s+(?={_CJK})", "", text).strip()


# 只表示犹豫的语气词。“嗯”“うん”可能是在回答“是”，所以不算
_FILLER = {
    "zh": r"(?:呃+|额+|唔+|那个|这个|就是|然后)",
    "ja": r"(?:あの[ーう]*|え[えー]*っ?と[ーぉお]*|えー+|うー+ん*|その[ーう]*|まあ|なんか|あー+|んー+)",
}
# 这些放在句首时不会是正常词语的一部分，后面没有标点也可以去掉
_CLEAR_FILLER = {"zh": r"呃+", "ja": r"(?:え[えー]*っと[ーぉお]*|え[えー]+と[ーぉお]*|うーん+|あのー+|えー+)"}
_BREAK = r"[\s、。，,.…！？!?]"


def is_noise(text: str) -> bool:
    """只有标点或单个假名，多半是咳嗽、键盘声之类的误识别。"""
    return re.fullmatch(rf"{_BREAK}*[\u3040-\u30ff]?{_BREAK}*", text) is not None


def drop_fillers(text: str, language: str) -> str:
    """去掉句首的语气词；整句都是语气词时返回空字符串。"""
    filler, clear = _FILLER[language], _CLEAR_FILLER[language]
    if re.fullmatch(rf"(?:{filler}|{_BREAK})*", text):
        return ""
    return re.sub(rf"^(?:{_BREAK}|{clear}|{filler}(?={_BREAK}))+", "", text)


def join_sentences(before: str, text: str, language: str) -> str:
    """把新说的一句接在后面，前一句没有标点时补一个逗号。"""
    if before and not re.search(rf"{_BREAK}$", before):
        before += "、" if language == "ja" else "，"
    return before + text


def recognize(recognizer, samples: np.ndarray) -> str:
    stream = recognizer.create_stream()
    stream.accept_waveform(SAMPLE_RATE, samples)
    recognizer.decode_stream(stream)
    return tidy(stream.result.text)


class Listener:
    """接收音频块，每说完一句就回调 on_text(文字)。

    on_state 报告状态变化：idle 没人说话，ready 按住了但还没听到，hearing 正在听，working 正在识别。
    hold_to_talk 为真时只识别 press() 和 release() 之间的声音，松开后立刻出结果。timing 的内容和 TIMING 一样。
    """

    def __init__(self, recognizer, hold_to_talk: bool, timing: dict, vad_path: str, on_text, on_state, on_error):
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = vad_path
        config.silero_vad.threshold = 0.5
        config.silero_vad.min_silence_duration = timing["pause"]
        config.silero_vad.min_speech_duration = min(timing["shortest"], TIMING["shortest"])
        config.silero_vad.max_speech_duration = 15
        config.sample_rate = SAMPLE_RATE
        self._shortest = int(timing["shortest"] * SAMPLE_RATE)
        self._window = config.silero_vad.window_size
        self._vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self._open = not hold_to_talk
        self._restart()
        self._recognizer = recognizer
        self._on_text = on_text
        self._on_state = on_state
        self._state = "idle"
        self._hold_to_talk = hold_to_talk
        self._on_error = on_error
        self._queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def feed(self, samples: np.ndarray) -> None:
        self._queue.put(samples)

    def press(self) -> None:
        self._queue.put("press")

    def release(self) -> None:
        self._queue.put("release")

    def close(self) -> None:
        """处理完已收到的声音（包括最后半句）后结束。"""
        self._queue.put(None)

    def join(self) -> None:
        self._thread.join()

    def _restart(self) -> None:
        self._vad.reset()
        self._pending = np.empty(0, np.float32)
        self._history = np.empty(0, np.float32)  # 最近的声音，用来补句首
        self._history_start = 0
        self._last_end = 0

    def _run(self) -> None:
        before = np.empty(0, np.float32)  # 按键前的一点声音，免得第一个字被切掉
        try:
            while (item := self._queue.get()) is not None:
                if isinstance(item, str):
                    if item == "press":
                        self._open = True
                        self._accept(before)
                    else:
                        self._open = False
                        self._finish()
                    before = np.empty(0, np.float32)
                elif self._open:
                    self._accept(item)
                else:
                    before = np.concatenate([before, item])[-PRE_ROLL:]
            self._finish()
        except Exception as exc:
            self._on_error(exc)

    def _report(self, state: str = "") -> None:
        if not state:
            waiting = "ready" if self._hold_to_talk and self._open else "idle"
            state = "hearing" if self._vad.is_speech_detected() else waiting
        if state != self._state:
            self._state = state
            self._on_state(state)

    def _accept(self, samples: np.ndarray) -> None:
        self._pending = np.concatenate([self._pending, samples])
        while len(self._pending) >= self._window:
            block, self._pending = self._pending[: self._window], self._pending[self._window :]
            self._remember(block)
            self._vad.accept_waveform(block)
            self._drain()
        self._report()

    def _finish(self) -> None:
        self._vad.flush()
        self._drain()
        self._restart()
        self._report()

    def _remember(self, samples: np.ndarray) -> None:
        self._history = np.concatenate([self._history, samples])
        extra = len(self._history) - 30 * SAMPLE_RATE
        if extra > SAMPLE_RATE:
            self._history = self._history[extra:]
            self._history_start += extra

    def _drain(self) -> None:
        while not self._vad.empty():
            start = self._vad.front.start
            samples = np.array(self._vad.front.samples, dtype=np.float32)
            begin = max(start - PRE_ROLL, self._last_end, self._history_start)
            if begin < start:
                before = self._history[begin - self._history_start : start - self._history_start]
                samples = np.concatenate([before, samples])
            self._last_end = start + len(self._vad.front.samples)
            self._vad.pop()
            # 不靠断句模型过滤：它把阈值调大后，会把长句里短暂停顿之前的话也丢掉
            if self._last_end - start < self._shortest:
                continue
            self._report("working")
            text = recognize(self._recognizer, samples)
            if not is_noise(text):
                self._on_text(text)
