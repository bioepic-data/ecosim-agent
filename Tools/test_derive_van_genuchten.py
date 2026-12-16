"""Behavioral tests for retention fitting, grid preservation and invalid inputs."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import netCDF4 as nc
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Tools import derive_van_genuchten as vg


def grid_fixture(path, units=1):
    """Two supplied layers plus a padded, model-derived level in each unit."""
    with nc.Dataset(path, 'w') as ds:
        ds.createDimension('ntopou', units)
        ds.createDimension('nlevs', 3)
        for name, value in dict(NUI=1, NJ=2, NL1=0, NL2=1, PSIFC=-.033, PSIWP=-1.5).items():
            v = ds.createVariable(name, 'f8', ('ntopou',))
            v.units = 'MPa' if name.startswith('PSI') else '1'
            v[:] = value
        profiles = {
            'CDPTH': ([.02, .1], 'm'), 'CSAND': ([110, 100], 'kg Mg-1'),
            'CSILT': ([520, 530], 'kg Mg-1'), 'BKDSI': ([1.39, 1.4], 'Mg m-3'),
            'CORGC': ([17.6, 15], 'kg C/Mg soil'), 'FC': ([.361, .35], 'm3 m-3'),
            'WP': ([.192, .18], 'm3 m-3'), 'SCNV': ([50, 30], 'mm h-1'),
            'SCNH': ([60, 40], 'mm h-1'), 'FHOL': ([.01, 0], '1'),
            'ROCK': ([0, 0], '1'),
        }
        for name, (values, units_text) in profiles.items():
            v = ds.createVariable(name, 'f8', ('ntopou', 'nlevs'), fill_value=-999.9)
            v.units = units_text
            v[:, :2] = values
        ds.createVariable('soil_evap_dmeff', 'f8', ('ntopou',))[:] = 1


def fake_predict(samples):
    """A plausible PTF prior; tests below check independent retained anchors."""
    mean = np.tile([.06, .45, .006, 1.4, 10., 1., -.2], (len(samples), 1))
    return mean, np.ones_like(mean)*.01, np.full(len(samples), 5)


class HydraulicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.source = self.directory/'source.nc'
        grid_fixture(self.source)

    def tearDown(self):
        self.tmp.cleanup()

    def derive(self):
        with patch.object(vg, 'predict', side_effect=fake_predict):
            return vg.derive(self.source, 'ecosim-matrix')

    def edit(self, name, value, index=(0, 0)):
        with nc.Dataset(self.source, 'a') as ds:
            ds[name][index] = value

    def test_known_curve_recovered_from_two_anchors(self):
        tr, phi, alpha, n = .055, .46, .008, 1.6
        heads = [336.5, 15295.7]
        fc, wp = vg.water_content(heads, tr, phi, alpha, n)
        a_fit, n_fit = vg.fit_anchors(tr, phi, fc, wp, heads)
        np.testing.assert_allclose([a_fit, n_fit], [alpha, n], rtol=1.e-10)
        kr = vg.relative_conductivity(np.linspace(0, 1, 500), n_fit)
        self.assertEqual(kr[0], 0)
        self.assertEqual(kr[-1], 1)
        self.assertTrue(np.all(np.diff(kr) >= 0))

    def test_gravity_resolves_imported_expression_not_numeric_prefix(self):
        constants = self.directory/'EcoSimConst.F90'
        constants.write_text('use data_const_mod, only: GravAcceleration=>DAT_CONST_G\n'
                             'real(r8), parameter :: mGravAccelerat=1.e-3_r8*GravAcceleration ! units\n')
        constants.with_name('data_const_mod.F90').write_text('real(R8), parameter :: DAT_CONST_G=9.80616_R8\n')
        self.assertAlmostEqual(vg.model_gravity_mpa_per_m(constants), .00980616)
        constants.write_text(constants.read_text().replace('*GravAcceleration', '*UnknownGravity'))
        with self.assertRaisesRegex(ValueError, 'complete model gravity'):
            vg.model_gravity_mpa_per_m(constants)

    def test_invalid_anchor_is_not_clipped(self):
        with self.assertRaisesRegex(ValueError, 'theta_r'):
            vg.fit_anchors(.20, .45, .35, .18, [337, 15300])

    def test_texture_conversion_and_padding(self):
        report = self.derive()
        self.assertEqual(len(report['layers']), 2)
        self.assertEqual(report['layers'][0]['rosetta_input'][:3], [11, 52, 37])
        np.testing.assert_allclose(report['layers'][0]['anchor_water_content'], [.361, .192], atol=1.e-8)
        self.assertEqual(report['layers'][0]['fitted']['VG_L'], .5)
        self.assertIn('unverified', report['warnings'][0])
        # Independent pressure/head check: -33 kPa is ~336.5 cm, not 3300 cm.
        row = report['layers'][0]
        self.assertAlmostEqual(row['heads_cm'][0], .033/.00980616*100)
        f = row['fitted']
        physical_fc = vg.water_content(.033/.00980616*100, f['VG_THETA_R'],
                                       row['model_porosity'], f['VG_ALPHA'], f['VG_N'])
        self.assertAlmostEqual(float(physical_fc), .361)

    def test_multiple_units(self):
        self.source.unlink()
        grid_fixture(self.source, units=2)
        self.assertEqual(len(self.derive()['layers']), 4)

    def test_pressure_units_and_estimation_flags_rejected(self):
        self.edit('PSIFC', -.01, (0,))
        with self.assertRaisesRegex(ValueError, 'requires FC at'):
            self.derive()
        self.edit('PSIFC', -.033, (0,))
        with nc.Dataset(self.source, 'a') as ds:
            ds['CSAND'].units = '%'
        with self.assertRaisesRegex(ValueError, 'CSAND: expected units'):
            self.derive()
        with nc.Dataset(self.source, 'a') as ds:
            ds['CSAND'].units = 'kg Mg-1'
        self.edit('FC', -1)
        with self.assertRaisesRegex(ValueError, 'WP < FC'):
            self.derive()

    def test_porosity_conflict_and_bad_selector(self):
        self.edit('FC', .9)
        with self.assertRaisesRegex(ValueError, 'porosity'):
            self.derive()
        self.edit('FC', .361)
        self.edit('NJ', 3, (0,))
        with self.assertRaisesRegex(ValueError, 'missing/nonfinite'):
            self.derive()  # padding must never be fitted as a real layer

    def test_new_grid_preserves_original_and_dmeff(self):
        digest = vg.sha256(self.source)
        report = self.derive()
        output = self.directory/'vg.nc'
        vg.write_grid(self.source, output, report)
        self.assertEqual(vg.sha256(self.source), digest)
        with nc.Dataset(output) as ds:
            self.assertEqual(ds['soil_evap_dmeff'][0], 1)
            self.assertEqual(ds['VG_ALPHA'].units, 'cm-1')
            self.assertTrue(np.ma.is_masked(ds['VG_N'][0, 2]))
            self.assertEqual(ds['SCNV'][0, 0], 50)
            self.assertEqual(ds['SCNH'][0, 0], 60)
        with self.assertRaisesRegex(ValueError, 'new file'):
            vg.write_grid(self.source, output, report)
        with self.assertRaisesRegex(ValueError, 'new file'):
            vg.write_grid(self.source, self.source, report)

    def test_source_change_after_derivation_rejected(self):
        report = self.derive()
        self.edit('SCNV', 45)
        with self.assertRaisesRegex(ValueError, 'changed after'):
            vg.write_grid(self.source, self.directory/'vg.nc', report)

    def test_no_volume_basis_guessing(self):
        with self.assertRaisesRegex(ValueError, 'no bulk-to-matrix conversion'):
            vg.derive(self.source, 'bulk')

    @unittest.skipUnless(importlib.util.find_spec('rosetta'), 'optional Rosetta package not installed')
    def test_real_package_cli_end_to_end(self):
        report, output = self.directory/'report.json', self.directory/'vg.nc'
        subprocess.run([sys.executable, vg.__file__, '--grid', str(self.source),
                        '--input-volume-basis', 'ecosim-matrix', '--report', str(report),
                        '--output', str(output)], check=True, capture_output=True, text=True)
        data = json.loads(report.read_text())
        self.assertEqual(data['rosetta_package_version'], '0.3.2')
        self.assertTrue(data['readback'].startswith('passed'))
        self.assertEqual(data['layers'][0]['rosetta_model'], 5)
        # The real model returns linear alpha (~0.005), not log10(alpha).
        self.assertTrue(0 < data['layers'][0]['rosetta_mean']['alpha_cm-1'] < 1)
        self.assertEqual(data['output_sha256'], vg.sha256(output))


if __name__ == '__main__':
    unittest.main()
