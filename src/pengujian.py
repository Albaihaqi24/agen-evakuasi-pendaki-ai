"""Evaluasi kasus pengujian SAR Gunung Arjuno dan penyimpanan hasil ke folder pengujian/."""
from datetime import datetime
import heapq
from itertools import count
from math import inf
from pathlib import Path
import re
from time import perf_counter

from .knowledge_base import DATA_DIR, POS_DATA
from .simulation import simulate

PENGUJIAN_DIR = DATA_DIR.parent / 'pengujian'
_FILE_PATTERN = re.compile(r'^pengujian (\d+)\.txt$', re.IGNORECASE)

WEATHER_LABELS = {
    'cerah': 'Cerah',
    'hujan': 'Hujan',
    'kabut': 'Kabut',
    'ekstrem': 'Sangat buruk',
}

MODE_LABELS = {
    'both': 'Keduanya',
    'astar': 'A*',
    'bfs': 'BFS',
}


def format_waktu_proses(ms: float) -> str:
    """Memformat durasi proses ke ms (< 1000) atau s (>= 1000)."""
    if ms >= 1000.0:
        return f'{ms / 1000.0:.1f} s'
    if ms >= 0.1:
        return f'{ms:.1f} ms'
    return f'{ms:.2f} ms'


def _dijkstra_shortest(graph: dict, start: str, goal: str) -> float:
    """Oracle jarak terpendek independen (Dijkstra) tanpa heuristic."""
    if start not in graph or goal not in graph:
        return inf
    dist = {start: 0.0}
    serial = count()
    pq = [(0.0, next(serial), start)]
    while pq:
        d, _, node = heapq.heappop(pq)
        if d > dist.get(node, inf):
            continue
        if node == goal:
            return d
        for neighbor, weight in graph[node]:
            cand = d + weight
            if cand < dist.get(neighbor, inf):
                dist[neighbor] = cand
                heapq.heappush(pq, (cand, next(serial), neighbor))
    return inf


def _cek_tidak_melewati_diblokir(edge_lookup: dict, a_path: list[str], b_path: list[str]) -> tuple[bool, str]:
    """Memeriksa bahwa seluruh segmen rute A* dan BFS bukan jalur yang diblokir."""
    violations: list[str] = []
    for label, path in [('A*', a_path), ('BFS', b_path)]:
        for u, v in zip(path, path[1:]):
            edge = edge_lookup.get(frozenset((u, v)))
            if edge is None:
                violations.append(f'{label}: segmen {u}-{v} tidak terdaftar')
            elif edge['blocked']:
                violations.append(f'{label}: melewati jalur diblokir {u}-{v}')
    if violations:
        return False, '; '.join(violations)
    return True, 'Semua segmen bebas jalur diblokir'


def _cek_mencapai_tujuan(
    start: str,
    goal: str,
    unreachable: bool,
    a: dict,
    b: dict,
) -> tuple[bool, str]:
    """Memeriksa rute berawal di start, berakhir di goal, atau jelas melaporkan tidak ada rute."""
    if unreachable:
        a_clear = (not a['found']) and a['cost'] is None and a['path'] == []
        b_clear = (not b['found']) and b['cost'] is None and b['path'] == []
        if a_clear and b_clear:
            return True, 'Melaporkan tidak ada rute karena tujuan tidak dapat dicapai'
        return False, 'Tujuan tidak dapat dicapai tetapi rute masih dilaporkan ada'

    problems: list[str] = []
    for label, res in [('A*', a), ('BFS', b)]:
        path = res['path']
        if not res['found'] or not path:
            problems.append(f'{label} gagal menemukan rute')
        elif path[0] != start or path[-1] != goal:
            problems.append(f'{label} rute {path[0]}..{path[-1]} tidak sesuai {start}..{goal}')
    if problems:
        return False, '; '.join(problems)
    return True, f'Rute valid dari {start} sampai {goal}'


def _cek_astar_paling_ringan(unreachable: bool, a: dict, oracle_dist: float) -> tuple[bool, str]:
    """Memeriksa beban A* sama dengan jarak terpendek oracle Dijkstra."""
    if unreachable:
        if (not a['found']) and a['cost'] is None:
            return True, 'Konsisten tidak ada rute dengan oracle'
        return False, 'A* menemukan rute padahal oracle menyatakan tidak dapat dicapai'
    if not a['found'] or a['cost'] is None:
        return False, f'A* tidak menemukan rute padahal oracle = {oracle_dist:.4f}'
    if abs(a['cost'] - round(oracle_dist, 4)) > 1e-4:
        return False, f"Beban A* ({a['cost']}) tidak sama dengan oracle ({oracle_dist:.4f})"
    return True, f"Beban A* ({a['cost']}) sama dengan oracle ({round(oracle_dist, 4):g})"


def _cek_astar_leq_bfs(unreachable: bool, a: dict, b: dict) -> tuple[bool, str]:
    """Memeriksa beban A* <= beban BFS."""
    if unreachable:
        if (not a['found']) and (not b['found']):
            return True, 'Keduanya melaporkan tidak ada rute'
        return False, 'Hasil A* dan BFS tidak konsisten saat tujuan terisolasi'
    if not a['found'] or not b['found'] or a['cost'] is None or b['cost'] is None:
        return False, 'Salah satu algoritma gagal menemukan rute'
    if a['cost'] > b['cost'] + 1e-9:
        return False, f"Beban A* ({a['cost']}) lebih besar dari beban BFS ({b['cost']})"
    return True, f"Beban A* ({a['cost']}) <= beban BFS ({b['cost']})"


def evaluasi_kasus(
    start: str,
    goal: str,
    skenario: str,
    jalur_diblokir_manual=(),
    mode: str = 'both',
) -> dict:
    """Menjalankan simulasi dan memeriksa 5 syarat minimal proyek pada satu kasus uji."""
    t0 = perf_counter()
    jam = datetime.now().strftime('%H:%M:%S')
    manual_closed = {frozenset(pair) for pair in (jalur_diblokir_manual or ())}

    try:
        r = simulate(skenario, start, goal, manual_closed=manual_closed)
        a, b = r['astar'], r['bfs']
        edges = r['edges']
        blocked_edges = [e for e in edges if e['blocked']]
        blocked_count = len(blocked_edges)
        daftar_jalur_diblokir = [
            f"{e['u_name']} ({e['u']}) <-> {e['v_name']} ({e['v']}): "
            + ('; '.join(e['trace']) if e['trace'] else 'Diblokir')
            for e in blocked_edges
        ]

        # Bangun graf berbobot identik untuk verifikasi oracle independen (Dijkstra)
        graph: dict[str, list[tuple[str, float]]] = {}
        edge_lookup: dict[frozenset[str], dict] = {}
        for e in edges:
            edge_lookup[frozenset((e['u'], e['v']))] = e
            graph.setdefault(e['u'], [])
            graph.setdefault(e['v'], [])
            if not e['blocked']:
                graph[e['u']].append((e['v'], float(e['cost'])))
                graph[e['v']].append((e['u'], float(e['cost'])))

        oracle_dist = _dijkstra_shortest(graph, start, goal)
        unreachable = oracle_dist == inf

        raw_checks = [
            (1, 'Tidak melewati jalur diblokir', *_cek_tidak_melewati_diblokir(edge_lookup, a['path'], b['path'])),
            (2, 'Mencapai tujuan', *_cek_mencapai_tujuan(start, goal, unreachable, a, b)),
            (3, 'A* paling ringan', *_cek_astar_paling_ringan(unreachable, a, oracle_dist)),
            (4, 'A* tidak lebih berat dari BFS', *_cek_astar_leq_bfs(unreachable, a, b)),
            (5, 'Tanpa error', True, 'Selesai tanpa error'),
        ]
        cek = [
            {
                'no': no,
                'nama': nama,
                'lulus': lulus,
                'status': 'Sesuai' if lulus else 'Tidak sesuai',
                'detail': detail,
            }
            for no, nama, lulus, detail in raw_checks
        ]

        failed = [c for c in cek if not c['lulus']]
        hasil = 'Sesuai' if not failed else 'Tidak sesuai'
        catatan = '; '.join(f"{c['nama']}: {c['detail']}" for c in failed)

        lebih_ringan = None
        if a['found'] and b['found'] and a['cost'] is not None and b['cost']:
            lebih_ringan = round((b['cost'] - a['cost']) / b['cost'] * 100.0, 1)

        waktu_proses_ms = max(0.01, round((perf_counter() - t0) * 1000.0, 3))
        return dict(
            jam=jam,
            skenario=skenario,
            start=start,
            goal=goal,
            mode=mode,
            jalur_diblokir=blocked_count,
            daftar_jalur_diblokir=daftar_jalur_diblokir,
            beban_astar=a['cost'],
            langkah_astar=a['steps'],
            jalur_astar=list(a['path']),
            beban_bfs=b['cost'],
            langkah_bfs=b['steps'],
            jalur_bfs=list(b['path']),
            lebih_ringan=lebih_ringan,
            cek=cek,
            hasil=hasil,
            catatan=catatan,
            waktu_proses_ms=waktu_proses_ms,
        )
    except Exception as exc:
        waktu_proses_ms = max(0.01, round((perf_counter() - t0) * 1000.0, 3))
        err_msg = str(exc).strip() or exc.__class__.__name__
        cek = [
            {
                'no': no,
                'nama': nama,
                'lulus': False,
                'status': 'Tidak sesuai',
                'detail': err_msg if no == 5 else 'Tidak dapat diperiksa karena error',
            }
            for no, nama in [
                (1, 'Tidak melewati jalur diblokir'),
                (2, 'Mencapai tujuan'),
                (3, 'A* paling ringan'),
                (4, 'A* tidak lebih berat dari BFS'),
                (5, 'Tanpa error'),
            ]
        ]
        daftar_manual = [
            f"{POS_DATA[u].nama_pos if u in POS_DATA else u} ({u}) <-> "
            f"{POS_DATA[v].nama_pos if v in POS_DATA else v} ({v}): MANUAL"
            for pair in manual_closed
            for u, v in [sorted(pair)]
        ]
        return dict(
            jam=jam,
            skenario=skenario,
            start=start,
            goal=goal,
            mode=mode,
            jalur_diblokir=len(manual_closed),
            daftar_jalur_diblokir=daftar_manual,
            beban_astar=None,
            langkah_astar=None,
            jalur_astar=[],
            beban_bfs=None,
            langkah_bfs=None,
            jalur_bfs=[],
            lebih_ringan=None,
            cek=cek,
            hasil='Tidak sesuai',
            catatan=err_msg,
            waktu_proses_ms=waktu_proses_ms,
        )


def format_nilai_kasus(res: dict) -> dict[str, str]:
    """Menyusun tampilan teks nilai tabel & file agar konsisten."""
    start_id = res['start']
    goal_id = res['goal']
    dari_nama = POS_DATA[start_id].nama_pos if start_id in POS_DATA else start_id
    ke_nama = POS_DATA[goal_id].nama_pos if goal_id in POS_DATA else goal_id
    return dict(
        jam=res['jam'],
        cuaca=WEATHER_LABELS.get(res['skenario'], str(res['skenario']).title()),
        dari_ke=f'{dari_nama} → {ke_nama}',
        mode=MODE_LABELS.get(res['mode'], str(res['mode'])),
        jalur_diblokir=str(res['jalur_diblokir']),
        beban_astar='-' if res['beban_astar'] is None else f"{res['beban_astar']:.1f}",
        beban_bfs='-' if res['beban_bfs'] is None else f"{res['beban_bfs']:.1f}",
        lebih_ringan='-' if res['lebih_ringan'] is None else f"{res['lebih_ringan']:.1f}%",
        hasil=res['hasil'],
        catatan=res['catatan'] or '',
        waktu_proses=format_waktu_proses(res['waktu_proses_ms']),
    )


def nomor_pengujian_berikutnya(folder: Path = PENGUJIAN_DIR) -> int:
    """Mengembalikan nomor urut berikutnya (tertinggi + 1) tanpa mengisi celah."""
    if not folder.exists():
        return 1
    max_no = 0
    for item in folder.iterdir():
        if item.is_file():
            m = _FILE_PATTERN.match(item.name)
            if m:
                max_no = max(max_no, int(m.group(1)))
    return max_no + 1


def simpan_hasil_pengujian(res: dict, folder: Path = PENGUJIAN_DIR) -> tuple[int, Path]:
    """Menyimpan hasil satu pengujian ke pengujian/pengujian N.txt dalam teks biasa UTF-8."""
    folder.mkdir(parents=True, exist_ok=True)
    no = nomor_pengujian_berikutnya(folder)
    path = folder / f'pengujian {no}.txt'
    fmt = format_nilai_kasus(res)

    rute_a = ' → '.join(res['jalur_astar']) if res['jalur_astar'] else 'Tidak ada rute'
    rute_b = ' → '.join(res['jalur_bfs']) if res['jalur_bfs'] else 'Tidak ada rute'

    lines = [
        f'Pengujian {no}',
        f'No              : {no}',
        f"Jam             : {fmt['jam']}",
        f"Cuaca           : {fmt['cuaca']}",
        f"Dari → Ke       : {fmt['dari_ke']} ({res['start']} → {res['goal']})",
        f"Mode            : {fmt['mode']}",
        f"Jalur diblokir  : {fmt['jalur_diblokir']}",
        f"Beban rute A*   : {fmt['beban_astar']}",
        f"Beban rute BFS  : {fmt['beban_bfs']}",
        f"Lebih ringan    : {fmt['lebih_ringan']}",
        f"Hasil           : {fmt['hasil']}",
        f"Catatan         : {fmt['catatan'] or '-'}",
        f"Waktu proses    : {fmt['waktu_proses']}",
        '',
        f'Jalur A*        : {rute_a}',
        f'Jalur BFS       : {rute_b}',
        '',
        'Daftar jalur diblokir:',
    ]
    if res['daftar_jalur_diblokir']:
        lines.extend(f'- {item}' for item in res['daftar_jalur_diblokir'])
    else:
        lines.append('- Tidak ada jalur yang diblokir.')

    lines.extend(['', 'Pemeriksaan:'])
    for c in res['cek']:
        lines.append(f"{c['no']}. {c['nama']}: {c['status']} ({c['detail']})")

    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return no, path
