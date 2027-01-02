from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import AppConfig


class SettingsDialog(QDialog):
    """现代化侧边栏卡片式设置中心（深空暗色主题）"""

    clear_cache_requested = pyqtSignal()

    def __init__(self, cfg: AppConfig, translator=None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("TransCursor2 设置中心")
        self.resize(680, 600)
        self._cfg = cfg
        self._translator = translator

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # 左侧导航栏
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(168)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(12, 18, 12, 18)
        sb_layout.setSpacing(10)

        brand = QLabel("TransCursor2")
        brand.setObjectName("sbBrand")
        sub = QLabel("悬停 OCR 翻译器")
        sub.setObjectName("sbSub")
        sb_layout.addWidget(brand)
        sb_layout.addWidget(sub)
        sb_layout.addSpacing(8)

        self._nav = QListWidget()
        self._nav.setObjectName("navList")
        for label in ("常规与悬停", "OCR 与分段", "翻译与缓存", "术语表", "快捷键"):
            self._nav.addItem(label)
        sb_layout.addWidget(self._nav)
        sb_layout.addStretch()

        ver = QLabel("RapidOCR · SQLite")
        ver.setObjectName("sbVer")
        sb_layout.addWidget(ver)

        # 右侧内容区
        self._pages = QStackedWidget()
        self._pages.setObjectName("pageStack")
        self._pages.addWidget(self._build_general_tab())
        self._pages.addWidget(self._build_ocr_tab())
        self._pages.addWidget(self._build_translator_tab())
        self._pages.addWidget(self._build_glossary_tab())
        self._pages.addWidget(self._build_hotkey_tab())

        self._nav.currentRowChanged.connect(self._pages.setCurrentIndex)
        self._nav.setCurrentRow(0)

        body.addWidget(sidebar)
        body.addWidget(self._pages, 1)
        root.addLayout(body, 1)

        # 底部操作栏
        footer = QFrame()
        footer.setObjectName("footerBar")
        btn_row = QHBoxLayout(footer)
        btn_row.setContentsMargins(18, 12, 18, 12)
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        save_btn = QPushButton("保存并应用")
        save_btn.setObjectName("primaryBtn")
        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addWidget(footer)

        self.setStyleSheet(
            """
            QDialog {
                background-color: #f6f1e6;
                color: #2c241b;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 9.5pt;
            }
            QFrame#sidebar {
                background-color: #ebe2d0;
                border-right: 1px solid #cfc2aa;
            }
            QLabel#sbBrand {
                color: #2a2118;
                font-family: "Georgia", "Segoe UI", serif;
                font-size: 12pt;
                font-weight: 700;
            }
            QLabel#sbSub {
                color: #70604f;
                font-size: 8pt;
            }
            QLabel#sbVer {
                color: #8c7b67;
                font-size: 7.5pt;
            }
            QListWidget#navList {
                background: transparent;
                border: none;
                outline: 0;
            }
            QListWidget#navList::item {
                color: #4f4234;
                padding: 9px 12px;
                border-radius: 4px;
                margin-bottom: 4px;
                border: 1px solid transparent;
            }
            QListWidget#navList::item:hover {
                background-color: #e2d6bf;
                color: #241c14;
            }
            QListWidget#navList::item:selected {
                background-color: #fffdf8;
                border: 1px solid #c2b296;
                color: #a9442a;
                font-weight: 600;
            }
            QFrame#card {
                background-color: #fffdf8;
                border: 1px solid #d4c8b0;
                border-radius: 5px;
            }
            QFrame#statCard {
                background-color: #efe7d6;
                border: 1px solid #c7b89c;
                border-radius: 5px;
            }
            QLabel#pageTitle {
                color: #2a2118;
                font-size: 12.5pt;
                font-weight: 700;
            }
            QLabel#statNumber {
                color: #a9442a;
                font-family: "Georgia", "Segoe UI", serif;
                font-size: 17pt;
                font-weight: 700;
            }
            QLabel#statCaption {
                color: #6b5b49;
                font-size: 8pt;
            }
            QFrame#footerBar {
                background-color: #ebe2d0;
                border-top: 1px solid #cfc2aa;
            }
            QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background-color: #fffdf8;
                color: #2c241b;
                border: 1px solid #c7b99e;
                border-radius: 4px;
                padding: 5px 9px;
            }
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border-color: #b34a2e;
            }
            QComboBox QAbstractItemView {
                background-color: #fffdf8;
                color: #2c241b;
                selection-background-color: #efe5d2;
                selection-color: #a9442a;
                border: 1px solid #c7b99e;
            }
            QLabel { color: #362c22; }
            QCheckBox { color: #362c22; spacing: 8px; }
            QPushButton {
                background-color: #fffdf8;
                color: #362c22;
                border: 1px solid #bfb095;
                border-radius: 4px;
                padding: 6px 14px;
            }
            QPushButton:hover {
                background-color: #efe6d4;
                border-color: #8f7a5e;
            }
            QPushButton#primaryBtn {
                background-color: #b34a2e;
                border-color: #8f361e;
                color: #fffaf2;
                font-weight: 600;
                padding: 6px 18px;
            }
            QPushButton#primaryBtn:hover { background-color: #c25537; }
            """
        )

    @staticmethod
    def _make_card() -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        return card

    @staticmethod
    def _make_page_header(title: str) -> QLabel:
        lbl = QLabel(title)
        lbl.setObjectName("pageTitle")
        return lbl

    def _build_general_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(14)
        outer.addWidget(self._make_page_header("常规与悬停弹窗"))

        card1 = self._make_card()
        form = QFormLayout(card1)
        form.setSpacing(11)
        form.setContentsMargins(16, 14, 16, 14)

        self._src_lang = QComboBox()
        for label, val in [
            ("自动检测", "auto"),
            ("英语 (en)", "en"),
            ("日语 (ja)", "ja"),
            ("韩语 (ko)", "ko"),
            ("简体中文 (zh-CN)", "zh-CN"),
            ("法语 (fr)", "fr"),
            ("德语 (de)", "de"),
            ("俄语 (ru)", "ru"),
        ]:
            self._src_lang.addItem(label, val)
        self._set_combo(self._src_lang, self._cfg.source_lang)

        self._tgt_lang = QComboBox()
        for label, val in [
            ("简体中文", "zh-CN"),
            ("繁体中文", "zh-TW"),
            ("英语", "en"),
            ("日语", "ja"),
            ("韩语", "ko"),
        ]:
            self._tgt_lang.addItem(label, val)
        self._set_combo(self._tgt_lang, self._cfg.target_lang)

        self._hover_delay = QSpinBox()
        self._hover_delay.setRange(0, 1000)
        self._hover_delay.setSuffix(" ms")
        self._hover_delay.setValue(int(self._cfg.hover_delay_ms))

        self._font_size = QSpinBox()
        self._font_size.setRange(9, 28)
        self._font_size.setSuffix(" pt")
        self._font_size.setValue(int(self._cfg.tooltip_font_size))

        self._opacity = QDoubleSpinBox()
        self._opacity.setRange(0.5, 1.0)
        self._opacity.setSingleStep(0.05)
        self._opacity.setValue(float(self._cfg.tooltip_opacity))

        self._max_width = QSpinBox()
        self._max_width.setRange(220, 900)
        self._max_width.setSuffix(" px")
        self._max_width.setValue(int(self._cfg.tooltip_max_width))

        form.addRow("源语言：", self._src_lang)
        form.addRow("目标语言：", self._tgt_lang)
        form.addRow("悬停触发延迟：", self._hover_delay)
        form.addRow("弹窗字号：", self._font_size)
        form.addRow("弹窗透明度：", self._opacity)
        form.addRow("弹窗最大宽度：", self._max_width)
        outer.addWidget(card1)

        card2 = self._make_card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(16, 12, 16, 12)
        c2.setSpacing(8)
        self._show_orig = QCheckBox("在译文下方同时显示 OCR 原文")
        self._show_orig.setChecked(bool(self._cfg.show_original_text))
        self._show_badge = QCheckBox("显示粒度（段/行）与翻译源标签")
        self._show_badge.setChecked(bool(self._cfg.show_source_badge))
        self._show_hl = QCheckBox("悬停命中文字块时显示识别框")
        self._show_hl.setChecked(bool(self._cfg.show_highlight_box))
        self._show_all = QCheckBox("调试模式：全屏显示识别框与翻译状态")
        self._show_all.setChecked(bool(self._cfg.show_all_boxes))
        self._skip_nums = QCheckBox("不翻译纯数字、时间与符号")
        self._skip_nums.setChecked(bool(self._cfg.skip_numbers_and_symbols))
        self._skip_zh = QCheckBox("目标为中文时，默认不翻译中文文本")
        self._skip_zh.setChecked(bool(self._cfg.skip_chinese))
        self._restore_region = QCheckBox("启动时恢复上一次框选区域")
        self._restore_region.setChecked(bool(self._cfg.restore_last_region))
        for cb in (
            self._show_orig,
            self._show_badge,
            self._show_hl,
            self._show_all,
            self._skip_nums,
            self._skip_zh,
            self._restore_region,
        ):
            c2.addWidget(cb)
        outer.addWidget(card2)
        outer.addStretch()
        return w

    def _build_ocr_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(14)
        outer.addWidget(self._make_page_header("OCR 引擎与智能分段"))

        card = self._make_card()
        form = QFormLayout(card)
        form.setSpacing(12)
        form.setContentsMargins(16, 16, 16, 16)

        self._ocr_backend = QComboBox()
        for label, val in [
            ("RapidOCR (PP-OCRv6_small 轻量高精度)", "rapidocr"),
            ("Windows 自带 OCR (极低占用，零模型)", "winrt"),
            ("PaddleOCR 原生 (需要 paddlepaddle)", "paddle"),
        ]:
            self._ocr_backend.addItem(label, val)
        self._set_combo(self._ocr_backend, self._cfg.ocr_engine)

        self._ocr_lang = QComboBox()
        for label, val in [
            ("中英混合 (推荐)", "ch"),
            ("日语", "japan"),
            ("英语", "en"),
            ("韩语", "korean"),
        ]:
            self._ocr_lang.addItem(label, val)
        self._set_combo(self._ocr_lang, self._cfg.ocr_lang)

        self._uia_enabled = QCheckBox("优先使用 Windows UI 文本直读（终端/网页/桌面软件免 OCR，0 错字）")
        self._uia_enabled.setChecked(bool(self._cfg.uia_enabled))

        self._merge_para = QCheckBox("智能合并同一段落（自动识别边框/横线/句末断段）")
        self._merge_para.setChecked(bool(self._cfg.merge_paragraphs))

        self._auto_monitor = QCheckBox("自动监控选定区域画面变化并重新 OCR")
        self._auto_monitor.setChecked(bool(self._cfg.auto_monitor))

        self._interval = QSpinBox()
        self._interval.setRange(400, 10000)
        self._interval.setSingleStep(100)
        self._interval.setSuffix(" ms")
        self._interval.setValue(int(self._cfg.monitor_interval_ms))

        self._threshold = QDoubleSpinBox()
        self._threshold.setRange(1.0, 50.0)
        self._threshold.setSingleStep(1.0)
        self._threshold.setValue(float(self._cfg.change_threshold))

        self._min_score = QDoubleSpinBox()
        self._min_score.setRange(0.1, 0.99)
        self._min_score.setSingleStep(0.05)
        self._min_score.setValue(float(self._cfg.ocr_min_score))

        form.addRow("OCR 识别引擎：", self._ocr_backend)
        form.addRow("OCR 识别语言：", self._ocr_lang)
        form.addRow("", self._uia_enabled)
        form.addRow("", self._merge_para)
        form.addRow("", self._auto_monitor)
        form.addRow("监控检测间隔：", self._interval)
        form.addRow("画面变化阈值：", self._threshold)
        form.addRow("最小置信度：", self._min_score)
        outer.addWidget(card)

        tip_card = self._make_card()
        tl = QVBoxLayout(tip_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tip = QLabel(
            "当前默认使用 RapidOCR（ONNX PP-OCRv6_small 轻量模型），启动快、无需安装 paddlepaddle。\n"
            "悬停时可随时按住 Alt 临时只翻单行/小段，或按住 Shift 临时强制翻整段。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #6b5b49; font-size: 8.5pt; line-height: 1.5;")
        tl.addWidget(tip)
        outer.addWidget(tip_card)
        outer.addStretch()
        return w

    def _build_translator_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(22, 20, 22, 14)
        outer.setSpacing(12)
        outer.addWidget(self._make_page_header("翻译引擎与本地缓存"))

        # 顶部缓存统计卡
        stat_card = QFrame()
        stat_card.setObjectName("statCard")
        sl = QHBoxLayout(stat_card)
        sl.setContentsMargins(18, 12, 18, 12)

        self._stat_count = QLabel("0")
        self._stat_count.setObjectName("statNumber")
        self._stat_hits = QLabel("0")
        self._stat_hits.setObjectName("statNumber")

        col1 = QVBoxLayout()
        col1.addWidget(self._stat_count)
        c1_lbl = QLabel("已保存译文（条）")
        c1_lbl.setObjectName("statCaption")
        col1.addWidget(c1_lbl)

        col2 = QVBoxLayout()
        col2.addWidget(self._stat_hits)
        c2_lbl = QLabel("累计缓存命中（次）")
        c2_lbl.setObjectName("statCaption")
        col2.addWidget(c2_lbl)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(6)
        export_btn = QPushButton("导出 JSON")
        import_btn = QPushButton("导入 JSON")
        clear_btn = QPushButton("清空缓存")
        export_btn.clicked.connect(self._on_export_cache)
        import_btn.clicked.connect(self._on_import_cache)
        clear_btn.clicked.connect(self._on_clear_cache)
        row_io = QHBoxLayout()
        row_io.addWidget(export_btn)
        row_io.addWidget(import_btn)
        btn_col.addLayout(row_io)
        btn_col.addWidget(clear_btn)

        sl.addLayout(col1)
        sl.addSpacing(28)
        sl.addLayout(col2)
        sl.addStretch()
        sl.addLayout(btn_col)
        outer.addWidget(stat_card)
        self._update_cache_stats_label()

        card = self._make_card()
        form = QFormLayout(card)
        form.setSpacing(9)
        form.setContentsMargins(16, 12, 16, 12)

        self._trans_engine = QComboBox()
        for label, val in [
            ("Google 翻译（免 Key，需代理）", "google"),
            ("Lingva（免 Key，Google 开源镜像）", "lingva"),
            ("MyMemory（免 Key，限日额）", "mymemory"),
            ("LibreTranslate（开源/自建免 Key）", "libretranslate"),
            ("百度翻译（国内直连，需 AppID）", "baidu"),
            ("有道翻译（国内直连，需 AppKey）", "youdao"),
            ("小牛翻译（国内直连，需 API Key）", "niutrans"),
            ("微软 Azure Translator（免费月额，需 Key）", "azure"),
            ("DeepL API（高质量，日/英推荐）", "deepl"),
            ("OpenAI 兼容 API（DeepSeek/Ollama 等）", "openai"),
        ]:
            self._trans_engine.addItem(label, val)
        self._set_combo(self._trans_engine, self._cfg.translator)

        self._fallback_engine = QComboBox()
        for label, val in [
            ("不使用备用", "none"),
            ("百度翻译（国内直连，推荐）", "baidu"),
            ("有道翻译（国内直连）", "youdao"),
            ("小牛翻译（国内直连）", "niutrans"),
            ("微软 Azure Translator", "azure"),
            ("Lingva（免 Key 镜像）", "lingva"),
            ("DeepL API", "deepl"),
            ("LibreTranslate（开源/自建）", "libretranslate"),
            ("MyMemory（免 Key）", "mymemory"),
            ("Google 翻译（免 Key）", "google"),
            ("OpenAI 兼容 API", "openai"),
        ]:
            self._fallback_engine.addItem(label, val)
        self._set_combo(self._fallback_engine, self._cfg.fallback_translator)

        self._fallback_chain_box = QWidget()
        fc_grid = QGridLayout(self._fallback_chain_box)
        fc_grid.setContentsMargins(0, 2, 0, 2)
        fc_grid.setHorizontalSpacing(10)
        fc_grid.setVerticalSpacing(4)
        self._chain_checks = {}
        active_chain = set(self._cfg.fallback_chain or [])
        chain_opts = [
            ("Google", "google"),
            ("Lingva", "lingva"),
            ("MyMemory", "mymemory"),
            ("LibreTranslate", "libretranslate"),
            ("百度", "baidu"),
            ("有道", "youdao"),
            ("小牛", "niutrans"),
            ("Azure", "azure"),
            ("DeepL", "deepl"),
            ("LLM API", "openai"),
        ]
        for idx, (lbl, val) in enumerate(chain_opts):
            cb = QCheckBox(lbl)
            cb.setChecked(val in active_chain)
            self._chain_checks[val] = cb
            fc_grid.addWidget(cb, idx // 5, idx % 5)

        self._prefetch = QCheckBox("自动识别并后台翻译全部文字块（仅悬停时显示）")
        self._prefetch.setChecked(bool(self._cfg.prefetch_translations))

        self._fuzzy_cache = QCheckBox("近似模糊匹配缓存（容忍 OCR 轻微认错或标点抖动）")
        self._fuzzy_cache.setChecked(bool(self._cfg.fuzzy_cache_enabled))

        self._lingva_url = QLineEdit(self._cfg.lingva_url)
        self._lingva_url.setPlaceholderText("默认 https://lingva.ml，可填自建镜像地址")

        self._baidu_id = QLineEdit(self._cfg.baidu_app_id)
        self._baidu_id.setPlaceholderText("国内直连免 VPN 推荐（fanyi-api.baidu.com）")
        self._baidu_key = QLineEdit(self._cfg.baidu_api_key)
        self._baidu_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._baidu_key.setPlaceholderText("百度翻译开放平台密钥")

        self._youdao_key = QLineEdit(self._cfg.youdao_app_key)
        self._youdao_key.setPlaceholderText("有道智云应用 ID (AppKey)")
        self._youdao_secret = QLineEdit(self._cfg.youdao_app_secret)
        self._youdao_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self._youdao_secret.setPlaceholderText("有道智云应用密钥")

        self._niutrans_key = QLineEdit(self._cfg.niutrans_api_key)
        self._niutrans_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._niutrans_key.setPlaceholderText("小牛翻译开放平台 API Key")

        self._azure_key = QLineEdit(self._cfg.azure_api_key)
        self._azure_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._azure_key.setPlaceholderText("Azure Translator 订阅密钥")
        self._azure_region = QLineEdit(self._cfg.azure_region)
        self._azure_region.setPlaceholderText("例如 eastasia / global")

        self._deepl_key = QLineEdit(self._cfg.deepl_api_key)
        self._deepl_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._deepl_key.setPlaceholderText("免费版以 :fx 结尾，自动识别端点")

        self._lt_url = QLineEdit(self._cfg.libretranslate_url)
        self._lt_url.setPlaceholderText("例如 https://libretranslate.com 或本地地址")
        self._lt_key = QLineEdit(self._cfg.libretranslate_api_key)
        self._lt_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._lt_key.setPlaceholderText("自建服务通常可留空")

        self._api_url = QLineEdit(self._cfg.openai_base_url)
        self._api_key = QLineEdit(self._cfg.openai_api_key)
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key.setPlaceholderText("Ollama 本地服务可留空")
        self._api_model = QLineEdit(self._cfg.openai_model)

        self._sys_prompt = QPlainTextEdit(self._cfg.openai_system_prompt)
        self._sys_prompt.setFixedHeight(64)

        form.addRow("主翻译引擎：", self._trans_engine)
        form.addRow("备用引擎：", self._fallback_engine)
        form.addRow("多引擎轮询链：", self._fallback_chain_box)
        form.addRow("", self._prefetch)
        form.addRow("", self._fuzzy_cache)
        form.addRow("Lingva 地址：", self._lingva_url)
        form.addRow("百度 AppID：", self._baidu_id)
        form.addRow("百度密钥：", self._baidu_key)
        form.addRow("有道 AppKey：", self._youdao_key)
        form.addRow("有道密钥：", self._youdao_secret)
        form.addRow("小牛 API Key：", self._niutrans_key)
        form.addRow("Azure Key：", self._azure_key)
        form.addRow("Azure 区域：", self._azure_region)
        form.addRow("DeepL Key：", self._deepl_key)
        form.addRow("LibreTranslate：", self._lt_url)
        form.addRow("LT API Key：", self._lt_key)
        form.addRow("API Base URL：", self._api_url)
        form.addRow("API Key：", self._api_key)
        form.addRow("模型名称：", self._api_model)
        form.addRow("提示词模板：", self._sys_prompt)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.setWidget(card)
        outer.addWidget(scroll, 1)
        return w

    def _build_glossary_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(12)
        outer.addWidget(self._make_page_header("自定义术语表（专有名词）"))

        tip = QLabel(
            "每行一条，格式：原文=译文（例如：Export Report=导出报告）。\n"
            "识别到完全相同的词句时直接返回固定译名（优先级高于缓存和机翻）；"
            "使用 LLM API 时也会自动把命中的术语提示给模型。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #6b5b49; font-size: 8.5pt; line-height: 1.5;")
        outer.addWidget(tip)

        card = self._make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 14, 14, 14)
        self._glossary_edit = QPlainTextEdit()
        self._glossary_edit.setPlaceholderText("示例：\nExport Report=导出报告\nさくら=小樱\nHP=生命值")
        lines = [f"{k}={v}" for k, v in (self._cfg.glossary or {}).items()]
        self._glossary_edit.setPlainText("\n".join(lines))
        cl.addWidget(self._glossary_edit)
        outer.addWidget(card, 1)
        return w

    def _build_hotkey_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(14)
        outer.addWidget(self._make_page_header("快捷键与悬停手势"))

        card = self._make_card()
        form = QFormLayout(card)
        form.setSpacing(12)
        form.setContentsMargins(18, 16, 18, 16)
        rows = [
            ("Ctrl + Shift + O", "框选要识别翻译的屏幕区域"),
            ("Ctrl + Shift + S", "立即重新扫描当前区域 OCR"),
            ("Ctrl + Shift + T", "开启 / 暂停鼠标悬停翻译"),
            ("Ctrl + Shift + B", "开关全屏调试模式（查看识别框与缓存状态）"),
            ("Ctrl + Shift + C", "一键复制当前悬停文字块的译文"),
            ("Ctrl + Shift + R", "强制跳过缓存，重新翻译当前悬停文字块"),
            ("Ctrl + Shift + L", "手动框选区域并作为一整段长文本翻译"),
            ("按住 Ctrl 悬停", "单词级查词：只翻译鼠标正下方的单个词"),
            ("按住 Alt 悬停", "临时只翻译鼠标正指着的那一行 / 小段"),
            ("按住 Shift 悬停", "临时强制翻译所在的整段文字"),
        ]
        for key_txt, desc in rows:
            k = QLabel(key_txt)
            k.setStyleSheet(
                "background:#efe6d4; border:1px solid #c7b89c; border-radius:4px;"
                "padding:3px 10px; color:#8f361e; font-weight:600; font-size:8.5pt;"
            )
            form.addRow(k, QLabel(desc))
        outer.addWidget(card)
        outer.addStretch()
        return w

    def _update_cache_stats_label(self) -> None:
        if self._translator is None:
            self._stat_count.setText("-")
            self._stat_hits.setText("-")
            return
        count, hits = self._translator.cache_stats()
        self._stat_count.setText(str(count))
        self._stat_hits.setText(str(hits))

    def _on_export_cache(self) -> None:
        if self._translator is None:
            return
        path_str, _ = QFileDialog.getSaveFileName(
            self, "导出翻译缓存", "translation_cache_backup.json", "JSON 文件 (*.json)"
        )
        if not path_str:
            return
        try:
            n = self._translator.export_cache(Path(path_str))
            QMessageBox.information(self, "导出成功", f"已导出 {n} 条翻译缓存。")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def _on_import_cache(self) -> None:
        if self._translator is None:
            return
        path_str, _ = QFileDialog.getOpenFileName(
            self, "导入翻译缓存", "", "JSON 文件 (*.json)"
        )
        if not path_str:
            return
        try:
            n = self._translator.import_cache(Path(path_str))
            self._update_cache_stats_label()
            QMessageBox.information(
                self, "导入成功", f"已导入 {n} 条翻译缓存，下次识别到相同文本将直接使用。"
            )
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def _on_clear_cache(self) -> None:
        self.clear_cache_requested.emit()
        self._update_cache_stats_label()
        QMessageBox.information(self, "提示", "本地翻译缓存已清空。")

    @staticmethod
    def _set_combo(combo: QComboBox, value: str) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _on_save(self) -> None:
        self._cfg.source_lang = str(self._src_lang.currentData())
        self._cfg.target_lang = str(self._tgt_lang.currentData())
        self._cfg.hover_delay_ms = int(self._hover_delay.value())
        self._cfg.tooltip_font_size = int(self._font_size.value())
        self._cfg.tooltip_opacity = float(self._opacity.value())
        self._cfg.tooltip_max_width = int(self._max_width.value())
        self._cfg.show_original_text = self._show_orig.isChecked()
        self._cfg.show_source_badge = self._show_badge.isChecked()
        self._cfg.show_highlight_box = self._show_hl.isChecked()
        self._cfg.show_all_boxes = self._show_all.isChecked()
        self._cfg.skip_numbers_and_symbols = self._skip_nums.isChecked()
        self._cfg.skip_chinese = self._skip_zh.isChecked()
        self._cfg.restore_last_region = self._restore_region.isChecked()

        self._cfg.ocr_engine = str(self._ocr_backend.currentData())
        self._cfg.ocr_lang = str(self._ocr_lang.currentData())
        self._cfg.uia_enabled = self._uia_enabled.isChecked()
        self._cfg.merge_paragraphs = self._merge_para.isChecked()
        self._cfg.auto_monitor = self._auto_monitor.isChecked()
        self._cfg.monitor_interval_ms = int(self._interval.value())
        self._cfg.change_threshold = float(self._threshold.value())
        self._cfg.ocr_min_score = float(self._min_score.value())

        self._cfg.translator = str(self._trans_engine.currentData())
        self._cfg.fallback_translator = str(self._fallback_engine.currentData())
        self._cfg.fallback_chain = [val for val, cb in self._chain_checks.items() if cb.isChecked()]
        self._cfg.prefetch_translations = self._prefetch.isChecked()
        self._cfg.fuzzy_cache_enabled = self._fuzzy_cache.isChecked()
        self._cfg.lingva_url = self._lingva_url.text().strip()
        self._cfg.baidu_app_id = self._baidu_id.text().strip()
        self._cfg.baidu_api_key = self._baidu_key.text().strip()
        self._cfg.youdao_app_key = self._youdao_key.text().strip()
        self._cfg.youdao_app_secret = self._youdao_secret.text().strip()
        self._cfg.niutrans_api_key = self._niutrans_key.text().strip()
        self._cfg.azure_api_key = self._azure_key.text().strip()
        self._cfg.azure_region = self._azure_region.text().strip() or "eastasia"
        self._cfg.deepl_api_key = self._deepl_key.text().strip()
        self._cfg.libretranslate_url = self._lt_url.text().strip()
        self._cfg.libretranslate_api_key = self._lt_key.text().strip()
        self._cfg.openai_base_url = self._api_url.text().strip()
        self._cfg.openai_api_key = self._api_key.text().strip()
        self._cfg.openai_model = self._api_model.text().strip()
        self._cfg.openai_system_prompt = self._sys_prompt.toPlainText().strip()

        glossary: dict = {}
        for line in self._glossary_edit.toPlainText().splitlines():
            s = line.strip()
            if not s or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if k and v:
                glossary[k] = v
        self._cfg.glossary = glossary
        self.accept()
