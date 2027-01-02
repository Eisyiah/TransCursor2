from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

CONFIG_DIR = Path(os.path.expanduser("~")) / ".transcursor2"
CONFIG_PATH = CONFIG_DIR / "config.json"
CACHE_PATH = CONFIG_DIR / "translation_cache.json"


@dataclass
class AppConfig:
    # 常规与悬停行为
    source_lang: str = "auto"  # auto / en / ja / ko / zh / fr / de / ru
    target_lang: str = "zh-CN"  # zh-CN / zh-TW / en / ja
    hover_delay_ms: int = 80
    hit_padding_px: int = 6
    tooltip_offset_x: int = 18
    tooltip_offset_y: int = 18
    tooltip_font_size: int = 13
    tooltip_opacity: float = 0.94
    tooltip_max_width: int = 440
    show_original_text: bool = False
    show_source_badge: bool = False
    show_highlight_box: bool = False
    show_all_boxes: bool = False  # 调试模式：显示全屏识别框、翻译状态与统计面板
    hide_on_leave_immediately: bool = True

    # OCR 与监控
    ocr_engine: str = "rapidocr"  # rapidocr (ONNX 轻量 PaddleOCR，推荐) / winrt / paddle
    ocr_lang: str = "ch"  # ch (中英混合) / japan / en / korean
    uia_enabled: bool = True  # 优先使用 Windows UI Automation 免 OCR 直读（终端/网页/桌面软件，0 错字）
    merge_paragraphs: bool = True
    skip_numbers_and_symbols: bool = True  # 不翻译纯数字、时间、符号
    skip_chinese: bool = True  # 目标语言为中文时，默认不翻译中文
    restore_last_region: bool = True  # 启动时保留并恢复上一次框选区域
    auto_monitor: bool = True
    monitor_interval_ms: int = 1200
    change_threshold: float = 6.0  # 图像平均像素差异阈值（0~255）
    ocr_min_score: float = 0.45
    last_region: Optional[List[int]] = None  # [left, top, width, height]

    # 翻译引擎
    translator: str = "google"  # google / mymemory / lingva / baidu / youdao / deepl / niutrans / azure / libretranslate / openai
    fallback_translator: str = "mymemory"  # 兼容旧配置
    fallback_chain: List[str] = field(
        default_factory=lambda: ["mymemory", "baidu", "youdao", "niutrans", "deepl", "openai"]
    )  # 多引擎自动轮询备用链（自动跳过未配置 Key 的引擎）
    prefetch_translations: bool = True  # True=自动识别并后台翻译全部文本，仅悬停时显示
    fuzzy_cache_enabled: bool = True  # 近似模糊匹配本地缓存（容忍 OCR 轻微抖动）
    fuzzy_cache_threshold: float = 0.92
    glossary: dict = field(default_factory=dict)  # 固定术语表：{"原文": "指定译文"}
    lingva_url: str = "https://lingva.ml"
    baidu_app_id: str = ""
    baidu_api_key: str = ""
    youdao_app_key: str = ""
    youdao_app_secret: str = ""
    niutrans_api_key: str = ""
    azure_api_key: str = ""
    azure_region: str = "eastasia"
    deepl_api_key: str = ""
    libretranslate_url: str = "https://libretranslate.com"
    libretranslate_api_key: str = ""
    openai_base_url: str = "https://api.deepseek.com/v1"
    openai_api_key: str = ""
    openai_model: str = "deepseek-chat"
    openai_system_prompt: str = (
        "你是一个专业的屏幕翻译助手。请将用户提供的文本准确、自然地翻译为{target_lang}。"
        "只输出译文，不要解释，不要加引号。"
    )
    request_timeout_s: float = 8.0

    # UI 状态
    control_bar_pos: Optional[List[int]] = None
    start_minimized_to_tray: bool = False
    hotkeys: dict = field(
        default_factory=lambda: {
            "select_region": "Ctrl+Shift+O",
            "scan_now": "Ctrl+Shift+S",
            "toggle_enabled": "Ctrl+Shift+T",
            "toggle_boxes": "Ctrl+Shift+B",
            "copy_translation": "Ctrl+Shift+C",
            "retranslate_hovered": "Ctrl+Shift+R",
            "translate_long_region": "Ctrl+Shift+L",
        }
    )


def load_config() -> AppConfig:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        cfg = AppConfig()
        save_config(cfg)
        return cfg
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        defaults = asdict(AppConfig())
        merged = {**defaults, **{k: v for k, v in data.items() if k in defaults}}
        if isinstance(merged.get("hotkeys"), dict):
            merged["hotkeys"] = {**defaults["hotkeys"], **merged["hotkeys"]}
        if not isinstance(merged.get("glossary"), dict):
            merged["glossary"] = {}
        return AppConfig(**merged)
    except Exception:
        return AppConfig()


def save_config(cfg: AppConfig) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
