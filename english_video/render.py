# -*- coding: utf-8 -*-
"""Renders the decorated video (no audio).
usage:  python3 render.py stills t1 t2 ...      -> PNG previews at given OUTPUT seconds
        python3 render.py chunk i n out.mp4      -> render part i of n
"""
import sys, os, math, subprocess, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from config import *

HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(HERE, "fonts")
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEJAVU_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

GOLD = (255, 205, 80)
RED = (210, 32, 52)
GREEN = (20, 83, 45)
WHITE = (255, 255, 255)

# ============================================================== timeline
FF_LEN = (FF_E - FF_S) / FF_K
def s2u(s):
    if s <= FF_S: return T0 + s
    if s <= FF_E: return T0 + FF_S + (s - FF_S) / FF_K
    return T0 + FF_S + FF_LEN + (s - FF_E)
def u2s(u):
    a = u - T0
    if a <= FF_S: return a
    if a <= FF_S + FF_LEN: return FF_S + (a - FF_S) * FF_K
    return FF_E + (a - FF_S - FF_LEN)
U_OUT = s2u(OUT_SRC)
TOTAL = U_OUT + OUTRO
NFRAMES = int(round(TOTAL * FPS))

# ============================================================== easing
def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def lin(t, a, b): return clamp((t - a) / (b - a)) if b != a else float(t >= a)
def e_out(x): return 1 - (1 - x) ** 3
def e_inout(x): return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2
def e_back(x, k=1.70158):
    x -= 1; return 1 + (k + 1) * x ** 3 + k * x ** 2
def e_elastic(x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    return 2 ** (-10 * x) * math.sin((x * 10 - 0.75) * (2 * math.pi) / 3) + 1
def e_bounce(x):
    n, d = 7.5625, 2.75
    if x < 1 / d: return n * x * x
    if x < 2 / d: x -= 1.5 / d; return n * x * x + 0.75
    if x < 2.5 / d: x -= 2.25 / d; return n * x * x + 0.9375
    x -= 2.625 / d; return n * x * x + 0.984375
def window(t, a, b, fin=0.25, fout=0.25):
    """0..1 envelope: rises at a, falls at b"""
    return min(lin(t, a, a + fin), 1 - lin(t, b - fout, b))

# ============================================================== fonts / sprites
_fc = {}
def font(name, size, var=None):
    k = (name, size, var)
    if k not in _fc:
        p = name if name.startswith("/") else os.path.join(FD, name)
        f = ImageFont.truetype(p, size)
        if var: f.set_variation_by_name(var)
        _fc[k] = f
    return _fc[k]

def to_np(im): return np.asarray(im, np.float32) / 255.0

class Spr:
    """PIL RGBA image with cached scaled / rotated numpy versions"""
    def __init__(s, im): s.im = im; s.c = {}
    def get(s, sc=1.0, rot=0.0):
        k = (round(sc, 2), int(round(rot)))
        a = s.c.get(k)
        if a is None:
            im = s.im
            if k[0] != 1.0:
                im = im.resize((max(1, int(im.width * k[0])), max(1, int(im.height * k[0]))), Image.LANCZOS)
            if k[1]:
                im = im.rotate(k[1], resample=Image.BICUBIC, expand=True)
            a = to_np(im)
            if len(s.c) > 300: s.c.clear()
            s.c[k] = a
        return a

def blend(fr, a, cx, cy, op=1.0, mode="over"):
    """composite float rgba sprite a centred at (cx,cy) on float frame fr"""
    if op <= 0.003: return
    h, w = a.shape[:2]
    x0 = int(round(cx - w / 2)); y0 = int(round(cy - h / 2))
    X0, Y0 = max(0, x0), max(0, y0)
    X1, Y1 = min(fr.shape[1], x0 + w), min(fr.shape[0], y0 + h)
    if X1 <= X0 or Y1 <= Y0: return
    sub = a[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]
    reg = fr[Y0:Y1, X0:X1]
    al = sub[..., 3:4] * op
    if mode == "over":
        reg *= (1 - al); reg += sub[..., :3] * al
    else:  # additive
        reg += sub[..., :3] * al

def shadowed(layer, blur=10, dy=6, op=0.55, color=(0, 0, 0), glow=None):
    """put drop shadow (and optional coloured glow) under a transparent layer"""
    out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    al = layer.split()[3]
    if glow:
        gc, gr, gop = glow
        g = al.filter(ImageFilter.GaussianBlur(gr)).point(lambda v: int(min(255, v * gop)))
        out.paste(Image.new("RGBA", layer.size, gc + (255,)), (0, 0), g)
    if op > 0:
        sh = al.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
        tmp = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        tmp.paste(Image.new("RGBA", layer.size, color + (255,)), (0, dy), sh)
        out.alpha_composite(tmp)
    out.alpha_composite(layer)
    return out

def text_layer(txt, f, fill, stroke=0, sfill=None, pad=60, tracking=0):
    asc, desc = f.getmetrics()
    if tracking:
        widths = [f.getlength(c) + tracking for c in txt]
        tw = int(sum(widths) - tracking)
    else:
        tw = int(f.getlength(txt))
    im = Image.new("RGBA", (tw + 2 * pad + 2 * stroke, asc + desc + 2 * pad + 2 * stroke), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if tracking:
        x = pad + stroke
        for c, wd in zip(txt, widths):
            d.text((x, pad + stroke), c, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)
            x += wd
    else:
        d.text((pad + stroke, pad + stroke), txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)
    return im

def text_spr(txt, f, fill, stroke=0, sfill=None, shadow=(12, 6, 0.6), glow=None, tracking=0):
    lay = text_layer(txt, f, fill, stroke, sfill, tracking=tracking)
    return Spr(shadowed(lay, blur=shadow[0], dy=shadow[1], op=shadow[2], glow=glow) if (shadow or glow) else lay)

def rrect_mask(w, h, r, ss=3):
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], r * ss, fill=255)
    return m.resize((w, h), Image.LANCZOS)

# ============================================================== static assets
rng = np.random.default_rng(7)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

def radial(r, power=2.0, ring=0.0):
    s = int(r * 2 + 4)
    y, x = np.mgrid[0:s, 0:s].astype(np.float32)
    d = np.sqrt((x - s / 2) ** 2 + (y - s / 2) ** 2) / r
    a = np.clip(1 - d, 0, 1) ** power
    if ring: a = a * (1 - ring) + ring * np.exp(-((d - 0.85) / 0.08) ** 2) * (d < 1.05)
    return a

def color_sprite(alpha, col):
    a = np.zeros(alpha.shape + (4,), np.float32)
    a[..., 0], a[..., 1], a[..., 2] = col[0] / 255, col[1] / 255, col[2] / 255
    a[..., 3] = alpha
    return a

# vignette
_d = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H * 0.48) / (H * 0.6)) ** 2)
VIG = (1 - 0.42 * np.clip(_d - 0.45, 0, 1) ** 1.6)[..., None].astype(np.float32)

# snow sprites
SNOW_DOTS = [color_sprite(radial(r, 1.6), (255, 255, 255)) for r in (2.2, 3.2, 4.5, 6.5, 9)]
def flake_img(size):
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = s / 2; L = s * 0.46; lw = max(2, s // 26)
    for k in range(6):
        a = k * math.pi / 3
        ex, ey = c + L * math.cos(a), c + L * math.sin(a)
        d.line([(c, c), (ex, ey)], fill=(255, 255, 255, 255), width=lw)
        for fpos in (0.45, 0.7):
            bx, by = c + L * fpos * math.cos(a), c + L * fpos * math.sin(a)
            for sgn in (-1, 1):
                b = a + sgn * 0.75
                d.line([(bx, by), (bx + L * 0.25 * math.cos(b), by + L * 0.25 * math.sin(b))],
                       fill=(255, 255, 255, 255), width=lw)
    d.ellipse([c - lw * 1.5, c - lw * 1.5, c + lw * 1.5, c + lw * 1.5], fill=(255, 255, 255, 255))
    im = im.resize((size, size), Image.LANCZOS)
    return shadowed(im, blur=2, dy=0, op=0.0, glow=((200, 230, 255), 3, 0.8))
FLAKES = [Spr(flake_img(s)) for s in (26, 34, 44)]

class Snow:
    def __init__(s, n, seed, near=0.12):
        r = np.random.default_rng(seed)
        s.x0 = r.uniform(0, W, n); s.y0 = r.uniform(0, H + 200, n)
        s.layer = r.choice(5, n, p=[0.32, 0.28, 0.2, 0.12, 0.08])
        s.v = 40 + s.layer * 28 + r.uniform(0, 30, n)
        s.amp = r.uniform(10, 45, n); s.w = r.uniform(0.3, 1.1, n); s.ph = r.uniform(0, 6.3, n)
        s.op = r.uniform(0.45, 0.95, n)
        s.flake = r.random(n) < near; s.fk = r.integers(0, 3, n); s.rs = r.uniform(-40, 40, n)
    def draw(s, fr, t, dens=1.0):
        n = int(len(s.x0) * dens)
        ys = (s.y0[:n] + s.v[:n] * t) % (H + 200) - 100
        xs = (s.x0[:n] + s.amp[:n] * np.sin(s.w[:n] * t + s.ph[:n]) + 18 * t) % (W + 80) - 40
        for i in range(n):
            if s.flake[i]:
                blend(fr, FLAKES[s.fk[i]].get(1.0, (s.rs[i] * t) % 360), xs[i], ys[i], s.op[i] * 0.9)
            else:
                blend(fr, SNOW_DOTS[s.layer[i]], xs[i], ys[i], s.op[i], "add")

SNOW_MAIN = Snow(110, 1, near=0.08)
SNOW_BIG = Snow(260, 2, near=0.14)

# bokeh
BOKEH_COLS = [(255, 190, 90), (255, 120, 90), (255, 220, 140), (120, 220, 150), (255, 150, 170)]
class Bokeh:
    def __init__(s, n, seed, edge=True):
        r = np.random.default_rng(seed)
        s.items = []
        for i in range(n):
            rad = r.uniform(40, 120)
            if edge:
                x = r.choice([r.uniform(-40, 220), r.uniform(860, W + 40)])
            else:
                x = r.uniform(0, W)
            spr = color_sprite(radial(rad, 0.6, ring=0.35) * 0.9, BOKEH_COLS[r.integers(0, 5)])
            s.items.append((spr, x, r.uniform(0, H), r.uniform(8, 25), r.uniform(0.05, 0.16), r.uniform(0, 6.3)))
    def draw(s, fr, t, k=1.0):
        for spr, x, y, v, op, ph in s.items:
            yy_ = (y - v * t) % (H + 300) - 150
            blend(fr, spr, x + 20 * math.sin(0.3 * t + ph), yy_, op * k * (0.75 + 0.25 * math.sin(1.3 * t + ph)), "add")
BOKEH_MAIN = Bokeh(12, 3, True)
BOKEH_ALL = Bokeh(22, 4, False)

# --------------------------------------------------------------- garland
BULB_COLS = [(255, 60, 60), (255, 200, 60), (60, 220, 110), (80, 170, 255), (255, 110, 200)]
def build_garland():
    lay = Image.new("RGBA", (W * 2, 300 * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    swags = [(-60, 380), (380, 760), (760, 1140)]
    pts = []
    for (a, b) in swags:
        xs = np.linspace(a, b, 160)
        m = (a + b) / 2; hw = (b - a) / 2
        ys = 22 + 92 * (1 - ((xs - m) / hw) ** 2)
        pts += list(zip(xs, ys))
    d.line([(x * 2, y * 2) for x, y in pts], fill=(25, 60, 35, 255), width=8, joint="curve")
    d.line([(x * 2, y * 2 - 2) for x, y in pts], fill=(70, 120, 80, 255), width=2)
    bulbs = []
    rr = random.Random(5)
    for (a, b) in swags:
        m = (a + b) / 2; hw = (b - a) / 2
        for x in np.linspace(a + 32, b - 32, 6):
            y = 22 + 92 * (1 - ((x - m) / hw) ** 2)
            slope = -2 * 92 * (x - m) / hw ** 2
            ang = math.degrees(math.atan(slope)) * 0.5
            bulbs.append([x, y, ang, BULB_COLS[len(bulbs) % 5], rr.uniform(0, 6.3), rr.uniform(1.2, 2.6)])
    base = lay.resize((W, 300), Image.LANCZOS)
    return base, bulbs

def bulb_img(col, lit):
    s = 4
    im = Image.new("RGBA", (40 * s, 64 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    # socket
    d.rounded_rectangle([13 * s, 2 * s, 27 * s, 16 * s], 3 * s, fill=(40, 70, 45, 255))
    c = col if lit else tuple(int(v * 0.35) for v in col)
    d.ellipse([7 * s, 12 * s, 33 * s, 58 * s], fill=c + (255,))
    hl = tuple(min(255, int(v + (255 - v) * (0.7 if lit else 0.25))) for v in col)
    d.ellipse([12 * s, 18 * s, 19 * s, 34 * s], fill=hl + (220,))
    return im.resize((40, 64), Image.LANCZOS)

G_BASE, BULBS = build_garland()
G_BASE_N = to_np(G_BASE)
for b in BULBS:
    b.append(Spr(bulb_img(b[3], False)))
    b.append(Spr(bulb_img(b[3], True)))
    b.append(color_sprite(radial(70, 1.8), b[3]))

def draw_garland(fr, t):
    top = fr[:300]
    a = G_BASE_N[..., 3:4]; top *= (1 - a); top += G_BASE_N[..., :3] * a
    for i, (x, y, ang, col, ph, f, dim, lit, glow) in enumerate(BULBS):
        chase = 0.5 + 0.5 * math.sin(t * 2.2 - i * 0.9)
        k = clamp(0.35 + 0.45 * chase + 0.2 * math.sin(t * f * 3 + ph))
        # bulb hangs below wire: offset along rotated axis
        r = math.radians(ang)
        cx, cy = x - 24 * math.sin(r), y + 24 * math.cos(r)
        blend(fr, glow, cx, cy + 6, 0.55 * k, "add")
        blend(fr, dim.get(1.0, -ang), cx, cy, 1.0)
        blend(fr, lit.get(1.0, -ang), cx, cy, k)

# --------------------------------------------------------------- sparkles, rays
def sparkle_img(size, col=(255, 250, 220)):
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = s / 2; L = s * 0.48; w = s * 0.07
    d.polygon([(c, c - L), (c + w, c - w), (c + L, c), (c + w, c + w), (c, c + L), (c - w, c + w), (c - L, c), (c - w, c - w)],
              fill=col + (255,))
    im = im.resize((size, size), Image.LANCZOS)
    return shadowed(im, op=0, glow=((255, 220, 120), max(2, size // 10), 1.6))
SPARK = Spr(sparkle_img(90))
SPARK_SMALL = Spr(sparkle_img(46))
GLOW_W = color_sprite(radial(120, 2.2), (255, 240, 200))

def rays_img():
    s = 1800
    im = Image.new("L", (s, s), 0); d = ImageDraw.Draw(im)
    c = s / 2
    for k in range(18):
        a0 = k * 2 * math.pi / 18; a1 = a0 + 0.11
        d.polygon([(c, c), (c + c * 1.5 * math.cos(a0), c + c * 1.5 * math.sin(a0)),
                   (c + c * 1.5 * math.cos(a1), c + c * 1.5 * math.sin(a1))], fill=255)
    im = im.filter(ImageFilter.GaussianBlur(14))
    y, x = np.mgrid[0:s, 0:s].astype(np.float32)
    fall = np.clip(1 - np.sqrt((x - c) ** 2 + (y - c) ** 2) / c, 0, 1) ** 1.3
    a = np.asarray(im, np.float32) / 255 * fall
    return Image.fromarray((a * 255).astype(np.uint8))
RAYS = rays_img()

# --------------------------------------------------------------- gift box (drawn)
def gift_img(W0=440):
    s = 2; Wd = W0 * s
    im = Image.new("RGBA", (Wd, Wd), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    bx0, bx1, by0, by1 = int(Wd * .14), int(Wd * .86), int(Wd * .44), int(Wd * .95)
    for y in range(by0, by1):  # body gradient
        k = (y - by0) / (by1 - by0)
        d.line([(bx0, y), (bx1, y)], fill=(int(220 - 70 * k), int(36 - 14 * k), int(56 - 16 * k), 255))
    # pattern dots
    rr = random.Random(3)
    for _ in range(26):
        x = rr.uniform(bx0 + 20, bx1 - 20); y = rr.uniform(by0 + 30, by1 - 20)
        r = rr.uniform(6, 12)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 235, 235, 90))
    lx0, lx1, ly0, ly1 = int(Wd * .10), int(Wd * .90), int(Wd * .33), int(Wd * .46)
    for y in range(ly0, ly1):
        k = (y - ly0) / (ly1 - ly0)
        d.line([(lx0, y), (lx1, y)], fill=(int(240 - 40 * k), int(56 - 20 * k), int(72 - 20 * k), 255))
    d.rectangle([lx0, ly1 - 6, lx1, ly1 + 8], fill=(110, 12, 28, 120))
    # ribbon vertical
    rx0, rx1 = int(Wd * .45), int(Wd * .55)
    for x in range(rx0, rx1):
        k = (x - rx0) / (rx1 - rx0)
        g = 1 - abs(k - 0.35) * 1.2
        d.line([(x, ly0), (x, by1)], fill=(int(235 + 20 * g), int(170 + 60 * g), int(40 + 80 * g), 255))
    # bow loops
    def loop(cx, cy, w, h, ang):
        L = Image.new("RGBA", (Wd, Wd), (0, 0, 0, 0)); dl = ImageDraw.Draw(L)
        dl.ellipse([cx - w, cy - h, cx + w, cy + h], fill=(250, 195, 60, 255))
        dl.ellipse([cx - w * .55, cy - h * .45, cx + w * .55, cy + h * .45], fill=(200, 130, 20, 255))
        dl.ellipse([cx - w * .8, cy - h * .9, cx - w * .1, cy - h * .5], fill=(255, 240, 170, 180))
        return L.rotate(ang, center=(Wd * .5, ly0), resample=Image.BICUBIC)
    cx, cy = Wd * .5, ly0
    im.alpha_composite(loop(cx - Wd * .13, cy - Wd * .06, Wd * .13, Wd * .075, -18))
    im.alpha_composite(loop(cx + Wd * .13, cy - Wd * .06, Wd * .13, Wd * .075, 18))
    d = ImageDraw.Draw(im)
    d.polygon([(cx - 10, cy), (cx - Wd * .16, cy + Wd * .14), (cx - Wd * .11, cy + Wd * .15), (cx - Wd * .07, cy + Wd * .12)], fill=(230, 160, 40, 255))
    d.polygon([(cx + 10, cy), (cx + Wd * .16, cy + Wd * .14), (cx + Wd * .11, cy + Wd * .15), (cx + Wd * .07, cy + Wd * .12)], fill=(230, 160, 40, 255))
    d.ellipse([cx - Wd * .045, cy - Wd * .05, cx + Wd * .045, cy + Wd * .03], fill=(255, 210, 80, 255))
    d.ellipse([cx - Wd * .025, cy - Wd * .035, cx + Wd * .005, cy - Wd * .01], fill=(255, 245, 200, 220))
    im = im.resize((W0, W0), Image.LANCZOS)
    return shadowed(im, blur=18, dy=16, op=0.5)
GIFT = Spr(gift_img())

# --------------------------------------------------------------- backgrounds
def night_bg():
    top = np.array([10, 22, 52], np.float32) / 255; bot = np.array([12, 58, 42], np.float32) / 255
    k = (yy / H)[..., None]
    bg = top * (1 - k) + bot * k
    glow = np.exp(-(((xx - W / 2) / 520) ** 2 + ((yy - H * 0.45) / 700) ** 2))[..., None]
    bg = bg + glow * np.array([0.35, 0.22, 0.08], np.float32)
    return bg.astype(np.float32)
NIGHT = night_bg()
r_ = np.random.default_rng(11)
STARS = [(r_.uniform(0, W), r_.uniform(250, 1100), r_.uniform(0.3, 1.0), r_.uniform(0, 6.3), r_.uniform(1, 3)) for _ in range(70)]
def draw_stars(fr, t, k=1.0):
    for x, y, op, ph, f in STARS:
        tw = 0.5 + 0.5 * math.sin(t * f + ph)
        blend(fr, SNOW_DOTS[1], x, y, op * tw * k, "add")

# ============================================================== text assets
F_SUB = font("Fredoka.ttf", 66, "SemiBold")
SUB_SPR = {}
def sub_word(w, state):
    k = (w, state)
    if k not in SUB_SPR:
        if state == "active":
            lay = text_layer(w, F_SUB, (255, 214, 90), 4, (90, 40, 0))
            SUB_SPR[k] = Spr(shadowed(lay, blur=10, dy=4, op=0.6, glow=((255, 180, 60), 16, 0.9)))
        else:
            lay = text_layer(w, F_SUB, (255, 255, 255), 4, (20, 30, 40))
            SUB_SPR[k] = Spr(shadowed(lay, blur=8, dy=4, op=0.55))
    return SUB_SPR[k]
PADW = 60  # padding in word sprites (text_layer pad)

def layout_phrase(words, maxw=880):
    sp = F_SUB.getlength(" ")
    ws = [F_SUB.getlength(w) for w, a, b in words]
    def width(i, j): return sum(ws[i:j]) + sp * (j - i - 1)
    n = len(words)
    if width(0, n) <= maxw:
        splits = [n]
    else:
        best = None
        for k in range(1, n):
            m = max(width(0, k), width(k, n))
            if words[k - 1][0][-1] in ",.!?": m -= 120   # prefer breaking after punctuation
            if width(0, k) <= maxw and width(k, n) <= maxw and (best is None or m < best[0]):
                best = (m, k)
        splits = [best[1], n]
    lines, st = [], 0
    for e in splits:
        lines.append(([(i, ws[i]) for i in range(st, e)], width(st, e))); st = e
    lh = 86
    pos = {}
    for li, (ln, lw) in enumerate(lines):
        x = -lw / 2
        for i, ww in ln:
            pos[i] = (x + ww / 2, li * lh)
            x += ww + sp
    hgt = len(lines) * lh
    widest = max(lw for _, lw in lines)
    return pos, hgt, widest
LAYOUTS = [layout_phrase(p) for p in SUBS]

GLASS_MASKS = {}
def glass_box(fr, cx, cy, w, h, op):
    w, h = int(w), int(h)
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    x0c, y0c = max(0, x0), max(0, y0); x1c, y1c = min(W, x0 + w), min(H, y0 + h)
    if x1c <= x0c or y1c <= y0c: return
    k = (w, h)
    if k not in GLASS_MASKS:
        m = rrect_mask(w, h, 36)
        border = Image.new("L", (w, h), 0)
        ImageDraw.Draw(border).rounded_rectangle([1, 1, w - 2, h - 2], 35, outline=255, width=2)
        sh = Image.new("L", (w + 80, h + 80), 0)
        sh.paste(m, (40, 52)); sh = sh.filter(ImageFilter.GaussianBlur(18))
        GLASS_MASKS[k] = (to_np(m)[..., None], to_np(border)[..., None], to_np(sh)[..., None])
    m, border, sh = GLASS_MASKS[k]
    # shadow
    sx0, sy0 = x0 - 40, y0 - 40
    S = sh[max(0, -sy0):min(sh.shape[0], H - sy0), max(0, -sx0):min(sh.shape[1], W - sx0)]
    reg = fr[max(0, sy0):max(0, sy0) + S.shape[0], max(0, sx0):max(0, sx0) + S.shape[1]]
    reg *= (1 - S * 0.45 * op)
    reg = fr[y0c:y1c, x0c:x1c]
    small = Image.fromarray((np.clip(reg, 0, 1) * 255).astype(np.uint8)).resize(((x1c - x0c) // 6 + 1, (y1c - y0c) // 6 + 1), Image.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(4)).resize((x1c - x0c, y1c - y0c), Image.BILINEAR)
    bl = to_np(small)
    tint = bl * 0.55 + np.array([0.06, 0.09, 0.14], np.float32) * 0.45
    mm = m[y0c - y0:y1c - y0, x0c - x0:x1c - x0] * op
    bb = border[y0c - y0:y1c - y0, x0c - x0:x1c - x0] * op
    reg *= (1 - mm); reg += tint * mm
    reg += bb * 0.35

def draw_subs(fr, s):
    for pi, words in enumerate(SUBS):
        a = words[0][1] - 0.25
        nxt = SUBS[pi + 1][0][1] - 0.15 if pi + 1 < len(SUBS) else 1e9
        b = min(words[-1][2] + 0.9, nxt)
        if not (a <= s <= b): continue
        env = window(s, a, b, 0.2, 0.2)
        pos, hgt, widest = LAYOUTS[pi]
        cy = 1620
        sc = 0.92 + 0.08 * e_back(lin(s, a, a + 0.3))
        glass_box(fr, W / 2, cy + hgt / 2 - 43, (widest + 90) * sc, (hgt + 44) * sc, env)
        for i, (w, ws, we) in enumerate(words):
            px, py = pos[i]
            x = W / 2 + px * sc; y = cy + py * sc
            if s >= ws and s < max(we, ws + 0.25) + 0.08:
                kk = lin(s, ws, ws + 0.22)
                bounce = math.sin(math.pi * kk) * 14
                spr = sub_word(w, "active").get(sc * (1 + 0.05 * math.sin(math.pi * kk)))
                blend(fr, spr, x, y - bounce, env)
            elif s >= ws:
                blend(fr, sub_word(w, "said").get(sc), x, y, env)
            else:
                blend(fr, sub_word(w, "said").get(sc), x, y, env * 0.45)

# --- step badges
F_STEP = font("LilitaOne.ttf", 44)
F_STEPT = font("Fredoka.ttf", 46, "SemiBold")
def step_img(num, title):
    s = 3
    lab = "STEP " + num if num.isdigit() else num
    fl = font("LilitaOne.ttf", 44 * s) if num.isdigit() else font(DEJAVU_B, 46 * s)
    ft = font("Fredoka.ttf", 46 * s, "SemiBold")
    lw = int(fl.getlength(lab)) + 44 * s
    tw = int(ft.getlength(title)) + 52 * s
    h = 84 * s
    im = Image.new("RGBA", (lw + tw + 10 * s, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, lw + tw, h - 1], h // 2, fill=(255, 255, 255, 240))
    d.rounded_rectangle([0, 0, lw, h - 1], h // 2, fill=RED + (255,))
    # candy stripes on the red part
    stripe = Image.new("RGBA", im.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(stripe)
    for x in range(-h, lw + h, 26 * s):
        ds.polygon([(x, h), (x + 10 * s, h), (x + 10 * s + h, 0), (x + h, 0)], fill=(255, 255, 255, 40))
    mask = Image.new("L", im.size, 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, lw, h - 1], h // 2, fill=255)
    im.paste(stripe, (0, 0), Image.composite(stripe.split()[3], Image.new("L", im.size, 0), mask))
    asc, desc = fl.getmetrics()
    d.text((22 * s, (h - asc - desc) / 2 + 3 * s), lab, font=fl, fill=WHITE)
    asc, desc = ft.getmetrics()
    d.text((lw + 22 * s, (h - asc - desc) / 2), title, font=ft, fill=GREEN)
    im = im.resize((im.width // s, im.height // s), Image.LANCZOS)
    pad = Image.new("RGBA", (im.width + 60, im.height + 60), (0, 0, 0, 0)); pad.paste(im, (30, 30))
    return Spr(shadowed(pad, blur=12, dy=8, op=0.45))
STEP_SPR = [step_img(n, ttl) for (_, _, n, ttl) in STEPS]

def draw_steps(fr, s):
    for i, (a, b, n, ttl) in enumerate(STEPS):
        if not (a <= s <= b): continue
        spr = STEP_SPR[i].get()
        w = spr.shape[1]
        kin = e_back(lin(s, a, a + 0.55), 2.2)
        kout = e_inout(lin(s, b - 0.35, b))
        x = -w / 2 + (40 + w / 2 + w / 2) * kin - (w + 80) * kout
        blend(fr, spr, x, 232, 1.0)

# --- vocabulary cards
def vocab_img(word, ipa):
    s = 3
    fw = font("LilitaOne.ttf", 58 * s); fi = font(DEJAVU, 32 * s)
    w = int(max(fw.getlength(word), fi.getlength(ipa))) + 70 * s
    h = 150 * s
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 28 * s, fill=(255, 253, 247, 250))
    m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], 28 * s, fill=255)
    band = Image.new("RGBA", (w, h), (0, 0, 0, 0)); ImageDraw.Draw(band).rectangle([0, 0, 16 * s, h], fill=RED + (255,))
    im.paste(band, (0, 0), Image.composite(band.split()[3], Image.new("L", (w, h), 0), m))
    d.rounded_rectangle([3 * s, 3 * s, w - 3 * s, h - 3 * s], 26 * s, outline=(255, 205, 80, 255), width=3 * s)
    d.text((40 * s, 14 * s), word, font=fw, fill=GREEN)
    d.text((40 * s, 92 * s), ipa, font=fi, fill=(120, 110, 100))
    im = im.resize((w // s, h // s), Image.LANCZOS)
    pad = Image.new("RGBA", (im.width + 60, im.height + 60), (0, 0, 0, 0)); pad.paste(im, (30, 30))
    return Spr(shadowed(pad, blur=14, dy=10, op=0.5))
VOCAB_SPR = [vocab_img(v[2], v[3]) for v in VOCAB]
DOT = None
def dot_img():
    s = 4; r = 18
    im = Image.new("RGBA", (r * 2 * s, r * 2 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse([0, 0, r * 2 * s - 1, r * 2 * s - 1], fill=(255, 255, 255, 255))
    d.ellipse([5 * s, 5 * s, (r * 2 - 5) * s, (r * 2 - 5) * s], fill=RED + (255,))
    im = im.resize((r * 2, r * 2), Image.LANCZOS)
    pad = Image.new("RGBA", (r * 2 + 40, r * 2 + 40), (0, 0, 0, 0)); pad.paste(im, (20, 20))
    return Spr(shadowed(pad, blur=6, dy=3, op=0.5))
DOT = dot_img()
RING = color_sprite(radial(40, 1.0, ring=0.9) * 0.9, (255, 255, 255))

def draw_line(fr, p0, p1, prog, op):
    if prog <= 0: return
    x0, y0 = p0; x1 = x0 + (p1[0] - x0) * prog; y1 = y0 + (p1[1] - y0) * prog
    bx0, by0 = int(min(x0, x1)) - 12, int(min(y0, y1)) - 12
    bw, bh = int(abs(x1 - x0)) + 26, int(abs(y1 - y0)) + 26
    im = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    pts = [((x0 - bx0) * 2, (y0 - by0) * 2), ((x1 - bx0) * 2, (y1 - by0) * 2)]
    d.line([(p[0], p[1] + 4) for p in pts], fill=(0, 0, 0, 90), width=10)
    d.line(pts, fill=(255, 255, 255, 255), width=7)
    im = im.resize((bw, bh), Image.LANCZOS)
    blend(fr, to_np(im), bx0 + bw / 2, by0 + bh / 2, op)

def draw_vocab(fr, s):
    for i, (a, b, word, ipa, anc, pos) in enumerate(VOCAB):
        if not (a - 0.05 <= s <= b): continue
        kin = lin(s, a, a + 0.5); kout = lin(s, b - 0.3, b)
        sc = e_elastic(kin) * (1 - e_inout(kout))
        if sc <= 0.01: continue
        op = min(1.0, kin * 4) * (1 - kout)
        wob = 3 * math.sin(s * 2.0 + i)
        if anc:
            lp = e_out(lin(s, a + 0.05, a + 0.35)) * (1 - kout)
            draw_line(fr, pos, anc, lp, op)
            pulse = (s - a) % 1.2 / 1.2
            blend(fr, DOT.get(0.6 + 0.4 * e_back(lin(s, a + 0.25, a + 0.45))), anc[0], anc[1], op if s > a + 0.25 else 0)
            ring = color_sprite(radial(18 + 40 * pulse, 1.0, ring=1.0), (255, 255, 255))
            blend(fr, ring, anc[0], anc[1], (1 - pulse) * 0.7 * op)
        blend(fr, VOCAB_SPR[i].get(max(0.05, sc), wob - 3), pos[0], pos[1], op)

# --- fast forward badge
def ff_img():
    s = 3; h = 76 * s
    f = font("LilitaOne.ttf", 46 * s)
    txt = "x%.1f" % FF_K
    w = int(f.getlength(txt)) + 130 * s
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=(15, 25, 35, 200), outline=(255, 205, 80, 255), width=3 * s)
    for k in range(2):
        x = 26 * s + k * 30 * s
        d.polygon([(x, 20 * s), (x + 30 * s, h / 2), (x, h - 20 * s)], fill=(255, 205, 80, 255))
    asc, desc = f.getmetrics()
    d.text((96 * s, (h - asc - desc) / 2 + 2 * s), txt, font=f, fill=WHITE)
    im = im.resize((w // s, h // s), Image.LANCZOS)
    pad = Image.new("RGBA", (im.width + 40, im.height + 40), (0, 0, 0, 0)); pad.paste(im, (20, 20))
    return Spr(shadowed(pad, blur=10, dy=6, op=0.5))
FF_SPR = ff_img()

# --- ta-da sticker
def tada_img():
    lay = text_layer("Ta-da!", font("Pacifico.ttf", 120), (255, 220, 90), 6, (150, 20, 30))
    return Spr(shadowed(lay, blur=14, dy=8, op=0.6, glow=((255, 160, 60), 24, 1.0)))
TADA = tada_img()

# --- progress bar (candy cane)
def candy_strip(w, h=14):
    im = Image.new("RGBA", (w + 64, h), (255, 255, 255, 255)); d = ImageDraw.Draw(im)
    for x in range(-h, w + 64 + h, 32):
        d.polygon([(x, h), (x + 16, h), (x + 16 + h, 0), (x + h, 0)], fill=RED + (255,))
    return to_np(im)
CANDY = candy_strip(W)

def draw_progress(fr, u):
    p = clamp((u - T0) / (U_OUT - T0))
    h = CANDY.shape[0]
    fr[H - h - 6:H - 6] *= 0.6
    w = int(W * p)
    if w > 0:
        off = int(u * 40) % 32
        fr[H - h - 6:H - 6, :w] = CANDY[:, off:off + w, :3]
    # little star at the head
    blend(fr, SPARK_SMALL.get(0.8, u * 90), max(10, w), H - h / 2 - 6, 1.0)

# ============================================================== particles: glitter + confetti
def glitter(fr, s, a, b, cx, cy, rx, ry, n=46, seed=1, burst=False):
    r = np.random.default_rng(seed)
    for i in range(n):
        if burst:
            t0 = a + r.uniform(0, 0.1); life = r.uniform(0.7, 1.2)
            if not (t0 <= s <= t0 + life): continue
            k = (s - t0) / life
            ang = r.uniform(0, 6.283); sp = r.uniform(250, 600)
            d = sp * (1 - (1 - k) ** 2) * 1.0
            x, y = cx + math.cos(ang) * d, cy + math.sin(ang) * d * 0.8 + 120 * k * k
            sc = (0.35 + r.uniform(0, 0.5)) * math.sin(math.pi * k)
        else:
            period = r.uniform(0.6, 1.1); off = r.uniform(0, period)
            if s < a or s > b: continue
            cyc = math.floor((s - a + off) / period)
            k = ((s - a + off) % period) / period
            rr = np.random.default_rng(seed * 1000 + i * 37 + cyc)
            ang = rr.uniform(0, 6.283); rad = rr.uniform(0.55, 1.15)
            x, y = cx + math.cos(ang) * rx * rad, cy + math.sin(ang) * ry * rad
            sc = rr.uniform(0.25, 0.7) * math.sin(math.pi * k)
        if sc > 0.03:
            blend(fr, SPARK.get(sc, (s * 120 + i * 40) % 90), x, y, 1.0, "add")

CONF_COLS = [(255, 60, 70), (255, 205, 70), (70, 210, 120), (80, 170, 255), (255, 120, 210), (255, 255, 255)]
r_ = np.random.default_rng(21)
CONF = []
for i in range(170):
    side = i % 2
    p0 = np.array([-20.0 if side == 0 else W + 20.0, H * 0.82])
    ang = math.radians(r_.uniform(55, 82)); sp = r_.uniform(1500, 2700)
    v0 = np.array([math.cos(ang) * sp * (1 if side == 0 else -1), -math.sin(ang) * sp])
    CONF.append((p0, v0, r_.uniform(0, 0.15), CONF_COLS[r_.integers(0, 6)], r_.uniform(12, 22), r_.uniform(7, 11),
                 r_.uniform(3, 9), r_.uniform(0, 6.3), r_.uniform(1.6, 2.6)))
def draw_confetti(fr, tt):
    """tt = seconds since burst"""
    if tt < 0 or tt > 6: return
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    g = np.array([0, 900.0]); kd = 2.2; vt = 260.0
    drawn = 0
    for p0, v0, dl, col, lw, lh, spin, ph, drag in CONF:
        t = tt - dl
        if t <= 0: continue
        e = math.exp(-drag * t)
        pos = p0 + v0 * (1 - e) / drag + np.array([0, vt]) * (t - (1 - e) / drag)
        x = pos[0] + 30 * math.sin(3 * t + ph); y = pos[1]
        if y > H + 40: continue
        a = spin * t + ph
        c, s_ = math.cos(a), math.sin(a)
        hh = lh * abs(math.cos(2.3 * t + ph))
        pts = [(x + c * dx - s_ * dy, y + s_ * dx + c * dy) for dx, dy in ((-lw / 2, -hh / 2), (lw / 2, -hh / 2), (lw / 2, hh / 2), (-lw / 2, hh / 2))]
        sh = 0.75 + 0.25 * abs(math.cos(2.3 * t + ph))
        d.polygon(pts, fill=tuple(int(v * sh) for v in col) + (255,))
        drawn += 1
    if drawn:
        a = to_np(lay)
        al = a[..., 3:4]; fr *= (1 - al); fr += a[..., :3] * al

# ============================================================== frame reader
GRADE = ("fps=30,scale=%d:%d:flags=lanczos,unsharp=5:5:0.55:5:5:0,"
         "eq=contrast=1.08:brightness=0.02:saturation=1.25:gamma=1.04,"
         "colorbalance=rs=0.02:bs=-0.04:rm=0.03:bm=-0.03:rh=0.02:bh=-0.02" % (W, H))
class Reader:
    def __init__(s, start_idx=0):
        s.start = start_idx
        cmd = ["ffmpeg", "-v", "error"]
        if start_idx > 0: cmd += ["-ss", "%.4f" % (start_idx / FPS)]
        cmd += ["-i", SRC, "-vf", GRADE, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        s.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=W * H * 3 * 2)
        s.idx = start_idx - 1; s.cur = None
    def get(s, i):
        while s.idx < i:
            b = s.p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            s.cur = np.frombuffer(b, np.uint8).reshape(H, W, 3); s.idx += 1
        return s.cur

def zoom_of(s):
    if s < REVEAL - 0.05 or s > REVEAL_END + 0.6: return 1.0
    zin = e_back(lin(s, REVEAL, REVEAL + 0.5), 1.4)
    zout = e_inout(lin(s, REVEAL_END, REVEAL_END + 0.6))
    return 1 + 0.13 * zin * (1 - zout)

def zoomed(img, z, c):
    if abs(z - 1) < 1e-3: return img
    cw, ch = W / z, H / z
    x0 = clamp(c[0] - cw / 2, 0, W - cw); y0 = clamp(c[1] - ch / 2, 0, H - ch)
    return np.asarray(Image.fromarray(img).resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch)))

# ============================================================== scenes
def letters(fr, text, f, fill, cx, cy, t, t0, stagger, stroke=0, sfill=None, glow=None, key=None, drop=140):
    cache = LETTER_CACHE.setdefault(key, {})
    total = f.getlength(text)
    x = cx - total / 2
    for i, ch in enumerate(text):
        cw = f.getlength(ch)
        if ch != " ":
            if ch not in cache:
                lay = text_layer(ch, f, fill, stroke, sfill)
                cache[ch] = Spr(shadowed(lay, blur=12, dy=8, op=0.55, glow=glow))
            k = lin(t, t0 + i * stagger, t0 + i * stagger + 0.6)
            if k > 0:
                sc = 0.4 + 0.6 * e_back(k, 2.5)
                yoff = -drop * (1 - e_out(k))
                rot = 25 * (1 - e_out(k)) * (1 if i % 2 else -1)
                spr = cache[ch].get(sc, rot)
                asc, desc = f.getmetrics()
                blend(fr, spr, x + cw / 2, cy + yoff, min(1, k * 3))
        x += cw
LETTER_CACHE = {}

F_T1 = font("LilitaOne.ttf", 150)
F_T2 = font("Pacifico.ttf", 150)
F_KICK = font("Fredoka.ttf", 40, "SemiBold")
F_FOOT = font("Fredoka.ttf", 36, "Medium")
KICK_SPR = text_spr(INTRO_KICKER, F_KICK, GOLD, tracking=10, shadow=(8, 3, 0.5))
FOOT_SPR = text_spr(INTRO_FOOT, F_FOOT, (230, 235, 240), shadow=(8, 3, 0.5))
AUTH_SPR = text_spr(AUTHOR, font("Pacifico.ttf", 70), WHITE, shadow=(10, 4, 0.6)) if AUTHOR else None

GIFT_LAND = 1.55
def gift_pose(t, t_drop, land_y):
    """returns (y, sx, sy)"""
    k = lin(t, t_drop, t_drop + 0.85)
    y = -300 + (land_y + 300) * e_bounce(k)
    sq = 0.0
    if t > t_drop + 0.25:
        # squash on impacts
        for imp, amp in ((t_drop + 0.31, 0.16), (t_drop + 0.62, 0.07), (t_drop + 0.78, 0.03)):
            dt = t - imp
            if 0 <= dt < 0.18: sq = max(sq, amp * math.sin(math.pi * dt / 0.18))
    idle = 0.02 * math.sin((t - t_drop) * 3.2) if k >= 1 else 0
    return y, 1 + sq + idle, 1 - sq - idle

def draw_gift(fr, t, cx, y, sx, sy, op=1.0, scale=1.0):
    base = GIFT.get(scale)
    if abs(sx - 1) > 0.004 or abs(sy - 1) > 0.004:
        im = GIFT.im.resize((int(GIFT.im.width * scale * sx), int(GIFT.im.height * scale * sy)), Image.BILINEAR)
        base = to_np(im)
    # anchor at bottom of the gift
    blend(fr, base, cx, y - base.shape[0] / 2, op)

def intro_frame(u):
    fr = NIGHT.copy()
    BOKEH_ALL.draw(fr, u, 1.3)
    draw_stars(fr, u)
    # warm glow behind title
    k = e_out(lin(u, 0.2, 1.2))
    blend(fr, GLOW_W, W / 2, 700, 0.25 * k, "add")
    blend(fr, KICK_SPR.get(), W / 2, 470 - 20 * (1 - e_out(lin(u, 0.15, 0.7))), e_out(lin(u, 0.15, 0.7)))
    letters(fr, INTRO_L1, F_T1, WHITE, W / 2, 610, u, 0.25, 0.05, 5, (110, 15, 30), glow=((255, 120, 90), 18, 0.6), key="t1")
    letters(fr, INTRO_L2, F_T2, GOLD, W / 2, 800, u, 0.75, 0.06, 5, (120, 40, 0), glow=((255, 170, 60), 22, 0.9), key="t2")
    if AUTH_SPR: blend(fr, AUTH_SPR.get(), W / 2, 960, e_out(lin(u, 1.4, 1.9)))
    blend(fr, FOOT_SPR.get(), W / 2, 1720, e_out(lin(u, 1.2, 1.8)))
    # gift drop
    land = 1400
    y, sx, sy = gift_pose(u, 0.7, land)
    pop = lin(u, 2.75, 3.0)
    gsc = 1 + 0.25 * e_out(pop)
    if pop < 1:
        # contact shadow
        blend(fr, color_sprite(radial(200, 1.5), (0, 0, 0)), W / 2, land - 10, 0.35 * lin(u, 1.0, 1.55) * (1 - pop))
        draw_gift(fr, u, W / 2, y, sx * gsc, sy * gsc, 1 - pop)
    glitter(fr, u, GIFT_LAND, 0, W / 2, land - 200, 0, 0, n=30, seed=5, burst=True)
    glitter(fr, u, 2.8, 0, W / 2, land - 200, 0, 0, n=40, seed=6, burst=True)
    glitter(fr, u, 1.7, 3.2, W / 2, land - 200, 260, 220, n=14, seed=7)
    SNOW_BIG.draw(fr, u)
    return fr

def iris(fr_intro, fr_video, u):
    k = e_inout(lin(u, T0, T0 + 0.6))
    if k <= 0: return fr_intro
    if k >= 1: return fr_video
    cx, cy = W / 2, 1200
    R = k * 1500
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    m = np.clip((R - d) / 6, 0, 1)[..., None]
    out = fr_intro * (1 - m) + fr_video * m
    ring = np.exp(-((d - R) / 10) ** 2)[..., None] * np.array([1.0, 0.8, 0.35], np.float32) * (1 - k * 0.5)
    return out + ring

def main_frame(u, img):
    s = u2s(u)
    z = zoom_of(s)
    img = zoomed(img, z, GIFT_C)
    fr = img.astype(np.float32) * (1 / 255.0)
    BOKEH_MAIN.draw(fr, u, 0.9)
    # reveal: rays + flash
    if REVEAL - 0.1 < s < REVEAL_END + 0.5:
        env = window(s, REVEAL, REVEAL_END + 0.3, 0.35, 0.8)
        if env > 0:
            rot = RAYS.rotate(s * 9 % 360, resample=Image.BILINEAR)
            ra = to_np(rot)[..., None] * np.array([1.0, 0.85, 0.55], np.float32)
            gx, gy = GIFT_C[0], GIFT_C[1]
            sz = ra.shape[0]
            a = np.concatenate([ra, np.ones((sz, sz, 1), np.float32)], 2)
            blend(fr, a, gx, gy, 0.33 * env, "add")
        fl = 1 - lin(s, REVEAL, REVEAL + 0.35)
        if REVEAL <= s and fl > 0: fr += 0.35 * fl * fl
        glitter(fr, s, REVEAL, REVEAL_END, GIFT_C[0], GIFT_C[1], 400, 300, n=40, seed=3)
        glitter(fr, s, REVEAL, 0, GIFT_C[0], GIFT_C[1], 0, 0, n=40, seed=4, burst=True)
        glitter(fr, s, BEAUTIFUL, 0, GIFT_C[0], GIFT_C[1], 0, 0, n=50, seed=8, burst=True)
        kt = lin(s, REVEAL + 0.1, REVEAL + 0.6); ko = lin(s, REVEAL_END - 0.6, REVEAL_END - 0.2)
        if kt > 0 and ko < 1:
            blend(fr, TADA.get(max(0.05, e_elastic(kt) * (1 - ko)), -8 + 3 * math.sin(s * 4)), 760, 1250, 1 - ko)
    fr *= VIG
    SNOW_MAIN.draw(fr, u, 1.0)
    draw_garland(fr, u)
    draw_steps(fr, s)
    if FF_S - 0.2 < s < FF_E + 0.3:
        e = window(s, FF_S, FF_E + 0.2, 0.2, 0.25)
        blink = 0.75 + 0.25 * math.sin(u * 10)
        blend(fr, FF_SPR.get(0.7 + 0.3 * e_back(lin(s, FF_S, FF_S + 0.4))), W - 150, 232, e * blink)
    draw_vocab(fr, s)
    draw_subs(fr, s)
    draw_confetti(fr, s - BYE)
    draw_progress(fr, u)
    return fr

OUT_SPR = None
def outro_frame(u, img_last, base_main):
    t = u - U_OUT
    k = e_inout(lin(t, 0, TR))
    # background: blurred, tinted last video frame mixed with night gradient
    if not hasattr(outro_frame, "bg"):
        r0 = Reader(int(57.6 * FPS) - 1); img_last = r0.get(int(57.6 * FPS)); r0.p.kill()
        sm = Image.fromarray(img_last).resize((W // 8, H // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
        bl = to_np(sm.resize((W, H), Image.BICUBIC))
        outro_frame.bg = bl * 0.35 + NIGHT * 0.75
    bg = outro_frame.bg.copy()
    fr = base_main * (1 - k) + bg * k if k < 1 else bg
    BOKEH_ALL.draw(fr, u, 1.2 * k)
    draw_stars(fr, u, k)
    tt = t - TR * 0.6
    blend(fr, GLOW_W, W / 2, 760, 0.3 * e_out(lin(tt, 0, 1)), "add")
    letters(fr, OUTRO_L1, F_T2, WHITE, W / 2, 560, tt, 0.0, 0.07, 5, (110, 15, 30), glow=((255, 150, 90), 20, 0.7), key="o1")
    letters(fr, OUTRO_L2, F_T2, GOLD, W / 2, 760, tt, 0.3, 0.06, 5, (120, 40, 0), glow=((255, 170, 60), 22, 1.0), key="o2")
    global OUT_SPR
    if OUT_SPR is None:
        OUT_SPR = (text_spr(OUTRO_L3, font("Fredoka.ttf", 70, "SemiBold"), WHITE, 4, (20, 40, 30)),
                   text_spr(OUTRO_L4, font("Fredoka.ttf", 50, "Medium"), GOLD, shadow=(8, 4, 0.6)))
    k3 = e_out(lin(tt, 1.3, 1.9)); k4 = e_out(lin(tt, 1.8, 2.4))
    blend(fr, OUT_SPR[0].get(), W / 2, 1010 + 40 * (1 - k3), k3)
    blend(fr, OUT_SPR[1].get(), W / 2, 1120 + 40 * (1 - k4), k4)
    land = 1560
    y, sx, sy = gift_pose(tt, 1.0, land)
    if tt > 1.0:
        blend(fr, color_sprite(radial(200, 1.5), (0, 0, 0)), W / 2, land - 10, 0.35 * lin(tt, 1.3, 1.85))
        draw_gift(fr, tt, W / 2, y, sx, sy, 1.0, 0.9)
    glitter(fr, tt, 1.85, 0, W / 2, land - 180, 0, 0, n=30, seed=9, burst=True)
    glitter(fr, tt, 0.4, 9, W / 2, 680, 470, 230, n=26, seed=10)
    SNOW_BIG.draw(fr, u, 0.3 + 0.7 * k)
    draw_garland(fr, u)
    draw_confetti(fr, u2s(u) - BYE)
    # fade to black
    fr *= 1 - e_inout(lin(u, TOTAL - 0.7, TOTAL))
    return fr

# ============================================================== driver
def render_frame(fi, reader):
    u = fi / FPS
    if u < T0:
        fr = intro_frame(u)
    elif u < T0 + 0.6:
        img = reader.get(int(round(u2s(u) * FPS)))
        fr = iris(intro_frame(u), main_frame(u, img), u)
    elif u < U_OUT:
        img = reader.get(int(round(u2s(u) * FPS)))
        fr = main_frame(u, img)
    else:
        s = u2s(u)
        img = reader.get(min(int(round(s * FPS)), int(57.9 * FPS)))
        base = main_frame(u, img) if u < U_OUT + TR else None
        if base is None:
            base = np.zeros((H, W, 3), np.float32)
        fr = outro_frame(u, None, base)
    return (np.clip(fr, 0, 1) * 255 + 0.5).astype(np.uint8)

def src_index_for(fi):
    u = fi / FPS
    if u < T0: return 0
    return int(round(min(u2s(u), 57.9) * FPS))

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "stills":
        os.makedirs("stills", exist_ok=True)
        for a in sys.argv[2:]:
            u = float(a); fi = int(round(u * FPS))
            si = src_index_for(fi)
            rd = Reader(max(0, si - 2))
            out = render_frame(fi, rd)
            rd.p.kill()
            Image.fromarray(out).save("stills/u%06.2f.png" % u)
            print("saved", u, "src", u2s(u))
    elif mode == "chunk":
        i, n, outp = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
        a = NFRAMES * i // n; b = NFRAMES * (i + 1) // n
        rd = Reader(max(0, src_index_for(a) - 1))
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
                                "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
                                "-pix_fmt", "yuv420p", "-profile:v", "high", outp], stdin=subprocess.PIPE)
        import time; t0 = time.time()
        for fi in range(a, b):
            enc.stdin.write(render_frame(fi, rd).tobytes())
            if (fi - a) % 60 == 0:
                print("chunk", i, fi - a, "/", b - a, "%.1fs" % (time.time() - t0), flush=True)
        enc.stdin.close(); enc.wait(); rd.p.kill()
        print("done chunk", i)
    elif mode == "info":
        print("TOTAL", TOTAL, "NFRAMES", NFRAMES, "U_OUT", U_OUT)
