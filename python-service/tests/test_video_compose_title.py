from pathlib import Path

from PIL import Image

from modules.videoComposeModule import _get_font, _make_subtitle_img, _make_title_img


def test_long_chinese_title_stays_inside_portrait_safe_area(tmp_path):
    output = _make_title_img(
        str(tmp_path),
        720,
        1280,
        "揭秘企业AI服务：为什么真正落地比购买工具更重要",
        "",
        _get_font(76),
    )

    image = Image.open(output)
    alpha = image.getchannel("A")
    bbox = alpha.getbbox()

    assert Path(output).exists()
    assert bbox is not None
    assert bbox[0] >= 50
    assert bbox[2] <= 670
    assert bbox[3] < 260


def test_subtitle_uses_safe_width_and_selected_style(tmp_path):
    output, height = _make_subtitle_img(
        str(tmp_path),
        720,
        "这里的核心是让字幕真正显示在安全区域",
        {
            "font_size": 56,
            "color": "#FFFFFF",
            "stroke_color": "#000000",
            "stroke_width": 3,
            "position": "bottom",
            "highlight_rules": [
                {"color": "#FFD700", "match_keywords": ["核心", "安全区域"]}
            ],
        },
        0,
    )

    image = Image.open(output)
    bbox = image.getchannel("A").getbbox()

    assert bbox is not None
    assert bbox[0] >= 40
    assert bbox[2] <= 680
    assert height < 180
    assert any(
        image.getpixel((x, y)) == (255, 215, 0, 255)
        for y in range(image.height)
        for x in range(image.width)
    )
