from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class Rect:
    """逻辑屏幕坐标矩形（与 Qt QCursor.pos() 坐标系一致）"""

    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def contains(self, x: int, y: int, padding: int = 0) -> bool:
        return (
            self.left - padding <= x <= self.right + padding
            and self.top - padding <= y <= self.bottom + padding
        )

    def as_tuple(self) -> Tuple[int, int, int, int]:
        return (self.left, self.top, self.width, self.height)


@dataclass
class TextBlock:
    """OCR 识别出的一个文本块（可为单行或合并后的段落）"""

    text: str
    bbox: Rect  # 全局屏幕逻辑坐标
    score: float = 1.0
    line_count: int = 1
    translation: Optional[str] = None
    translation_source: str = ""
    error: str = ""

    @property
    def normalized_text(self) -> str:
        return self.text.strip()
