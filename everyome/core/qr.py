"""QR codes, drawn as SVG, so a phone camera can open a link the Mac shows (Everyome Pocket pairing).

Our own small encoder (byte mode, error correction level M, versions 1-10: up to 213 bytes), written from the
QR Code standard (ISO/IEC 18004) so Everyome needs no extra package. Follows the structure of Project Nayuki's
reference implementation (https://www.nayuki.io/page/qr-code-generator-library).
"""
from __future__ import annotations

# Level M: (error-correction codewords per block, number of blocks) for versions 1-10.
_ECC_M = {1: (10, 1), 2: (16, 1), 3: (26, 1), 4: (18, 2), 5: (24, 2), 6: (16, 4), 7: (18, 4), 8: (22, 4), 9: (22, 5), 10: (26, 5)}
_FORMAT_M = 0  # the two format bits for level M


def _raw_modules(v: int) -> int:
    n = (16 * v + 128) * v + 64
    if v >= 2:
        k = v // 7 + 2
        n -= (25 * k - 10) * k - 55
        if v >= 7:
            n -= 36
    return n


def _data_codewords(v: int) -> int:
    e, b = _ECC_M[v]
    return _raw_modules(v) // 8 - e * b


def _gf_mul(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree: int) -> list[int]:
    out, root = [0] * (degree - 1) + [1], 1
    for _ in range(degree):
        for j in range(degree):
            out[j] = _gf_mul(out[j], root)
            if j + 1 < degree:
                out[j] ^= out[j + 1]
        root = _gf_mul(root, 0x02)
    return out


def _rs_remainder(data: list[int], divisor: list[int]) -> list[int]:
    out = [0] * len(divisor)
    for b in data:
        f = b ^ out.pop(0)
        out.append(0)
        for i, c in enumerate(divisor):
            out[i] ^= _gf_mul(c, f)
    return out


def _codewords(text: str) -> tuple[int, list[int]]:
    data = text.encode("utf-8")
    for v in range(1, 11):
        cap, cc = _data_codewords(v) * 8, 8 if v <= 9 else 16
        if 4 + cc + 8 * len(data) <= cap:
            break
    else:
        raise ValueError("Too long for a QR code here.")
    bits: list[int] = []
    put = lambda val, n: bits.extend((val >> i) & 1 for i in reversed(range(n)))  # noqa: E731
    put(0b0100, 4)  # byte mode
    put(len(data), cc)
    for b in data:
        put(b, 8)
    put(0, min(4, cap - len(bits)))
    put(0, -len(bits) % 8)
    pad = 0xEC
    while len(bits) < cap:
        put(pad, 8)
        pad ^= 0xEC ^ 0x11
    cws = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    # Split into blocks, add error correction to each, then interleave.
    e, nb = _ECC_M[v]
    raw = _raw_modules(v) // 8
    short_n, short_len = nb - raw % nb, raw // nb
    div, blocks, k = _rs_divisor(e), [], 0
    for i in range(nb):
        n = short_len - e + (0 if i < short_n else 1)
        d = cws[k:k + n]
        k += n
        ecc = _rs_remainder(d, div)
        blocks.append(d + ([0] if i < short_n else []) + ecc)
    out = []
    for i in range(len(blocks[0])):
        for j, blk in enumerate(blocks):
            if i != short_len - e or j >= short_n:
                out.append(blk[i])
    return v, out


class _Matrix:
    def __init__(self, v: int):
        self.v, self.size = v, v * 4 + 17
        self.m = [[False] * self.size for _ in range(self.size)]
        self.fn = [[False] * self.size for _ in range(self.size)]

    def set(self, x, y, dark):
        self.m[y][x], self.fn[y][x] = dark, True

    def functions(self):
        s = self.size
        for i in range(s):
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (s - 4, 3), (3, s - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < s and 0 <= y < s:
                        self.set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = self.align()
        last = len(pos) - 1
        for i, a in enumerate(pos):
            for j, b in enumerate(pos):
                if (i, j) not in ((0, 0), (0, last), (last, 0)):
                    for dy in range(-2, 3):
                        for dx in range(-2, 3):
                            self.set(a + dx, b + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)
        if self.v >= 7:
            rem = self.v
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.v << 12 | rem
            for i in range(18):
                bit, a, b = (bits >> i) & 1 == 1, s - 11 + i % 3, i // 3
                self.set(a, b, bit)
                self.set(b, a, bit)

    def align(self) -> list[int]:
        if self.v == 1:
            return []
        n = self.v // 7 + 2
        step = (self.v * 8 + n * 3 + 5) // (n * 4 - 4) * 2
        out, p = [6], self.size - 7
        for _ in range(n - 1):
            out.insert(1, p)
            p -= step
        return out

    def format(self, mask: int):
        data = _FORMAT_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        b = lambda i: (bits >> i) & 1 == 1  # noqa: E731
        s = self.size
        for i in range(6):
            self.set(8, i, b(i))
        self.set(8, 7, b(6))
        self.set(8, 8, b(7))
        self.set(7, 8, b(8))
        for i in range(9, 15):
            self.set(14 - i, 8, b(i))
        for i in range(8):
            self.set(s - 1 - i, 8, b(i))
        for i in range(8, 15):
            self.set(8, s - 15 + i, b(i))
        self.set(8, s - 8, True)

    def place(self, data: list[int]):
        s, i, right = self.size, 0, self.size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(s):
                for j in range(2):
                    x = right - j
                    y = s - 1 - vert if (right + 1) & 2 == 0 else vert
                    if not self.fn[y][x] and i < len(data) * 8:
                        self.m[y][x] = (data[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def mask(self, k: int):
        f = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
             lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
             lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)[k]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fn[y][x] and f(x, y):
                    self.m[y][x] = not self.m[y][x]

    def penalty(self) -> int:
        """Long runs, 2x2 blocks and an uneven dark/light balance make a code harder to read (the standard's rules 1, 2, 4)."""
        s, m, p = self.size, self.m, 0
        for lines in (m, [list(c) for c in zip(*m)]):
            for row in lines:
                run = 1
                for a, b in zip(row, row[1:]):
                    if a == b:
                        run += 1
                    else:
                        p += run - 2 if run >= 5 else 0
                        run = 1
                p += run - 2 if run >= 5 else 0
        for y in range(s - 1):
            for x in range(s - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    p += 3
        dark = sum(map(sum, m))
        p += abs(dark * 20 - s * s * 10) // (s * s) * 10
        return p


def matrix(text: str) -> list[list[bool]]:
    v, data = _codewords(text)
    best = None
    for k in range(8):
        q = _Matrix(v)
        q.functions()
        q.place(data)
        q.mask(k)
        q.format(k)
        score = q.penalty()
        if best is None or score < best[0]:
            best = (score, q)
    return best[1].m


def svg(text: str, *, scale: int = 6, dark: str = "#1C1620", light: str = "#FFFFFF") -> str:
    """An SVG QR code for `text`, with the quiet border around it that cameras need."""
    m = matrix(text)
    n, border = len(m), 4
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, d in enumerate(row) if d)
    w = (n + 2 * border) * scale
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n + 2 * border} {n + 2 * border}" width="{w}" height="{w}" '
            f'shape-rendering="crispEdges" role="img" aria-label="QR code"><rect width="100%" height="100%" fill="{light}"/>'
            f'<path d="{path}" fill="{dark}"/></svg>')
