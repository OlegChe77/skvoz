"""Рисует web/icon.ico (16-256 px) по рисунку web/icon.svg: зелёный квадрат и стрелка «насквозь».
Только стандартная библиотека: свой растеризатор многоугольников со сглаживанием 4x4, PNG внутри ICO.
Запуск: python\\python.exe tools\\make_icon.py"""
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GREEN = (0x0f, 0x8a, 0x6a)
ARROW = [(24, 22), (38, 22), (38, 14), (52, 32), (38, 50), (38, 42), (24, 42)]
SHADOW = [(x - 12, y) for x, y in ARROW]


def inside(poly, x, y):
    c = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def in_rrect(x, y, r=16):
    cx = min(max(x, r), 64 - r)
    cy = min(max(y, r), 64 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r and 0 <= x <= 64 and 0 <= y <= 64


def pixel(px, py, n):
    acc = [0.0, 0.0, 0.0, 0.0]
    ss = 4
    for sy in range(ss):
        for sx in range(ss):
            x = (px + (sx + .5) / ss) * 64 / n
            y = (py + (sy + .5) / ss) * 64 / n
            if not in_rrect(x, y):
                continue
            col = GREEN
            if inside(ARROW, x, y):
                col = (255, 255, 255)
            elif inside(SHADOW, x, y):
                col = tuple(int(g + (255 - g) * .35) for g in GREEN)
            acc[0] += col[0]
            acc[1] += col[1]
            acc[2] += col[2]
            acc[3] += 1
    a = acc[3] / (ss * ss)
    if not acc[3]:
        return (0, 0, 0, 0)
    return (int(acc[0] / acc[3]), int(acc[1] / acc[3]), int(acc[2] / acc[3]), int(a * 255))


def png(n):
    rows = b''.join(b'\0' + bytes(c for x in range(n) for c in pixel(x, y, n)) for y in range(n))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', n, n, 8, 6, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))


def main():
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [png(n) for n in sizes]
    out = struct.pack('<HHH', 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    for n, data in zip(sizes, imgs):
        out += struct.pack('<BBBBHHII', n % 256, n % 256, 0, 0, 1, 32, len(data), off)
        off += len(data)
    with open(os.path.join(ROOT, 'web', 'icon.ico'), 'wb') as f:
        f.write(out + b''.join(imgs))
    print('web/icon.ico', off, 'bytes')


if __name__ == '__main__':
    main()
