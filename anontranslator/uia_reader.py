from __future__ import annotations

import os
import threading
from ctypes import wintypes
from typing import Callable, Optional, Tuple

from anontranslator.models import Rect, TextBlock
from anontranslator.ocr_engine import _is_list_item, _is_standalone_tag
from anontranslator.screen_capture import logical_to_physical, physical_to_logical
from config import CONFIG_DIR

# UI Automation Pattern & TextUnit 常量
_UIA_TEXT_PATTERN_ID = 10014
_UIA_VALUE_PATTERN_ID = 10002
_TEXT_UNIT_WORD = 2
_TEXT_UNIT_LINE = 3
_TEXT_UNIT_PARAGRAPH = 4

# 忽略容器类控件（防止悬停到空白区域把整个窗口标题当成文本）
_CONTAINER_CONTROL_TYPES = {
    50032,  # Window
    50033,  # Pane
    50026,  # Group
    50030,  # Document (仅在有 TextPattern 时读取，否则忽略)
    50008,  # List
    50023,  # Tree
    50028,  # Table
    50021,  # ToolBar
    50014,  # ScrollBar
}


class UIATextReader:
    """
    基于 Windows UI Automation (COM IUIAutomation) 的免注入无损文本直读器：
    - 运行在独立 STA 线程中，不阻塞 PyQt6 主线程。
    - 优先读取 TextPattern（支持 Windows Terminal / NetHack / 浏览器 / 记事本 / VS Code / Word），
      可按行 (Alt) / 按段落 (Shift) / 智能自动精确区分大段与小段。
    - 次选读取控件 Name / Value（按钮、菜单、链接、网页元素等）。
    - 无法读取时返回 None，由调用方无缝回退到 OCR。
    """

    def __init__(self) -> None:
        self._my_pid = os.getpid()
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._stopping = False
        self._pending: Optional[Tuple[int, int, str, int, Callable]] = None
        self._seq = 0
        self._available = False
        self._ready_event = threading.Event()

        self._thread = threading.Thread(
            target=self._worker_loop, daemon=True, name="uia-sta-worker"
        )
        self._thread.start()
        self._ready_event.wait(timeout=3.0)

    @property
    def is_available(self) -> bool:
        return self._available

    def query_async(
        self,
        logical_x: int,
        logical_y: int,
        mode: str,
        callback: Callable[[int, Optional[TextBlock]], None],
    ) -> int:
        """提交一次异步 UIA 查询（新查询自动覆盖尚未执行的旧查询，避免积压）"""
        with self._cond:
            self._seq += 1
            seq = self._seq
            self._pending = (logical_x, logical_y, mode, seq, callback)
            self._cond.notify()
            return seq

    def stop(self) -> None:
        with self._cond:
            self._stopping = True
            self._pending = None
            self._cond.notify_all()

    def _worker_loop(self) -> None:
        comtypes_mod = None
        uia = None
        ui_mod = None
        try:
            import comtypes
            import comtypes.client

            # 打包成 EXE 放在只读目录（如 Program Files）时，把 comtypes 生成缓存重定向到可写用户目录
            gen_dir = CONFIG_DIR / "comtypes_gen"
            gen_dir.mkdir(parents=True, exist_ok=True)
            comtypes.client.gen_dir = str(gen_dir)

            comtypes.CoInitialize()
            comtypes_mod = comtypes
            ui_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=ui_mod.IUIAutomation,
            )
            self._available = True
        except Exception:
            self._available = False
        finally:
            self._ready_event.set()

        if not self._available or uia is None or ui_mod is None:
            return

        try:
            while True:
                with self._cond:
                    while not self._stopping and self._pending is None:
                        self._cond.wait(timeout=0.5)
                    if self._stopping:
                        break
                    req = self._pending
                    self._pending = None

                if req is None:
                    continue
                lx, ly, mode, seq, cb = req
                block: Optional[TextBlock] = None
                try:
                    block = self._read_at_point(uia, ui_mod, lx, ly, mode)
                except Exception:
                    block = None
                try:
                    cb(seq, block)
                except Exception:
                    pass
        finally:
            if comtypes_mod is not None:
                try:
                    comtypes_mod.CoUninitialize()
                except Exception:
                    pass

    def _read_at_point(
        self, uia, ui_mod, logical_x: int, logical_y: int, mode: str
    ) -> Optional[TextBlock]:
        phys_pt, _dpr = logical_to_physical(Rect(logical_x, logical_y, 1, 1))
        pt = wintypes.POINT(phys_pt.left, phys_pt.top)
        el = uia.ElementFromPoint(pt)
        if el is None:
            return None

        # 忽略自身进程（控制栏/弹窗/调试层）
        try:
            if int(el.CurrentProcessId) == self._my_pid:
                return None
        except Exception:
            pass

        # 1. 优先尝试 TextPattern（Windows Terminal / NetHack / 浏览器文档 / 编辑器等）
        try:
            raw_pat = el.GetCurrentPattern(_UIA_TEXT_PATTERN_ID)
            if raw_pat:
                text_pat = raw_pat.QueryInterface(ui_mod.IUIAutomationTextPattern)
                blk = self._extract_from_text_pattern(text_pat, pt, el, mode)
                if blk is not None:
                    return blk
        except Exception:
            pass

        # 2. 次选：读取普通 UI 控件的 Name / Value（按钮、菜单项、链接、标签等）
        try:
            ctrl_type = int(el.CurrentControlType)
        except Exception:
            ctrl_type = 0
        if ctrl_type in _CONTAINER_CONTROL_TYPES:
            return None

        text = ""
        try:
            text = (el.CurrentName or "").strip()
        except Exception:
            text = ""
        if not text:
            try:
                vpat = el.GetCurrentPattern(_UIA_VALUE_PATTERN_ID)
                if vpat:
                    vp = vpat.QueryInterface(ui_mod.IUIAutomationValuePattern)
                    text = (vp.CurrentValue or "").strip()
            except Exception:
                pass

        if not text or len(text) > 600:
            return None

        rect = self._element_logical_rect(el)
        if rect is None or rect.width > 1200 or rect.height > 360:
            return None
        return TextBlock(text=text, bbox=rect, score=1.0, line_count=max(1, text.count("\n") + 1))

    def _extract_from_text_pattern(
        self, text_pat, pt: wintypes.POINT, el, mode: str
    ) -> Optional[TextBlock]:
        rng = text_pat.RangeFromPoint(pt)
        if rng is None:
            return None

        # Ctrl 单词模式：直接用 UIA TextUnit_Word 精确取鼠标下单个词
        if mode == "word":
            word_rng = rng.Clone()
            word_rng.ExpandToEnclosingUnit(_TEXT_UNIT_WORD)
            word_text = (word_rng.GetText(120) or "").strip()
            if word_text:
                wrect = self._range_logical_rect(word_rng) or self._element_logical_rect(el)
                if wrect is not None:
                    return TextBlock(text=word_text, bbox=wrect, score=1.0, line_count=1)

        # 先取当前行文本
        line_rng = rng.Clone()
        line_rng.ExpandToEnclosingUnit(_TEXT_UNIT_LINE)
        line_text = (line_rng.GetText(600) or "").strip()
        if not line_text:
            return None

        chosen_rng = line_rng
        chosen_text = line_text

        if mode == "merged":
            para_rng = rng.Clone()
            para_rng.ExpandToEnclosingUnit(_TEXT_UNIT_PARAGRAPH)
            para_text = (para_rng.GetText(1200) or "").strip()
            if para_text:
                chosen_rng = para_rng
                chosen_text = para_text
        elif mode == "smart":
            # 列表项 / 独立标签 / 终端短行：严格保持单行，不与上下行混在一起
            if not _is_list_item(line_text) and not _is_standalone_tag(line_text):
                para_rng = rng.Clone()
                para_rng.ExpandToEnclosingUnit(_TEXT_UNIT_PARAGRAPH)
                para_text = (para_rng.GetText(900) or "").strip()
                para_lines = [ln.strip() for ln in para_text.splitlines() if ln.strip()]
                # 若真实段落有多行且不是列表集合（例如网页正文、文档段落），则使用整段
                if (
                    1 < len(para_lines) <= 6
                    and len(para_text) <= 650
                    and not any(_is_list_item(ln) for ln in para_lines)
                ):
                    chosen_rng = para_rng
                    chosen_text = " ".join(para_lines)

        rect = self._range_logical_rect(chosen_rng) or self._element_logical_rect(el)
        if rect is None:
            return None
        line_cnt = max(1, len([ln for ln in chosen_text.splitlines() if ln.strip()]))
        return TextBlock(text=chosen_text, bbox=rect, score=1.0, line_count=line_cnt)

    @staticmethod
    def _range_logical_rect(rng) -> Optional[Rect]:
        try:
            rects = rng.GetBoundingRectangles()
            if not rects or len(rects) < 4:
                return None
            xs1, ys1, xs2, ys2 = [], [], [], []
            for i in range(0, len(rects) - 3, 4):
                x, y, w, h = float(rects[i]), float(rects[i + 1]), float(rects[i + 2]), float(rects[i + 3])
                if w > 0 and h > 0:
                    xs1.append(x)
                    ys1.append(y)
                    xs2.append(x + w)
                    ys2.append(y + h)
            if not xs1:
                return None
            phys = Rect(
                int(round(min(xs1))),
                int(round(min(ys1))),
                max(1, int(round(max(xs2) - min(xs1)))),
                max(1, int(round(max(ys2) - min(ys1)))),
            )
            return physical_to_logical(phys)
        except Exception:
            return None

    @staticmethod
    def _element_logical_rect(el) -> Optional[Rect]:
        try:
            r = el.CurrentBoundingRectangle
            pw = int(r.right - r.left)
            ph = int(r.bottom - r.top)
            if pw <= 0 or ph <= 0:
                return None
            return physical_to_logical(Rect(int(r.left), int(r.top), pw, ph))
        except Exception:
            return None
