from __future__ import annotations

import os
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


def _has_visual_separator(
    image_bgr: Optional[np.ndarray],
    upper: Rect,
    lower: Rect,
    region_origin: Tuple[int, int] = (0, 0),
    dpr: float = 1.0,
) -> bool:
    """
    检查两行文字间隙中间是否存在视觉分隔（卡片边框、横线、底色突变）。
    若存在明显分隔，说明两行属于不同 UI 元素/通知条，不应合并。
    """
    if image_bgr is None or image_bgr.size == 0:
        return False

    h, w = image_bgr.shape[:2]
    ox, oy = region_origin

    # 转回图像局部物理像素坐标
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
    # 转灰度计算每行的平均亮度与边缘梯度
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


def merge_text_lines(
    lines: List[TextBlock],
    image_bgr: Optional[np.ndarray] = None,
    region_origin: Tuple[int, int] = (0, 0),
    dpr: float = 1.0,
) -> List[TextBlock]:
    """
    智能合并同一段落的相邻文本行：
    1. 结合几何距离、高度比例、水平对齐。
    2. 利用句末标点与行宽突变识别独立标题 / 列表项 / 通知条，防止误合。
    3. 利用截图本身做视觉分隔检测（横线、卡片边框、底色突变）。
    """
    if len(lines) <= 1:
        return lines

    sorted_lines = sorted(lines, key=lambda b: (b.bbox.top, b.bbox.left))
    groups: List[List[TextBlock]] = []

    for blk in sorted_lines:
        placed = False
        best_group = None
        best_gap = 10**9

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

            # 若非同行拼接，检查断段启发式规则
            if not same_row_adjacent:
                last_txt = last.normalized_text
                # 上一行以句末标点结束且两行宽度接近或有明显间隙 → 多半是独立列表/通知条目
                if last_txt.endswith(_SENTENCE_END_CHARS):
                    if v_gap >= avg_h * 0.32:
                        continue
                    w_ratio = max(last.bbox.width, blk.bbox.width) / max(1.0, min(last.bbox.width, blk.bbox.width))
                    if w_ratio <= 1.35 and len(last_txt) <= 46:
                        continue
                # 宽度突变（如短标题在长正文上方），不强行合并
                if len(grp) == 1 and last.bbox.width < blk.bbox.width * 0.58 and not last_txt.endswith((",", "，")):
                    continue
                # 视觉分隔检测：两行之间有边框 / 横线 / 底色突变 → 绝不合并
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
            self._backend = backend
            self._ocr = None
            self._loaded_lang = None
            self._active_backend = ""
            self._model_info = "待重新加载"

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

        # RapidOCR 3.x 默认内置轻量 PP-OCR ONNX 模型（中英/日文/韩文等按需轻量加载）
        try:
            self._ocr = RapidOCR()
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
