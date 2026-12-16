#!/usr/bin/env python3
"""Tests for terrain routing and soil-profile gap filling in create_ecosim_grid_forcing."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import create_ecosim_grid_forcing as grid

FILL = grid.SOIL_FILL_VALUE


def profile():
    # Organic O horizon (layers 1-2) over sand, as gSSURGO returns for US-UMB.
    return {
        "CDPTH": [0.01, 0.04, 0.07, 0.14, 0.25, 0.51],
        "BKDSI": [FILL, FILL, 1.31, 1.39, 1.46, 1.58],
        "FC": [0.05, 0.05, 0.14, 0.16, 0.15, 0.11],
        "WP": [FILL, FILL, 0.09, 0.07, 0.05, 0.02],
        "SCNV": [1080.0, 1080.0, 492.0, 198.0, 198.0, 198.0],
        "SCNH": [1080.0, 1080.0, 492.0, 198.0, 198.0, 198.0],
        "CSAND": [FILL, FILL, 910.0, 921.0, 926.0, 970.0],
        "CSILT": [FILL, FILL, 70.0, 59.0, 52.0, 20.0],
        "ROCK": [FILL, FILL, 0.03, 0.03, 0.03, 0.03],
        "PH": [FILL, FILL, 4.8, 4.9, 5.1, 6.1],
        "CEC": [92.0, 92.0, 92.0, FILL, 2.8, 0.8],
        "CORGC": [493.0, 493.0, 71.0, 13.7, 8.3, 2.9],
    }


class TerrainTests(unittest.TestCase):
    def test_compass_bearings(self):
        for bearing, directions in [(0, 'N'), (45, 'NE'), (90, 'E'), (135, 'ES'),
                                    (180, 'S'), (225, 'SW'), (270, 'W'), (315, 'NW'), (360, 'N')]:
            with self.subTest(bearing=bearing):
                gates = [int(d in directions) for d in 'NESW']
                values = grid.downslope_boundaries(bearing, 2)
                self.assertEqual(values['surface'], gates)
                for value, gate in zip(values['subsurface'], gates):
                    self.assertAlmostEqual(value, gate / len(directions))
                    if not gate:
                        self.assertEqual(value, 0)

    def test_unequal_split_and_flat(self):
        n, e, s, w = grid.downslope_boundaries(210, 2)['subsurface']
        self.assertEqual((n, e), (0, 0))
        self.assertAlmostEqual(s / w, 3**0.5)
        self.assertAlmostEqual(s + w, 1)
        for values in grid.downslope_boundaries(225, 0).values():
            self.assertEqual(values, [0] * 4)

    def test_invalid_terrain_or_overrides(self):
        for inputs in [dict(ASPX=-1), dict(ASPX=361), dict(ASPX=float('nan')),
                       dict(SL0=-1), dict(SL0=90), dict(SL0=float('inf')),
                       dict(RCHGEUG=0), dict(RCHQNG=0, RCHQEG=2, RCHQSG=0, RCHQWG=0)]:
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                grid.grid_terrain(inputs)

    def test_explicit_boundary_sets_are_independent(self):
        settings = dict(ASPX=180, RCHGNUG=0, RCHGEUG=0, RCHGSUG=0, RCHGWUG=0.3)
        config = grid.grid_terrain(settings)
        self.assertEqual(list(config['subsurface']['coefficients'].values()), [0, 0, 0, 0.3])
        self.assertEqual(list(config['surface']['coefficients'].values()), [0, 0, 1, 0])

    def test_written_grid_matches_terrain_and_report(self):
        site = dict(site_name='US-Tst', ALATG=45, ALTIG=200, ATCAG=6, IETYPG=42, IXTYP1=34)
        template = Path(grid.PROJECT_ROOT) / 'templates/Blodget_grid_20251115_modified.nc.template'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'grid.nc'
            for bearing, expected in [(None, [0, 1, 0, 0]), (180, [0, 0, 1, 0]),
                                      (225, [0, 0, 0.5, 0.5]), (359.999999, [1, 0, 0, 0])]:
                if bearing is not None:
                    site.update(ASPX=bearing, SL0=2, _grid_parameter_assumptions={
                        'ASPX': {'source': 'survey example', 'interpretation': 'test input'}})
                report = grid.create_grid_netcdf(site, None, template, path)
                with grid.nc.Dataset(path) as ds:
                    terrain = report['lateral_boundaries']
                    self.assertEqual(ds['ASPX'][0], terrain['ASPX'])
                    self.assertEqual(ds['ASPX'].source, 'template_default_unverified'
                                     if bearing is None else 'survey example')
                    self.assertEqual(ds['RCHGDG'][0], 0)
                    for direction, weight in zip('NESW', expected):
                        name = f'RCHG{direction}UG'
                        self.assertEqual(ds[name][0], weight)
                        self.assertAlmostEqual(terrain['subsurface']['coefficients'][name], weight)
                        self.assertEqual(ds[name].source, grid.TERRAIN_SOURCE)
                        self.assertEqual(ds[f'RCHQ{direction}G'][0], int(weight > 0))
                        self.assertEqual(ds[f'RCHG{direction}TG'][0], 0)


class GapFillTests(unittest.TestCase):
    def test_organic_layers_get_organic_defaults(self):
        filled, _ = grid.gap_fill_soil_profile(profile(), 20)
        self.assertEqual(filled["BKDSI"][:2], [grid.ORGANIC_BULK_DENSITY] * 2)
        self.assertEqual(filled["ROCK"][:2], [0.0, 0.0])

    def test_mineral_properties_copied_from_nearest_layer(self):
        filled, notes = grid.gap_fill_soil_profile(profile(), 20)
        self.assertEqual(filled["CSAND"][:2], [910.0, 910.0])
        self.assertEqual(filled["PH"][:2], [4.8, 4.8])
        self.assertIn("PH layer 1: copied from layer 3", notes)

    def test_model_estimated_variables_use_negative_sentinel(self):
        filled, _ = grid.gap_fill_soil_profile(profile(), 20)
        self.assertEqual(filled["WP"][:2], [-1.0, -1.0])
        self.assertEqual(filled["CEC"][3], -1.0)

    def test_template_defaults_replace_fill_only_variables(self):
        filled, _ = grid.gap_fill_soil_profile(profile(), 20)
        self.assertEqual(filled["FHOL"], [0.15, 0.15, 0.15, 0.15, 0.15, 0.0])
        self.assertEqual(filled["AEC"], [grid.DEFAULT_AEC] * 6)
        self.assertAlmostEqual(filled["CORGR"][0], grid.DEFAULT_CORGR_FRACTION * 493.0)

    def test_no_required_value_left_invalid(self):
        filled, _ = grid.gap_fill_soil_profile(profile(), 20)
        for varname in grid.REQUIRED_SOIL_RANGES:
            for value in filled[varname]:
                self.assertTrue(grid.in_range(varname, value), (varname, value))

    def test_inverted_fc_wp_left_to_model(self):
        data = profile()
        data["WP"][4] = 0.20  # above FC 0.15
        filled, notes = grid.gap_fill_soil_profile(data, 20)
        self.assertEqual((filled["FC"][4], filled["WP"][4]), (-1.0, -1.0))
        self.assertTrue(any("FC/WP layer 5" in n for n in notes))
        self.assertEqual(filled["FC"][3], 0.16)

    def test_missing_depths_raise(self):
        data = profile()
        data["CDPTH"][2] = FILL
        with self.assertRaises(ValueError):
            grid.gap_fill_soil_profile(data, 20)


if __name__ == "__main__":
    unittest.main()
