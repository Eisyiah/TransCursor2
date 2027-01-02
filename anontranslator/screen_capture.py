from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import List, Optional, Tuple

import mss
import numpy as np
from PyQt6.QtGui import QGuiApplication

from anontranslator.models import Rect


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


def _win32_monitors() -> dict:
    """返回 {device_name: Rect(phys_left, phys_top, phys_w, phys_h)}"""
    result: dict = {}
    try:
        user32 = ctypes.windll.user32
        MONITORENUMPROC = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
        )

        def _cb(hmon, _hdc, _lprc, _lparam) -> bool:
            info = _MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcMonitor
                result[info.szDevice] = Rect(r.left, r.top, max(1, r.right - r.left), max(1, r.bottom - r.top))
            return True

        user32.EnumDisplayMonitors(0, 0, MONITORENUMPROC(_cb), 0)
    except Exception:
        pass
    return result


def get_primary_logical_rect() -> Rect:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return Rect(0, 0, 1920, 1080)
    geo = screen.geometry()
    return Rect(geo.x(), geo.y(), geo.width(), geo.height())


def get_virtual_logical_rect() -> Rect:
    """返回所有显示器合并后的逻辑桌面矩形"""
    screens = QGuiApplication.screens()
    if not screens:
        return get_primary_logical_rect()
    geo = screens[0].geometry()
    for s in screens[1:]:
        geo = geo.united(s.geometry())
    return Rect(geo.x(), geo.y(), geo.width(), geo.height())


def clamp_rect_to_bounds(rect: Rect, bounds: Rect) -> Optional[Rect]:
    """将矩形裁剪到 bounds 内，若无交集则返回 None"""
    x1 = max(rect.left, bounds.left)
    y1 = max(rect.top, bounds.top)
    x2 = min(rect.right, bounds.right)
    y2 = min(rect.bottom, bounds.bottom)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    return Rect(x1, y1, x2 - x1, y2 - y1)


def get_screen_dpr_for_rect(rect: Rect) -> float:
    """获取指定逻辑矩形中心所在屏幕的 DPR（设备像素比）"""
    cx = rect.left + rect.width // 2
    cy = rect.top + rect.height // 2
    for screen in QGuiApplication.screens():
        if screen.geometry().contains(cx, cy):
            return float(screen.devicePixelRatio())
    primary = QGuiApplication.primaryScreen()
    return float(primary.devicePixelRatio()) if primary else 1.0


def _match_screen_and_phys_origin(cx: int, cy: int):
    target_screen = QGuiApplication.primaryScreen()
    for screen in QGuiApplication.screens():
        if screen.geometry().contains(cx, cy):
            target_screen = screen
            break
    if target_screen is None:
        return None, 0, 0, 1.0

    geo = target_screen.geometry()
    dpr = float(target_screen.devicePixelRatio())
    mons = _win32_monitors()
    phys_mon = mons.get(target_screen.name())
    if phys_mon is not None:
        return target_screen, phys_mon.left, phys_mon.top, dpr
    # 兜底：按 DPR 线性换算
    return target_screen, int(round(geo.x() * dpr)), int(round(geo.y() * dpr)), dpr


def logical_to_physical(rect: Rect) -> Tuple[Rect, float]:
    """
    将 Qt 逻辑坐标矩形转为 mss 所需的真实物理像素矩形（支持混合 DPI 与负坐标副屏）。
    同时返回目标屏幕的 dpr。
    """
    cx = rect.left + rect.width // 2
    cy = rect.top + rect.height // 2
    target_screen, phys_ox, phys_oy, dpr = _match_screen_and_phys_origin(cx, cy)
    if target_screen is None:
        return rect, 1.0

    geo = target_screen.geometry()
    rel_x = rect.left - geo.x()
    rel_y = rect.top - geo.y()
    phys_left = phys_ox + int(round(rel_x * dpr))
    phys_top = phys_oy + int(round(rel_y * dpr))
    phys_w = max(1, int(round(rect.width * dpr)))
    phys_h = max(1, int(round(rect.height * dpr)))
    return Rect(phys_left, phys_top, phys_w, phys_h), dpr


def physical_to_logical(rect: Rect) -> Rect:
    """将 Win32 物理像素矩形转为 Qt 逻辑坐标矩形（支持混合 DPI 与负坐标副屏）"""
    cx = rect.left + rect.width // 2
    cy = rect.top + rect.height // 2
    mons = _win32_monitors()
    for screen in QGuiApplication.screens():
        pm = mons.get(screen.name())
        geo = screen.geometry()
        dpr = float(screen.devicePixelRatio())
        if pm is not None:
            if pm.left <= cx <= pm.right and pm.top <= cy <= pm.bottom:
                inv = 1.0 / dpr if dpr > 0 else 1.0
                return Rect(
                    geo.x() + int(round((rect.left - pm.left) * inv)),
                    geo.y() + int(round((rect.top - pm.top) * inv)),
                    max(1, int(round(rect.width * inv))),
                    max(1, int(round(rect.height * inv))),
                )

    # 兜底
    primary = QGuiApplication.primaryScreen()
    dpr = float(primary.devicePixelRatio()) if primary else 1.0
    inv = 1.0 / dpr if dpr > 0 else 1.0
    return Rect(
        int(round(rect.left * inv)),
        int(round(rect.top * inv)),
        max(1, int(round(rect.width * inv))),
        max(1, int(round(rect.height * inv))),
    )


def capture_region_bgr(logical_rect: Rect) -> Tuple[np.ndarray, float]:
    """抓取逻辑屏幕矩形区域（自动裁剪到虚拟桌面边界），返回 (BGR numpy 数组, dpr)"""
    phys_rect, dpr = logical_to_physical(logical_rect)
    with mss.mss() as sct:
        vmon = sct.monitors[0]
        vbounds = Rect(vmon["left"], vmon["top"], vmon["width"], vmon["height"])
        clamped = clamp_rect_to_bounds(phys_rect, vbounds)
        if clamped is None:
            raise ValueError("截图区域超出当前屏幕范围")
        monitor = {
            "left": clamped.left,
            "top": clamped.top,
            "width": clamped.width,
            "height": clamped.height,
        }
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
        return max(global_mean, tile_max * 0.65)
    return global_mean


def compute_changed_subrect(
    img_a: Optional[np.ndarray],
    img_b: np.ndarray,
    pixel_thresh: float = 16.0,
    pad_px: int = 24,
) -> Optional[Rect]:
    """
    计算两帧图像中发生明显变化的局部物理像素包围盒（相对于图像左上角）。
    - 若无变化返回 None。
    - 若局部变化面积 < 45% 原图面积，返回裁剪子区域（用于局部增量 OCR，省 CPU）。
    - 若变化面积过大或尺寸不同，返回整图 Rect(0, 0, w, h)。
    """
    h, w = img_b.shape[:2]
    if img_a is None or img_a.shape != img_b.shape:
        return Rect(0, 0, w, h)

    step_y = max(1, h // 120)
    step_x = max(1, w // 120)
    diff = np.abs(
        img_a[::step_y, ::step_x].astype(np.int16)
        - img_b[::step_y, ::step_x].astype(np.int16)
    ).mean(axis=2)

    ys, xs = np.where(diff >= pixel_thresh)
    if ys.size == 0:
        return None

    x1 = max(0, int(xs.min()) * step_x - pad_px)
    y1 = max(0, int(ys.min()) * step_y - pad_px)
    x2 = min(w, (int(xs.max()) + 1) * step_x + pad_px)
    y2 = min(h, (int(ys.max()) + 1) * step_y + pad_px)

    cw, ch = max(1, x2 - x1), max(1, y2 - y1)
    # 变化面积超过原图 45% 时直接全图 OCR 更划算
    if (cw * ch) >= (w * h * 0.45):
        return Rect(0, 0, w, h)
    # 过小的噪点区域适当扩充到最小识别尺寸
    if cw < 64:
        x1 = max(0, x1 - (64 - cw) // 2)
        cw = min(w - x1, 64)
    if ch < 32:
        y1 = max(0, y1 - (32 - ch) // 2)
        ch = min(h - y1, 32)
    return Rect(x1, y1, cw, ch)
