"""Pure-Python ISO/IEC 18004 QR Code encoder (Byte mode, ECC Level L, V1-V8).
Generates exact boolean matrices and crisp SVG strings with zero native C/Pillow DLLs,
so Windows Smart App Control never blocks UPI QR generation.
"""

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        fac = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, fac)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    rem = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


_SPECS = {
    1: (19, 7, 1, 19, 0, 0, []),
    2: (34, 10, 1, 34, 0, 0, [6, 18]),
    3: (55, 15, 1, 55, 0, 0, [6, 22]),
    4: (80, 20, 1, 80, 0, 0, [6, 26]),
    5: (108, 26, 1, 108, 0, 0, [6, 30]),
    6: (136, 18, 2, 68, 0, 0, [6, 34]),
    7: (156, 20, 2, 78, 0, 0, [6, 22, 38]),
    8: (194, 24, 2, 97, 0, 0, [6, 24, 42]),
}


def _encode_data(payload: bytes) -> tuple[int, list[int]]:
    length = len(payload)
    ver = None
    for v, spec in _SPECS.items():
        if (4 + 8 + 8 * length) <= spec[0] * 8:
            ver = v
            break
    if ver is None:
        payload = payload[:190]
        length = len(payload)
        ver = 8

    cap_cw = _SPECS[ver][0]
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for s in range(width - 1, -1, -1):
            bits.append((val >> s) & 1)

    push(0b0100, 4)
    push(length, 8)
    for b in payload:
        push(b, 8)

    max_bits = cap_cw * 8
    bits.extend([0] * min(4, max_bits - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)

    cw: list[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | b
        cw.append(val)

    pads = (0xEC, 0x11)
    idx = 0
    while len(cw) < cap_cw:
        cw.append(pads[idx & 1])
        idx += 1
    return ver, cw


def _interleave(ver: int, data_cw: list[int]) -> list[int]:
    _, ec_len, g1_b, g1_d, g2_b, g2_d, _ = _SPECS[ver]
    blocks, ecs = [], []
    off = 0
    for _ in range(g1_b):
        blk = data_cw[off : off + g1_d]
        off += g1_d
        blocks.append(blk)
        ecs.append(_rs_remainder(blk, ec_len))
    for _ in range(g2_b):
        blk = data_cw[off : off + g2_d]
        off += g2_d
        blocks.append(blk)
        ecs.append(_rs_remainder(blk, ec_len))

    out: list[int] = []
    for i in range(max(len(b) for b in blocks)):
        for blk in blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for ec in ecs:
            out.append(ec[i])
    return out


def _format_bits(mask: int) -> int:
    data = (0b01 << 3) | mask
    rem = data << 10
    gen = 0b10100110111
    for i in range(4, -1, -1):
        if (rem >> (i + 10)) & 1:
            rem ^= gen << i
    return ((data << 10) | rem) ^ 0b101010000010010


def _version_bits(ver: int) -> int:
    rem = ver << 12
    gen = 0b1111100100101
    for i in range(5, -1, -1):
        if (rem >> (i + 12)) & 1:
            rem ^= gen << i
    return (ver << 12) | rem


def generate_qr_matrix(text: str) -> list[list[bool]]:
    ver, data_cw = _encode_data(text.encode("utf-8"))
    final_cw = _interleave(ver, data_cw)
    size = 17 + 4 * ver

    mat = [[False] * size for _ in range(size)]
    res = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            res[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_box = 0 <= dr <= 6 and 0 <= dc <= 6
                    border = dr in (0, 6) or dc in (0, 6)
                    core = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_fn(r, c, in_box and (border or core))

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for i in range(8, size - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)

    for cr in _SPECS[ver][6]:
        for cc in _SPECS[ver][6]:
            if res[cr][cc]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    set_fn(cr + dr, cc + dc, max(abs(dr), abs(dc)) != 1)

    set_fn(4 * ver + 9, 8, True)

    for i in range(9):
        if i != 6:
            res[8][i] = True
            res[i][8] = True
    for i in range(8):
        res[8][size - 1 - i] = True
        res[size - 1 - i][8] = True

    if ver >= 7:
        vbits = _version_bits(ver)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            a = size - 11 + (i % 3)
            b = i // 3
            set_fn(a, b, bit)
            set_fn(b, a, bit)

    bits: list[bool] = []
    for cw in final_cw:
        for s in range(7, -1, -1):
            bits.append(bool((cw >> s) & 1))

    idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not res[r][c]:
                    b = bits[idx] if idx < len(bits) else False
                    idx += 1
                    if (r + c) % 2 == 0:
                        b = not b
                    mat[r][c] = b
        col -= 2
        up = not up

    fbits = _format_bits(0)
    tl_coords = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    sp_coords = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for pos in range(15):
        bit = bool((fbits >> (14 - pos)) & 1)
        r1, c1 = tl_coords[pos]
        r2, c2 = sp_coords[pos]
        mat[r1][c1] = bit
        mat[r2][c2] = bit

    return mat


def generate_qr_svg(text: str, box_size: int = 4, border: int = 3) -> str:
    mat = generate_qr_matrix(text)
    dim = len(mat) + 2 * border
    px = dim * box_size
    rects = []
    for r, row in enumerate(mat):
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}" fill="#0f172a"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {px} {px}" '
        f'width="{px}" height="{px}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'{"".join(rects)}</svg>'
    )
