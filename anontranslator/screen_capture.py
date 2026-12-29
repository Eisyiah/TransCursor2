from __future__ import annotations

from typing import Optional, Tuple

import mss
import numpy as np
from PyQt6.QtGui import QGuiApplication

from anontranslator.models import Rect


def get_primary_logical_rect() -> Rect:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return Rect(0, 0, 1920, 1080)
    geo = screen.geometry()
    return Rect(geo.x(), geo.y(), geo.width(), geo.height())


def get_screen_dpr_for_rect(rect: Rect) -> float:
    """获取指定逻辑矩形中心所在屏幕的 DPR（设备像素比）"""
    cx = rect.left + rect.width // 2
    cy = rect.top + rect.height // 2
    for screen in QGuiApplication.screens():
        if screen.geometry().contains(cx, cy):
            return float(screen.devicePixelRatio())
    primary = QGuiApplication.primaryScreen()
    return float(primary.devicePixelRatio()) if primary else 1.0


def logical_to_physical(rect: Rect) -> Tuple[Rect, float]:
    """将 Qt 逻辑坐标矩形转为 mss 所需的物理像素矩形，同时返回 dpr"""
    cx = rect.left + rect.width // 2
    cy = rect.top + rect.height // 2
    target_screen = QGuiApplication.primaryScreen()
    for screen in QGuiApplication.screens():
        if screen.geometry().contains(cx, cy):
            target_screen = screen
            break

    if target_screen is None:
        return rect, 1.0

    geo = target_screen.geometry()
    dpr = float(target_screen.devicePixelRatio())
    # 在 Windows 高 DPI 下，屏幕左上角相对虚拟桌面原点的偏移也可能涉及 DPR
    rel_x = rect.left - geo.x()
    rel_y = rect.top - geo.y()
    phys_left = int(round(geo.x() * dpr + rel_x * dpr))
    phys_top = int(round(geo.y() * dpr + rel_y * dpr))
    phys_w = max(1, int(round(rect.width * dpr)))
    phys_h = max(1, int(round(rect.height * dpr)))
    return Rect(phys_left, phys_top, phys_w, phys_h), dpr


def capture_region_bgr(logical_rect: Rect) -> Tuple[np.ndarray, float]:
    """抓取逻辑屏幕矩形区域，返回 (BGR numpy 数组, dpr)"""
    phys_rect, dpr = logical_to_physical(logical_rect)
    monitor = {
        "left": phys_rect.left,
        "top": phys_rect.top,
        "width": phys_rect.width,
        "height": phys_rect.height,
    }
    with mss.mss() as sct:
        shot = sct.grab(monitor)
        arr = np.asarray(shot, dtype=np.uint8)  # BGRA
        bgr = arr[:, :, :3].copy()
    return bgr, dpr


def compute_image_diff(img_a: Optional[np.ndarray], img_b: np.ndarray) -> float:
    """
    快速下采样计算两帧图像差异 (0~255)：
    同时检查整体均值与 4x4 分块最大差异，确保静态大背景里只换了一行字幕也能及时触发 OCR。
    """
    if img_a is None or img_a.shape != img_b.shape:
        return 255.0
    step_y = max(1, img_b.shape[0] // 120)
    step_x = max(1, img_b.shape[1] // 120)
    diff = np.abs(
        img_a[::step_y, ::step_x].astype(np.int16)
        - img_b[::step_y, ::step_x].astype(np.int16)
    )
    global_mean = float(np.mean(diff))
    h, w = diff.shape[:2]
    if h >= 16 and w >= 16:
        gh, gw = h // 4, w // 4
        tile_max = 0.0
        for r in range(4):
            for c in range(4):
                tm = float(np.mean(diff[r * gh : (r + 1) * gh, c * gw : (c + 1) * gw]))
                if tm > tile_max:
                    tile_max = tm
        # 若某一小块变化很明显，按一定权重抬高差异分数
        return max(global_mean, tile_max * 0.65)
    return global_mean
