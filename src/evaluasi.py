"""Evaluasi kebenaran dan waktu pencarian sesuai catatan kuliah Evaluasi Algoritma."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from math import inf, isclose
import platform
from statistics import mean, median, stdev
from time import get_clock_info, perf_counter_ns

from .knowledge_base import EDGES, SCENARIOS
from .pengujian import PENGUJIAN_DIR, _dijkstra_shortest, evaluasi_kasus
from .reasoning_engine import build_safe_graph
from .search_agent import astar, bfs


def statistik_waktu(samples_ns):
    """Statistik memakai nilai asli; hanya modus dikelompokkan ke 0,001 ms."""
    if len(samples_ns) < 2 or any(value < 0 for value in samples_ns):
        raise ValueError('Perlu minimal dua durasi nonnegatif')
    values = [value / 1_000_000 for value in samples_ns]
    frequencies = Counter(round(value, 3) for value in values)
    highest = max(frequencies.values())
    average, deviation = mean(values), stdev(values)
    return dict(
        jumlah=len(values), mean_ms=average, median_ms=median(values),
        modus_ms=sorted(value for value, freq in frequencies.items() if freq == highest)
        if highest > 1 else [],
        frekuensi_modus=highest, pembulatan_modus_ms=0.001,
        standar_deviasi_sampel_ms=deviation,
        variasi_relatif_persen=deviation / average * 100 if average else None,
        minimum_ms=min(values), maksimum_ms=max(values),
    )


def _hasil_sesuai(graph, result, start, goal, acuan, berbobot=True):
    """Periksa rute dan nilainya, termasuk kasus tujuan tidak terjangkau."""
    if acuan == inf:
        return (not result['found'] and result['path'] == []
                and result['cost'] is None and result['steps'] is None)
    path = result['path']
    if not result['found'] or not path or path[0] != start or path[-1] != goal:
        return False
    total = 0.0
    for u, v in zip(path, path[1:]):
        weight = dict(graph.get(u, [])).get(v)
        if weight is None:
            return False
        total += weight
    if result['cost'] is None or not isclose(result['cost'], total, rel_tol=0, abs_tol=1e-4):
        return False
    if result['steps'] != len(path) - 1:
        return False
    value = result['cost'] if berbobot else result['steps']
    return isclose(value, acuan, rel_tol=0, abs_tol=1e-4)


def evaluasi_waktu(skenario='ekstrem', start='P01', goal='P08', pengulangan=20):
    if pengulangan < 20:
        raise ValueError('Evaluasi waktu membutuhkan minimal 20 pengulangan')
    rain, fog = SCENARIOS[skenario]
    graph, _ = build_safe_graph(rain, fog)
    # Seluruh acuan dihitung sebelum timer pencarian dinyalakan.
    acuan_biaya = _dijkstra_shortest(graph, start, goal)
    unit_graph = {u: [(v, 1.0) for v, _ in neighbors] for u, neighbors in graph.items()}
    acuan_langkah = _dijkstra_shortest(unit_graph, start, goal)
    algorithms = {'astar': astar, 'bfs': bfs}
    for _ in range(5):
        for search in algorithms.values():
            search(graph, start, goal)
    rows = []
    for index in range(pengulangan):
        row = {'percobaan': index + 1}
        # Bergantian untuk mengurangi pengaruh urutan A* lalu BFS terus-menerus.
        order = ['astar', 'bfs'] if index % 2 == 0 else ['bfs', 'astar']
        for name in order:
            search = algorithms[name]
            before = perf_counter_ns()
            result = search(graph, start, goal)
            duration = perf_counter_ns() - before
            sesuai = _hasil_sesuai(
                graph, result, start, goal,
                acuan_biaya if name == 'astar' else acuan_langkah,
                berbobot=name == 'astar',
            )
            row[name] = dict(waktu_ns=duration, biaya=result['cost'],
                             langkah=result['steps'], rute=result['path'], sesuai=sesuai)
        rows.append(row)
    return dict(
        skenario=skenario, start=start, goal=goal, penutupan_manual=[],
        pengulangan_per_algoritma=pengulangan, pemanasan_per_algoritma=5,
        resolusi_timer_detik=get_clock_info('perf_counter').resolution,
        percobaan=rows,
        statistik={name: statistik_waktu([row[name]['waktu_ns'] for row in rows])
                   for name in algorithms},
        semua_sesuai=all(row[name]['sesuai'] for row in rows for name in algorithms),
    )


def evaluasi_kebenaran():
    isolated = [(edge.u, edge.v) for edge in EDGES if 'P01' in (edge.u, edge.v)]
    cases = [
        ('Puncak ke Tretes', 'P01', 'P08', []),
        ('Puncak ke Purwosari', 'P01', 'P11', []),
        ('Rute balik dengan penutupan manual', 'P08', 'P01', [('P05', 'P07')]),
        ('Pos awal terisolasi', 'P01', 'P08', isolated),
        ('Pos awal sama dengan tujuan', 'P03', 'P03', []),
    ]
    rows = []
    for weather, (rain, fog) in SCENARIOS.items():
        for label, start, goal, closed in cases:
            result = evaluasi_kasus(start, goal, weather, closed)
            graph, _ = build_safe_graph(rain, fog, closed)
            cost = _dijkstra_shortest(graph, start, goal)
            unit_graph = {u: [(v, 1.0) for v, _ in neighbors] for u, neighbors in graph.items()}
            steps = _dijkstra_shortest(unit_graph, start, goal)
            a, b = {}, {}
            for target, name in [(a, 'astar'), (b, 'bfs')]:
                target.update(found=bool(result[f'jalur_{name}']), path=result[f'jalur_{name}'],
                              cost=result[f'beban_{name}'], steps=result[f'langkah_{name}'])
            rows.append(dict(
                no=len(rows) + 1, kasus=label, skenario=weather, start=start, goal=goal,
                penutupan_manual=closed, terjangkau=cost != inf,
                acuan_biaya=None if cost == inf else cost,
                acuan_langkah=None if steps == inf else steps,
                astar_sesuai=_hasil_sesuai(graph, a, start, goal, cost),
                bfs_sesuai=_hasil_sesuai(graph, b, start, goal, steps, berbobot=False),
                evaluasi=result,
            ))
    reachable = [row for row in rows if row['terjangkau']]
    correct = sum(row['astar_sesuai'] and row['bfs_sesuai']
                  and row['evaluasi']['hasil'] == 'Sesuai' for row in rows)
    return dict(
        jumlah=len(rows), sesuai=correct, gagal=len(rows) - correct,
        rr_sistem_persen=correct / len(rows) * 100,
        astar_sesuai=sum(row['astar_sesuai'] for row in rows),
        bfs_sesuai=sum(row['bfs_sesuai'] for row in rows),
        jumlah_terjangkau=len(reachable),
        astar_optimal_terjangkau=sum(row['astar_sesuai'] for row in reachable),
        jumlah_tidak_terjangkau=len(rows) - len(reachable), kasus=rows,
    )


def format_laporan(report):
    waktu, benar = report['waktu'], report['kebenaran']
    lines = [
        'EVALUASI ALGORITMA MOUNTAIN SAR EVACUATION AI',
        f"Waktu: {report['dibuat_pada']}",
        f"Lingkungan: Python {report['python']}; {report['platform']}",
        '', '1. METODE DAN ACUAN CATATAN KULIAH',
        'Halaman 3-5: mean, median, modus, standar deviasi, pengulangan input tetap.',
        'Halaman 5-7 dan 13: recognition rate (RR) serta waktu untuk proyek rute.',
        'Halaman 9 dan 13: similarity digunakan sesuai jenis proyek; tidak wajib untuk rute.',
        'Objektif A*: minimum bobot evakuasi = jarak + beban medan + penalti kabut.',
        'Objektif BFS: minimum jumlah segmen. Haversine adalah heuristic A*.',
        'Acuan biaya: Dijkstra; acuan langkah: Dijkstra pada graf berbobot satu.',
        '', '2. EVALUASI INTERNAL: INPUT TETAP',
        f"Cuaca={waktu['skenario']}; awal={waktu['start']}; tujuan={waktu['goal']}; manual=tidak ada.",
        f"Pengulangan tercatat: {waktu['pengulangan_per_algoritma']} per algoritma.",
        'Pemanasan: 5 kali per algoritma, dikecualikan dari sampel statistik.',
        'Graf yang sama dipakai ulang; urutan A*/BFS bergantian setiap percobaan.',
        'Timer perf_counter_ns hanya meliputi pemanggilan fungsi pencarian.',
        'Termasuk: heuristic, antrean, penelusuran, rekonstruksi rute dan trace fungsi.',
        'Di luar timer: impor, dataset, graf/Forward Chaining, Dijkstra, validasi, GUI dan file.',
        f"Resolusi timer: {waktu['resolusi_timer_detik']:.9g} detik.",
        '', 'Ke | A* (ms) | BFS (ms) | Biaya A* | Biaya BFS | Valid A*/BFS',
    ]
    for row in waktu['percobaan']:
        a, b = row['astar'], row['bfs']
        lines.append(f"{row['percobaan']:02d} | {a['waktu_ns']/1e6:.6f} | {b['waktu_ns']/1e6:.6f}"
                     f" | {a['biaya']} | {b['biaya']} | {a['sesuai']}/{b['sesuai']}")
    lines.extend(['', '3. STATISTIK WAKTU (ms)'])
    for name, stats in waktu['statistik'].items():
        modes = ', '.join(f'{value:.3f}' for value in stats['modus_ms']) or 'Tidak ada modus berulang'
        variation = stats['variasi_relatif_persen']
        cv = f'{variation:.2f}%' if variation is not None else 'Tidak terdefinisi (mean nol)'
        lines.extend([
            f"{name.upper()}: n={stats['jumlah']}; mean={stats['mean_ms']:.6f}; "
            f"median={stats['median_ms']:.6f}; modus={modes}",
            f"  SD sampel={stats['standar_deviasi_sampel_ms']:.6f}; "
            f"min={stats['minimum_ms']:.6f}; max={stats['maksimum_ms']:.6f}; SD/mean={cv}",
            f"  Modus: pembulatan 0,001 ms; frekuensi tertinggi={stats['frekuensi_modus']}.",
            f"  Selisih mean-median={abs(stats['mean_ms']-stats['median_ms']):.6f} ms.",
        ])
    lines.extend([
        'Mean/median/SD dihitung dari durasi asli; SD menggunakan pembagi n-1.',
        'Modus dapat lebih dari satu; pembulatan modus tidak memengaruhi statistik lainnya.',
        '', '4. KEBENARAN: 20 VARIASI KASUS (4 CUACA x 5 KASUS)',
        'Ke | Cuaca | Kasus | Awal->Tujuan | Biaya A*/BFS | Sesuai A*/BFS',
    ])
    for row in benar['kasus']:
        ev = row['evaluasi']
        lines.append(f"{row['no']:02d} | {row['skenario']} | {row['kasus']} | "
                     f"{row['start']}->{row['goal']} | {ev['beban_astar']}/{ev['beban_bfs']} | "
                     f"{row['astar_sesuai']}/{row['bfs_sesuai']}")
    lines.extend([
        '', f"RR sistem = {benar['sesuai']}/{benar['jumlah']} x 100% = {benar['rr_sistem_persen']:.2f}%.",
        f"Sesuai={benar['sesuai']}; gagal={benar['gagal']}.",
        f"A* sesuai acuan biaya/status: {benar['astar_sesuai']}/{benar['jumlah']}.",
        f"BFS sesuai acuan langkah/status: {benar['bfs_sesuai']}/{benar['jumlah']}.",
        f"Optimalitas biaya A* pada kasus terjangkau: "
        f"{benar['astar_optimal_terjangkau']}/{benar['jumlah_terjangkau']}.",
        f"Kasus tidak terjangkau: {benar['jumlah_tidak_terjangkau']}; jawaban benar adalah tidak ada rute.",
        'Kasus awal=tujuan masuk kasus terjangkau dengan biaya dan langkah nol.',
        'Biaya None berarti tidak ada rute; semua rincian acuan dan pemeriksaan ada di JSON.',
        '', '5. PEMBAHASAN DAN BATAS KESIMPULAN',
        'RR mengukur kesesuaian hasil terhadap acuan pada graf dan kasus yang diuji.',
        'BFS dinilai berdasarkan jumlah segmen; biaya BFS dapat lebih besar dari biaya A*.',
        'Penghematan biaya A* terhadap BFS merupakan perbandingan biaya evakuasi.',
        'Haversine dan persentase penghematan tersebut tidak dilaporkan sebagai similarity score.',
    ])
    for name, stats in waktu['statistik'].items():
        cv = stats['variasi_relatif_persen']
        if cv is not None:
            lines.append(f"{name.upper()}: simpangan waktu {cv:.2f}% dari mean; "
                         f"rentang {stats['minimum_ms']:.6f}-{stats['maksimum_ms']:.6f} ms.")
        slowest = max(waktu['percobaan'], key=lambda row: row[name]['waktu_ns'])
        lines.append(f"  Waktu maksimum terjadi pada percobaan {slowest['percobaan']}; "
                     'semua sampel tetap masuk perhitungan.')
        if cv is not None and cv >= 100:
            lines.append('  SD setara atau melebihi mean: waktu sesi ini menyebar lebar; '
                         'kestabilan waktu belum terbukti pada sesi ini.')
    lines.extend([
        'Variasi relatif lebih kecil menunjukkan konsistensi lebih tinggi pada pengukuran ini.',
        'Catatan kuliah tidak menetapkan ambang numerik stabil; tidak digunakan label lulus dari SD.',
        'Durasi sangat singkat dipengaruhi penjadwalan OS, cache, dan beban komputer.',
        'Kesimpulan hanya untuk sesi, perangkat, dataset, dan konfigurasi ini.',
        'Hasil simulasi ini tidak memvalidasi kondisi lapangan, tampilan peta atau interaksi GUI.',
        '', '6. BAHAN PRESENTASI',
        'Jelaskan tujuan: minimum bobot evakuasi; terangkan Forward Chaining, A*, dan BFS.',
        'Tunjukkan 20 variasi kasus dan RR, termasuk penanganan tidak ada rute.',
        'Tunjukkan 20 pengulangan input tetap, 3M, SD dan perbandingan SD dengan mean.',
        'Gunakan hasil terukur di atas; bahas variasi dan batas kesimpulannya.',
        '', f"Seluruh pemeriksaan kebenaran sesuai: {report['semua_sesuai']}",
    ])
    return '\n'.join(lines) + '\n'


def jalankan_evaluasi(skenario='ekstrem', start='P01', goal='P08'):
    dibuat = datetime.now(timezone(timedelta(hours=7)))
    waktu = evaluasi_waktu(skenario, start, goal)
    benar = evaluasi_kebenaran()
    report = dict(
        dibuat_pada=dibuat.isoformat(), python=platform.python_version(),
        platform=platform.platform(), waktu=waktu, kebenaran=benar,
        semua_sesuai=waktu['semua_sesuai'] and benar['gagal'] == 0,
    )
    folder = PENGUJIAN_DIR / f'evaluasi_{dibuat:%Y%m%d_%H%M%S_%f}'
    folder.mkdir(parents=True, exist_ok=False)
    (folder / 'hasil.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    (folder / 'laporan.txt').write_text(format_laporan(report), encoding='utf-8')
    return report, folder
