from __future__ import annotations

import json
import os
import subprocess
import tempfile
from typing import List, Tuple

import cv2
import numpy as np

from anontranslator.models import Rect, TextBlock

_LANG_TAG_MAP = {
    "en": "en-US",
    "ch": "zh-Hans-CN",
    "japan": "ja-JP",
    "korean": "ko-KR",
}

_PS_WINRT_OCR_SCRIPT = r"""
param(
    [string]$ImagePath,
    [string]$LangTag
)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

function Await-WinRT($AsyncOp, $ResultType) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0].MakeGenericMethod($ResultType)
    $task = $asTask.Invoke($null, @($AsyncOp))
    $task.Wait()
    return $task.Result
}

$file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

$engine = $null
if ($LangTag) {
    $lang = New-Object Windows.Globalization.Language($LangTag)
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    }
}
if (-not $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if (-not $engine) {
    throw "No available Windows OCR language pack."
}

$result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = @()
foreach ($line in $result.Lines) {
    $words = @($line.Words)
    if ($words.Count -eq 0) { continue }
    $minX = [double]::MaxValue
    $minY = [double]::MaxValue
    $maxX = [double]::MinValue
    $maxY = [double]::MinValue
    foreach ($w in $words) {
        $r = $w.BoundingRect
        if ($r.X -lt $minX) { $minX = $r.X }
        if ($r.Y -lt $minY) { $minY = $r.Y }
        if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
        if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
    }
    $lines += [PSCustomObject]@{
        text = $line.Text
        x = [int][Math]::Floor($minX)
        y = [int][Math]::Floor($minY)
        w = [int][Math]::Max(1, [Math]::Ceiling($maxX - $minX))
        h = [int][Math]::Max(1, [Math]::Ceiling($maxY - $minY))
    }
}
$stream.Dispose()
ConvertTo-Json -InputObject @($lines) -Compress
"""


class WinRTOCREngine:
    """零额外依赖的 Windows 自带 WinRT OCR（Windows.Media.Ocr，极低内存/CPU）"""

    def __init__(self, lang: str = "en") -> None:
        self._lang = lang
        self._script_path = os.path.join(tempfile.gettempdir(), "anontranslator_winrt_ocr.ps1")
        with open(self._script_path, "w", encoding="utf-8-sig") as f:
            f.write(_PS_WINRT_OCR_SCRIPT)

    def set_lang(self, lang: str) -> None:
        self._lang = lang

    def recognize(
        self,
        image_bgr: np.ndarray,
        region_origin: Tuple[int, int] = (0, 0),
        dpr: float = 1.0,
    ) -> List[TextBlock]:
        if image_bgr is None or image_bgr.size == 0:
            return []

        fd, img_path = tempfile.mkstemp(prefix="anon_winrt_", suffix=".png")
        os.close(fd)
        try:
            cv2.imwrite(img_path, image_bgr)
            lang_tag = _LANG_TAG_MAP.get(self._lang, "en-US")
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    self._script_path,
                    "-ImagePath",
                    img_path,
                    "-LangTag",
                    lang_tag,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=12,
                creationflags=creation_flags,
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"WinRT OCR 失败: {err[:180]}")

            raw = (proc.stdout or "").strip()
            if not raw:
                return []
            data = json.loads(raw)
            if isinstance(data, dict):
                data = [data]

            ox, oy = region_origin
            inv_dpr = 1.0 / dpr if dpr > 0 else 1.0
            blocks: List[TextBlock] = []
            for item in data:
                txt = str(item.get("text", "")).strip()
                if not txt:
                    continue
                gx = ox + int(round(int(item["x"]) * inv_dpr))
                gy = oy + int(round(int(item["y"]) * inv_dpr))
                gw = max(1, int(round(int(item["w"]) * inv_dpr)))
                gh = max(1, int(round(int(item["h"]) * inv_dpr)))
                blocks.append(TextBlock(text=txt, bbox=Rect(gx, gy, gw, gh), score=0.95))
            return blocks
        finally:
            try:
                os.remove(img_path)
            except OSError:
                pass
