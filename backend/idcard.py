"""Employee ID card in the Agile lanyard design (front and back), drawn with Pillow.

Size: CR80 portrait (54 x 86 mm). Drawn at 2x and scaled down for smooth edges; output 1012 x 1612 px (about 476 dpi).
Font: Montserrat (SIL Open Font License, backend/assets/fonts). Logo: backend/assets/logo-mark.png.

front(info, photo_bytes, qr_png_bytes) -> PNG bytes
back() -> PNG bytes
pdf(front_png, back_png) -> PDF (both sides at real card size on an A4 sheet, with cut marks)
"""
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent / "assets"
OUT_W, OUT_H = 1012, 1612
S = 2                                   # supersampling
W, H = OUT_W * S, OUT_H * S

TEAL_DARK = (8, 58, 64)
TEAL = (12, 103, 98)
TEAL_MID = (16, 132, 122)
TEAL_LIGHT = (62, 196, 180)
MINT = (226, 244, 240)
GREEN = (96, 205, 140)


@lru_cache(maxsize=32)
def font(size, weight=700):
    f = ImageFont.truetype(str(HERE / "fonts" / "Montserrat-VF.ttf"), int(size * S))
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


@lru_cache(maxsize=4)
def logo_rgba():
    return Image.open(HERE / "logo-mark.png").convert("RGBA")


def tinted_logo(width, color=None, opacity=1.0):
    lg = logo_rgba()
    h = int(lg.height * width / lg.width)
    lg = lg.resize((width, h), Image.LANCZOS)
    if color:
        solid = Image.new("RGBA", lg.size, color + (255,))
        solid.putalpha(lg.getchannel("A"))
        lg = solid
    if opacity < 1:
        a = lg.getchannel("A").point(lambda v: int(v * opacity))
        lg.putalpha(a)
    return lg


def vgrad(w, h, stops):
    """Vertical gradient image. stops: [(pos 0..1, (r,g,b)), ...]"""
    col = Image.new("RGB", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p0 <= t <= p1:
                k = (t - p0) / max(1e-6, p1 - p0)
                px[0, y] = tuple(int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))
                break
        else:
            px[0, y] = stops[-1][1]
    return col.resize((w, h))


def dgrad(w, h, c0, c1):
    """Diagonal gradient (top-left c0 to bottom-right c1)."""
    v = Image.linear_gradient("L").resize((w, h))
    hz = Image.linear_gradient("L").transpose(Image.ROTATE_90).transpose(Image.FLIP_LEFT_RIGHT).resize((w, h))
    g = ImageChops.add(v, hz, scale=2.0)
    return Image.composite(Image.new("RGB", (w, h), c1), Image.new("RGB", (w, h), c0), g)


def rmask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    return m


def paste_round(base, img, xy, r):
    base.paste(img, xy, rmask(img.width, img.height, r))


def shadow(base, box, r, blur=40, offset=(0, 18), alpha=90):
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]), r, fill=(3, 30, 34, alpha))
    sh = soft(sh, blur)
    base.alpha_composite(sh)


def text_w(txt, f, spacing=0):
    if not txt:
        return 0
    return int(ImageDraw.Draw(Image.new("L", (1, 1))).textlength(txt, font=f) + spacing * S * (len(txt) - 1))


def draw_spaced(d, xy, txt, f, fill, spacing=0):
    x, y = xy
    for ch in txt:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + spacing * S


def fit_font(txt, max_w, size, weight=700, min_size=18):
    while size > min_size and text_w(txt, font(size, weight)) > max_w:
        size -= 1
    return font(size, weight)


def gradient_text(base, xy, txt, f, top, bottom, spacing=0):
    w = text_w(txt, f, spacing) + 4 * S
    asc, desc = f.getmetrics()
    h = asc + desc
    m = Image.new("L", (w, h), 0)
    draw_spaced(ImageDraw.Draw(m), (0, 0), txt, f, 255, spacing)
    g = vgrad(w, h, [(0, top), (1, bottom)]).convert("RGBA")
    g.putalpha(m)
    base.alpha_composite(g, (int(xy[0]), int(xy[1])))


def slot(base, cx, y):
    d = ImageDraw.Draw(base)
    w, h = 150 * S, 26 * S
    d.rounded_rectangle((cx - w // 2, y, cx + w // 2, y + h), h // 2, fill=(236, 246, 244, 255), outline=(170, 205, 200, 255), width=2 * S)
    d.rounded_rectangle((cx - w // 2 + 6 * S, y + 6 * S, cx + w // 2 - 6 * S, y + h - 5 * S), (h - 11 * S) // 2, fill=(120, 160, 158, 255))


def finish(img):
    card = img.resize((OUT_W, OUT_H), Image.LANCZOS)
    m = rmask(OUT_W, OUT_H, 56)
    out = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    out.paste(card, (0, 0), m)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def qr_image(text, size):
    """Black-on-white QR code as a Pillow image (ReportLab's encoder, no extra package)."""
    from reportlab.graphics.barcode import qrencoder
    q = None
    for ver in range(1, 41):
        try:
            q = qrencoder.QRCode(ver, qrencoder.QRErrorCorrectLevel.M)
            q.addData(text)
            q.make()
            break
        except Exception:
            q = None
    if q is None:
        return Image.new("RGB", (size, size), (255, 255, 255))
    n = q.getModuleCount()
    border = 1
    m = Image.new("1", (n + 2 * border, n + 2 * border), 1)
    px = m.load()
    for r in range(n):
        for c in range(n):
            if q.isDark(r, c):
                px[c + border, r + border] = 0
    return m.convert("RGB").resize((size, size), Image.NEAREST)


def soft(layer, radius):
    """Blur at a quarter of the size (much faster for wide glows)."""
    small = layer.resize((layer.width // 4, layer.height // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(1, radius // 4)))
    return small.resize(layer.size, Image.BILINEAR)


# ------------------------------------------------------------------ photo cut-out
_SESSION = None


def cutout(jpg):
    """Remove the background of a portrait (U^2-Net small model, runs offline on the CPU).
    Returns PNG bytes with transparency, or None when it can't be done (then the plain photo is used)."""
    global _SESSION
    try:
        import numpy as np
        import onnxruntime as ort
        if _SESSION is None:
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            _SESSION = ort.InferenceSession(str(HERE / "models" / "u2netp.onnx"), opts, providers=["CPUExecutionProvider"])
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(jpg))).convert("RGB")
        x = np.asarray(im.resize((320, 320), Image.LANCZOS)).astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
        x = x.transpose(2, 0, 1)[None].astype(np.float32)
        o = _SESSION.run(None, {_SESSION.get_inputs()[0].name: x})[0][0, 0]
        o = (o - o.min()) / (o.max() - o.min() + 1e-8)
        o = np.clip((o - 0.08) / 0.84, 0, 1)                     # firmer edges
        if o.mean() < 0.05:                                        # nobody found: keep the plain photo
            return None
        a = Image.fromarray((o * 255).astype("uint8")).resize(im.size, Image.LANCZOS)
        out = im.convert("RGBA")
        out.putalpha(a)
        buf = io.BytesIO()
        out.save(buf, "PNG")
        return buf.getvalue()
    except Exception:
        return None


# ------------------------------------------------------------------ front
def front(info, photo=None, qr_text="", cut=None):
    """info: name, designation, emp_code, phone. qr_text: what the QR code holds.
    photo: JPEG bytes; cut: the same photo with the background removed (PNG), used when there."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    # card body: deep teal at the bottom, lighter teal at the top
    img.paste(vgrad(W, H, [(0, (112, 156, 156)), (0.40, (52, 128, 124)), (0.75, (16, 86, 90)), (1, (9, 60, 70))]), (0, 0))
    # soft light bloom top-left
    bloom = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bloom).ellipse((-W * 0.4, -H * 0.25, W * 0.9, H * 0.45), fill=(255, 255, 255, 70))
    img.alpha_composite(soft(bloom, 120 * S))

    # frosted glass panel (top part, holds logo and photo)
    px0, py0, px1, py1 = int(W * 0.05), int(H * 0.045), int(W * 0.95), int(H * 0.80)
    pw, ph = px1 - px0, py1 - py0
    shadow(img, (px0, py0, px1, py1), 46 * S, blur=30 * S, offset=(0, 12 * S), alpha=80)
    panel = vgrad(pw, ph, [(0, (240, 249, 247)), (0.42, (214, 237, 233)), (0.72, (120, 182, 176)), (1, (22, 104, 100))]).convert("RGBA")
    panel.putalpha(235)
    gloss = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).polygon([(0, 0), (pw * 0.65, 0), (0, ph * 0.55)], fill=(255, 255, 255, 60))
    panel.alpha_composite(soft(gloss, 40 * S))
    pm = rmask(pw, ph, 46 * S)
    img.paste(panel, (px0, py0), pm)
    ImageDraw.Draw(img).rounded_rectangle((px0, py0, px1, py1), 46 * S, outline=(255, 255, 255, 150), width=3 * S)

    # big faint tree behind the photo
    wm = tinted_logo(int(W * 0.78), color=(18, 120, 110), opacity=0.16)
    img.alpha_composite(wm, (int(W * 0.34), int(H * 0.17)))

    slot(img, W // 2, int(H * 0.022))

    # brand: tree + AGILE / TECH EXPERTS
    lg = tinted_logo(int(W * 0.17))
    lx, ly = int(W * 0.12), int(H * 0.085)
    img.alpha_composite(lg, (lx, ly))
    fa = font(92, 600)
    tx = lx + lg.width + int(W * 0.03)
    gradient_text(img, (tx, ly - 4 * S), "AGILE", fa, (54, 190, 172), (14, 120, 110), spacing=6)
    ft = font(38, 500)
    draw_spaced(ImageDraw.Draw(img), (tx + 4 * S, ly + 100 * S), "TECH EXPERTS", ft, (16, 118, 110), spacing=4)

    # photo: the person stands on the card (background removed), cut straight at the bottom with a thin cyan line
    phx0, phy0, phx1, phy1 = int(W * 0.335), int(H * 0.215), int(W * 0.865), int(H * 0.605)
    pw2, ph2 = phx1 - phx0, phy1 - phy0
    pim = None
    for src in (cut, photo):
        if not src:
            continue
        try:
            pim = ImageOps.exif_transpose(Image.open(io.BytesIO(src))).convert("RGBA")
            pim = ImageOps.fit(pim, (pw2, ph2), Image.LANCZOS, centering=(0.5, 0.25))
            if src is photo:   # no cut-out: rounded top corners so it still sits on the panel
                m = Image.new("L", (pw2, ph2), 0)
                ImageDraw.Draw(m).rounded_rectangle((0, 0, pw2 - 1, ph2 + 40 * S), 22 * S, fill=255)
                pim.putalpha(m)
            break
        except Exception:
            pim = None
    if pim is None:            # no photo yet: initials in a soft circle
        pim = Image.new("RGBA", (pw2, ph2), (0, 0, 0, 0))
        d = ImageDraw.Draw(pim)
        r = int(pw2 * 0.36)
        d.ellipse((pw2 // 2 - r, ph2 // 2 - r - 20 * S, pw2 // 2 + r, ph2 // 2 + r - 20 * S), fill=(18, 128, 118, 200))
        ini = "".join(w[0] for w in (info.get("name") or "?").split()[:2]).upper()
        fi = font(170, 700)
        d.text(((pw2 - text_w(ini, fi)) // 2, ph2 // 2 - 140 * S), ini, font=fi, fill=(255, 255, 255))
    img.alpha_composite(pim, (phx0, phy0))
    d = ImageDraw.Draw(img)
    d.rectangle((phx0 - 6 * S, phy1 - 2 * S, phx1 + 10 * S, phy1 + 2 * S), fill=(64, 214, 200, 255))

    # left tab: AGILE / TECH EXPERTS written upwards
    tx0, ty0, tx1, ty1 = int(W * 0.0), int(H * 0.535), int(W * 0.235), int(H * 0.875)
    shadow(img, (tx0, ty0, tx1, ty1), 34 * S, blur=18 * S, offset=(8 * S, 10 * S), alpha=90)
    tab = vgrad(tx1 - tx0, ty1 - ty0, [(0, (70, 206, 188)), (1, (14, 128, 118))]).convert("RGBA")
    m = Image.new("L", tab.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((-60 * S, 0, tab.width - 1, tab.height - 1), 34 * S, fill=255)
    img.paste(tab, (tx0, ty0), m)
    band = Image.new("RGBA", (ty1 - ty0, tx1 - tx0), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    fb = fit_font("AGILE", band.width - 60 * S, 96, 800)
    fs = font(30, 600)
    wa, ws = text_w("AGILE", fb, 4), text_w("TECH EXPERTS", fs, 3)
    draw_spaced(bd, ((band.width - wa) // 2, 18 * S), "AGILE", fb, (255, 255, 255), spacing=4)
    draw_spaced(bd, ((band.width - ws) // 2, 18 * S + fb.getmetrics()[0] + 10 * S), "TECH EXPERTS", fs, (225, 250, 246), spacing=3)
    band = band.rotate(90, expand=True)
    img.alpha_composite(band, (tx0 + ((tx1 - tx0) - band.width) // 2, ty0))

    # name and designation (white, on the darker lower part of the panel)
    d = ImageDraw.Draw(img)
    nx, max_w = int(W * 0.31), int(W * 0.62)
    name = (info.get("name") or "").strip()
    fn = fit_font(name, max_w, 72, 700)
    d.text((nx, int(H * 0.64)), name, font=fn, fill=(255, 255, 255))
    if info.get("designation"):
        fd = fit_font(info["designation"], max_w, 36, 500)
        d.text((nx, int(H * 0.64) + fn.getmetrics()[0] + 18 * S), info["designation"], font=fd, fill=(214, 243, 238))

    # corporate ID details (bottom, right of the tab) + QR
    bx = int(W * 0.31)
    fl = font(21, 600)
    draw_spaced(d, (bx, int(H * 0.835)), "CORPORATE ID DETAILS", fl, (190, 232, 225), spacing=3)
    y = int(H * 0.835) + 38 * S
    if info.get("emp_code"):
        fc = fit_font(info["emp_code"], int(W * 0.40), 34, 700)
        d.text((bx, y), info["emp_code"], font=fc, fill=(255, 255, 255))
        y += fc.getmetrics()[0] + 12 * S
    if info.get("phone"):
        fp = fit_font(info["phone"], int(W * 0.40), 27, 500)
        d.text((bx, y), info["phone"], font=fp, fill=(205, 240, 234))
    qx0, qy0, qs = int(W * 0.765), int(H * 0.83), int(W * 0.165)
    d.rounded_rectangle((qx0 - 10 * S, qy0 - 10 * S, qx0 + qs + 10 * S, qy0 + qs + 10 * S), 14 * S, fill=(255, 255, 255))
    if qr_text:
        img.paste(qr_image(qr_text, qs), (qx0, qy0))
    return finish(img)


# ------------------------------------------------------------------ back
def back():
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    img.paste(dgrad(W, H, (22, 98, 98), (10, 66, 72)), (0, 0))
    # big "AI" letters behind (A cut by the left edge, I on the right)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    fai = font(760, 800)
    ld.text((int(-W * 0.16), int(H * 0.17)), "A", font=fai, fill=(80, 168, 146, 62))
    ld.text((int(W * 0.70), int(H * 0.17)), "I", font=fai, fill=(80, 168, 146, 62))
    img.alpha_composite(layer)
    # wide lighter wave bands
    waves = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(waves)
    wd.ellipse((-W * 0.55, -H * 0.42, W * 1.25, H * 0.30), outline=(78, 170, 145, 85), width=170 * S)       # top arc
    wd.ellipse((-W * 0.35, H * 0.60, W * 2.3, H * 1.95), outline=(72, 166, 142, 82), width=150 * S)      # bottom wave rising to the right
    img.alpha_composite(soft(waves, 8 * S))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((W * 0.45, H * 0.55, W * 1.45, H * 1.15), fill=(70, 165, 140, 70))     # soft light bottom-right
    img.alpha_composite(soft(glow, 90 * S))
    # tree watermark bottom-right
    img.alpha_composite(tinted_logo(int(W * 0.40), color=(140, 225, 195), opacity=0.22), (int(W * 0.58), int(H * 0.60)))
    slot(img, W // 2, int(H * 0.035))
    d = ImageDraw.Draw(img)
    # centre: green tree, white AGILE, white TECH EXPERTS (same width as AGILE)
    lg = tinted_logo(int(W * 0.30))
    green = vgrad(lg.width, lg.height, [(0, (150, 240, 165)), (1, (40, 165, 115))]).convert("RGBA")
    green.putalpha(lg.getchannel("A"))
    img.alpha_composite(green, ((W - lg.width) // 2, int(H * 0.27)))
    ya = int(H * 0.27) + lg.height - 4 * S
    fa = font(200, 700)
    wa = text_w("AGILE", fa, 2)
    draw_spaced(d, ((W - wa) // 2, ya), "AGILE", fa, (250, 255, 253), spacing=2)
    ft = fit_font("TECH EXPERTS", wa + 20 * S, 90, 500)
    wt = text_w("TECH EXPERTS", ft, 1)
    draw_spaced(d, ((W - wt) // 2, ya + 205 * S), "TECH EXPERTS", ft, (240, 252, 248), spacing=1)
    # lower green AGILE / TECH EXPERTS
    fa2 = font(118, 600)
    w2 = text_w("AGILE", fa2, 2)
    ft2 = fit_font("TECH EXPERTS", int(w2 * 1.25), 56, 500)
    w3 = text_w("TECH EXPERTS", ft2, 1)
    x2 = (W - w3) // 2
    gradient_text(img, (x2, int(H * 0.77)), "AGILE", fa2, (160, 240, 170), (70, 195, 130), spacing=2)
    gradient_text(img, (x2, int(H * 0.77) + 128 * S), "TECH EXPERTS", ft2, (150, 232, 170), (80, 195, 140), spacing=1)
    return finish(img)


# ------------------------------------------------------------------ print sheet
def pdf(front_png, back_png):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    pw, ph = A4
    cw, ch = 54 * mm, 86 * mm
    gap = 14 * mm
    x0 = (pw - (2 * cw + gap)) / 2
    y0 = ph - 30 * mm - ch
    for i, png in enumerate((front_png, back_png)):
        x = x0 + i * (cw + gap)
        c.drawImage(ImageReader(io.BytesIO(png)), x, y0, cw, ch, mask="auto")
        c.setLineWidth(0.3)
        c.setStrokeGray(0.5)
        for (ax, ay) in ((x, y0), (x + cw, y0), (x, y0 + ch), (x + cw, y0 + ch)):
            c.line(ax - 3 * mm if ax == x else ax + 1 * mm, ay, ax - 1 * mm if ax == x else ax + 3 * mm, ay)
            c.line(ax, ay - 3 * mm if ay == y0 else ay + 1 * mm, ax, ay - 1 * mm if ay == y0 else ay + 3 * mm)
    c.setFont("Helvetica", 8)
    c.setFillGray(0.4)
    c.drawCentredString(pw / 2, y0 - 10 * mm, "Front                                                              Back")
    c.drawCentredString(pw / 2, y0 - 16 * mm, "Card size 54 x 86 mm (CR80). Print at 100% (no scaling).")
    c.showPage()
    c.save()
    return buf.getvalue()
