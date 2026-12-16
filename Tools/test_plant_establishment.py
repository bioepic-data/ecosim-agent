"""Observable establishment outcomes, including masked and unplanted PFTs."""
import tempfile
import unittest
from pathlib import Path

import netCDF4 as nc
import numpy as np

from Tools.plant_establishment import assess, check


class EstablishmentTests(unittest.TestCase):
    def test_planted_but_unemerged_is_warning(self):
        out = assess({'Root_C_pft': np.array([[.01], [0.]]),
                      'Growth_Stage_pft': np.zeros((2, 1)), 'CAN_GPP_pft': np.zeros((2, 1))})
        self.assertEqual(out['status'], 'warning')
        self.assertTrue(out['pfts'][0]['biomass_or_reserves_observed'])

    def test_unplanted_and_masked_slots_are_not_failed_plants(self):
        a = np.ma.array([[0., 0.], [0., 0.]], mask=[[False, True], [False, True]])
        out = assess({'Root_C_pft': a, 'CAN_GPP_pft': a})
        self.assertFalse(out['warnings'])
        self.assertEqual(len(out['pfts']), 1)
        self.assertEqual(out['pfts'][0]['status'], 'planting_not_observed')

    def test_positive_activity_does_not_hide_failed_other_cohort(self):
        out = assess({'CAN_GPP_pft': np.array([[.1]])}, ['Failed emergence: PFT 1 year 2002 day 20'])
        self.assertEqual(out['status'], 'warning')
        self.assertTrue(out['pfts'][0]['positive_GPP_observed'])

    def test_no_diagnostics_is_unverified(self):
        self.assertEqual(assess({})['status'], 'warning')

    def test_confirmed_planting_without_any_growth_warns(self):
        values = {'Root_C_pft': np.zeros((2, 1)), 'CAN_GPP_pft': np.zeros((2, 1))}
        result = assess(values, planted_slots=[1])
        self.assertEqual(result['status'], 'warning')
        self.assertFalse(result['pfts'][0]['biomass_or_reserves_observed'])
        self.assertTrue(result['pfts'][0]['planting_confirmed_by_caller'])

    def test_all_splits_are_read_and_raw_files_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for year, c in [(2001, 0.), (2002, .05)]:
                with nc.Dataset(root/f'CASE.ecosim.h0.{year}-01-01-00000.nc', 'w') as d:
                    d.createDimension('time', 1)
                    d.createDimension('pft', 1)
                    for name, value in [('Root_C_pft', c), ('CAN_GPP_pft', 0.), ('Growth_Stage_pft', 0.)]:
                        d.createVariable(name, 'f8', ('time', 'pft'))[:] = value
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            result = check(root, 'CASE')
            self.assertEqual(result['status'], 'warning')
            self.assertEqual(result['pfts'][0]['maxima']['Root_C_pft'], .05)
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})


if __name__ == '__main__':
    unittest.main()
