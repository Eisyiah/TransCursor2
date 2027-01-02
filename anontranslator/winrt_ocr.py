from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
from typing import List, Optional, Tuple

import cv2
import numpy as np

from anontranslator.models import Rect, TextBlock

_LANG_TAG_MAP = {
    "en": "en-US",
    "ch": "zh-Hans-CN",
    "japan": "ja-JP",
    "korean": "ko-KR",
}

# 常驻 PowerShell WinRT OCR 服务脚本：仅初始化一次 WinRT 类型与引擎，
# 之后循环从 stdin 读取 "<image_path>\t<lang_tag>" 并输出单行 JSON（延迟从 ~1.1s 降至 ~0.1s）
_PS_WINRT_DAEMON_SCRIPT = r"""
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($AsyncOp, $ResultType) {
    $task = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($AsyncOp))
    $task.Wait()
    return $task.Result
}

$engines = @{}
function Get-OcrEngine($tag) {
    $key = if ($tag) { $tag } else { "__default__" }
    if ($engines.ContainsKey($key)) { return $engines[$key] }
    $eng = $null
    if ($tag) {
        try {
            $lang = New-Object Windows.Globalization.Language($tag)
            if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) {
                $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
            }
        } catch {}
    }
    if (-not $eng) {
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }
    $engines[$key] = $eng
    return $eng
}

[Console]::Out.WriteLine("READY")
[Console]::Out.Flush()

while ($true) {
    $req = [Console]::In.ReadLine()
    if ($null -eq $req) { break }
    if ($req -eq "__EXIT__") { break }
    try {
        $parts = $req -split "`t", 2
        $imgPath = $parts[0]
        $langTag = if ($parts.Count -gt 1) { $parts[1] } else { "" }

        $engine = Get-OcrEngine $langTag
        if (-not $engine) {
            [Console]::Out.WriteLine('{"ok":false,"err":"No available Windows OCR language pack"}')
            [Console]::Out.Flush()
            continue
        }

        $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
        $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $stream.Dispose()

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
        $payload = [PSCustomObject]@{ ok = $true; lines = @($lines) }
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject $payload -Depth 4 -Compress))
        [Console]::Out.Flush()
    } catch {
        $msg = $_.Exception.Message -replace '[\r\n"]', ' '
        [Console]::Out.WriteLine("{`"ok`":false,`"err`":`"$msg`"}")
        [Console]::Out.Flush()
    }
}
"""


class WinRTOCREngine:
    """常驻管道式 Windows 自带 WinRT OCR（首次预热后 ~50–150ms/帧，零额外依赖）"""

    def __init__(self, lang: str = "en") -> None:
        self._lang = lang
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._script_path = os.path.join(tempfile.gettempdir(), "anontranslator_winrt_daemon.ps1")
        with open(self._script_path, "w", encoding="utf-8-sig") as f:
            f.write(_PS_WINRT_DAEMON_SCRIPT)

    def set_lang(self, lang: str) -> None:
        self._lang = lang

    def _ensure_daemon(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self.close()
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                self._script_path,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creation_flags,
        )
        assert proc.stdout is not None
        ready = proc.stdout.readline().strip()
        if ready != "READY":
            err = (proc.stderr.read() if proc.stderr else "").strip()
            proc.kill()
            raise RuntimeError(f"WinRT OCR 常驻服务启动失败: {err[:180]}")
        self._proc = proc
        return proc

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write("__EXIT__\n")
                proc.stdin.flush()
                proc.wait(timeout=1.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def recognize(
        self,
        image_bgr: np.ndarray,
        region_origin: Tuple[int, int] = (0, 0),
        dpr: float = 1.0,
    ) -> List[TextBlock]:
        if image_bgr is None or image_bgr.size == 0:
            return []

        # BMP 无压缩编码极快（~1ms），且 BitmapDecoder 原生支持
        fd, img_path = tempfile.mkstemp(prefix="anon_winrt_", suffix=".bmp")
        os.close(fd)
        try:
            cv2.imwrite(img_path, image_bgr)
            lang_tag = _LANG_TAG_MAP.get(self._lang, "en-US")

            with self._lock:
                proc = self._ensure_daemon()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(f"{img_path}\t{lang_tag}\n")
                proc.stdin.flush()
                line = proc.stdout.readline().strip()
                if not line:
                    # 进程意外退出，自动重启重试一次
                    self.close()
                    proc = self._ensure_daemon()
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(f"{img_path}\t{lang_tag}\n")
                    proc.stdin.flush()
                    line = proc.stdout.readline().strip()

            if not line:
                return []
            resp = json.loads(line)
            if not resp.get("ok"):
                raise RuntimeError(f"WinRT OCR 失败: {resp.get('err', '未知错误')}")

            data = resp.get("lines") or []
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
