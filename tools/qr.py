"""Tiny QR code encoder, standard library only (byte mode, error correction L, versions 1-5).

Enough for a URL up to 106 characters, e.g. http://192.168.178.23:9955. Follows ISO/IEC 18004;
the structure mirrors Project Nayuki's reference implementation (MIT).
"""

# version: (data codewords, error-correction codewords), level L, one block each
CAPACITY = {1: (19, 7), 2: (34, 10), 3: (55, 15), 4: (80, 20), 5: (108, 26)}


def _gf_mul(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_ecc(data: list[int], degree: int) -> list[int]:
    gen = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            gen[j] = _gf_mul(gen[j], root)
            if j + 1 < degree:
                gen[j] ^= gen[j + 1]
        root = _gf_mul(root, 0x02)
    rem = [0] * degree
    for b in data:
        factor = b ^ rem.pop(0)
        rem.append(0)
        for i, coef in enumerate(gen):
            rem[i] ^= _gf_mul(coef, factor)
    return rem


def _codewords(text: str) -> tuple[int, list[int]]:
    data = text.encode("utf-8")
    version = next((v for v, (n, _) in CAPACITY.items() if len(data) + 2 <= n), None)
    if version is None:
        raise ValueError("text too long for this tiny encoder (max 106 bytes)")
    n_data, n_ecc = CAPACITY[version]
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in reversed(range(8))]     # byte mode + length
    for b in data:
        bits += [(b >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, n_data * 8 - len(bits))                                  # terminator
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    words += [pad[i % 2] for i in range(n_data - len(words))]
    return version, words + _rs_ecc(words, n_ecc)


def make(text: str) -> list[list[bool]]:
    """Return the QR matrix (True = dark), without quiet zone."""
    version, words = _codewords(text)
    size = 17 + 4 * version
    dark = [[False] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def put(x, y, value):
        dark[y][x], func[y][x] = value, True

    for i in range(size):                                   # timing patterns
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):   # finder patterns + separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    if version >= 2:                                        # one alignment pattern (v2-v5)
        c = size - 7
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                put(c + dx, c + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask):
        data = (0b01 << 3) | mask                           # level L = 01
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        bit = [(bits >> i) & 1 == 1 for i in range(15)]
        for i in range(6):
            put(8, i, bit[i])
        put(8, 7, bit[6]); put(8, 8, bit[7]); put(7, 8, bit[8])
        for i in range(9, 15):
            put(14 - i, 8, bit[i])
        for i in range(8):
            put(size - 1 - i, 8, bit[i])
        for i in range(8, 15):
            put(8, size - 15 + i, bit[i])
        put(8, size - 8, True)                              # the always-dark module

    format_bits(0)                                          # reserve the format areas

    i = 0                                                   # zig-zag data placement
    for right in range(size - 1, 0, -2):
        if right <= 6:
            right -= 1
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not func[y][x] and i < len(words) * 8:
                    dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1

    masks = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
             lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
             lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
             lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]

    def masked(m):
        return [[dark[y][x] ^ (not func[y][x] and masks[m](x, y)) for x in range(size)] for y in range(size)]

    def penalty(grid):                                      # rules 1, 2 and 4 of the standard
        score = 0
        for line in grid + [list(col) for col in zip(*grid)]:
            run = 1
            for a, b in zip(line, line[1:] + [None]):
                if a == b:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
        score += 3 * sum(grid[y][x] == grid[y][x + 1] == grid[y + 1][x] == grid[y + 1][x + 1]
                         for y in range(size - 1) for x in range(size - 1))
        percent = 100 * sum(map(sum, grid)) / size ** 2
        return score + 10 * int(abs(percent - 50) // 5)

    best = min(range(8), key=lambda m: (format_bits(m), penalty(masked(m)))[1])
    format_bits(best)
    return masked(best)


def svg(text: str, module: int = 12) -> str:
    grid, quiet = make(text), 4
    n = len(grid) + 2 * quiet
    rects = "".join(f"M{x + quiet},{y + quiet}h1v1h-1z" for y, row in enumerate(grid)
                    for x, on in enumerate(row) if on)
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {n} {n}' width='{n * module}' "
            f"height='{n * module}' shape-rendering='crispEdges'><rect width='{n}' height='{n}' "
            f"fill='#fff'/><path d='{rects}' fill='#000'/></svg>")
