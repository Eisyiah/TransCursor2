# TransCursor2

简洁复古明亮风格的 Windows 桌面鼠标悬停 OCR 翻译器：  
**自动识别屏幕文字并按距离指针近远优先翻译，平时隐藏不遮挡；只有鼠标指针移到文字上时，才在指针右下角弹出纯净译文**（移开即隐、点击穿透）。

## 下载即用

在 GitHub **Releases** 页面下载 `TransCursor2-win64.zip`，解压后双击 `TransCursor2.exe` 即可运行（无需安装 Python 环境）。

## 从源码运行

```bash
pip install -r requirements.txt
python main.py
```

或直接双击 `run.bat`。

## 主要特性

- **简洁复古明亮 UI**：暖米白纸感纯图标浮框（带关闭按钮）、无竖线纯净译文卡片、侧边栏卡片式设置中心。
- **双 OCR 引擎可切换**：
  - **RapidOCR（默认）**：ONNX Runtime 运行轻量 `PP-OCRv6_small` 模型，对描边/暗色背景识别准确，自带 1600px 大图缩放优化。
  - **Windows 自带 WinRT OCR**：零额外模型、极低内存/CPU 占用。
- **智能分段 & 双粒度切换**：结合视觉分隔检测（横线/边框/底色突变）与句末标点断段；悬停时按住 `Alt` 临时只翻单行，按住 `Shift` 临时强制翻整段。
- **窗口绑定模式**：点击浮框上的窗口图标绑定目标程序，识别区域自动跟随移动与缩放。
- **手动框选长文本翻译**：点击长文图标（或 `Ctrl+Shift+L`）拖选区域，合并为整段长文翻译并支持一键复制。
- **智能过滤 & 按指针距离排序**：
  - 默认跳过纯数字、时间、符号；目标为中文时默认跳过中文文本（不影响日文/韩文）。
  - 后台翻译队列按**距离鼠标指针近远 + 防饿死权重**动态出队。
- **持久化 SQLite 翻译记忆 & 术语表**：支持近似模糊匹配、命中统计、导出/导入 JSON、自定义 `原文=译文` 术语表。
- **10 大翻译渠道**（主引擎失败自动回退备用，`429` 自动冷却 60s）：
  - 免 Key：Google、Lingva（可自建镜像）、MyMemory、LibreTranslate（可自建）
  - 需 Key / 官方免费额度：百度翻译、有道智云、小牛翻译、微软 Azure Translator、DeepL、OpenAI 兼容 API（DeepSeek / Qwen / Ollama）

## 全局快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| `Ctrl + Shift + O` | 框选 OCR 识别区域 |
| `Ctrl + Shift + L` | 手动框选长文本翻译 |
| `Ctrl + Shift + S` | 立即重新扫描当前区域 OCR |
| `Ctrl + Shift + T` | 开启 / 暂停悬停翻译 |
| `Ctrl + Shift + B` | 开关全屏调试模式 |
| `Ctrl + Shift + C` | 一键复制当前悬停译文 |
| `Ctrl + Shift + R` | 强制跳过缓存重译当前悬停块 |

## 隐私与配置说明

所有个人配置、API Key、翻译缓存和运行日志均只保存在用户本地目录 `%USERPROFILE%\.transcursor2\`，不会随代码或发行包上传。

## 自行打包 EXE

运行 `build.bat` 即可通过 PyInstaller 在 `dist\TransCursor2\` 生成免环境发行目录。
