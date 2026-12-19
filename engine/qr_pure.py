"""Zero-dependency pure-Python ISO/IEC 18004 QR Code encoder (Byte mode, ECC Level L, Versions 1..5).

Produces standard scannable QR boolean matrices & PIL images for registration URLs such as
`http://127.0.0.1:3053/?event=1&view=register` without requiring external `qrcode` packages.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

# Version specs for ECC Level L (all single-block Reed-Solomon: 0 interleaving complexity):
# version: (size, data_codewords, ec_codewords, alignment_centers)
_VER_SPECS_L: dict[int, tuple[int, int, int, list[int]]] = {
    1: (21, 19, 7, []),
    2: (25, 34, 10, [6, 18]),
    3: (29, 55, 15, [6, 22]),
    4: (33, 80, 20, [6, 26]),
    5: (37, 108, 26, [6, 30]),
}

# GF(256) log/exp tables with primitive polynomial 0x11D (x^8 + x^4 + x^3 + x^2 + 1)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_val = 1
for _i in range(255):
    _GF_EXP[_i] = _val
    _GF_LOG[_val] = _i
    _val <<= 1
    if _val & 0x100:
        _val ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, root)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    rem = [0] * ec_len
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor != 0:
            for j in range(ec_len):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _format_bits_level_l(mask_id: int) -> int:
    # ECC Level L indicator in QR format info is 0b01
    data = (0b01 << 3) | (mask_id & 0b111)
    rem = data << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= 0x537 << i
    raw15 = ((data << 10) | rem) ^ 0x5412
    return raw15


def _select_version_l(payload_len: int) -> int:
    # Byte mode header = 4 bits mode (0100) + 8 bits char count = 12 bits (+4 terminator bits -> +2 bytes)
    for ver, (_, data_cw, _, _) in sorted(_VER_SPECS_L.items()):
        if payload_len + 2 <= data_cw:
            return ver
    raise ValueError(f"QR payload too long ({payload_len} bytes; max 106 bytes for Version 5-L)")


def _build_codewords(payload: bytes, data_cw: int, ec_cw: int) -> list[int]:
    bits: list[int] = []

    def _push(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    _push(0b0100, 4)          # Byte mode
    _push(len(payload), 8)    # 8-bit character count (Versions 1..9)
    for b in payload:
        _push(b, 8)

    max_bits = data_cw * 8
    _push(0, min(4, max_bits - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = []
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i : i + 8]:
            byte = (byte << 1) | bit
        codewords.append(byte)

    pad_bytes = (0xEC, 0x11)
    p_idx = 0
    while len(codewords) < data_cw:
        codewords.append(pad_bytes[p_idx % 2])
        p_idx += 1

    ec = _rs_encode(codewords, ec_cw)
    return codewords + ec


def _mask_predicate(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2 + (r * c) % 3) % 2) == 0
    return (((r + c) % 2 + (r * c) % 3) % 2) == 0


def _score_penalty(mat: list[list[bool]]) -> int:
    n = len(mat)
    score = 0
    for r in range(n):
        run = 1
        for c in range(1, n):
            if mat[r][c] == mat[r][c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(n):
        run = 1
        for r in range(1, n):
            if mat[r][c] == mat[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    return score


def encode_qr_matrix(text: str) -> list[list[bool]]:
    """Encode UTF-8 string into an exact scannable ISO/IEC 18004 QR boolean matrix."""
    payload = text.encode("utf-8")
    ver = _select_version_l(len(payload))
    size, data_cw, ec_cw, align_centers = _VER_SPECS_L[ver]
    all_cw = _build_codewords(payload, data_cw, ec_cw)

    base: list[list[bool | None]] = [[None] * size for _ in range(size)]
    reserved: list[list[bool]] = [[False] * size for _ in range(size)]

    def _set_mod(r: int, c: int, dark: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            base[r][c] = dark
            reserved[r][c] = True

    def _place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_ring = dr in (0, 6) or dc in (0, 6)
                    in_core = 2 <= dr <= 4 and 2 <= dc <= 4
                    _set_mod(r, c, bool(in_outer and (on_ring or in_core)))

    _place_finder(0, 0)
    _place_finder(0, size - 7)
    _place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        if not reserved[6][i]:
            _set_mod(6, i, i % 2 == 0)
        if not reserved[i][6]:
            _set_mod(i, 6, i % 2 == 0)

    # Alignment patterns
    for ar in align_centers:
        for ac in align_centers:
            if reserved[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) in (0, 2)
                    _set_mod(ar + dr, ac + dc, dark)

    # Dark module & reserve format information slots
    _set_mod(4 * ver + 9, 8, True)
    for i in range(9):
        if not reserved[8][i]:
            reserved[8][i] = True
            base[8][i] = False
        if not reserved[i][8]:
            reserved[i][8] = True
            base[i][8] = False
    for i in range(8):
        if not reserved[8][size - 1 - i]:
            reserved[8][size - 1 - i] = True
            base[8][size - 1 - i] = False
    for i in range(7):
        if not reserved[size - 1 - i][8]:
            reserved[size - 1 - i][8] = True
            base[size - 1 - i][8] = False

    # Stream data + EC bits in standard upward/downward 2-column zigzag
    data_bits: list[int] = []
    for cw in all_cw:
        for shift in range(7, -1, -1):
            data_bits.append((cw >> shift) & 1)

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    bit = data_bits[bit_idx] if bit_idx < len(data_bits) else 0
                    base[r][c] = bool(bit)
                    bit_idx += 1
        upward = not upward
        col -= 2

    def _write_format(mat: list[list[bool]], mask_id: int) -> None:
        fmt = _format_bits_level_l(mask_id)
        # Bit 0 is LSB, Bit 14 is MSB in ISO/IEC 18004 Figure 25
        def _b(idx: int) -> bool:
            return bool((fmt >> idx) & 1)

        # Around top-left finder
        tl_coords = [
            (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
            (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
        ]
        for bit_pos, (r, c) in enumerate(tl_coords):
            mat[r][c] = _b(14 - bit_pos)

        # Bottom-left vertical + top-right horizontal
        for i in range(7):
            mat[size - 1 - i][8] = _b(14 - i)
        for i in range(8):
            mat[8][size - 8 + i] = _b(7 - i)

    best_mat: list[list[bool]] | None = None
    best_score = 10**9
    for mask_id in range(8):
        cand = [[bool(base[r][c]) for c in range(size)] for r in range(size)]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_predicate(mask_id, r, c):
                    cand[r][c] = not cand[r][c]
        _write_format(cand, mask_id)
        sc = _score_penalty(cand)
        if sc < best_score:
            best_score = sc
            best_mat = cand

    assert best_mat is not None
    return best_mat


def render_qr_pil(
    url: str,
    box_px: int = 164,
    ink: tuple[int, int, int] = (22, 32, 31),
    bg: tuple[int, int, int] = (255, 255, 255),
    quiet_modules: int = 3,
) -> Image.Image:
    """Render a crisp, high-contrast scannable QR PIL image fitted cleanly into `box_px` × `box_px`."""
    mat = encode_qr_matrix(url)
    n = len(mat)
    total_mods = n + quiet_modules * 2
    cell = max(2, box_px // total_mods)
    actual = total_mods * cell
    qr_img = Image.new("RGB", (box_px, box_px), bg)
    draw = ImageDraw.Draw(qr_img)
    pad = (box_px - actual) // 2
    for r in range(n):
        for c in range(n):
            if mat[r][c]:
                x0 = pad + (c + quiet_modules) * cell
                y0 = pad + (r + quiet_modules) * cell
                draw.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], fill=ink)
    draw.rounded_rectangle([0, 0, box_px - 1, box_px - 1], radius=8, outline=ink, width=2)
    return qr_img
