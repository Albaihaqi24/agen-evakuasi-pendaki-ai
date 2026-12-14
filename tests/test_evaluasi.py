import json
from math import inf, sqrt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src import evaluasi


class EvaluasiTests(unittest.TestCase):
    def test_statistics_use_raw_samples_and_sample_sd(self):
        stats = evaluasi.statistik_waktu([1_000_000, 2_000_000, 2_000_000, 3_000_000])
        self.assertEqual(stats['mean_ms'], 2.0)
        self.assertEqual(stats['median_ms'], 2.0)
        self.assertEqual(stats['modus_ms'], [2.0])
        self.assertAlmostEqual(stats['standar_deviasi_sampel_ms'], sqrt(2 / 3))
        # Pembulatan modus tidak boleh mengubah statistik durasi yang lebih kecil.
        tiny = evaluasi.statistik_waktu([1_100, 1_200])
        self.assertEqual(tiny['modus_ms'], [0.001])
        self.assertAlmostEqual(tiny['mean_ms'], 0.00115)
        self.assertGreater(tiny['standar_deviasi_sampel_ms'], 0)

    def test_modes_handle_ties_unique_and_zero_durations(self):
        tied = evaluasi.statistik_waktu([1_000_000, 1_000_000, 2_000_000, 2_000_000])
        self.assertEqual(tied['modus_ms'], [1.0, 2.0])
        self.assertEqual(evaluasi.statistik_waktu([1_000_000, 2_000_000])['modus_ms'], [])
        self.assertIsNone(evaluasi.statistik_waktu([0, 0])['variasi_relatif_persen'])
        for invalid in [[], [1], [1, -1]]:
            with self.assertRaises(ValueError):
                evaluasi.statistik_waktu(invalid)

    def test_validation_rejects_wrong_cost_or_route(self):
        graph = {'A': [('B', 2.0)], 'B': [('A', 2.0)]}
        result = dict(found=True, path=['A', 'B'], cost=2.0, steps=1)
        self.assertTrue(evaluasi._hasil_sesuai(graph, result, 'A', 'B', 2.0))
        self.assertTrue(evaluasi._hasil_sesuai(graph, result, 'A', 'B', 1, berbobot=False))
        self.assertFalse(evaluasi._hasil_sesuai(graph, {**result, 'cost': 1}, 'A', 'B', 2))
        self.assertFalse(evaluasi._hasil_sesuai(graph, {**result, 'path': ['A', 'C', 'B']}, 'A', 'B', 2))
        missing = dict(found=False, path=[], cost=None, steps=None)
        self.assertTrue(evaluasi._hasil_sesuai(graph, missing, 'A', 'B', inf))
        self.assertFalse(evaluasi._hasil_sesuai(graph, result, 'A', 'B', inf))

    def test_twenty_samples_exclude_warmup_and_oracle(self):
        with patch.object(evaluasi, 'perf_counter_ns', side_effect=range(0, 80_000, 1000)) as timer, \
                patch.object(evaluasi, 'astar', wraps=evaluasi.astar) as a, \
                patch.object(evaluasi, 'bfs', wraps=evaluasi.bfs) as b, \
                patch.object(evaluasi, 'build_safe_graph', wraps=evaluasi.build_safe_graph) as build:
            def oracle(*args):
                self.assertEqual(timer.call_count, 0, 'Oracle harus selesai sebelum pengukuran')
                return original_oracle(*args)

            original_oracle = evaluasi._dijkstra_shortest
            with patch.object(evaluasi, '_dijkstra_shortest', side_effect=oracle):
                result = evaluasi.evaluasi_waktu()
            self.assertEqual(timer.call_count, 80)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(a.call_count, 25)
            self.assertEqual(b.call_count, 25)
        self.assertEqual(len(result['percobaan']), 20)
        self.assertTrue(result['semua_sesuai'])
        self.assertEqual(result['statistik']['astar']['mean_ms'], 0.001)
        self.assertEqual(result['statistik']['bfs']['mean_ms'], 0.001)
        self.assertEqual(result['percobaan'][0]['astar']['biaya'], 19.33)
        self.assertEqual(result['percobaan'][0]['bfs']['biaya'], 23.7)
        with self.assertRaises(ValueError):
            evaluasi.evaluasi_waktu(pengulangan=19)

    def test_rr_includes_correct_unreachable_and_identity_cases(self):
        result = evaluasi.evaluasi_kebenaran()
        self.assertEqual(result['jumlah'], 20)
        self.assertEqual(result['jumlah_terjangkau'], 16)
        self.assertEqual(result['jumlah_tidak_terjangkau'], 4)
        self.assertEqual(result['astar_optimal_terjangkau'], 16)
        self.assertEqual(result['rr_sistem_persen'], 100)
        self.assertEqual(result['bfs_sesuai'], 20)
        self.assertEqual(sum(row['start'] == row['goal'] for row in result['kasus']), 4)

    def test_wrong_search_result_is_reported_as_failure(self):
        original = evaluasi.astar

        def wrong_cost(*args):
            return {**original(*args), 'cost': -1}

        with patch.object(evaluasi, 'astar', side_effect=wrong_cost):
            result = evaluasi.evaluasi_waktu()
        self.assertFalse(result['semua_sesuai'])
        self.assertTrue(all(not row['astar']['sesuai'] for row in result['percobaan']))

    def test_reports_save_raw_data_and_preserve_previous_runs(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(evaluasi, 'PENGUJIAN_DIR', Path(tmp)):
            report, folder = evaluasi.jalankan_evaluasi()
            _, second = evaluasi.jalankan_evaluasi()
            self.assertNotEqual(folder, second)
            saved = json.loads((folder / 'hasil.json').read_text(encoding='utf-8'))
            self.assertTrue(saved['semua_sesuai'])
            self.assertEqual(saved['kebenaran']['sesuai'], 20)
            self.assertEqual(len(saved['waktu']['percobaan']), 20)
            self.assertEqual(saved['waktu']['percobaan'][0]['astar']['rute'],
                             report['waktu']['percobaan'][0]['astar']['rute'])
            # Nilai lambat tetap dilaporkan, bukan dibuang agar hasil tampak stabil.
            report['waktu']['statistik']['astar']['variasi_relatif_persen'] = 200
            self.assertIn('kestabilan waktu belum terbukti', evaluasi.format_laporan(report))
            text = (folder / 'laporan.txt').read_text(encoding='utf-8')
            self.assertIn('20/20 x 100% = 100.00%', text)
            self.assertIn('SD sampel=', text)
            self.assertIn('tidak menetapkan ambang numerik stabil', text)


if __name__ == '__main__':
    unittest.main()
