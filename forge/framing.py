"""Crops a render to its format and puts it in the frame. web/app.js (drawFrame) uses the same numbers."""
from io import BytesIO

from PIL import Image, ImageDraw

from .config import ROOT


def save_clean(data: bytes, path):
    """Saves ComfyUI's picture as a plain PNG (no embedded workflow), without black bars."""
    im = trim_bars(Image.open(BytesIO(data)).convert("RGB"))
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.frombytes("RGB", im.size, im.tobytes()).save(path)


def _bar(gray: Image.Image) -> int:
    """Height of a dark, even band at the top that ends in a hard edge."""
    w, h = gray.size
    small = gray.crop((0, 0, w, h // 10 + 6)).resize((64, h // 10 + 6), Image.BOX)
    px = small.load()
    rows = [[px[x, y] for x in range(64)] for y in range(small.height)]
    for y in range(3, len(rows) - 5):
        if max(rows[y - 3]) > 70 or max(rows[y - 3]) - min(rows[y - 3]) > 26:
            return 0            # not an even dark band: part of the picture
        if sum(abs(p - q) > 14 for p, q in zip(rows[y - 3], rows[y + 3])) > 40:
            return y + 4        # most of the width changes at once
    return 0


def trim_bars(im: Image.Image) -> Image.Image:
    """Cuts the letterbox bars and thin borders models sometimes draw."""
    gray = im.convert("L")
    top, bottom = _bar(gray), _bar(gray.transpose(Image.FLIP_TOP_BOTTOM))
    left, right = _bar(gray.transpose(Image.ROTATE_270)), _bar(gray.transpose(Image.ROTATE_90))
    return im.crop((left, top, im.width - right, im.height - bottom))


def cover(art: Image.Image, w: float, h: float, zoom: float, ox: float, oy: float):
    """The art scaled to cover w x h, and where its corner goes. ox/oy slide it, -1..1."""
    scale = max(w / art.width, h / art.height) * max(1.0, zoom)
    sw, sh = round(art.width * scale), round(art.height * scale)
    return art.resize((sw, sh), Image.LANCZOS), (w - sw) / 2 + ox * (sw - w) / 2, (h - sh) / 2 + oy * (sh - h) / 2


def export(render, fmt: dict, zoom=1.0, ox=0.0, oy=0.0, dim=0.0) -> Image.Image:
    art = Image.open(render).convert("RGB")
    w, h = fmt["export"]
    frame = fmt.get("frame")
    if not frame:
        art, x, y = cover(art, w, h, zoom, ox, oy)
        out = Image.new("RGB", (w, h))
        out.paste(art, (round(x), round(y)))
        return Image.blend(out, Image.new("RGB", (w, h)), min(0.8, dim)) if dim > 0 else out

    win = frame["window"]       # an oval hole in the frame; the art runs a little under its rim
    art, x, y = cover(art, 2 * win["rx"], 2 * win["ry"], zoom, ox, oy)
    layer = Image.new("RGBA", (w, h))
    layer.paste(art, (round(win["cx"] - win["rx"] + x), round(win["cy"] - win["ry"] + y)))
    ss, rx, ry = 4, win["rx"] + win.get("bleed", 0), win["ry"] + win.get("bleed", 0)
    mask = Image.new("L", (w * ss, h * ss))
    box = (win["cx"] - rx, win["cy"] - ry, win["cx"] + rx, win["cy"] + ry)
    ImageDraw.Draw(mask).ellipse([v * ss for v in box], fill=255)
    out = Image.new("RGBA", (w, h))
    out.paste(layer, (0, 0), mask.resize((w, h), Image.LANCZOS))
    return Image.alpha_composite(out, Image.open(ROOT / frame["image"]).convert("RGBA"))
