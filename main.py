"""Jalankan `python main.py` untuk dashboard Google Maps POV, atau `--cli` untuk terminal."""
import argparse
import json
from pathlib import Path

from src.knowledge_base import (
    DEFAULT_GOAL,
    DEFAULT_START,
    MOUNTAIN_NAME,
    NODES,
    POS_DATA,
    SCENARIOS,
)
from src.simulation import simulate


def main():
    parser = argparse.ArgumentParser(
        description=f'Simulasi Agen Evakuasi Pendaki {MOUNTAIN_NAME}: Forward Chaining + A* vs BFS'
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--cli', action='store_true', help='Mode terminal tanpa GUI')
    mode.add_argument('--evaluasi', action='store_true',
                      help='20 pengulangan A*/BFS, statistik waktu dan RR; simpan laporan di pengujian/')
    parser.add_argument('--scenario', choices=SCENARIOS, default='ekstrem')
    parser.add_argument('--start', choices=NODES, default=DEFAULT_START)
    parser.add_argument('--goal', choices=NODES, default=DEFAULT_GOAL)
    parser.add_argument('--output', type=Path, help='Simpan hasil CLI sebagai JSON')
    args = parser.parse_args()

    if args.evaluasi:
        if args.output:
            parser.error('--output digunakan untuk hasil --cli; laporan --evaluasi tersimpan di pengujian/')
        from src.evaluasi import jalankan_evaluasi

        report, folder = jalankan_evaluasi(args.scenario, args.start, args.goal)
        print(f"Evaluasi waktu: {report['waktu']['pengulangan_per_algoritma']} kali per algoritma")
        benar = report['kebenaran']
        print(f"RR sistem: {benar['sesuai']}/{benar['jumlah']} = {benar['rr_sistem_persen']:.2f}%")
        print(f'Laporan: {folder / "laporan.txt"}')
        print(f'Data lengkap: {folder / "hasil.json"}')
        if not report['semua_sesuai']:
            parser.exit(1, 'Ada pemeriksaan yang tidak sesuai; periksa laporan.\n')
        return

    if not args.cli:
        try:
            from src.visualizer import launch

            launch()
        except (ImportError, RuntimeError) as e:
            parser.exit(1, f'GUI tidak tersedia: {e}\nGunakan python main.py --cli\n')
        except Exception as e:
            # TclError biasanya muncul pada mesin tanpa display.
            if e.__class__.__name__ != 'TclError':
                raise
            parser.exit(1, f'Display/Tkinter tidak tersedia: {e}\nGunakan python main.py --cli\n')
        return

    result = simulate(args.scenario, args.start, args.goal)
    print(f"STUDI KASUS : {result['mountain']}")
    print(
        f"SKENARIO    : {args.scenario.upper()} | "
        f"{args.start} ({POS_DATA[args.start].nama_pos}) -> "
        f"{args.goal} ({POS_DATA[args.goal].nama_pos})"
    )
    print('-' * 72)
    for name, key in [('A* ', 'astar'), ('BFS', 'bfs')]:
        r = result[key]
        path_str = ' -> '.join(r['path']) if r['found'] else 'TIDAK ADA RUTE'
        print(
            f"{name}: {path_str} | cost={r['cost']} | langkah={r['steps']} | ekspansi={r['expanded']}"
        )
    a, b = result['astar'], result['bfs']
    if a['found'] and b['found'] and b['cost']:
        saving = (b['cost'] - a['cost']) / b['cost'] * 100.0
        print(f'Penghematan cost A* dibanding BFS: {saving:.1f}%')
    print('-' * 72)
    for e in result['edges']:
        status = 'DITUTUP' if e['blocked'] else 'TERBUKA'
        print(f"\n[{e['id']}] {e['u']} ({e['u_name']}) <-> {e['v']} ({e['v_name']}): {status}, cost={e['cost']:g}")
        for line in e['trace'] or ['Tidak ada aturan bahaya yang terpenuhi.']:
            print('  ', line)
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\nTersimpan: {args.output}')


if __name__ == '__main__':
    main()
