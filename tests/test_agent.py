from pathlib import Path
from math import inf
import tempfile
import unittest

from src.knowledge_base import (
    DEFAULT_GOAL,
    DEFAULT_START,
    EDGE_GEOMETRIES,
    EDGES,
    GEOMETRI_GEOJSON_PATH,
    JALUR_CSV_PATH,
    NODES,
    POS_CSV_PATH,
    POS_DATA,
    SCENARIOS,
    get_edge_points,
    haversine_km,
    heuristic,
)
from src.pengujian import (
    evaluasi_kasus,
    format_waktu_proses,
    nomor_pengujian_berikutnya,
    simpan_hasil_pengujian,
)
from src.reasoning_engine import build_safe_graph, infer
from src.search_agent import astar, bfs


class AgentTests(unittest.TestCase):
    def test_dataset_csv_loaded(self):
        self.assertTrue(POS_CSV_PATH.exists())
        self.assertTrue(JALUR_CSV_PATH.exists())
        self.assertTrue(GEOMETRI_GEOJSON_PATH.exists())
        self.assertEqual(len(POS_DATA), 11)
        self.assertEqual(len(EDGES), 20)
        self.assertEqual(len(EDGE_GEOMETRIES), 20)
        self.assertEqual(POS_DATA['P01'].nama_pos, 'Puncak Arjuno (Ogal-Agil)')
        self.assertEqual(POS_DATA['P01'].elevasi_mdpl, 3339)
        self.assertEqual(POS_DATA['P01'].status_verifikasi, 'terverifikasi')
        self.assertEqual(POS_DATA['P04'].status_verifikasi, 'belum_terverifikasi')
        self.assertEqual(POS_DATA['P08'].nama_pos, 'Basecamp Tretes')
        self.assertEqual(POS_DATA['P11'].nama_pos, 'Basecamp Purwosari')
        for e in EDGES:
            pts = get_edge_points(e.u, e.v)
            self.assertGreaterEqual(len(pts), 2)
            self.assertAlmostEqual(pts[0][0], POS_DATA[e.u].latitude, places=5)
            self.assertAlmostEqual(pts[0][1], POS_DATA[e.u].longitude, places=5)
            self.assertAlmostEqual(pts[-1][0], POS_DATA[e.v].latitude, places=5)
            self.assertAlmostEqual(pts[-1][1], POS_DATA[e.v].longitude, places=5)
            rev_pts = get_edge_points(e.v, e.u)
            self.assertEqual(rev_pts, list(reversed(pts)))

    def test_tc01_rain_closes_steep_and_river(self):
        _, reports = build_safe_graph(rain=True, fog=False)
        blocked = {(e['u'], e['v']) for e in reports if e['blocked']}
        self.assertEqual(
            blocked,
            {('P01', 'P03'), ('P05', 'P06'), ('P06', 'P07'), ('P06', 'P08'), ('P01', 'P09')},
        )
        facts, trace, penalty = infer({'hujan_lebat', 'medan_curam'})
        self.assertIn('risiko_longsor', facts)
        self.assertIn('JALUR_DITUTUP', facts)
        self.assertTrue(any('R1' in line for line in trace))
        self.assertTrue(any('R4' in line for line in trace))
        self.assertEqual(penalty, 0.0)
        ev = evaluasi_kasus(DEFAULT_START, DEFAULT_GOAL, 'hujan', ())
        self.assertEqual(ev['hasil'], 'Sesuai', msg=ev['catatan'])
        self.assertEqual(ev['jalur_diblokir'], 5)
        self.assertEqual(len(ev['daftar_jalur_diblokir']), 5)
        self.assertGreater(ev['waktu_proses_ms'], 0.0)

    def test_tc02_clear_arjuno_to_tretes(self):
        ev = evaluasi_kasus(DEFAULT_START, DEFAULT_GOAL, 'cerah', ())
        self.assertEqual(ev['hasil'], 'Sesuai', msg=ev['catatan'])
        self.assertEqual(ev['catatan'], '')
        self.assertEqual(ev['jalur_diblokir'], 0)
        self.assertEqual(ev['daftar_jalur_diblokir'], [])
        self.assertEqual(ev['jalur_astar'], ['P01', 'P03', 'P05', 'P06', 'P07', 'P08'])
        self.assertAlmostEqual(ev['beban_astar'], 11.41, places=4)
        self.assertEqual(ev['jalur_bfs'], ['P01', 'P04', 'P08'])
        self.assertAlmostEqual(ev['beban_bfs'], 21.7, places=4)

    def test_tc03_extreme_arjuno_to_tretes(self):
        ev = evaluasi_kasus(DEFAULT_START, DEFAULT_GOAL, 'ekstrem', ())
        self.assertEqual(ev['hasil'], 'Sesuai', msg=ev['catatan'])
        self.assertEqual(ev['jalur_diblokir'], 9)
        self.assertEqual(ev['jalur_astar'], ['P01', 'P02', 'P03', 'P05', 'P07', 'P08'])
        self.assertAlmostEqual(ev['beban_astar'], 19.33, places=4)
        self.assertEqual(ev['langkah_astar'], 5)
        self.assertEqual(ev['jalur_bfs'], ['P01', 'P04', 'P08'])
        self.assertAlmostEqual(ev['beban_bfs'], 23.7, places=4)
        self.assertEqual(ev['langkah_bfs'], 2)
        self.assertLess(ev['beban_astar'], ev['beban_bfs'])

    def test_tc04_evacuation_to_purwosari(self):
        ev_clear = evaluasi_kasus('P01', 'P11', 'cerah', ())
        self.assertEqual(ev_clear['hasil'], 'Sesuai', msg=ev_clear['catatan'])
        self.assertEqual(ev_clear['jalur_astar'], ['P01', 'P09', 'P10', 'P11'])
        self.assertAlmostEqual(ev_clear['beban_astar'], 15.8, places=4)

        ev_extreme = evaluasi_kasus('P01', 'P11', 'ekstrem', ())
        self.assertEqual(ev_extreme['hasil'], 'Sesuai', msg=ev_extreme['catatan'])
        self.assertEqual(ev_extreme['jalur_astar'], ['P01', 'P02', 'P09', 'P10', 'P11'])
        self.assertAlmostEqual(ev_extreme['beban_astar'], 22.86, places=4)

    def test_fog_negation_stratified(self):
        facts, _, penalty = infer({'kabut_tebal', 'tepi_jurang'})
        self.assertIn('risiko_tersesat_jatuh', facts)
        self.assertIn('JALUR_DITUTUP', facts)
        self.assertNotIn('PENALTI_KECEPATAN', facts)
        self.assertEqual(penalty, 0.0)
        self.assertEqual(infer({'kabut_tebal'})[2], 1.0)
        ev = evaluasi_kasus('P01', 'P08', 'kabut', ())
        self.assertEqual(ev['hasil'], 'Sesuai', msg=ev['catatan'])

    def test_isolated_start_and_identity(self):
        closures = {frozenset((e.u, e.v)) for e in EDGES if 'P01' in (e.u, e.v)}
        ev_iso = evaluasi_kasus('P01', 'P08', 'ekstrem', closures)
        self.assertEqual(ev_iso['hasil'], 'Sesuai', msg=ev_iso['catatan'])
        self.assertIsNone(ev_iso['beban_astar'])
        self.assertIsNone(ev_iso['beban_bfs'])
        self.assertEqual(ev_iso['jalur_astar'], [])
        self.assertEqual(ev_iso['jalur_bfs'], [])
        self.assertTrue(all(c['lulus'] for c in ev_iso['cek']))

        ev_id = evaluasi_kasus('P01', 'P01', 'ekstrem', ())
        self.assertEqual(ev_id['hasil'], 'Sesuai', msg=ev_id['catatan'])
        self.assertEqual(ev_id['jalur_astar'], ['P01'])
        self.assertEqual(ev_id['beban_astar'], 0.0)

    def test_all_pairs_against_floyd_warshall(self):
        """Oracle jarak terpendek independen di seluruh 11x11 pos, 4 cuaca, & tutup manual."""
        for rain, fog in SCENARIOS.values():
            for closures in [set(), {frozenset(('P05', 'P07'))}]:
                graph, reports = build_safe_graph(rain, fog, closures)
                dist = {(u, v): (0.0 if u == v else inf) for u in NODES for v in NODES}
                for u, neighbors in graph.items():
                    for v, w in neighbors:
                        dist[u, v] = min(dist[u, v], w)
                for k in NODES:
                    for u in NODES:
                        for v in NODES:
                            if dist[u, k] + dist[k, v] < dist[u, v]:
                                dist[u, v] = dist[u, k] + dist[k, v]
                for start in NODES:
                    for goal in NODES:
                        a = astar(graph, start, goal)
                        b = bfs(graph, start, goal)
                        if dist[start, goal] == inf:
                            self.assertFalse(a['found'])
                            self.assertIsNone(a['cost'])
                        else:
                            self.assertTrue(a['found'])
                            self.assertAlmostEqual(a['cost'], dist[start, goal], places=4)
                        self.assertLessEqual(heuristic(start, goal), dist[start, goal] + 1e-9)
                        if a['found']:
                            self.assertLessEqual(a['cost'], b['cost'] + 1e-9)
                            for u, v in zip(a['path'], a['path'][1:]):
                                edge = next(e for e in reports if {e['u'], e['v']} == {u, v})
                                self.assertFalse(edge['blocked'])
                        for v, w in graph[start]:
                            self.assertLessEqual(heuristic(start, goal), w + heuristic(v, goal) + 1e-9)

    def test_haversine_heuristic_admissibility_per_edge(self):
        for e in EDGES:
            pu, pv = POS_DATA[e.u], POS_DATA[e.v]
            straight_km = haversine_km(pu.latitude, pu.longitude, pv.latitude, pv.longitude)
            self.assertGreaterEqual(e.distance, straight_km)
            self.assertGreaterEqual(e.distance + e.terrain_cost, straight_km)

    def test_invalid_node(self):
        with self.assertRaises(ValueError):
            astar({'P01': []}, 'invalid', 'P01')
        ev_bad_scen = evaluasi_kasus('P01', 'P08', 'tidak_valid', ())
        self.assertEqual(ev_bad_scen['hasil'], 'Tidak sesuai')
        self.assertTrue(ev_bad_scen['catatan'])
        self.assertFalse(ev_bad_scen['cek'][4]['lulus'])

        ev_bad_pos = evaluasi_kasus('P99', 'P08', 'cerah', ())
        self.assertEqual(ev_bad_pos['hasil'], 'Tidak sesuai')
        self.assertTrue(ev_bad_pos['catatan'])

    def test_simpan_hasil_pengujian_sequence_and_format(self):
        self.assertEqual(format_waktu_proses(1234.0), '1.2 s')
        self.assertEqual(format_waktu_proses(12.34), '12.3 ms')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'pengujian'
            self.assertEqual(nomor_pengujian_berikutnya(folder), 1)
            res = evaluasi_kasus('P01', 'P08', 'hujan', ())
            n1, p1 = simpan_hasil_pengujian(res, folder=folder)
            self.assertEqual(n1, 1)
            self.assertEqual(p1.name, 'pengujian 1.txt')
            txt = p1.read_text(encoding='utf-8')
            self.assertIn('Cuaca           : Hujan', txt)
            self.assertIn('Dari → Ke       : Puncak Arjuno (Ogal-Agil) → Basecamp Tretes', txt)
            self.assertIn('Hasil           : Sesuai', txt)
            self.assertIn('Waktu proses    :', txt)
            self.assertNotIn('|---', txt)

            # Simulasi celah nomor: buat file 2 dan 5 -> berikutnya harus 6, bukan 3 atau 4
            (folder / 'pengujian 2.txt').write_text('dummy', encoding='utf-8')
            (folder / 'pengujian 5.txt').write_text('dummy', encoding='utf-8')
            n6, p6 = simpan_hasil_pengujian(res, folder=folder)
            self.assertEqual(n6, 6)
            self.assertEqual(p6.name, 'pengujian 6.txt')
            self.assertFalse((folder / 'pengujian 3.txt').exists())
            self.assertFalse((folder / 'pengujian 4.txt').exists())


if __name__ == '__main__':
    unittest.main()
