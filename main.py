#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A flat-vector night scene drawn with a tiny pure-stdlib rasterizer:
inside the fridge at 3:00, a milk-carton guard catches a pickle
sneaking off with a slice of cake. Writes one PNG to the output dir.
"""

import math
import os
import struct
import zlib

W = H = 1024
px = bytearray(W * H * 3)


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def blend_at(x, y, color, alpha):
    i = (y * W + x) * 3
    if alpha >= 1.0:
        px[i], px[i + 1], px[i + 2] = color
    elif alpha > 0.0:
        inv = 1.0 - alpha
        px[i] = int(px[i] * inv + color[0] * alpha)
        px[i + 1] = int(px[i + 1] * inv + color[1] * alpha)
        px[i + 2] = int(px[i + 2] * inv + color[2] * alpha)


def rect(x0, y0, x1, y1, color, alpha=1.0):
    x0, x1 = int(clamp(x0, 0, W)), int(clamp(x1, 0, W))
    y0, y1 = int(clamp(y0, 0, H)), int(clamp(y1, 0, H))
    if x1 <= x0 or y1 <= y0:
        return
    if alpha >= 1.0:
        row = bytes(color) * (x1 - x0)
        for y in range(y0, y1):
            i = (y * W + x0) * 3
            px[i:i + len(row)] = row
    else:
        for y in range(y0, y1):
            for x in range(x0, x1):
                blend_at(x, y, color, alpha)


def vgrad(top, bottom):
    for y in range(H):
        t = y / (H - 1)
        c = bytes(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        i = y * W * 3
        px[i:i + W * 3] = c * W


def ellipse(cx, cy, rx, ry, color, alpha=1.0):
    y0 = int(clamp(cy - ry, 0, H - 1))
    y1 = int(clamp(cy + ry, 0, H - 1))
    for y in range(y0, y1 + 1):
        t = (y + 0.5 - cy) / ry
        if abs(t) >= 1.0:
            continue
        half = rx * math.sqrt(1.0 - t * t)
        rect(cx - half, y, cx + half, y + 1, color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def poly(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    y0 = int(clamp(min(ys), 0, H - 1))
    y1 = int(clamp(max(ys), 0, H - 1))
    n = len(points)
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        nodes = []
        for i in range(n):
            x1, yy1 = points[i]
            x2, yy2 = points[(i + 1) % n]
            if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                nodes.append(x1 + (yc - yy1) / (yy2 - yy1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            rect(nodes[i], y, nodes[i + 1], y + 1, color, alpha)


def line(x0, y0, x1, y1, width, color, alpha=1.0):
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
          (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, alpha)
    circle(x0, y0, width / 2, color, alpha)
    circle(x1, y1, width / 2, color, alpha)


def arc(cx, cy, r, a0, a1, width, color, alpha=1.0):
    steps = max(8, int(abs(a1 - a0) * r / 4))
    prev = None
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        p = (cx + r * math.cos(a), cy + r * math.sin(a))
        if prev is not None:
            line(prev[0], prev[1], p[0], p[1], width, color, alpha)
        prev = p


def rrect(x0, y0, x1, y1, r, color, alpha=1.0):
    rect(x0 + r, y0, x1 - r, y1, color, alpha)
    rect(x0, y0 + r, x1, y1 - r, color, alpha)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        circle(cx, cy, r, color, alpha)


def glow(cx, cy, r, color, strength):
    x0 = int(clamp(cx - r, 0, W - 1))
    x1 = int(clamp(cx + r, 0, W - 1))
    y0 = int(clamp(cy - r, 0, H - 1))
    y1 = int(clamp(cy + r, 0, H - 1))
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            d = math.hypot(x - cx, y - cy) / r
            if d < 1.0:
                blend_at(x, y, color, strength * (1.0 - d) ** 2)


FONT = {
    "0": ["111", "101", "101", "101", "111"],
    "3": ["111", "001", "011", "001", "111"],
    ":": ["000", "010", "000", "010", "000"],
    "Z": ["111", "001", "010", "100", "111"],
    "z": ["111", "001", "010", "100", "111"],
}


def text(x, y, s, scale, color, alpha=1.0):
    cx = x
    for ch in s:
        glyph = FONT.get(ch)
        if glyph:
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        rect(cx + gx * scale, y + gy * scale,
                             cx + (gx + 1) * scale - 1,
                             y + (gy + 1) * scale - 1, color, alpha)
        cx += 4 * scale


def write_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        i = y * W * 3
        raw += px[i:i + W * 3]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    os.chmod(path, 0o644)


# ---------- scene ----------

INK = (24, 32, 48)
WHITE = (255, 255, 255)


def eyes(cx, cy, gap, r, look=0):
    for s in (-1, 1):
        circle(cx + s * gap, cy, r, WHITE)
        circle(cx + s * gap + look, cy + 1, r * 0.45, INK)
        circle(cx + s * gap + look - r * 0.15, cy - r * 0.2, r * 0.16, WHITE)


def shelf(y):
    rect(40, y + 24, 984, y + 52, (0, 0, 0), 0.28)
    rect(40, y, 984, y + 10, (185, 217, 242))
    rect(40, y + 10, 984, y + 24, (113, 158, 198))


def shadow(cx, cy, rx):
    ellipse(cx, cy, rx, 14, (0, 0, 0), 0.30)


def cheese():
    shadow(195, 340, 120)
    poly([(85, 336), (305, 336), (305, 228)], (255, 211, 77))
    poly([(85, 336), (305, 336), (305, 312), (140, 312)], (240, 185, 60))
    for cx, cy, r in ((262, 300, 17), (215, 322, 12), (285, 262, 11),
                      (180, 330, 8)):
        circle(cx, cy, r, (232, 174, 46))
    arc(238, 282, 13, 0.15 * math.pi, 0.85 * math.pi, 5, INK)
    arc(262, 300, 10, 0.1 * math.pi, 0.7 * math.pi, 4, INK)
    text(322, 196, "Z", 9, (170, 215, 255), 0.85)
    text(368, 148, "Z", 13, (170, 215, 255), 0.65)


def eggs():
    shadow(712, 340, 130)
    for cx, cy in ((648, 278), (714, 268), (780, 278)):
        ellipse(cx, cy, 35, 46, (253, 246, 236))
        ellipse(cx - 10, cy - 16, 12, 18, WHITE, 0.7)
    rect(596, 302, 828, 336, (176, 137, 104))
    rect(596, 302, 828, 314, (196, 157, 122))
    arc(636, 276, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    arc(660, 276, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    eyes(714, 262, 13, 10)
    ellipse(714, 292, 8, 11, INK)
    arc(768, 276, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    arc(792, 276, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)


def jar(x, base, w, h, content, lid):
    shadow(x + w / 2, base + 4, w * 0.55)
    rrect(x, base - h, x + w, base, 14, (190, 220, 240), 0.35)
    rrect(x + 8, base - h + 26, x + w - 8, base - 6, 10, content)
    rect(x + 14, base - h + 34, x + 26, base - 20, WHITE, 0.35)
    rrect(x - 4, base - h - 18, x + w + 4, base - h + 8, 8, lid)


def cake():
    shadow(455, 652, 165)
    ellipse(455, 640, 158, 20, (214, 230, 244))
    ellipse(455, 636, 158, 20, (240, 248, 255))
    rect(340, 520, 570, 638, (242, 200, 121))
    rect(340, 562, 570, 578, (255, 243, 224))
    rect(340, 604, 570, 620, (255, 243, 224))
    poly([(455, 520), (570, 498), (570, 638), (502, 638)],
         (247, 217, 160))
    line(528, 570, 570, 562, 9, (255, 243, 224))
    line(514, 612, 570, 604, 9, (255, 243, 224))
    line(455, 520, 502, 638, 5, (214, 164, 92))
    ellipse(455, 520, 115, 27, (255, 143, 181))
    poly([(455, 520), (570, 498), (570, 520), (500, 540)],
         (247, 217, 160))
    for cx in range(356, 500, 24):
        circle(cx, 528, 13, (255, 143, 181))
    rect(340, 520, 500, 534, (255, 143, 181))
    circle(402, 494, 17, (230, 57, 80))
    circle(396, 488, 6, (255, 150, 165))
    line(402, 480, 416, 462, 5, (90, 140, 60))
    eyes(415, 556, 24, 15, look=6)
    ellipse(415, 596, 11, 15, INK)
    line(378, 528, 402, 538, 6, INK)
    line(452, 528, 428, 538, 6, INK)


def milk_guard():
    shadow(185, 652, 95)
    poly([(122, 648), (122, 472), (185, 416), (248, 472), (248, 648)],
         (244, 248, 252))
    poly([(185, 416), (248, 472), (248, 648), (185, 648)], (219, 232, 244))
    rect(122, 560, 248, 600, (58, 123, 213))
    circle(185, 580, 15, WHITE)
    poly([(138, 452), (185, 402), (232, 452), (232, 470), (138, 470)],
         (34, 53, 94))
    rrect(126, 462, 244, 482, 9, (24, 39, 71))
    circle(185, 420, 10, (255, 211, 77))
    eyes(185, 516, 22, 13, look=7)
    line(152, 492, 176, 500, 6, INK)
    line(218, 492, 194, 500, 6, INK)
    line(168, 542, 202, 542, 6, INK)
    line(248, 548, 316, 522, 17, (244, 248, 252))
    circle(320, 520, 13, (244, 248, 252))
    poly([(318, 502), (356, 494), (360, 528), (322, 538)], (52, 64, 84))
    ellipse(358, 511, 9, 18, (255, 242, 196))


def pickle():
    shadow(748, 652, 95)
    line(724, 636, 700, 646, 13, (63, 125, 41))
    ellipse(692, 648, 20, 8, (63, 125, 41))
    line(768, 632, 802, 614, 13, (124, 194, 79))
    line(802, 614, 826, 630, 11, (124, 194, 79))
    ellipse(836, 634, 18, 8, (124, 194, 79))
    ellipse(745, 516, 63, 130, (87, 166, 57))
    ellipse(726, 540, 38, 104, (124, 194, 79))
    for cx, cy in ((706, 470), (782, 500), (716, 580), (788, 592),
                   (752, 640), (700, 530)):
        circle(cx, cy, 7, (63, 125, 41), 0.55)
    line(692, 520, 648, 478, 15, (87, 166, 57))
    circle(646, 476, 12, (87, 166, 57))
    line(646, 476, 618, 428, 7, (200, 212, 224))
    for dx in (-12, 0, 12):
        line(618 + dx, 428, 612 + dx, 402, 5, (200, 212, 224))
    line(798, 528, 838, 566, 15, (87, 166, 57))
    circle(842, 570, 12, (87, 166, 57))
    poly([(678, 402), (814, 402), (746, 334)], (242, 200, 121))
    line(678, 402, 814, 402, 17, (255, 143, 181))
    for cx in (706, 746, 786):
        circle(cx, 408, 9, (255, 143, 181))
    line(712, 376, 780, 376, 9, (255, 243, 224))
    circle(746, 326, 13, (230, 57, 80))
    eyes(745, 452, 21, 14, look=-7)
    arc(745, 492, 14, 1.15 * math.pi, 1.85 * math.pi, 5, INK)
    circle(816, 420, 9, (140, 210, 255))
    poly([(807, 420), (825, 420), (816, 398)], (140, 210, 255))


def bottom_shelf():
    jar(120, 908, 112, 168, (245, 150, 60), (200, 60, 50))
    shadow(378, 912, 62)
    rrect(330, 766, 426, 908, 22, (217, 58, 43))
    poly([(348, 766), (408, 766), (396, 724), (360, 724)], (217, 58, 43))
    rrect(356, 692, 400, 726, 7, (242, 242, 242))
    rrect(344, 806, 412, 872, 10, (255, 243, 224))
    circle(378, 839, 17, (217, 58, 43))
    rect(344, 776, 358, 896, WHITE, 0.30)
    shadow(596, 912, 72)
    poly([(532, 908), (544, 806), (648, 806), (660, 908)],
         (240, 248, 255))
    rrect(536, 782, 656, 812, 10, (58, 123, 213))
    circle(596, 858, 24, (255, 143, 181))
    jar(730, 908, 122, 178, (110, 170, 80), (90, 140, 60))
    for cx, cy in ((772, 800), (812, 838), (778, 868)):
        ellipse(cx, cy, 17, 26, (87, 166, 57))


def scene():
    vgrad((26, 47, 71), (12, 24, 40))
    glow(430, 60, 440, (255, 217, 138), 0.45)
    rect(408, 0, 452, 34, (70, 84, 104))
    circle(430, 58, 21, (255, 242, 196))
    circle(430, 58, 34, (255, 242, 196), 0.35)
    rrect(792, 36, 988, 124, 18, (8, 17, 29))
    text(812, 55, "3:00", 10, (138, 255, 193))
    shelf(336)
    shelf(648)
    rect(40, 908, 984, 984, (20, 36, 56))
    shelf(908)
    cheese()
    eggs()
    jar(884, 336, 82, 118, (200, 60, 80), (255, 211, 77))
    cake()
    poly([(360, 494), (668, 348), (884, 652), (362, 530)],
         (255, 233, 168), 0.30)
    glow(748, 500, 215, (255, 233, 168), 0.32)
    milk_guard()
    pickle()
    for cx, cy in ((592, 640), (624, 646), (656, 638), (684, 646)):
        circle(cx, cy, 6, (242, 200, 121))
    bottom_shelf()
    rect(0, 0, 34, H, (46, 76, 108))
    rect(W - 34, 0, W, H, (46, 76, 108))
    rect(0, 0, W, 26, (46, 76, 108))
    rect(0, H - 34, W, H, (34, 58, 84))
    rect(34, 26, 40, H - 34, WHITE, 0.14)
    rect(W - 40, 26, W - 34, H - 34, WHITE, 0.14)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):
        path = os.path.join(out_dir, name)
        if os.path.isfile(path):
            os.remove(path)
    scene()
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
