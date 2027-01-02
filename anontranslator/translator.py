from __future__ import annotations

from contextlib import contextmanager
from difflib import SequenceMatcher
import hashlib
import json
import random
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Optional, Tuple

import requests

from config import CACHE_PATH, CONFIG_DIR, AppConfig

CACHE_DB_PATH = CONFIG_DIR / "translation_cache.db"

_TARGET_LANG_NAMES = {
    "zh-CN": "简体中文",
    "zh-TW": "繁体中文",
    "en": "英语",
    "ja": "日语",
    "ko": "韩语",
}

_WS_RE = re.compile(r"\s+")
# 仅包含数字、空白或常见标点符号（含 #16、12:34、100%、2026/12/29、v1.2.3）
_NO_NEED_TRANSLATE_RE = re.compile(r"^[\d\s\W_]+$", re.UNICODE)
_SIMPLE_NUM_TAG_RE = re.compile(r"^[#vV]?\d+(?:[.,:/\-]\d+)*[%°℃℉kKmMgGbB]?$")


def normalize_cache_text(text: str) -> str:
    """归一化文本：折叠连续空白与换行，提升缓存命中率"""
    return _WS_RE.sub(" ", text or "").strip()


def is_chinese_text(text: str) -> bool:
    """判断文本是否主要为中文（包含假名或韩文时返回 False，避免误跳日文/韩文）"""
    if not text:
        return False
    has_kana = False
    has_hangul = False
    cjk_count = 0
    latin_count = 0
    for ch in text:
        if "\u3040" <= ch <= "\u30ff":
            has_kana = True
        elif "\uac00" <= ch <= "\ud7af":
            has_hangul = True
        elif "\u4e00" <= ch <= "\u9fff":
            cjk_count += 1
        elif ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
            latin_count += 1
    if has_kana or has_hangul or cjk_count == 0:
        return False
    if latin_count == 0:
        return True
    return (cjk_count / (cjk_count + latin_count)) >= 0.45


def should_skip_translation(
    text: str,
    target_lang: str = "zh-CN",
    skip_numbers: bool = True,
    skip_chinese: bool = True,
) -> bool:
    cleaned = normalize_cache_text(text)
    if not cleaned:
        return True
    if skip_numbers:
        if _NO_NEED_TRANSLATE_RE.match(cleaned) or _SIMPLE_NUM_TAG_RE.match(cleaned):
            return True
    if skip_chinese and (target_lang or "").lower().startswith("zh"):
        if is_chinese_text(cleaned):
            return True
    return False


class TranslationCache:
    """
    基于 SQLite 的持久化翻译记忆缓存（Translation Memory）。
    特性：
    - 即时落盘，异常退出不丢缓存
    - 自动从旧版 translation_cache.json 迁移
    - 记录命中次数 hit_count 与更新时间
    - 支持统计、导入、导出 JSON 备份
    """

    def __init__(self, db_path: Path = CACHE_DB_PATH) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._mem: Dict[str, Tuple[str, str]] = {}
        self._init_db()
        self._migrate_legacy_json()

    @contextmanager
    def _connect(self):
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS translations (
                        cache_key TEXT PRIMARY KEY,
                        engine TEXT NOT NULL,
                        src_lang TEXT NOT NULL,
                        tgt_lang TEXT NOT NULL,
                        orig_text TEXT NOT NULL,
                        norm_text TEXT NOT NULL,
                        translated TEXT NOT NULL,
                        actual_source TEXT NOT NULL,
                        hit_count INTEGER NOT NULL DEFAULT 0,
                        updated_at INTEGER NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_norm_tgt ON translations (norm_text, tgt_lang)"
                )

    def _migrate_legacy_json(self) -> None:
        if not CACHE_PATH.exists():
            return
        try:
            raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not raw:
                return
            now = int(time.time())
            rows = []
            for k, v in raw.items():
                if not isinstance(v, list) or len(v) != 2:
                    continue
                parts = str(k).split("|", 3)
                if len(parts) != 4:
                    continue
                engine, src, tgt, orig = parts
                norm = normalize_cache_text(orig)
                rows.append(
                    (
                        self._make_key(engine, src, tgt, norm),
                        engine,
                        src,
                        tgt,
                        orig,
                        norm,
                        str(v[0]),
                        str(v[1]),
                        0,
                        now,
                    )
                )
            if rows:
                with self._lock:
                    with self._connect() as conn:
                        conn.executemany(
                            """
                            INSERT OR IGNORE INTO translations
                            (cache_key, engine, src_lang, tgt_lang, orig_text, norm_text,
                             translated, actual_source, hit_count, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            rows,
                        )
        except Exception:
            pass

    @staticmethod
    def _make_key(engine: str, src: str, tgt: str, norm_text: str) -> str:
        return f"{engine}|{src}|{tgt}|{norm_text}"

    def get(
        self,
        engine: str,
        src: str,
        tgt: str,
        text: str,
        count_hit: bool = True,
        allow_fuzzy: bool = True,
        fuzzy_threshold: float = 0.92,
    ) -> Optional[Tuple[str, str]]:
        norm = normalize_cache_text(text)
        if not norm:
            return None
        key = self._make_key(engine, src, tgt, norm)

        with self._lock:
            val = self._mem.get(key)
            if val is not None:
                if count_hit:
                    try:
                        with self._connect() as conn:
                            conn.execute(
                                "UPDATE translations SET hit_count = hit_count + 1 WHERE cache_key = ?",
                                (key,),
                            )
                    except Exception:
                        pass
                return val

            try:
                with self._connect() as conn:
                    # 1. 优先精确匹配 (engine + src + tgt + norm_text)
                    row = conn.execute(
                        "SELECT cache_key, translated, actual_source FROM translations WHERE cache_key = ?",
                        (key,),
                    ).fetchone()
                    # 2. 次选复用同一目标语言、同一归一化原文的已有译文（换引擎/源语言也能直接导入）
                    if row is None:
                        row = conn.execute(
                            """
                            SELECT cache_key, translated, actual_source FROM translations
                            WHERE norm_text = ? AND tgt_lang = ?
                            ORDER BY updated_at DESC LIMIT 1
                            """,
                            (norm, tgt),
                        ).fetchone()
                    # 3. 近似模糊匹配：容忍 OCR 轻微抖动（少一个标点/认错 1 个字符）
                    is_fuzzy = False
                    if row is None and allow_fuzzy and len(norm) >= 6:
                        nlen = len(norm)
                        tol = max(2, int(nlen * 0.12))
                        candidates = conn.execute(
                            """
                            SELECT cache_key, norm_text, translated, actual_source FROM translations
                            WHERE tgt_lang = ? AND LENGTH(norm_text) BETWEEN ? AND ?
                            ORDER BY updated_at DESC LIMIT 150
                            """,
                            (tgt, max(1, nlen - tol), nlen + tol),
                        ).fetchall()
                        best_ratio = 0.0
                        best_row = None
                        norm_low = norm.lower()
                        for c_key, c_norm, c_trans, c_src in candidates:
                            ratio = SequenceMatcher(None, norm_low, str(c_norm).lower()).ratio()
                            if ratio > best_ratio:
                                best_ratio = ratio
                                best_row = (c_key, c_trans, c_src)
                        if best_row is not None and best_ratio >= fuzzy_threshold:
                            row = best_row
                            is_fuzzy = True

                    if row is None:
                        return None
                    matched_key, translated, actual_source = row
                    if count_hit:
                        conn.execute(
                            "UPDATE translations SET hit_count = hit_count + 1 WHERE cache_key = ?",
                            (matched_key,),
                        )
                    src_label = f"近似 · {actual_source}" if is_fuzzy else str(actual_source)
                    res = (str(translated), src_label)
                    if not is_fuzzy:
                        self._mem[key] = res
                    return res
            except Exception:
                return None

    def set(
        self,
        engine: str,
        src: str,
        tgt: str,
        text: str,
        translated: str,
        actual_source: str,
    ) -> None:
        norm = normalize_cache_text(text)
        if not norm or not translated:
            return
        key = self._make_key(engine, src, tgt, norm)
        now = int(time.time())
        with self._lock:
            self._mem[key] = (translated, actual_source)
            try:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO translations
                        (cache_key, engine, src_lang, tgt_lang, orig_text, norm_text,
                         translated, actual_source, hit_count, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                        ON CONFLICT(cache_key) DO UPDATE SET
                            translated = excluded.translated,
                            actual_source = excluded.actual_source,
                            updated_at = excluded.updated_at
                        """,
                        (key, engine, src, tgt, text.strip(), norm, translated, actual_source, now),
                    )
            except Exception:
                pass

    def stats(self) -> Tuple[int, int]:
        """返回 (缓存条目总数, 累计命中次数)"""
        with self._lock:
            try:
                with self._connect() as conn:
                    row = conn.execute(
                        "SELECT COUNT(*), COALESCE(SUM(hit_count), 0) FROM translations"
                    ).fetchone()
                    return int(row[0]), int(row[1])
            except Exception:
                return 0, 0

    def recent(self, limit: int = 120, query: str = "") -> list:
        """返回最近的翻译记录列表 [(cache_key, orig_text, translated, actual_source, hit_count, updated_at), ...]"""
        q = (query or "").strip()
        with self._lock:
            try:
                with self._connect() as conn:
                    if q:
                        like = f"%{q}%"
                        rows = conn.execute(
                            """
                            SELECT cache_key, orig_text, translated, actual_source, hit_count, updated_at
                            FROM translations
                            WHERE orig_text LIKE ? OR translated LIKE ?
                            ORDER BY updated_at DESC LIMIT ?
                            """,
                            (like, like, int(limit)),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            """
                            SELECT cache_key, orig_text, translated, actual_source, hit_count, updated_at
                            FROM translations
                            ORDER BY updated_at DESC LIMIT ?
                            """,
                            (int(limit),),
                        ).fetchall()
                    return list(rows)
            except Exception:
                return []

    def update_translation(self, cache_key: str, new_translated: str) -> bool:
        """手动修正某条缓存译文并立即落盘（清空内存缓存确保立刻生效）"""
        cleaned = (new_translated or "").strip()
        if not cache_key or not cleaned:
            return False
        now = int(time.time())
        with self._lock:
            self._mem.clear()
            try:
                with self._connect() as conn:
                    cur = conn.execute(
                        """
                        UPDATE translations
                        SET translated = ?, actual_source = '手动修正', updated_at = ?
                        WHERE cache_key = ?
                        """,
                        (cleaned, now, cache_key),
                    )
                    return cur.rowcount > 0
            except Exception:
                return False

    def delete_entry(self, cache_key: str) -> bool:
        if not cache_key:
            return False
        with self._lock:
            self._mem.clear()
            try:
                with self._connect() as conn:
                    cur = conn.execute("DELETE FROM translations WHERE cache_key = ?", (cache_key,))
                    return cur.rowcount > 0
            except Exception:
                return False

    def export_json(self, path: Path) -> int:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT engine, src_lang, tgt_lang, orig_text, translated, actual_source, hit_count, updated_at
                    FROM translations ORDER BY updated_at DESC
                    """
                ).fetchall()
        items = [
            {
                "engine": r[0],
                "src_lang": r[1],
                "tgt_lang": r[2],
                "orig_text": r[3],
                "translated": r[4],
                "actual_source": r[5],
                "hit_count": r[6],
                "updated_at": r[7],
            }
            for r in rows
        ]
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(items)

    def import_json(self, path: Path) -> int:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("缓存文件格式不正确（应为 JSON 数组）")
        now = int(time.time())
        rows = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            orig = str(item.get("orig_text", "")).strip()
            trans = str(item.get("translated", "")).strip()
            if not orig or not trans:
                continue
            engine = str(item.get("engine", "google"))
            src = str(item.get("src_lang", "auto"))
            tgt = str(item.get("tgt_lang", "zh-CN"))
            actual = str(item.get("actual_source", engine))
            norm = normalize_cache_text(orig)
            rows.append(
                (
                    self._make_key(engine, src, tgt, norm),
                    engine,
                    src,
                    tgt,
                    orig,
                    norm,
                    trans,
                    actual,
                    int(item.get("hit_count", 0)),
                    int(item.get("updated_at", now)),
                )
            )
        with self._lock:
            self._mem.clear()
            with self._connect() as conn:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO translations
                    (cache_key, engine, src_lang, tgt_lang, orig_text, norm_text,
                     translated, actual_source, hit_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
        return len(rows)

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()
            try:
                with self._connect() as conn:
                    conn.execute("DELETE FROM translations")
            except Exception:
                pass

    def save(self) -> None:
        # SQLite 已即时落盘，保留空方法以兼容调用
        pass


class TranslatorService:
    """多源翻译服务：Google 免 Key / MyMemory 免 Key / OpenAI 兼容 API（含自动回退与 SQLite 缓存）"""

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._cache = TranslationCache()
        self._cooldown_until: Dict[str, float] = {}
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
                )
            }
        )

    def update_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg

    def clear_cache(self) -> None:
        self._cache.clear()

    def cache_stats(self) -> Tuple[int, int]:
        return self._cache.stats()

    def recent_translations(self, limit: int = 120, query: str = "") -> list:
        return self._cache.recent(limit=limit, query=query)

    def update_cached_translation(self, cache_key: str, new_translated: str) -> bool:
        return self._cache.update_translation(cache_key, new_translated)

    def delete_cached_translation(self, cache_key: str) -> bool:
        return self._cache.delete_entry(cache_key)

    def _is_engine_configured(self, engine: str) -> bool:
        """判断需 Key 引擎是否已填入凭据（备用链中未配置的引擎自动跳过，避免无意义报错）"""
        if engine in ("google", "mymemory", "lingva", "libretranslate"):
            return True
        if engine == "baidu":
            return bool((self._cfg.baidu_app_id or "").strip() and (self._cfg.baidu_api_key or "").strip())
        if engine == "youdao":
            return bool((self._cfg.youdao_app_key or "").strip() and (self._cfg.youdao_app_secret or "").strip())
        if engine == "niutrans":
            return bool((self._cfg.niutrans_api_key or "").strip())
        if engine == "azure":
            return bool((self._cfg.azure_api_key or "").strip())
        if engine == "deepl":
            return bool((self._cfg.deepl_api_key or "").strip())
        if engine == "openai":
            url = (self._cfg.openai_base_url or "").strip()
            model = (self._cfg.openai_model or "").strip()
            key = (self._cfg.openai_api_key or "").strip()
            # 本地 Ollama 允许无 Key，云端 API 需填 Key
            is_local = "localhost" in url or "127.0.0.1" in url
            return bool(url and model and (key or is_local))
        return False

    def _build_engine_chain(self) -> list:
        primary = self._cfg.translator or "google"
        engines = [primary]
        chain = list(self._cfg.fallback_chain or [])
        legacy_fb = self._cfg.fallback_translator or "none"
        if legacy_fb != "none" and legacy_fb not in chain:
            chain.insert(0, legacy_fb)
        for eng in chain:
            if eng and eng != "none" and eng not in engines and self._is_engine_configured(eng):
                engines.append(eng)
        return engines

    def export_cache(self, path: Path) -> int:
        return self._cache.export_json(path)

    def import_cache(self, path: Path) -> int:
        return self._cache.import_json(path)

    def flush_cache(self) -> None:
        self._cache.save()

    def _lookup_glossary(self, text: str) -> Optional[str]:
        glossary = self._cfg.glossary
        if not glossary or not isinstance(glossary, dict):
            return None
        norm = normalize_cache_text(text).lower()
        for src_term, tgt_term in glossary.items():
            if normalize_cache_text(str(src_term)).lower() == norm:
                val = str(tgt_term).strip()
                if val:
                    return val
        return None

    def _matching_glossary_hint(self, text: str) -> str:
        glossary = self._cfg.glossary
        if not glossary or not isinstance(glossary, dict):
            return ""
        low = text.lower()
        hits = []
        for src_term, tgt_term in glossary.items():
            s = str(src_term).strip()
            t = str(tgt_term).strip()
            if s and t and s.lower() in low:
                hits.append(f"- {s} => {t}")
        if not hits:
            return ""
        return "\n请严格按以下术语表翻译：\n" + "\n".join(hits[:25])

    def should_skip(self, text: str) -> bool:
        return should_skip_translation(
            text,
            target_lang=self._cfg.target_lang or "zh-CN",
            skip_numbers=bool(self._cfg.skip_numbers_and_symbols),
            skip_chinese=bool(self._cfg.skip_chinese),
        )

    def get_cached_only(self, text: str) -> Optional[Tuple[str, str]]:
        """仅查询术语表与本地缓存（零网络请求）"""
        cleaned = text.strip()
        if self.should_skip(cleaned):
            return None
        pinned = self._lookup_glossary(cleaned)
        if pinned is not None:
            return pinned, "术语"
        src = self._cfg.source_lang or "auto"
        tgt = self._cfg.target_lang or "zh-CN"
        primary = self._cfg.translator or "google"
        cached = self._cache.get(
            primary,
            src,
            tgt,
            cleaned,
            count_hit=True,
            allow_fuzzy=bool(self._cfg.fuzzy_cache_enabled),
            fuzzy_threshold=float(self._cfg.fuzzy_cache_threshold or 0.92),
        )
        if cached is not None:
            translated, actual_source = cached
            badge = actual_source if actual_source.startswith(("缓存", "近似")) else f"缓存 · {actual_source}"
            return translated, badge
        return None

    def translate(self, text: str, bypass_cache: bool = False) -> Tuple[str, str]:
        """返回 (译文, 实际使用的翻译源名称)；失败时抛出 RuntimeError"""
        cleaned = text.strip()
        if not cleaned or self.should_skip(cleaned):
            return "", ""

        pinned = self._lookup_glossary(cleaned)
        if pinned is not None:
            return pinned, "术语"

        src = self._cfg.source_lang or "auto"
        tgt = self._cfg.target_lang or "zh-CN"
        primary = self._cfg.translator or "google"
        fallback = self._cfg.fallback_translator or "none"

        if not bypass_cache:
            cached = self._cache.get(
                primary,
                src,
                tgt,
                cleaned,
                count_hit=True,
                allow_fuzzy=bool(self._cfg.fuzzy_cache_enabled),
                fuzzy_threshold=float(self._cfg.fuzzy_cache_threshold or 0.92),
            )
            if cached is not None:
                translated, actual_source = cached
                badge = actual_source if actual_source.startswith(("缓存", "近似")) else f"缓存 · {actual_source}"
                return translated, badge

        engines = self._build_engine_chain()

        now = time.monotonic()
        errors = []
        for engine in engines:
            label = self._engine_label(engine)
            cool_until = self._cooldown_until.get(engine, 0.0)
            if now < cool_until:
                remain = int(cool_until - now)
                errors.append(f"{label}: 限流冷却中({remain}s)")
                continue
            try:
                result = self._call_engine(engine, cleaned, src, tgt)
                if result:
                    self._cache.set(primary, src, tgt, cleaned, result, label)
                    return result, label
            except Exception as exc:
                msg = str(exc)
                if "429" in msg:
                    # 触发 429 限流时冷却 60 秒，避免反复请求加重封禁
                    self._cooldown_until[engine] = time.monotonic() + 60.0
                errors.append(f"{label}: {msg}")

        raise RuntimeError(" | ".join(errors) or "翻译失败")

    @staticmethod
    def _engine_label(engine: str) -> str:
        return {
            "google": "Google",
            "mymemory": "MyMemory",
            "lingva": "Lingva",
            "baidu": "百度翻译",
            "youdao": "有道翻译",
            "niutrans": "小牛翻译",
            "azure": "微软 Azure",
            "deepl": "DeepL",
            "libretranslate": "LibreTranslate",
            "openai": "LLM API",
        }.get(engine, engine)

    def _call_engine(self, engine: str, text: str, src: str, tgt: str) -> str:
        timeout = float(self._cfg.request_timeout_s or 8.0)
        if engine == "google":
            return self._translate_google(text, src, tgt, timeout)
        if engine == "mymemory":
            return self._translate_mymemory(text, src, tgt, timeout)
        if engine == "lingva":
            return self._translate_lingva(text, src, tgt, timeout)
        if engine == "baidu":
            return self._translate_baidu(text, src, tgt, timeout)
        if engine == "youdao":
            return self._translate_youdao(text, src, tgt, timeout)
        if engine == "niutrans":
            return self._translate_niutrans(text, src, tgt, timeout)
        if engine == "azure":
            return self._translate_azure(text, src, tgt, timeout)
        if engine == "deepl":
            return self._translate_deepl(text, src, tgt, timeout)
        if engine == "libretranslate":
            return self._translate_libretranslate(text, src, tgt, timeout)
        if engine == "openai":
            return self._translate_openai(text, tgt, timeout)
        raise ValueError(f"未知翻译引擎: {engine}")

    def _translate_lingva(self, text: str, src: str, tgt: str, timeout: float) -> str:
        from urllib.parse import quote

        base = (self._cfg.lingva_url or "https://lingva.ml").rstrip("/")
        lang_map = {"auto": "auto", "zh-CN": "zh", "zh-TW": "zh_HANT", "en": "en", "ja": "ja", "ko": "ko"}
        sl = lang_map.get(src, "auto")
        tl = lang_map.get(tgt, "zh")
        url = f"{base}/api/v1/{sl}/{tl}/{quote(text, safe='')}"
        resp = self._session.get(url, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        translated = str(data.get("translation", "")).strip()
        if not translated:
            raise RuntimeError("Lingva 未返回译文")
        return translated

    def _translate_niutrans(self, text: str, src: str, tgt: str, timeout: float) -> str:
        api_key = (self._cfg.niutrans_api_key or "").strip()
        if not api_key:
            raise RuntimeError("未配置小牛翻译 API Key")
        lang_map = {"auto": "auto", "zh-CN": "zh", "zh-TW": "cht", "en": "en", "ja": "ja", "ko": "ko", "fr": "fr", "de": "de", "ru": "ru"}
        resp = self._session.post(
            "https://api.niutrans.com/NiuTransServer/translation",
            json={
                "from": lang_map.get(src, "auto"),
                "to": lang_map.get(tgt, "zh"),
                "apikey": api_key,
                "src_text": text,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("error_code"):
            raise RuntimeError(f"小牛错误 {data.get('error_code')}: {data.get('error_msg', '')}".strip())
        translated = str(data.get("tgt_text", "")).strip()
        if not translated:
            raise RuntimeError("小牛翻译未返回译文")
        return translated

    def _translate_azure(self, text: str, src: str, tgt: str, timeout: float) -> str:
        api_key = (self._cfg.azure_api_key or "").strip()
        region = (self._cfg.azure_region or "eastasia").strip()
        if not api_key:
            raise RuntimeError("未配置微软 Azure Translator API Key")
        tgt_map = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "en": "en", "ja": "ja", "ko": "ko"}
        params: dict = {"api-version": "3.0", "to": tgt_map.get(tgt, "zh-Hans")}
        if src and src != "auto":
            params["from"] = src.replace("zh-CN", "zh-Hans").replace("zh-TW", "zh-Hant")
        resp = self._session.post(
            "https://api.cognitive.microsofttranslator.com/translate",
            params=params,
            headers={
                "Ocp-Apim-Subscription-Key": api_key,
                "Ocp-Apim-Subscription-Region": region,
                "Content-Type": "application/json",
            },
            json=[{"Text": text}],
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data or not data[0].get("translations"):
            raise RuntimeError("Azure 未返回译文")
        return str(data[0]["translations"][0].get("text", "")).strip()

    def _translate_youdao(self, text: str, src: str, tgt: str, timeout: float) -> str:
        app_key = (self._cfg.youdao_app_key or "").strip()
        app_secret = (self._cfg.youdao_app_secret or "").strip()
        if not app_key or not app_secret:
            raise RuntimeError("未配置有道智云 AppKey 或密钥")
        lang_map = {
            "auto": "auto",
            "zh-CN": "zh-CHS",
            "zh-TW": "zh-CHT",
            "en": "en",
            "ja": "ja",
            "ko": "ko",
            "fr": "fr",
            "de": "de",
            "ru": "ru",
        }
        curtime = str(int(time.time()))
        salt = str(uuid.uuid4())
        q_input = text if len(text) <= 20 else f"{text[:10]}{len(text)}{text[-10:]}"
        sign_str = f"{app_key}{q_input}{salt}{curtime}{app_secret}"
        sign = hashlib.sha256(sign_str.encode("utf-8")).hexdigest()
        resp = self._session.post(
            "https://openapi.youdao.com/api",
            data={
                "q": text,
                "from": lang_map.get(src, "auto"),
                "to": lang_map.get(tgt, "zh-CHS"),
                "appKey": app_key,
                "salt": salt,
                "sign": sign,
                "signType": "v3",
                "curtime": curtime,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        err = str(data.get("errorCode", "0"))
        if err != "0":
            raise RuntimeError(f"有道错误码 {err}")
        parts = data.get("translation") or []
        if not parts:
            raise RuntimeError("有道未返回译文")
        return "\n".join(str(p).strip() for p in parts).strip()

    def _translate_deepl(self, text: str, src: str, tgt: str, timeout: float) -> str:
        api_key = (self._cfg.deepl_api_key or "").strip()
        if not api_key:
            raise RuntimeError("未配置 DeepL API Key")
        endpoint = (
            "https://api-free.deepl.com/v2/translate"
            if api_key.endswith(":fx")
            else "https://api.deepl.com/v2/translate"
        )
        tgt_map = {
            "zh-CN": "ZH-HANS",
            "zh-TW": "ZH-HANT",
            "en": "EN",
            "ja": "JA",
            "ko": "KO",
        }
        src_map = {
            "zh-CN": "ZH",
            "zh-TW": "ZH",
            "en": "EN",
            "ja": "JA",
            "ko": "KO",
            "fr": "FR",
            "de": "DE",
            "ru": "RU",
        }
        payload: dict = {"text": [text], "target_lang": tgt_map.get(tgt, "ZH-HANS")}
        if src != "auto" and src in src_map:
            payload["source_lang"] = src_map[src]
        resp = self._session.post(
            endpoint,
            headers={"Authorization": f"DeepL-Auth-Key {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        trans = data.get("translations") or []
        if not trans:
            raise RuntimeError("DeepL 未返回译文")
        return str(trans[0].get("text", "")).strip()

    def _translate_libretranslate(self, text: str, src: str, tgt: str, timeout: float) -> str:
        base_url = (self._cfg.libretranslate_url or "").rstrip("/")
        if not base_url:
            raise RuntimeError("未配置 LibreTranslate 服务地址")
        endpoint = base_url if base_url.endswith("/translate") else f"{base_url}/translate"
        lang_map = {
            "auto": "auto",
            "zh-CN": "zh-Hans",
            "zh-TW": "zh-Hant",
            "en": "en",
            "ja": "ja",
            "ko": "ko",
            "fr": "fr",
            "de": "de",
            "ru": "ru",
        }
        payload = {
            "q": text,
            "source": lang_map.get(src, "auto"),
            "target": lang_map.get(tgt, "zh-Hans"),
            "format": "text",
        }
        api_key = (self._cfg.libretranslate_api_key or "").strip()
        if api_key:
            payload["api_key"] = api_key
        resp = self._session.post(endpoint, json=payload, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        translated = str(data.get("translatedText", "")).strip()
        if not translated:
            raise RuntimeError("LibreTranslate 未返回译文")
        return translated

    def _translate_baidu(self, text: str, src: str, tgt: str, timeout: float) -> str:
        app_id = (self._cfg.baidu_app_id or "").strip()
        api_key = (self._cfg.baidu_api_key or "").strip()
        if not app_id or not api_key:
            raise RuntimeError("未配置百度翻译 AppID 或密钥")

        lang_map = {
            "auto": "auto",
            "zh-CN": "zh",
            "zh-TW": "cht",
            "en": "en",
            "ja": "jp",
            "ko": "kor",
            "fr": "fra",
            "de": "de",
            "ru": "ru",
        }
        from_lang = lang_map.get(src, "auto")
        to_lang = lang_map.get(tgt, "zh")
        salt = str(random.randint(32768, 65536))
        sign_str = f"{app_id}{text}{salt}{api_key}"
        sign = hashlib.md5(sign_str.encode("utf-8")).hexdigest()

        resp = self._session.post(
            "https://fanyi-api.baidu.com/api/trans/vip/translate",
            data={
                "q": text,
                "from": from_lang,
                "to": to_lang,
                "appid": app_id,
                "salt": salt,
                "sign": sign,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if "error_code" in data:
            raise RuntimeError(f"{data.get('error_code')} {data.get('error_msg', '')}".strip())
        trans_result = data.get("trans_result") or []
        if not trans_result:
            raise RuntimeError("百度翻译未返回结果")
        return "\n".join(str(item.get("dst", "")).strip() for item in trans_result).strip()

    def _translate_google(self, text: str, src: str, tgt: str, timeout: float) -> str:
        sl = "auto" if src == "auto" else src
        tl = tgt
        url = "https://translate.googleapis.com/translate_a/single"
        params = {
            "client": "gtx",
            "sl": sl,
            "tl": tl,
            "dt": "t",
            "q": text,
        }
        resp = self._session.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        if not data or not isinstance(data, list) or not data[0]:
            raise RuntimeError("返回格式异常")
        parts = [seg[0] for seg in data[0] if seg and seg[0]]
        return "".join(parts).strip()

    def _translate_mymemory(self, text: str, src: str, tgt: str, timeout: float) -> str:
        src_guess = self._guess_lang(text) if src == "auto" else src
        tgt_mm = tgt if tgt != "zh-CN" else "zh-CN"
        if src_guess == tgt_mm or (src_guess.startswith("zh") and tgt_mm.startswith("zh")):
            return text
        url = "https://api.mymemory.translated.net/get"
        params = {"q": text, "langpair": f"{src_guess}|{tgt_mm}"}
        resp = self._session.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        translated = (data.get("responseData") or {}).get("translatedText", "")
        if not translated:
            raise RuntimeError("未返回译文")
        return str(translated).strip()

    def _translate_openai(self, text: str, tgt: str, timeout: float) -> str:
        base_url = (self._cfg.openai_base_url or "").rstrip("/")
        api_key = (self._cfg.openai_api_key or "").strip()
        model = (self._cfg.openai_model or "").strip()
        if not base_url or not model:
            raise RuntimeError("未配置 OpenAI 兼容 API 地址或模型")
        endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        tgt_name = _TARGET_LANG_NAMES.get(tgt, tgt)
        sys_prompt = (self._cfg.openai_system_prompt or "").replace("{target_lang}", tgt_name)
        sys_prompt += self._matching_glossary_hint(text)
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": text},
            ],
            "temperature": 0.2,
        }
        resp = self._session.post(endpoint, headers=headers, json=payload, timeout=max(timeout, 15.0))
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    @staticmethod
    def _guess_lang(text: str) -> str:
        has_kana = any("\u3040" <= ch <= "\u30ff" for ch in text)
        if has_kana:
            return "ja"
        has_hangul = any("\uac00" <= ch <= "\ud7af" for ch in text)
        if has_hangul:
            return "ko"
        has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
        if has_cjk:
            return "zh"
        return "en"
