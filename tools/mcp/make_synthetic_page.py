"""生成一张"像扫描件"的合成教材页，用于验证 OCR **通路**（不是验证质量）。

⚠️ 合成页只能证明"图片 → OCR 工具 → 结构化块"这条路走通；**版面还原质量必须用真实
扫描教材样张**来判。脚本刻意留在仓库里，就是为了让"这是合成页"这件事可核查。

用法：
    .venv\\Scripts\\python.exe tools\\mcp\\make_synthetic_page.py [输出路径]
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1000, 1320


def load_font(size: int):
    for name in ("msyh.ttc", "msyhbd.ttc", "simsun.ttc", "arial.ttf"):
        candidate = Path("C:/Windows/Fonts") / name
        if candidate.is_file():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "tools/mcp/synthetic-page.png")
    image = Image.new("RGB", (WIDTH, HEIGHT), (252, 250, 246))  # 略带暖色的纸张底
    draw = ImageDraw.Draw(image)
    title, body, small = load_font(40), load_font(26), load_font(22)

    draw.text((70, 70), "第 6 章  时间序列预测", font=title, fill=(20, 20, 24))
    draw.text((70, 150), "6.2  移动平均法", font=title, fill=(20, 20, 24))

    paragraph = ("移动平均法用最近若干期观测值的算术平均作为下一期的预测值。"
                 "窗口长度 k 越大，序列越平滑，但对真实变化的反应也越慢。")
    draw.multiline_text((70, 230), paragraph[:24] + "\n" + paragraph[24:], font=body, fill=(28, 28, 32), spacing=12)

    draw.text((70, 380), "预测公式：", font=body, fill=(28, 28, 32))
    draw.text((250, 372), "ŷ(t+1) = (1/k) · Σ(i=t-k+1..t) y(i)", font=body, fill=(16, 16, 20))

    draw.text((70, 470), "其中 k 为窗口长度，y(i) 为第 i 期观测值。", font=body, fill=(28, 28, 32))

    # 一张小表格
    top, left, row_h, col_w = 560, 70, 52, 240
    headers = ["期数 t", "观测值 y(t)", "预测值 ŷ(t)"]
    rows = [["1", "102", "—"], ["2", "108", "102.0"], ["3", "115", "105.0"], ["4", "119", "108.3"]]
    for index, text in enumerate(headers):
        draw.rectangle([left + index * col_w, top, left + (index + 1) * col_w, top + row_h], outline=(60, 60, 66), width=2)
        draw.text((left + index * col_w + 16, top + 14), text, font=small, fill=(20, 20, 24))
    for r, row in enumerate(rows, start=1):
        for index, text in enumerate(row):
            draw.rectangle([left + index * col_w, top + r * row_h, left + (index + 1) * col_w, top + (r + 1) * row_h],
                           outline=(60, 60, 66), width=2)
            draw.text((left + index * col_w + 16, top + r * row_h + 14), text, font=small, fill=(20, 20, 24))

    draw.text((70, 880), "例 6.2", font=title, fill=(20, 20, 24))
    draw.multiline_text((70, 950),
                        "某城市连续四周的日均客流如下表所示，取 k=3，\n"
                        "计算第 5 周的移动平均预测值，并说明窗口\n"
                        "长度改为 k=2 时预测值会怎样变化。",
                        font=body, fill=(28, 28, 32), spacing=12)

    # 轻微噪点，模拟扫描
    pixels = image.load()
    for y in range(0, HEIGHT, 3):
        for x in range(0, WIDTH, 3):
            base = pixels[x, y]
            delta = ((x * 7 + y * 13) % 11) - 5
            pixels[x, y] = tuple(max(0, min(255, channel + delta)) for channel in base)

    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    # 同时产出一份"扫描件式 PDF"：用来回答"OCR 工具能不能直接吃 PDF"——
    # 若能，就不需要引入页面栅格化依赖（PyMuPDF/poppler）。
    pdf_target = target.with_suffix(".pdf")
    image.save(pdf_target, "PDF", resolution=150.0)
    print(f"已生成合成页：{target}  {image.size[0]}x{image.size[1]}  {target.stat().st_size} 字节")
    print(f"已生成合成页 PDF：{pdf_target}  {pdf_target.stat().st_size} 字节")
    print("[注意] 这是合成页：只能验证 OCR 通路，不能作为版面还原质量的证据。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
