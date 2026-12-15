"""QR-код (байтовый режим, UTF-8) -> SVG. Только стандартная библиотека.
Алгоритм - по qrcodegen (Project Nayuki, MIT): коды Рида-Соломона, чередование блоков, выбор маски."""

# Кодовых слов коррекции на блок и число блоков: [уровень][версия], версия 1..40 (индекс 0 не используется)
ECC_CW = {
    'L': [-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28,
          30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
    'M': [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28,
          28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28],
    'Q': [-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28,
          30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
    'H': [-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30,
          30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
}
BLOCKS = {
    'L': [-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17,
          18, 19, 19, 20, 21, 22, 24, 25],
    'M': [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29,
          31, 33, 35, 37, 38, 40, 43, 45, 47, 49],
    'Q': [-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38,
          40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68],
    'H': [-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45,
          48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81],
}
FORMAT = {'L': 1, 'M': 0, 'Q': 3, 'H': 2}


def _mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(deg):
    res = [0] * (deg - 1) + [1]
    root = 1
    for _ in range(deg):
        for j in range(deg):
            res[j] = _mul(res[j], root)
            if j + 1 < deg:
                res[j] ^= res[j + 1]
        root = _mul(root, 0x02)
    return res


def _remainder(data, div):
    res = [0] * len(div)
    for b in data:
        f = b ^ res.pop(0)
        res.append(0)
        for i, c in enumerate(div):
            res[i] ^= _mul(c, f)
    return res


def _raw_modules(ver):
    r = (16 * ver + 128) * ver + 64
    if ver >= 2:
        n = ver // 7 + 2
        r -= (25 * n - 10) * n - 55
        if ver >= 7:
            r -= 36
    return r


def _data_cw(ver, ecl):
    return _raw_modules(ver) // 8 - ECC_CW[ecl][ver] * BLOCKS[ecl][ver]


def _align(ver):
    if ver == 1:
        return []
    n = ver // 7 + 2
    size = ver * 4 + 17
    step = (ver * 8 + n * 3 + 5) // (n * 4 - 4) * 2
    return list(reversed([size - 7 - i * step for i in range(n - 1)] + [6]))


MASKS = [
    lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


class QR:
    def __init__(self, text, ecl=None):
        data = text.encode('utf-8')
        ecl = ecl or ('M' if len(data) <= 1200 else 'L')
        for ver in range(1, 41):
            cap = _data_cw(ver, ecl) * 8
            if 4 + (8 if ver <= 9 else 16) + len(data) * 8 <= cap:
                break
        else:
            raise ValueError('слишком длинный текст для QR-кода')
        # повышаем уровень коррекции, если влезает в ту же версию
        for e in ('M', 'Q', 'H'):
            if 'LMQH'.index(e) > 'LMQH'.index(ecl) and 4 + (8 if ver <= 9 else 16) + len(data) * 8 <= _data_cw(ver, e) * 8:
                ecl = e
        self.ver, self.ecl, self.size = ver, ecl, ver * 4 + 17
        cap = _data_cw(ver, ecl) * 8
        bits = []

        def add(v, n):
            bits.extend((v >> i) & 1 for i in reversed(range(n)))
        add(4, 4)
        add(len(data), 8 if ver <= 9 else 16)
        for b in data:
            add(b, 8)
        add(0, min(4, cap - len(bits)))
        add(0, (-len(bits)) % 8)
        pad = 0xEC
        while len(bits) < cap:
            add(pad, 8)
            pad ^= 0xEC ^ 0x11
        cw = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
        self.m = [[False] * self.size for _ in range(self.size)]
        self.f = [[False] * self.size for _ in range(self.size)]
        self._functions()
        self._codewords(self._interleave(cw))
        best = None
        for mask in range(8):
            self._mask(mask)
            self._format(mask)
            p = self._penalty()
            if best is None or p < best[0]:
                best = (p, mask)
            self._mask(mask)   # XOR: снимаем
        self._mask(best[1])
        self._format(best[1])

    def _set(self, x, y, dark):
        self.m[y][x] = bool(dark)
        self.f[y][x] = True

    def _functions(self):
        n = self.size
        for i in range(n):
            self._set(6, i, i % 2 == 0)
            self._set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self._set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        al = _align(self.ver)
        k = len(al)
        for i in range(k):
            for j in range(k):
                if (i == 0 and j == 0) or (i == 0 and j == k - 1) or (i == k - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set(al[i] + dx, al[j] + dy, max(abs(dx), abs(dy)) != 1)
        self._format(0)
        if self.ver >= 7:
            rem = self.ver
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            b = self.ver << 12 | rem
            for i in range(18):
                bit = (b >> i) & 1
                a, c = n - 11 + i % 3, i // 3
                self._set(a, c, bit)
                self._set(c, a, bit)

    def _format(self, mask):
        data = FORMAT[self.ecl] << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        b = (data << 10 | rem) ^ 0x5412
        bit = lambda i: (b >> i) & 1  # noqa: E731
        n = self.size
        for i in range(6):
            self._set(8, i, bit(i))
        self._set(8, 7, bit(6))
        self._set(8, 8, bit(7))
        self._set(7, 8, bit(8))
        for i in range(9, 15):
            self._set(14 - i, 8, bit(i))
        for i in range(8):
            self._set(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self._set(8, n - 15 + i, bit(i))
        self._set(8, n - 8, True)

    def _interleave(self, cw):
        nb, eb = BLOCKS[self.ecl][self.ver], ECC_CW[self.ecl][self.ver]
        raw = _raw_modules(self.ver) // 8
        nshort, shortlen = nb - raw % nb, raw // nb
        div = _divisor(eb)
        blocks, k = [], 0
        for i in range(nb):
            dat = cw[k:k + shortlen - eb + (0 if i < nshort else 1)]
            k += len(dat)
            ecc = _remainder(dat, div)
            if i < nshort:
                dat = dat + [0]
            blocks.append(dat + ecc)
        out = []
        for i in range(len(blocks[0])):
            for j, b in enumerate(blocks):
                if i != shortlen - eb or j >= nshort:
                    out.append(b[i])
        return out

    def _codewords(self, data):
        n, i, right = self.size, 0, self.size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    up = ((right + 1) & 2) == 0
                    y = n - 1 - vert if up else vert
                    if not self.f[y][x] and i < len(data) * 8:
                        self.m[y][x] = bool((data[i >> 3] >> (7 - (i & 7))) & 1)
                        i += 1
            right -= 2

    def _mask(self, k):
        fn = MASKS[k]
        for y in range(self.size):
            for x in range(self.size):
                if not self.f[y][x] and fn(x, y):
                    self.m[y][x] = not self.m[y][x]

    def _penalty(self):
        n, m, p = self.size, self.m, 0
        for lines in (m, list(zip(*m))):
            for row in lines:
                # узор, похожий на искатель (1:1:3:1:1 со светлым полем), путает сканеры
                s = '0000' + ''.join('1' if v else '0' for v in row) + '0000'
                p += 40 * sum(s.count(t) for t in ('10111010000', '00001011101'))
                run, prev = 0, None
                for v in row:
                    if v == prev:
                        run += 1
                        if run == 5:
                            p += 3
                        elif run > 5:
                            p += 1
                    else:
                        run, prev = 1, v
        for y in range(n - 1):
            for x in range(n - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    p += 3
        dark = sum(sum(r) for r in m)
        total = n * n
        p += (abs(dark * 20 - total * 10) + total - 1) // total * 10
        return p

    def svg(self, border=4):
        n = self.size + border * 2
        path = ''.join(f'M{x + border},{y + border}h1v1h-1z' for y in range(self.size) for x in range(self.size)
                       if self.m[y][x])
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
                f'<rect width="100%" height="100%" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def svg(text):
    return QR(text).svg()
