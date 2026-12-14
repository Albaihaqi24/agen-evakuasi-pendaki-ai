import ast
from pathlib import Path
import unittest

from src import route_anim


class RouteAnimTests(unittest.TestCase):
    def test_ease_out_cubic_bounds_and_shape(self):
        self.assertEqual(route_anim.ease_out_cubic(-0.5), 0.0)
        self.assertEqual(route_anim.ease_out_cubic(0.0), 0.0)
        self.assertEqual(route_anim.ease_out_cubic(1.0), 1.0)
        self.assertEqual(route_anim.ease_out_cubic(1.5), 1.0)
        self.assertAlmostEqual(route_anim.ease_out_cubic(0.5), 0.875)
        samples = [route_anim.ease_out_cubic(k / 10) for k in range(11)]
        self.assertTrue(all(a <= b for a, b in zip(samples, samples[1:])))

    def test_partial_segments_zero_and_full(self):
        pts = [(0.0, 0.0), (0.0, 2.0), (1.0, 2.0)]
        self.assertEqual(route_anim.partial_segments([], 0.5), [])
        self.assertEqual(route_anim.partial_segments([(0.0, 0.0)], 0.5), [])
        self.assertEqual(route_anim.partial_segments(pts, 0.0), [])
        self.assertEqual(route_anim.partial_segments(pts, -0.2), [])
        full = route_anim.partial_segments(pts, 1.0)
        self.assertEqual(full, [(0, [(0.0, 0.0), (0.0, 2.0)]), (1, [(0.0, 2.0), (1.0, 2.0)])])
        self.assertEqual(route_anim.partial_segments(pts, 1.5), full)

    def test_partial_segments_interpolates_by_distance(self):
        pts = [(0.0, 0.0), (0.0, 3.0), (0.0, 4.0)]  # total panjang = 4.0
        half = route_anim.partial_segments(pts, 0.5)
        self.assertEqual(len(half), 1)
        self.assertEqual(half[0][0], 0)
        self.assertEqual(half[0][1][0], (0.0, 0.0))
        self.assertAlmostEqual(half[0][1][1][1], 2.0)

        boundary = route_anim.partial_segments(pts, 0.75)
        self.assertEqual(boundary, [(0, [(0.0, 0.0), (0.0, 3.0)])])

        second = route_anim.partial_segments(pts, 0.875)
        self.assertEqual(len(second), 2)
        self.assertEqual(second[0], (0, [(0.0, 0.0), (0.0, 3.0)]))
        self.assertEqual(second[1][0], 1)
        self.assertAlmostEqual(second[1][1][1][1], 3.5)

    def test_partial_segments_zero_length_polyline(self):
        pts = [(1.0, 2.0), (1.0, 2.0), (1.0, 2.0)]
        self.assertEqual(route_anim.partial_segments(pts, 0.5), [])
        self.assertEqual(len(route_anim.partial_segments(pts, 1.0)), 2)

    def test_blend_hex_endpoints_and_midpoint(self):
        self.assertEqual(route_anim.blend_hex('#22c55e', '#0e1116', 1.0), '#22c55e')
        self.assertEqual(route_anim.blend_hex('#22c55e', '#0e1116', 0.0), '#0e1116')
        self.assertEqual(route_anim.blend_hex('#22c55e', '#0e1116', 2.0), '#22c55e')
        self.assertEqual(route_anim.blend_hex('#22c55e', '#0e1116', -1.0), '#0e1116')
        self.assertEqual(route_anim.blend_hex('#ff0000', '#000000', 0.5), '#800000')

    def test_blend_hex_shorthand_and_invalid(self):
        self.assertEqual(route_anim.blend_hex('#F00', '#00F', 0.5), '#800080')
        with self.assertRaises(ValueError):
            route_anim.blend_hex('#12', '#000000', 0.5)

    def test_route_anim_has_no_tkinter_dependency(self):
        source = Path(route_anim.__file__).read_text(encoding='utf-8')
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split('.')[0])
        self.assertNotIn('tkinter', imported)
        self.assertNotIn('tkintermapview', imported)

    def test_partial_segments_multipoint_three_point_polyline(self):
        # Polyline 3 titik per segmen mengikuti belokan jalur (bukan 2 titik lurus)
        poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]  # total panjang = 2.0
        q1 = route_anim.partial_segments([poly], 0.25)
        self.assertEqual(q1, [(0, [(0.0, 0.0), (0.5, 0.0)])])

        half = route_anim.partial_segments([poly], 0.5)
        self.assertEqual(half, [(0, [(0.0, 0.0), (1.0, 0.0)])])

        q3 = route_anim.partial_segments([poly], 0.75)
        self.assertEqual(len(q3), 1)
        self.assertEqual(q3[0][0], 0)
        self.assertEqual(q3[0][1][:2], [(0.0, 0.0), (1.0, 0.0)])
        self.assertAlmostEqual(q3[0][1][2][0], 1.0)
        self.assertAlmostEqual(q3[0][1][2][1], 0.5)

        full = route_anim.partial_segments([poly], 1.0)
        self.assertEqual(full, [(0, poly)])

    def test_partial_segments_multi_edge_curved_polylines(self):
        seg0 = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]  # panjang = 2.0
        seg1 = [(1.0, 1.0), (2.0, 1.0)]              # panjang = 1.0
        res = route_anim.partial_segments([seg0, seg1], 5.0 / 6.0)  # target = 2.5
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0], (0, seg0))
        self.assertEqual(res[1][0], 1)
        self.assertEqual(res[1][1][0], (1.0, 1.0))
        self.assertAlmostEqual(res[1][1][1][0], 1.5)
        self.assertAlmostEqual(res[1][1][1][1], 1.0)


if __name__ == '__main__':
    unittest.main()
