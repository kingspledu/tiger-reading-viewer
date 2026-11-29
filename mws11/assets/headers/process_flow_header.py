"""
Reusable post-processing script for Google Flow 16:9 (1-col x 2-row) 2K Header Masters.

1. Detects the hand-drawn QR card interior on the right side of Row 1 (preserving all 4 hand-drawn borders).
2. Fetches & embeds a razor-sharp, 100% scannable sepia-ink QR code (#2C2420 on #FCF8EF).
3. Auto-detects the horizontal off-white paper gutter between Row 1 and Row 2.
4. Saves:
   - <prefix>_16x9_2k_master.png
   - <prefix>_page1_header.png
   - <prefix>_page8_infographic.png
"""
import argparse
import os
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw


def fetch_sepia_qr(target_url: str, out_path: str) -> str:
    qr_api = "https://api.qrserver.com/v1/create-qr-code/?" + urllib.parse.urlencode(
        {
            "size": "1000x1000",
            "ecc": "H",
            "margin": "0",
            "color": "2C2420",
            "bgcolor": "FCF8EF",
            "format": "png",
            "data": target_url,
        }
    )
    req = urllib.request.Request(qr_api, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        with open(out_path, "wb") as f:
            f.write(r.read())
    return out_path


def detect_gutter_y(im: Image.Image) -> int:
    w, h = im.size
    bright_ys = []
    for y in range(int(h * 0.45), int(h * 0.55)):
        xs = range(int(w * 0.05), int(w * 0.95), 10)
        bright = sum(1 for x in xs if sum(im.getpixel((x, y))) > 700)
        if bright / len(xs) > 0.95:
            bright_ys.append(y)
    if bright_ys:
        return (min(bright_ys) + max(bright_ys)) // 2
    return h // 2


def detect_qr_inner_box(im: Image.Image):
    w, h = im.size
    # Search inside the right-side QR card region of Row 1
    x_min, x_max = int(w * 0.845), int(w * 0.968)
    y_min, y_max = int(h * 0.115), int(h * 0.365)

    qr_rows = [
        y
        for y in range(y_min, y_max)
        if sum(1 for x in range(x_min, x_max) if sum(im.getpixel((x, y))) < 270)
        > (x_max - x_min) * 0.18
    ]
    if not qr_rows:
        return x_min, y_min, x_max, y_max

    ry0, ry1 = min(qr_rows), max(qr_rows)
    qr_cols = [
        x
        for x in range(x_min, x_max)
        if sum(1 for y in range(ry0, ry1 + 1) if sum(im.getpixel((x, y))) < 270)
        > (ry1 - ry0 + 1) * 0.18
    ]
    rx0, rx1 = (min(qr_cols), max(qr_cols)) if qr_cols else (x_min, x_max)
    return rx0, ry0, rx1, ry1


def main():
    parser = argparse.ArgumentParser(description="Embed scannable QR & slice 1x2 Google Flow header master.")
    parser.add_argument("--input", required=True, help="Path to 2K PNG downloaded from Google Flow")
    parser.add_argument("--url", required=True, help="Target URL for the scannable QR code")
    parser.add_argument("--prefix", required=True, help="Output filename prefix (e.g. mws11_ch3)")
    parser.add_argument("--outdir", default=None, help="Output directory (defaults to input file directory)")
    args = parser.parse_args()

    out_dir = args.outdir or os.path.dirname(os.path.abspath(args.input))
    os.makedirs(out_dir, exist_ok=True)

    im = Image.open(args.input).convert("RGB")
    w, h = im.size

    # 1. Replace inner QR area cleanly while preserving hand-drawn card borders
    rx0, ry0, rx1, ry1 = detect_qr_inner_box(im)
    card_bg = im.getpixel((max(0, rx0 - 6), max(0, ry0 - 6)))
    draw = ImageDraw.Draw(im)
    draw.rectangle([rx0 - 4, ry0 - 4, rx1 + 4, ry1 + 4], fill=card_bg)

    qr_tmp = os.path.join(out_dir, f"{args.prefix}_qr_sepia.png")
    fetch_sepia_qr(args.url, qr_tmp)
    qr_im = Image.open(qr_tmp).convert("RGB")

    side = int(min(rx1 - rx0, ry1 - ry0) * 0.94)
    cx, cy = (rx0 + rx1) // 2, (ry0 + ry1) // 2
    im.paste(qr_im.resize((side, side), Image.Resampling.NEAREST), (cx - side // 2, cy - side // 2))

    # 2. Slice cleanly at horizontal paper gutter
    cut_y = detect_gutter_y(im)

    master_path = os.path.join(out_dir, f"{args.prefix}_16x9_2k_master.png")
    row1_path = os.path.join(out_dir, f"{args.prefix}_page1_header.png")
    row2_path = os.path.join(out_dir, f"{args.prefix}_page8_infographic.png")

    im.save(master_path, "PNG", optimize=True)
    im.crop((0, 0, w, cut_y)).save(row1_path, "PNG", optimize=True)
    im.crop((0, cut_y, w, h)).save(row2_path, "PNG", optimize=True)

    print(f"Master ({w}x{h}): {master_path}")
    print(f"Row 1  ({w}x{cut_y}): {row1_path}")
    print(f"Row 2  ({w}x{h - cut_y}): {row2_path}")


if __name__ == "__main__":
    main()
