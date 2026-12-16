"""Check PFT editing/copying alongside shared plant parameter scalars."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import netCDF4 as nc
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'applications/notebooks'))
from scripts.ParamEditor import ParEditor


class SharedPlantEditorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'traits.nc'
        previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        with nc.Dataset(self.path, 'w') as ds:
            ds.createDimension('npfts', None)
            ds.createDimension('nchars', 10)
            ds.createVariable('pfts', 'S1', ('npfts','nchars'))[:] = np.array([list('maiz41    '), list('soyb41    ')], dtype='S1')
            ds.createVariable('VCMX', 'f8', ('npfts',))[:] = [100., 80.]
            ds.createVariable('GrothStageNorm4VegetaPheno', 'f8', ())[:] = 2.
            ds.createVariable('GrothStageNorm4ReprodPheno', 'f8', ())[:] = .667
            ds.createVariable('SLA2', 'f8', ())[:] = -.33
            ds.createVariable('RTDPX', 'f8', ())[:] = 0.
            ds.createVariable('Days2CallFalseBreak', 'i4', ())[:] = 10
            ds.createVariable('FLOAT_SCALAR', 'f4', ())[:] = 1.
            ds.createDimension('shared_RCCZ',4)
            ds.createVariable('RCCZ','f8',('shared_RCCZ',))[:]=[.1,.2,.3,.4]
            ds.createDimension('shared_INT_VECTOR',3)
            ds.createVariable('INT_VECTOR','i4',('shared_INT_VECTOR',))[:]=[1,2,3]
        self.editor = ParEditor(pftparfile=str(self.path))

    def test_shared_set_scale_and_log_leave_pfts_unchanged(self):
        self.editor.SharedPlantParamModify({'GrothStageNorm4VegetaPheno': 1.5})
        self.editor.SharedPlantParamModify({'GrothStageNorm4VegetaPheno': 2.}, iscale=True)
        with nc.Dataset(self.path) as ds:
            self.assertEqual(float(ds['GrothStageNorm4VegetaPheno'][:]), 3.)
            np.testing.assert_array_equal(ds['VCMX'][:], [100.,80.])
        rows=[json.loads(x) for x in (self.root/'traits.jsonl').read_text().splitlines()]
        self.assertTrue(all(x['scope']=='shared' for x in rows))

    def test_invalid_batch_does_not_partially_update(self):
        for bad in [float('nan'), float('inf')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.editor.SharedPlantParamModify({'GrothStageNorm4VegetaPheno': 1.5,
                                                   'GrothStageNorm4ReprodPheno': bad})
        with self.assertRaises(ValueError):
            self.editor.SharedPlantParamModify({'VCMX': 1.5})
        with nc.Dataset(self.path) as ds:
            self.assertEqual(float(ds['GrothStageNorm4VegetaPheno'][:]), 2.)

    def test_signed_zero_and_integer_shared_edits(self):
        self.editor.SharedPlantParamModify({'SLA2': -.5, 'RTDPX': 0., 'Days2CallFalseBreak': 0})
        self.editor.SharedPlantParamModify({'SLA2': 2.}, iscale=True)
        with nc.Dataset(self.path) as ds:
            self.assertEqual(float(ds['SLA2'][:]), -1.)
            self.assertEqual(float(ds['RTDPX'][:]), 0.)
            self.assertEqual(int(ds['Days2CallFalseBreak'][:]), 0)
        for name, bad in [('FLOAT_SCALAR', 1.e100), ('Days2CallFalseBreak', -2147483647)]:
            with self.subTest(parameter=name), self.assertRaises(ValueError):
                self.editor.SharedPlantParamModify({name: bad})
        for bad in [3.5, 2.**40]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.editor.SharedPlantParamModify({'SLA2': -.2, 'Days2CallFalseBreak': bad})
        with nc.Dataset(self.path) as ds:
            self.assertEqual(float(ds['SLA2'][:]), -1.)

    def test_pft_compare_copy_and_edit_preserve_shared_scalars(self):
        with redirect_stdout(io.StringIO()):
            self.editor.PlantParCompare('maiz41','soyb41')
            self.editor.CopyPlantPft('soyb41','test41')
            self.editor.PlantParamModify('maiz41', {'VCMX': 110.})
        with self.assertRaises(ValueError), redirect_stdout(io.StringIO()):
            self.editor.PlantParamModify('maiz41', {'GrothStageNorm4VegetaPheno': 1.5})
        with nc.Dataset(self.path) as ds:
            np.testing.assert_array_equal(ds['VCMX'][:], [110.,80.,80.])
            self.assertEqual(float(ds['GrothStageNorm4VegetaPheno'][:]), 2.)
            self.assertEqual(float(ds['GrothStageNorm4ReprodPheno'][:]), .667)
            np.testing.assert_array_equal(ds['RCCZ'][:],[.1,.2,.3,.4])

    def test_shared_vector_set_scale_shape_and_batch_validation(self):
        self.editor.SharedPlantParamModify({'RCCZ':[-.1,0.,.2,.3],'INT_VECTOR':[0,-1,2]})
        self.editor.SharedPlantParamModify({'RCCZ':2.},iscale=True)
        for bad in [[1,2], [1,float('nan'),3,4], 2.]:
            with self.subTest(value=bad),self.assertRaises(ValueError):
                self.editor.SharedPlantParamModify({'SLA2':-.8,'RCCZ':bad})
        with self.assertRaises(ValueError):
            self.editor.SharedPlantParamModify({'INT_VECTOR':[1,2.5,3]})
        with nc.Dataset(self.path) as ds:
            np.testing.assert_allclose(ds['RCCZ'][:],[-.2,0.,.4,.6])
            np.testing.assert_array_equal(ds['INT_VECTOR'][:],[0,-1,2])
            self.assertEqual(float(ds['SLA2'][:]),-.33)
        rows=[json.loads(x) for x in (self.root/'traits.jsonl').read_text().splitlines()]
        self.assertEqual(rows[0]['parvals'][0],[-.1,0.,.2,.3])


if __name__ == '__main__':
    unittest.main()
