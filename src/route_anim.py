"""Helper murni animasi rute (easing, interpolasi polyline, dan blending warna) tanpa Tkinter."""
from math import hypot


def ease_out_cubic(t: float) -> float:
    """Kurva easing ease-out cubic: cepat di awal lalu melambat menuju 1.0."""
    clamped = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - clamped) ** 3


def _parse_hex(color: str) -> tuple[int, int, int]:
    code = color.strip().lstrip('#')
    if len(code) == 3:
        code = ''.join(ch * 2 for ch in code)
    if len(code) != 6:
        raise ValueError(f'Format warna hex tidak valid: {color!r}')
    return int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)


def blend_hex(color: str, background: str, alpha: float) -> str:
    """Mencampur warna hex ``color`` menuju ``background`` sesuai ``alpha`` (0..1)."""
    a = max(0.0, min(1.0, float(alpha)))
    r1, g1, b1 = _parse_hex(color)
    r2, g2, b2 = _parse_hex(background)
    r = round(r1 * a + r2 * (1.0 - a))
    g = round(g1 * a + g2 * (1.0 - a))
    b = round(b1 * a + b2 * (1.0 - a))
    return f'#{r:02x}{g:02x}{b:02x}'


def _is_point(item) -> bool:
    return (
        isinstance(item, (tuple, list))
        and len(item) >= 2
        and isinstance(item[0], (int, float))
        and not isinstance(item[0], bool)
    )


def _normalize_segments(points) -> list[tuple[int, list[tuple[float, float]]]]:
    seq = list(points)
    if not seq:
        return []
    if _is_point(seq[0]):
        if len(seq) < 2:
            return []
        pts = [(float(pt[0]), float(pt[1])) for pt in seq]
        return [(i, [pts[i], pts[i + 1]]) for i in range(len(pts) - 1)]
    segments: list[tuple[int, list[tuple[float, float]]]] = []
    for idx, seg in enumerate(seq):
        pts = [(float(pt[0]), float(pt[1])) for pt in seg]
        if len(pts) >= 2:
            segments.append((idx, pts))
    return segments


def partial_segments(points, progress: float) -> list[tuple[int, list[tuple[float, float]]]]:
    """Memotong daftar titik atau daftar polyline banyak titik sepanjang ``progress`` (0..1).

    Menerima baik:
    - Daftar titik datar ``[p0, p1, ...]`` (mengembalikan segmen berpasangan).
    - Daftar polyline per segmen ``[[p0, p1, ...], [q0, q1, ...]]`` (mengembalikan
      potongan polyline yang mengikuti seluruh belokan jalur).

    Mengembalikan daftar ``(indeks_segmen, [titik_awal, ..., titik_akhir])``.
    """
    segments = _normalize_segments(points)
    if not segments:
        return []

    p = max(0.0, min(1.0, float(progress)))
    if p <= 0.0:
        return []
    if p >= 1.0:
        return [(idx, list(pts)) for idx, pts in segments]

    sub_lengths = [
        [hypot(pts[j + 1][0] - pts[j][0], pts[j + 1][1] - pts[j][1]) for j in range(len(pts) - 1)]
        for _idx, pts in segments
    ]
    total = sum(sum(lens) for lens in sub_lengths)
    if total <= 0.0:
        return []

    target = total * p
    acc = 0.0
    eps = 1e-12
    result: list[tuple[int, list[tuple[float, float]]]] = []

    for (idx, pts), lens in zip(segments, sub_lengths):
        seg_total = sum(lens)
        if seg_total <= eps:
            continue
        if acc + seg_total <= target + eps:
            result.append((idx, list(pts)))
            acc += seg_total
            if acc >= target - eps:
                break
        else:
            sliced = [pts[0]]
            for j, slen in enumerate(lens):
                if slen <= eps:
                    continue
                if acc + slen <= target + eps:
                    sliced.append(pts[j + 1])
                    acc += slen
                    if acc >= target - eps:
                        break
                else:
                    frac = max(0.0, min(1.0, (target - acc) / slen))
                    if frac > eps:
                        p0, p1 = pts[j], pts[j + 1]
                        mid = (p0[0] + (p1[0] - p0[0]) * frac, p0[1] + (p1[1] - p0[1]) * frac)
                        sliced.append(mid)
                    break
            if len(sliced) >= 2:
                result.append((idx, sliced))
            break

    return result
