from __future__ import annotations

import os
import re
import threading
from typing import List, Optional, Sequence, Tuple

import numpy as np

from anontranslator.models import Rect, TextBlock

# 加快 PaddleX 启动速度，避免每次联网检查模型源
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("DISABLE_MODEL_SOURCE_CHECK", "True")


def _poly_to_rect(poly) -> Optional[Rect]:
    """将 4 点或多点多边形坐标转为轴对齐 Rect"""
    if poly is None:
        return None
    try:
        arr = np.asarray(poly, dtype=np.float32)
        if arr.ndim == 2 and arr.shape[0] >= 2 and arr.shape[1] >= 2:
            x1 = int(np.floor(arr[:, 0].min()))
            y1 = int(np.floor(arr[:, 1].min()))
            x2 = int(np.ceil(arr[:, 0].max()))
            y2 = int(np.ceil(arr[:, 1].max()))
            return Rect(x1, y1, max(1, x2 - x1), max(1, y2 - y1))
    except Exception:
        return None
    return None


def _is_cjk_char(ch: str) -> bool:
    return (
        "\u4e00" <= ch <= "\u9fff"
        or "\u3040" <= ch <= "\u30ff"
        or "\uac00" <= ch <= "\ud7af"
    )


def _join_lines(prev: str, nxt: str) -> str:
    prev = prev.strip()
    nxt = nxt.strip()
    if not prev:
        return nxt
    if not nxt:
        return prev
    if _is_cjk_char(prev[-1]) or _is_cjk_char(nxt[0]):
        return prev + nxt
    if prev.endswith("-"):
        return prev[:-1] + nxt
    return f"{prev} {nxt}"


_SENTENCE_END_CHARS = (".", "!", "?", "。", "！", "？", ";", "；", ":", "：")

# 列表项 / 快捷键菜单项前缀（如 "a - a +1 spear", "$ - 41 gold", "1. Foo", "[a] Bar", "- Item"）
_LIST_ITEM_RE = re.compile(
    r"^(?:"
    r"[A-Za-z0-9$#@&*•>]\s*[-–—.):\]]\s+\S"
    r"|\d{1,3}[.)、]\s*\S"
    r"|[-–—•*+▪▫▸►→]\s+\S"
    r"|\[[^\]]{1,4}\]\s*\S"
    r")"
)
_PAREN_TAG_RE = re.compile(r"^\([^)]{1,24}\)$")


def _is_list_item(text: str) -> bool:
    return bool(_LIST_ITEM_RE.match((text or "").strip()))


def _is_standalone_tag(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if _PAREN_TAG_RE.match(t):
        return True
    return False


_CONTINUATION_TAIL_WORDS = {
    "a", "an", "the", "to", "of", "in", "on", "at", "for", "with", "from",
    "by", "and", "or", "but", "as", "is", "are", "was", "were", "be", "that",
}


def _is_menu_label(text: str) -> bool:
    """判断是否为侧边栏/垂直导航菜单短项（如 Quick start / Tutorial / Cursor objects / Transactions）"""
    t = (text or "").strip()
    if not t or len(t) > 24:
        return False
    if t.endswith((",", "，", "、", "-", "—", ";", ":")):
        return False
    words = t.split()
    if len(words) > 3:
        return False
    if words[-1].lower() in _CONTINUATION_TAIL_WORDS:
        return False
    # 英文菜单项通常首字母大写；中文短导航项通常 <= 8 字
    first_ch = t[0]
    if "A" <= first_ch <= "Z":
        return True
    if _is_cjk_char(first_ch) and len(t) <= 8 and not t.endswith(("。", "！", "？")):
        return True
    return False


def _is_short_heading(text: str, own_w: int, other_w: int) -> bool:
    """短标题/分类标签（如 Coins, Weapons, Armor, Quick Actions），不与正文合并"""
    t = (text or "").strip()
    if not t or t.endswith((",", "，", "、", "-", "—")):
        return False
    # 单个英文单词或 <=2 个短词且宽度明显窄于相邻行
    words = t.split()
    if len(words) <= 2 and len(t) <= 18 and own_w < other_w * 0.65:
        return True
    return False


def _has_style_change(
    image_bgr: Optional[np.ndarray],
    upper: Rect,
    lower: Rect,
    region_origin: Tuple[int, int] = (0, 0),
    dpr: float = 1.0,
) -> bool:
    """
    比较两行文字框内部的背景明暗极性与前景文字颜色：
    - 反白/高亮标题行 vs 普通行（如终端反白标题 Weapons vs 黑底白字列表）
    - 不同颜色的文字行（如绿色装备 vs 白色装备、彩色终端日志）
    """
    if image_bgr is None or image_bgr.size == 0:
        return False

    h, w = image_bgr.shape[:2]
    ox, oy = region_origin

    def _box_stats(r: Rect):
        x1 = max(0, int(round((r.left - ox) * dpr)))
        y1 = max(0, int(round((r.top - oy) * dpr)))
        x2 = min(w, int(round((r.right - ox) * dpr)))
        y2 = min(h, int(round((r.bottom - oy) * dpr)))
        if x2 - x1 < 4 or y2 - y1 < 4:
            return None
        patch = image_bgr[y1:y2, x1:x2].reshape(-1, 3).astype(np.float32)
        # 背景色近似取中位数 BGR（文字框内背景像素通常占多数）
        bg_bgr = np.median(patch, axis=0)
        bg_lum = float(bg_bgr.mean())
        # 前景像素：与背景色欧氏距离最大的前 15% 像素
        dists = np.linalg.norm(patch - bg_bgr, axis=1)
        thresh = float(np.percentile(dists, 85))
        fg_mask = dists >= max(thresh, 18.0)
        fg_bgr = patch[fg_mask].mean(axis=0) if np.any(fg_mask) else bg_bgr
        return bg_bgr, bg_lum, fg_bgr

    st_u = _box_stats(upper)
    st_l = _box_stats(lower)
    if st_u is None or st_l is None:
        return False

    u_bg, u_lum, u_fg = st_u
    l_bg, l_lum, l_fg = st_l

    # 1. 背景亮度或底色突变（例如反白标题框 vs 黑底行）
    if abs(u_lum - l_lum) >= 38.0 or float(np.linalg.norm(u_bg - l_bg)) >= 45.0:
        return True

    # 2. 前景文字颜色明显不同（例如绿字道具 vs 白字道具、红/黄/绿终端日志）
    if float(np.linalg.norm(u_fg - l_fg)) >= 55.0:
        return True

    return False


def _has_visual_separator(
    image_bgr: Optional[np.ndarray],
    upper: Rect,
    lower: Rect,
    region_origin: Tuple[int, int] = (0, 0),
    dpr: float = 1.0,
) -> bool:
    """
    检查两行文字间隙中间是否存在视觉分隔（卡片边框、横线、底色突变）或文字样式突变。
    若存在明显分隔，说明两行属于不同 UI 元素/通知条/分类标题，不应合并。
    """
    if image_bgr is None or image_bgr.size == 0:
        return False

    if _has_style_change(image_bgr, upper, lower, region_origin, dpr):
        return True

    h, w = image_bgr.shape[:2]
    ox, oy = region_origin

    x1 = max(0, int(round((max(upper.left, lower.left) - ox) * dpr)))
    x2 = min(w, int(round((min(upper.right, lower.right) - ox) * dpr)))
    if x2 - x1 < 12:
        x1 = max(0, int(round((min(upper.left, lower.left) - ox) * dpr)))
        x2 = min(w, int(round((max(upper.right, lower.right) - ox) * dpr)))
    y1 = max(0, int(round((upper.bottom - oy) * dpr)))
    y2 = min(h, int(round((lower.top - oy) * dpr)))

    if x2 - x1 < 10 or y2 - y1 < 3:
        return False

    strip = image_bgr[y1:y2, x1:x2]
    gray = strip.mean(axis=2)
    row_means = gray.mean(axis=1)
    if row_means.size < 3:
        return False

    # 1. 若间隙中有水平暗/亮线（边框/分隔线），行均值会出现明显尖峰或谷值
    median_bg = float(np.median(row_means))
    max_dev = float(np.max(np.abs(row_means - median_bg)))
    if max_dev >= 18.0:
        return True

    # 2. 若上下两部分底色差明显（比如不同颜色的通知条或交替底纹）
    top_bg = float(np.mean(row_means[: max(1, row_means.size // 3)]))
    bot_bg = float(np.mean(row_means[-max(1, row_means.size // 3) :]))
    if abs(top_bg - bot_bg) >= 22.0:
        return True

    # 3. 比较各自紧邻背景色：上下两块文字所在区域底色差异过大也不合并
    u_cy = min(h - 1, max(0, int(round((upper.top + upper.height * 0.5 - oy) * dpr))))
    l_cy = min(h - 1, max(0, int(round((lower.top + lower.height * 0.5 - oy) * dpr))))
    ux = min(w - 1, max(0, int(round((upper.left - ox) * dpr))))
    lx = min(w - 1, max(0, int(round((lower.left - ox) * dpr))))
    u_bg = image_bgr[u_cy, max(0, ux - 4) : min(w, ux + 2)]
    l_bg = image_bgr[l_cy, max(0, lx - 4) : min(w, lx + 2)]
    if u_bg.size > 0 and l_bg.size > 0:
        bg_diff = float(np.linalg.norm(u_bg.mean(axis=(0, 1)) - l_bg.mean(axis=(0, 1))))
        if bg_diff >= 28.0:
            return True

    return False


def _looks_like_hard_newline(last: TextBlock, nxt: TextBlock, grp_right: int, avg_h: float) -> bool:
    """
    判断上一行是否是刻意换行（而非自然折行的段落）：
    如果下一行的第一个词完全放得进上一行末尾（且仍不超过当前栏宽），说明上一行并非因为空间不够而折行。
    """
    last_txt = last.normalized_text
    nxt_txt = nxt.normalized_text
    if not last_txt or not nxt_txt:
        return False
    col_right = max(grp_right, nxt.bbox.right)
    free_space = col_right - last.bbox.right
    if free_space <= avg_h * 1.2:
        return False

    # 估算下一行首个词（或 CJK 2 字）的像素宽度
    char_w = nxt.bbox.width / max(1, len(nxt_txt))
    if _is_cjk_char(nxt_txt[0]):
        first_token_w = char_w * 2.5
    else:
        first_word = nxt_txt.split(" ", 1)[0]
        first_token_w = char_w * (len(first_word) + 1.5)

    # 如果剩余空白远大于首词宽度，说明上一行是主动换行（如短列表项/菜单项）
    return free_space > first_token_w + avg_h * 1.4


def merge_text_lines(
    lines: List[TextBlock],
    image_bgr: Optional[np.ndarray] = None,
    region_origin: Tuple[int, int] = (0, 0),
    dpr: float = 1.0,
) -> List[TextBlock]:
    """
    智能合并同一段落的相邻文本行：
    1. 结合几何距离、高度比例、水平对齐。
    2. 识别列表/菜单/快捷键条目（如 "a - ..."）、页码标签（如 "(1 of 2)"）、短标题与主动换行，防止误合。
    3. 利用截图本身做视觉分隔与样式突变检测（横线、边框、反白标题、不同文字颜色）。
    """
    if len(lines) <= 1:
        return lines

    sorted_lines = sorted(lines, key=lambda b: (b.bbox.top, b.bbox.left))
    groups: List[List[TextBlock]] = []

    for blk in sorted_lines:
        placed = False
        best_group = None
        best_gap = 10**9
        blk_txt = blk.normalized_text
        blk_is_list = _is_list_item(blk_txt)
        blk_is_tag = _is_standalone_tag(blk_txt)

        for grp in groups:
            last = grp[-1]
            grp_left = min(g.bbox.left for g in grp)
            grp_right = max(g.bbox.right for g in grp)
            grp_bottom = max(g.bbox.bottom for g in grp)
            avg_h = sum(g.bbox.height for g in grp) / len(grp)

            # 高度相似性判断，防止标题和正文强行合并
            h_ratio = max(blk.bbox.height, avg_h) / max(1.0, min(blk.bbox.height, avg_h))
            if h_ratio > 1.45:
                continue

            v_gap = blk.bbox.top - grp_bottom
            if v_gap > avg_h * 0.68 or v_gap < -avg_h * 0.60:
                continue

            overlap_x = min(grp_right, blk.bbox.right) - max(grp_left, blk.bbox.left)
            left_aligned = abs(blk.bbox.left - grp_left) <= max(20.0, avg_h * 1.2)
            same_row_adjacent = (
                abs(blk.bbox.top - last.bbox.top) <= avg_h * 0.45
                and 0 <= (blk.bbox.left - last.bbox.right) <= avg_h * 2.0
            )
            if not (overlap_x > 0 or left_aligned or same_row_adjacent):
                continue

            # 若非同行拼接，检查断段与列表启发式规则
            if not same_row_adjacent:
                last_txt = last.normalized_text
                # 1. 独立列表项 / 快捷键条目 / 括号页码标签绝不向上合并
                if blk_is_list or blk_is_tag or _is_standalone_tag(last_txt):
                    continue
                # 2. 若上一行是列表项，只有明显右缩进的折行续行才允许合并，同左对齐一律拆开
                if _is_list_item(last_txt):
                    if blk.bbox.left <= last.bbox.left + avg_h * 0.9:
                        continue
                # 3. 分类短标题或垂直导航菜单短项（如侧边栏 Quick start / Tutorial / Cursor objects）不合并
                if _is_short_heading(last_txt, last.bbox.width, blk.bbox.width) or _is_short_heading(
                    blk_txt, blk.bbox.width, last.bbox.width
                ):
                    continue
                if v_gap >= avg_h * 0.25 and _is_menu_label(last_txt) and _is_menu_label(blk_txt):
                    continue
                # 4. 上一行以句末标点结束且两行宽度接近或有明显间隙 → 多半是独立列表/通知条目
                if last_txt.endswith(_SENTENCE_END_CHARS):
                    if v_gap >= avg_h * 0.32:
                        continue
                    w_ratio = max(last.bbox.width, blk.bbox.width) / max(1.0, min(last.bbox.width, blk.bbox.width))
                    if w_ratio <= 1.35 and len(last_txt) <= 46:
                        continue
                # 5. 主动换行检测（排除明显未写满就换行的独立短行）
                if _looks_like_hard_newline(last, blk, grp_right, avg_h):
                    continue
                # 6. 视觉分隔与样式突变检测（横线/边框/反白底色/不同文字颜色）
                if _has_visual_separator(image_bgr, last.bbox, blk.bbox, region_origin, dpr):
                    continue

            score_gap = abs(v_gap)
            if score_gap < best_gap:
                best_gap = score_gap
                best_group = grp

        if best_group is not None:
            best_group.append(blk)
            placed = True

        if not placed:
            groups.append([blk])

    merged: List[TextBlock] = []
    for grp in groups:
        avg_h = max(1.0, sum(g.bbox.height for g in grp) / len(grp))
        grp_sorted = sorted(grp, key=lambda b: (round(b.bbox.top / (avg_h * 0.6)), b.bbox.left))

        left = min(b.bbox.left for b in grp_sorted)
        top = min(b.bbox.top for b in grp_sorted)
        right = max(b.bbox.right for b in grp_sorted)
        bottom = max(b.bbox.bottom for b in grp_sorted)
        text = ""
        for b in grp_sorted:
            text = _join_lines(text, b.text)
        avg_score = sum(b.score for b in grp_sorted) / len(grp_sorted)
        merged.append(
            TextBlock(
                text=text,
                bbox=Rect(left, top, max(1, right - left), max(1, bottom - top)),
                score=avg_score,
                line_count=len(grp_sorted),
            )
        )

    return merged


class PaddleOCREngine:
    """
    线程安全的轻量 OCR 封装：
    - 默认使用 RapidOCR（ONNX Runtime 运行 PaddleOCR 轻量模型，兼容 Python 3.14，无需 paddlepaddle）
    - 保留 PaddleOCR 原生模式作为可选后端
    """

    def __init__(self, lang: str = "ch", backend: str = "rapidocr") -> None:
        self._lang = lang
        self._backend = backend
        self._ocr = None
        self._active_backend: str = ""
        self._model_info: str = "未加载"
        self._lock = threading.Lock()
        self._loaded_lang: Optional[str] = None

    def set_lang(self, lang: str) -> None:
        self._lang = lang
        if self._active_backend == "winrt" and self._ocr is not None:
            self._ocr.set_lang(lang)
            self._loaded_lang = lang

    def set_backend(self, backend: str) -> None:
        if backend != self._backend:
            self.close()
            self._backend = backend
            self._ocr = None
            self._loaded_lang = None
            self._active_backend = ""
            self._model_info = "待重新加载"

    def close(self) -> None:
        if self._active_backend == "winrt" and self._ocr is not None and hasattr(self._ocr, "close"):
            try:
                self._ocr.close()
            except Exception:
                pass

    @property
    def model_info(self) -> str:
        return self._model_info

    @property
    def is_loaded(self) -> bool:
        return self._ocr is not None and self._loaded_lang == self._lang

    def _ensure_loaded(self) -> None:
        if self._ocr is not None and self._loaded_lang == self._lang:
            return

        lang = self._lang or "ch"
        if self._backend == "winrt":
            from anontranslator.winrt_ocr import WinRTOCREngine

            self._ocr = WinRTOCREngine(lang=lang)
            self._active_backend = "winrt"
            self._loaded_lang = lang
            self._model_info = "Windows 自带 WinRT OCR"
            return

        if self._backend == "rapidocr":
            self._load_rapidocr(lang)
            return

        try:
            self._load_native_paddle(lang)
        except Exception as paddle_err:
            # 若原生 paddlepaddle 不可用（例如 Python 3.14），自动回退到 RapidOCR ONNX
            try:
                self._load_rapidocr(lang)
            except Exception as rapid_err:
                raise RuntimeError(f"OCR 初始化失败: {paddle_err} | RapidOCR: {rapid_err}") from rapid_err

    def _load_rapidocr(self, lang: str) -> None:
        from rapidocr import RapidOCR

        # 关闭 180° 倒置分类（屏幕文字均为正向），既加速又避免像素/反白终端字体被误判倒置
        try:
            try:
                self._ocr = RapidOCR(params={"Global.use_cls": False})
            except TypeError:
                self._ocr = RapidOCR(use_cls=False)
            self._active_backend = "rapidocr"
            self._loaded_lang = lang
            self._model_info = "RapidOCR (ONNX PP-OCR 轻量版)"
        except Exception as exc:
            raise RuntimeError(f"初始化 RapidOCR 失败: {exc}") from exc

    def _load_native_paddle(self, lang: str) -> None:
        from paddleocr import PaddleOCR

        model_candidates = [
            (
                "PP-OCRv6_small",
                {
                    "text_detection_model_name": "PP-OCRv6_small_det",
                    "text_recognition_model_name": "PP-OCRv6_small_rec",
                    "use_doc_orientation_classify": False,
                    "use_doc_unwarping": False,
                    "use_textline_orientation": False,
                },
            ),
            (
                "PP-OCRv4_mobile",
                {
                    "lang": "ch" if lang in ("ch", "japan", "korean") else "en",
                    "ocr_version": "PP-OCRv4",
                    "use_doc_orientation_classify": False,
                    "use_doc_unwarping": False,
                    "use_textline_orientation": False,
                },
            ),
        ]
        last_err: Optional[Exception] = None
        for label, kwargs in model_candidates:
            try:
                self._ocr = PaddleOCR(**kwargs)
                self._active_backend = "paddle"
                self._loaded_lang = lang
                self._model_info = f"PaddleOCR ({label})"
                return
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"初始化 PaddleOCR 失败: {last_err}")

    def recognize(
        self,
        image_bgr: np.ndarray,
        region_origin: Tuple[int, int] = (0, 0),
        dpr: float = 1.0,
        min_score: float = 0.45,
        merge_paragraphs: bool = True,
    ) -> List[TextBlock]:
        """对 BGR 图像执行 OCR，返回智能合并或单行文字块"""
        line_blocks, merged_blocks = self.recognize_dual(
            image_bgr, region_origin=region_origin, dpr=dpr, min_score=min_score
        )
        return merged_blocks if merge_paragraphs else line_blocks

    def recognize_dual(
        self,
        image_bgr: np.ndarray,
        region_origin: Tuple[int, int] = (0, 0),
        dpr: float = 1.0,
        min_score: float = 0.45,
    ) -> Tuple[List[TextBlock], List[TextBlock]]:
        """一次 OCR 同时返回 (单行/小段块列表, 智能合并段落块列表)，支持悬停时 Alt/Shift 切换粒度"""
        with self._lock:
            self._ensure_loaded()
            ocr = self._ocr
            assert ocr is not None

            if self._active_backend == "winrt":
                line_blocks = ocr.recognize(image_bgr, region_origin=region_origin, dpr=dpr)
                merged_blocks = (
                    merge_text_lines(line_blocks, image_bgr=image_bgr, region_origin=region_origin, dpr=dpr)
                    if len(line_blocks) > 1
                    else list(line_blocks)
                )
                return line_blocks, merged_blocks

            # 对超大 2K/4K 截图做上限缩放，显著降低 CPU 耗时并保持高识别率
            max_side = 1600
            h, w = image_bgr.shape[:2]
            scale = 1.0
            proc_img = image_bgr
            if max(h, w) > max_side:
                import cv2

                scale = max_side / float(max(h, w))
                proc_img = cv2.resize(
                    image_bgr,
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    interpolation=cv2.INTER_AREA,
                )

            raw_items: List[Tuple[Rect, str, float]] = []

            if self._active_backend == "rapidocr":
                result = ocr(proc_img)
                raw_items = self._parse_rapidocr_results(result)
            elif hasattr(ocr, "predict"):
                results = ocr.predict(proc_img)
                raw_items = self._parse_v3_results(results)
            else:
                results = ocr.ocr(proc_img, cls=False)
                raw_items = self._parse_v2_results(results)

        ox, oy = region_origin
        inv_dpr = (1.0 / dpr if dpr > 0 else 1.0) / scale
        line_blocks: List[TextBlock] = []

        for rect, text, score in raw_items:
            cleaned = (text or "").strip()
            if not cleaned or score < min_score:
                continue
            gx = ox + int(round(rect.left * inv_dpr))
            gy = oy + int(round(rect.top * inv_dpr))
            gw = max(1, int(round(rect.width * inv_dpr)))
            gh = max(1, int(round(rect.height * inv_dpr)))
            line_blocks.append(TextBlock(text=cleaned, bbox=Rect(gx, gy, gw, gh), score=score))

        merged_blocks = (
            merge_text_lines(line_blocks, image_bgr=image_bgr, region_origin=region_origin, dpr=dpr)
            if len(line_blocks) > 1
            else list(line_blocks)
        )
        return line_blocks, merged_blocks

    @staticmethod
    def _parse_rapidocr_results(result) -> List[Tuple[Rect, str, float]]:
        items: List[Tuple[Rect, str, float]] = []
        if result is None:
            return items

        # RapidOCR 3.x 返回 RapidOCROutput 对象（boxes / txts / scores）
        boxes = getattr(result, "boxes", None)
        txts = getattr(result, "txts", None)
        scores = getattr(result, "scores", None)
        if boxes is not None and txts is not None:
            for idx, text in enumerate(txts):
                poly = boxes[idx] if idx < len(boxes) else None
                rect = _poly_to_rect(poly)
                if rect is None:
                    continue
                score = float(scores[idx]) if scores is not None and idx < len(scores) else 1.0
                items.append((rect, str(text), score))
            return items

        # 兼容 RapidOCR 1.x/2.x 返回 (list_of_[box, txt, score], elapse)
        if isinstance(result, tuple):
            result = result[0]
        if isinstance(result, list):
            for entry in result:
                if not entry or len(entry) < 3:
                    continue
                rect = _poly_to_rect(entry[0])
                if rect is None:
                    continue
                items.append((rect, str(entry[1]), float(entry[2])))
        return items

    @staticmethod
    def _parse_v3_results(results) -> List[Tuple[Rect, str, float]]:
        items: List[Tuple[Rect, str, float]] = []
        if not results:
            return items
        for res in results:
            # PaddleX Result 对象既可能是 dict 也可能是支持键访问的对象
            data = res.get("res", res) if isinstance(res, dict) else getattr(res, "json", res)
            if callable(data):
                data = data()
            if isinstance(data, dict) and "res" in data and isinstance(data["res"], dict):
                data = data["res"]

            def _get(key: str):
                if isinstance(data, dict):
                    return data.get(key)
                return getattr(res, key, None)

            texts: Sequence[str] = _get("rec_texts") or []
            scores: Sequence[float] = _get("rec_scores") or []
            polys = _get("rec_polys")
            if polys is None:
                polys = _get("dt_polys")
            if polys is None:
                polys = _get("rec_boxes")

            if polys is None:
                continue

            for idx, text in enumerate(texts):
                poly = polys[idx] if idx < len(polys) else None
                # 兼容 rec_boxes 的 [x1, y1, x2, y2] 格式
                rect = None
                if poly is not None:
                    arr = np.asarray(poly)
                    if arr.ndim == 1 and arr.shape[0] == 4:
                        x1, y1, x2, y2 = [int(v) for v in arr]
                        rect = Rect(x1, y1, max(1, x2 - x1), max(1, y2 - y1))
                    else:
                        rect = _poly_to_rect(poly)
                if rect is None:
                    continue
                score = float(scores[idx]) if idx < len(scores) else 1.0
                items.append((rect, str(text), score))
        return items

    @staticmethod
    def _parse_v2_results(results) -> List[Tuple[Rect, str, float]]:
        items: List[Tuple[Rect, str, float]] = []
        if not results:
            return items
        page = results[0] if isinstance(results, list) and results else []
        if not page:
            return items
        for line in page:
            if not line or len(line) < 2:
                continue
            poly, rec = line[0], line[1]
            rect = _poly_to_rect(poly)
            if rect is None or not isinstance(rec, (list, tuple)) or len(rec) < 2:
                continue
            items.append((rect, str(rec[0]), float(rec[1])))
        return items
