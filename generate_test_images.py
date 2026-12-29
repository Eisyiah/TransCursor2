"""生成用于测试 AnonTranslator 的实验图片（输出到 test_images/）"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).parent / "test_images"
FONTS_DIR = Path(r"C:\Windows\Fonts")


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS_DIR / name
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.truetype(str(FONTS_DIR / "arial.ttf"), size)


def draw_rounded_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    radius: int,
    fill: tuple,
    outline: tuple | None = None,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def make_english_ui() -> Path:
    """01: 英文软件界面 + 多行段落（测试英文识别与段落合并）"""
    w, h = 1100, 680
    img = Image.new("RGB", (w, h), (242, 245, 250))
    d = ImageDraw.Draw(img)

    f_title = load_font("segoeuib.ttf", 30)
    f_h2 = load_font("segoeuib.ttf", 22)
    f_body = load_font("segoeui.ttf", 20)
    f_btn = load_font("segoeuib.ttf", 19)
    f_small = load_font("segoeui.ttf", 16)

    # 顶栏
    d.rectangle((0, 0, w, 68), fill=(36, 48, 72))
    d.text((34, 18), "Project Overview", font=f_title, fill=(245, 248, 255))
    draw_rounded_card(d, (880, 16, 1060, 52), 8, (64, 118, 245))
    d.text((908, 21), "Export Report", font=f_btn, fill=(255, 255, 255))

    # 左卡片：多行英文段落
    draw_rounded_card(d, (36, 100, 640, 390), 14, (255, 255, 255), (214, 222, 236), 2)
    d.text((66, 126), "Welcome to the Workspace", font=f_h2, fill=(28, 36, 52))
    para = (
        "This screen contains several independent text regions.\n"
        "Move your mouse cursor over any paragraph below to\n"
        "verify that the translation pops up cleanly at the\n"
        "bottom-right corner of the pointer without blocking clicks."
    )
    d.multiline_text((66, 174), para, font=f_body, fill=(52, 64, 84), spacing=10)
    d.text((66, 336), "Tip: Hover away to hide the tooltip immediately.", font=f_small, fill=(104, 120, 146))

    # 右卡片：状态通知
    draw_rounded_card(d, (676, 100, 1064, 390), 14, (255, 255, 255), (214, 222, 236), 2)
    d.text((706, 126), "System Notifications", font=f_h2, fill=(28, 36, 52))
    notes = [
        "Backup completed successfully.",
        "Three updates are waiting to install.",
        "Network latency is currently normal.",
        "Please save your work before exiting.",
    ]
    y = 176
    for n in notes:
        draw_rounded_card(d, (704, y, 1036, y + 40), 8, (238, 243, 252))
        d.text((718, y + 7), n, font=f_small, fill=(44, 58, 82))
        y += 50

    # 底部按钮栏（测试独立短词）
    draw_rounded_card(d, (36, 424, 1064, 628), 14, (255, 255, 255), (214, 222, 236), 2)
    d.text((66, 452), "Quick Actions", font=f_h2, fill=(28, 36, 52))
    buttons = [
        ("Open Settings", (66, 510, 270, 566), (59, 110, 245), (255, 255, 255)),
        ("Check for Updates", (306, 510, 536, 566), (235, 241, 252), (32, 48, 82)),
        ("Restore Defaults", (572, 510, 792, 566), (235, 241, 252), (32, 48, 82)),
        ("Cancel Changes", (828, 510, 1034, 566), (252, 236, 236), (168, 42, 42)),
    ]
    for label, box, bg, fg in buttons:
        draw_rounded_card(d, box, 10, bg)
        bbox = d.textbbox((0, 0), label, font=f_btn)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        bx = box[0] + (box[2] - box[0] - tw) // 2
        by = box[1] + (box[3] - box[1] - th) // 2 - 2
        d.text((bx, by), label, font=f_btn, fill=fg)

    out = OUT_DIR / "01_english_ui_and_paragraphs.png"
    img.save(out)
    return out


def make_japanese_dialog() -> Path:
    """02: 模拟日式 RPG / Galgame 对话框与选项（测试日文 OCR 与翻译）"""
    w, h = 1100, 680
    img = Image.new("RGB", (w, h), (38, 46, 74))
    d = ImageDraw.Draw(img)

    # 简单渐变夜空背景
    for y in range(h):
        r = int(28 + 38 * (y / h))
        g = int(34 + 52 * (y / h))
        b = int(68 + 64 * (y / h))
        d.line([(0, y), (w, y)], fill=(r, g, b))

    f_name = load_font("YuGothB.ttc", 24)
    f_dialog = load_font("YuGothM.ttc", 28)
    f_choice = load_font("YuGothB.ttc", 23)
    f_note = load_font("msyh.ttc", 16)

    d.text((34, 24), "テスト画像：日本語ゲーム会話（OCR 言語を「日本語」または「中英混合」に設定）", font=f_note, fill=(190, 206, 238))

    # 三个选项按钮（测试独立选项块悬停）
    choices = [
        "一緒に図書室へ行こう。",
        "今はまだ教室に残る。",
        "明日の朝にまた話そう。",
    ]
    cy = 150
    for c in choices:
        draw_rounded_card(d, (290, cy, 810, cy + 58), 12, (20, 26, 44), (140, 178, 245), 2)
        bbox = d.textbbox((0, 0), c, font=f_choice)
        tw = bbox[2] - bbox[0]
        d.text((550 - tw // 2, cy + 14), c, font=f_choice, fill=(242, 246, 255))
        cy += 78

    # 底部对话名牌与对话框
    draw_rounded_card(d, (72, 412, 256, 462), 10, (70, 108, 200), (190, 215, 255), 2)
    d.text((104, 422), "さくら", font=f_name, fill=(255, 255, 255))

    draw_rounded_card(d, (64, 456, 1036, 636), 16, (18, 22, 36), (170, 198, 250), 3)
    dialog_text = (
        "もうすぐ夕暮れの時間だね。\n"
        "もしよかったら、帰りに駅前のカフェで\n"
        "少しだけお話ししていかない？"
    )
    d.multiline_text((102, 488), dialog_text, font=f_dialog, fill=(245, 248, 255), spacing=14)

    out = OUT_DIR / "02_japanese_game_dialog.png"
    img.save(out)
    return out


def make_mixed_columns() -> Path:
    """03: 多栏排版与大小字号分离（测试不会把不同列强行合并）"""
    w, h = 1100, 680
    img = Image.new("RGB", (w, h), (252, 251, 248))
    d = ImageDraw.Draw(img)

    f_title = load_font("segoeuib.ttf", 34)
    f_sub = load_font("segoeuib.ttf", 22)
    f_body = load_font("segoeui.ttf", 19)
    f_foot = load_font("segoeui.ttf", 15)

    d.text((54, 38), "Dual-Column Reading Test", font=f_title, fill=(24, 24, 28))
    d.line([(54, 92), (1046, 92)], fill=(205, 202, 194), width=2)

    # 左栏
    d.text((54, 122), "Left Column: Morning Weather", font=f_sub, fill=(40, 82, 168))
    left_text = (
        "Clear skies are expected throughout the\n"
        "morning with light wind from the east.\n"
        "Temperatures will reach around twenty\n"
        "degrees by early afternoon.\n\n"
        "Carry a light jacket if you plan to walk\n"
        "near the river after sunset."
    )
    d.multiline_text((54, 166), left_text, font=f_body, fill=(44, 44, 50), spacing=10)

    # 分隔线
    d.line([(550, 118), (550, 560)], fill=(220, 218, 210), width=2)

    # 右栏
    d.text((590, 122), "Right Column: Travel Reminder", font=f_sub, fill=(168, 66, 40))
    right_text = (
        "Please arrive at the station at least\n"
        "fifteen minutes before departure time.\n"
        "Electronic tickets can be scanned directly\n"
        "at the automated boarding gate.\n\n"
        "Luggage exceeding twenty kilograms must\n"
        "be checked in at counter number four."
    )
    d.multiline_text((590, 166), right_text, font=f_body, fill=(44, 44, 50), spacing=10)

    # 页脚小字
    d.line([(54, 588), (1046, 588)], fill=(205, 202, 194), width=1)
    d.text(
        (54, 608),
        "Footnote: Left and right columns should stay separated when hovering.",
        font=f_foot,
        fill=(110, 112, 120),
    )

    out = OUT_DIR / "03_mixed_columns_and_small_text.png"
    img.save(out)
    return out


def make_dark_subtitle() -> Path:
    """04: 深色背景字幕 + 终端报错提示（测试暗色场景对比度）"""
    w, h = 1100, 680
    img = Image.new("RGB", (w, h), (16, 18, 24))
    d = ImageDraw.Draw(img)

    f_h = load_font("segoeuib.ttf", 22)
    f_mono = load_font("arial.ttf", 19)
    f_sub = load_font("segoeuib.ttf", 30)

    # 模拟终端窗口
    draw_rounded_card(d, (72, 60, 1028, 360), 12, (24, 28, 38), (64, 76, 104), 2)
    d.rectangle((74, 62, 1026, 100), fill=(36, 42, 56))
    d.text((96, 68), "Terminal Error Message Sample", font=f_h, fill=(210, 222, 245))

    lines = [
        ("Connection timed out while contacting the remote server.", (255, 130, 130)),
        ("Please check your proxy settings and try again later.", (235, 210, 120)),
        ("Configuration file saved successfully to local disk.", (130, 232, 165)),
        ("Press any key to return to the previous menu.", (196, 208, 232)),
    ]
    y = 132
    for text, color in lines:
        d.text((104, y), text, font=f_mono, fill=color)
        y += 52

    # 模拟电影字幕条
    draw_rounded_card(d, (110, 468, 990, 598), 10, (8, 10, 14), (70, 76, 92), 1)
    sub = "Every great journey begins with a single step\ninto the unknown future."
    d.multiline_text((170, 490), sub, font=f_sub, fill=(255, 246, 182), spacing=10, align="center")

    out = OUT_DIR / "04_dark_theme_subtitle.png"
    img.save(out)
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = [
        make_english_ui(),
        make_japanese_dialog(),
        make_mixed_columns(),
        make_dark_subtitle(),
    ]
    for f in files:
        print(f"Generated: {f}")


if __name__ == "__main__":
    main()
