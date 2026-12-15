"""Real NetCDF preflight tests; no model execution or user data required."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import netCDF4 as nc
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Tools import case_preflight as pre
from Tools.test_driving_data_conflicts import write_grid


class PreflightTests(unittest.TestCase):
    def test_prognostic_plants_do_not_require_prescribed_trait_fields(self):
        with nc.Dataset(self.root/'pft.nc', 'a') as ds:
            for name in ('IROOTJK', 'MFRUTL', 'CCPOLT', 'RTNSC', 'LFPRTC', 'CANHT'):
                if name in ds.variables:
                    ds.renameVariable(name, 'unused_' + name)
        self.assertFalse(any(f['category'] in ('pft_parameters', 'plant_management')
                             for f in self.errors()))

    def test_prescribed_trait_requirements_follow_reader_modes(self):
        conditional = {'IROOTJK', 'MFRUTL', 'CCPOLT', 'RTNSC', 'LFPRTC', 'CANHT'}
        for flags, expected in [
                ({}, set()),
                ({'ldo_sp_mode': False, 'ats_cpl_mode': False}, set()),
                ({'ldo_sp_mode': True}, conditional - {'CANHT'}),
                ({'ldo_radiation_test': True}, conditional - {'CANHT'}),
                ({'ats_cpl_mode': True}, conditional - {'RTNSC', 'LFPRTC'}),
                ({'ldo_sp_mode': True, 'ats_cpl_mode': True}, conditional)]:
            with self.subTest(flags=flags):
                names = pre.required_pft_reads(self.model, flags)
                self.assertEqual(names & conditional, expected)
                self.assertIn('VCMX', names)

    def test_soil_evap_dmeff_is_grid_only(self):
        self.nml.write_text(self.nml.read_text().replace('&ecosim\n', '&ecosim\nsoil_evap_dmeff=.5\n'))
        self.assertTrue(any(f['category']=='namelist' and 'soil_evap_dmeff' in f['message']
                            for f in self.errors()))

    def test_soil_evap_dmeff_is_optional_and_validated_when_present(self):
        with nc.Dataset(self.root/'grid.nc', 'a') as ds:
            if 'soil_evap_dmeff' in ds.variables:
                ds.renameVariable('soil_evap_dmeff', 'unused_soil_evap_dmeff')
        self.assertFalse(any(f['category']=='grid' for f in self.errors()))
        with nc.Dataset(self.root/'grid.nc', 'a') as ds:
            ds.createVariable('soil_evap_dmeff', 'f8', ('ntopou',), fill_value=9.)[:] = .75
        self.assertFalse(any(f['category']=='grid' for f in self.errors()))
        for value in [-.1, float('nan'), float('inf'), 9.]:
            with self.subTest(value=value):
                self.edit('grid.nc', 'soil_evap_dmeff', (), value)
                self.assertTrue(any(f['category']=='grid' for f in self.errors()))

    def test_soil_evap_dmeff_rejects_layer_axes_and_packing(self):
        with nc.Dataset(self.root/'grid.nc', 'a') as ds:
            if 'soil_evap_dmeff' in ds.variables:
                ds.renameVariable('soil_evap_dmeff', 'unused_soil_evap_dmeff')
            ds.createVariable('soil_evap_dmeff', 'f8', ('ntopou','nlevs'))[:] = .5
        self.assertTrue(any('soil_evap_dmeff' in f['message'] for f in self.errors()))
        with nc.Dataset(self.root/'grid.nc', 'a') as ds:
            ds.renameVariable('soil_evap_dmeff', 'layer_soil_evap_dmeff')
            var = ds.createVariable('soil_evap_dmeff', 'f8', ('ntopou',))
            var[:] = .5
            var.scale_factor = 1.
        self.assertTrue(any('packed' in f['message'] for f in self.errors()))

    def test_phenology_normalizations_keep_parameter_specific_positive_bounds(self):
        names = ['GrothStageNorm4VegetaPheno', 'GrothStageNorm4ReprodPheno']
        with nc.Dataset(self.root/'pft.nc', 'a') as ds:
            for name, value in zip(names, [1.5, 0.667]):
                ds.createVariable(name, 'f8', ())[:] = value
        self.assertFalse(any(f['category']=='pft_parameters' for f in self.errors()))
        for name in names:
            for value in [0., -1., float('nan'), float('inf')]:
                with self.subTest(parameter=name, value=value):
                    self.edit('pft.nc', name, (), value)
                    self.assertTrue(any(f['category']=='pft_parameters' for f in self.errors()))
            self.edit('pft.nc', name, (), 2.)

    def test_shared_plant_parameter_arrays_and_fill_block(self):
        with nc.Dataset(self.root/'pft.nc', 'a') as ds:
            ds.createVariable('GrothStageNorm4VegetaPheno', 'f8', ('npfts',))[:] = 1.5
        self.assertTrue(any('shared numeric scalar' in f['message'] for f in self.errors()))
        with nc.Dataset(self.root/'shared-fill.nc', 'w') as ds:
            ds.createVariable('GrothStageNorm4VegetaPheno', 'f8', (), fill_value=1.5)[:] = 1.5
        with nc.Dataset(self.root/'shared-fill.nc') as ds:
            with self.assertRaises(ValueError):
                pre.check_shared_plant_parameters(ds, self.model)

    def test_shared_signed_zero_and_integer_parameters(self):
        with nc.Dataset(self.root/'pft.nc', 'a') as ds:
            ds.createVariable('SLA2', 'f8', ())[:] = -0.5
            ds.createVariable('RTDPX', 'f8', ())[:] = 0.
            ds.createVariable('Days2CallFalseBreak', 'i4', ())[:] = 7
        self.assertFalse(any(f['category']=='pft_parameters' for f in self.errors()))
        with nc.Dataset(self.root/'fractional.nc', 'w') as ds:
            ds.createVariable('Days2CallFalseBreak', 'f8', ())[:] = 3.5
        with nc.Dataset(self.root/'fractional.nc') as ds, self.assertRaises(ValueError):
            pre.check_shared_plant_parameters(ds, self.model)
        with nc.Dataset(self.root/'overflow.nc', 'w') as ds:
            ds.createVariable('Days2CallFalseBreak', 'f8', ())[:] = 2.**40
        with nc.Dataset(self.root/'overflow.nc') as ds, self.assertRaises(ValueError):
            pre.check_shared_plant_parameters(ds, self.model)

    def test_shared_vectors_require_exact_axes_lengths_and_index_order(self):
        def write(name, length=4, axis='shared_RCCZ', lower=0, values=None):
            path = self.root/(name+'.nc')
            with nc.Dataset(path, 'w') as ds:
                ds.createDimension(axis,length)
                var=ds.createVariable('RCCZ','f8',(axis,))
                var[:]=np.arange(length) if values is None else values
                var.fortran_lower_bound=lower
            return path
        with nc.Dataset(write('good',values=[-.1,0.,.2,.3])) as ds:
            pre.check_shared_plant_parameters(ds,self.model)
        for path in [write('wrong_axis',axis='npfts'),write('short',length=2),
                     write('wrong_lower',lower=1),write('fractional_lower',lower=.5),
                     write('nan',values=[0.,np.nan,2.,3.])]:
            with self.subTest(path=path), nc.Dataset(path) as ds, self.assertRaises(ValueError):
                pre.check_shared_plant_parameters(ds,self.model)
        with nc.Dataset(self.root/'pft.nc','a') as ds:
            ds.createDimension('shared_RCCZ',4)
            ds.createVariable('RCCZ','f8',('shared_RCCZ',))[:]=[.1,.2,.3,.4]
        self.assertFalse(any(f['category']=='pft_parameters' for f in self.errors()))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.nml = self.root / 'US-Tst.namelist'
        self.model = pre.ROOT.parent
        weather = pre.module('.agents/skills/ecosim-climate-readiness/tests/test_climate_readiness.py', 'weather_fixture')
        weather.weather(self.root / 'weather.nc', [2001, 2002])
        write_grid(self.root / 'grid-seed.nc')
        with nc.Dataset(self.root/'grid-seed.nc') as src, nc.Dataset(self.root/'grid.nc','w') as dst:
            dst.createDimension('ntopou',1)
            dst.createDimension('nlevs',20)
            for name,var in src.variables.items():
                new=dst.createVariable(name,var.dtype,var.dimensions,fill_value=getattr(var,'_FillValue',None))
                new.setncatts({k:var.getncattr(k) for k in var.ncattrs() if k!='_FillValue'})
                if var.ndim==2:new[:,:4]=var[:]
                else:new[:]=var[:]
        with nc.Dataset(self.root / 'grid.nc', 'a') as ds:
            for name in pre.required_reads(self.model / 'f90src/IOutils/readimod.F90', 'grid_nfid', ['fAeroScalar']):
                if name not in ds.variables:
                    ds.createVariable(name, 'f8', ('ntopou',))[:] = 1
            ds['IETYPG'][:] = 0
        with nc.Dataset(self.root / 'pft.nc', 'w') as ds:
            for dim, size in [('npfts',1),('npft',1),('nkopenclms',1),('char',6),('JLI',4)]:
                ds.createDimension(dim,size)
            char = dict(pfts='npfts', pfts_short='npft', pfts_long='npft',
                        koppen_clim_no='nkopenclms', koppen_clim_short='nkopenclms', koppen_clim_long='nkopenclms')
            schema = pre.required_reads(self.model / 'f90src/IOutils/PlantInfoMod.F90', 'pft_nfid', ['IROOTJK','CANHT'], procedure='ReadPlantTraitTable')
            for name in schema:
                if name in char:
                    var=ds.createVariable(name,'S1',(char[name],'char'))
                    var[:]=np.array(list('GRAS00'),dtype='S1')
                else:
                    ds.createVariable(name,'f8',('npfts','JLI') if name=='CLASS' else ('npfts',))[:]=1
        with nc.Dataset(self.root / 'ghg.nc', 'w') as ds:
            ds.createDimension('time',24)
            ds.createVariable('year','f8',('time',))[:]=2001+np.arange(1,25)/12
            for name,value,unit in [('CO2',380,'ppm'),('CH4',1800,'ppb'),('N2O',320,'ppb')]:
                v=ds.createVariable(name,'f8',('time',));v[:]=value;v.units=unit
        with nc.Dataset(self.root / 'plant.nc','w') as ds:
            for name,size in [('year',2),('ntopou',1),('maxpfts',5),('maxpmgt',24),('char',128)]:
                ds.createDimension(name,size)
            ds.createVariable('year','i4',('year',))[:]=[2001,2002]
            for name in ('NH1','NV1','NH2','NV2','NZ'):
                ds.createVariable(name,'i4',('ntopou',))[:]=1
            ds.createVariable('pft_dflag','i4')[:]=1
            v=ds.createVariable('nmgnts','i4',('year','ntopou','maxpfts'),fill_value=-9999)
            v[:,:,0]=0  # inactive slot deliberately remains masked
            for name in ('pft_type','pft_pltinfo','pft_mgmt'):
                dims=('year','ntopou','maxpfts')+(('maxpmgt',) if name=='pft_mgmt' else ())+('char',)
                v=ds.createVariable(name,'S1',dims);v[:]=b' '
                if name=='pft_type':
                    v[:,:,0,:6]=np.array(list('GRAS00'),dtype='S1')
                elif name=='pft_pltinfo':
                    for i,year in enumerate([2001,2002]):
                        value=f'0101{year} 1 0.01'
                        v[i,0,0,:len(value)]=np.array(list(value),dtype='S1')
        soil=pre.module('.agents/skills/ecosim-soil-mgmt/scripts/soil_mgmt_excel_bridge.py','soil_fixture')
        soil.config_to_nc(dict(years=[2001,2002],topo_units=[dict(NH1=1,NV1=1,NH2=1,NV2=1,years={str(y):dict(fertf='NO',tillf='NO',irrigf='NO') for y in [2001,2002]})]),self.root/'soil.nc')
        self.nml.write_text("""&ecosim
case_name='US-Tst'
start_date='20010101000000'
continue_run=.false.
forc_periods=2001,2002,1,0,0,0,0,0,0
pft_file_in='pft.nc'
grid_file_in='grid.nc'
pft_mgmt_in='plant.nc'
soil_mgmt_in='soil.nc'
atm_ghg_in='ghg.nc'
clm_hour_file_in='weather.nc'
clm_factor_in='NO'
/
&ecosim_time
delta_time=3600.
stop_n=2
stop_option='nyears'
/
""")

    def report(self):
        return pre.validate(self.nml)

    def errors(self, report=None):
        return [f for f in (report or self.report())['findings'] if f['severity']=='error']

    def edit(self, filename, name, index, value):
        with nc.Dataset(self.root/filename,'a') as ds:
            ds[name][index]=value

    def test_van_genuchten_fields_depend_on_selected_scheme(self):
        with nc.Dataset(self.root/'grid.nc', 'a') as ds:
            for name in ('VG_ALPHA', 'VG_N', 'VG_THETA_R', 'VG_L'):
                if name in ds.variables:
                    ds.renameVariable(name, 'unused_' + name)
        self.assertFalse(self.errors())
        self.nml.write_text(self.nml.read_text().replace('&ecosim\n',
                            "&ecosim\nsoil_hydraulic_scheme='van_genuchten'\n"))
        errors = self.errors()
        self.assertTrue(any('VG_ALPHA' in x['message'] for x in errors))
        self.assertFalse(any('VG_L' in x['message'] for x in errors))

    def test_precipitation_plausibility_findings_reach_case_preflight(self):
        with nc.Dataset(self.root/'weather.nc', 'a') as ds:
            ds['RAINH'][:] = .4
            ds.precip_climatology_mm = 790.37
            ds.precip_climatology_source = 'test reference'
        report = pre.validate(self.nml)
        codes = [f['category'] for f in report['findings']]
        self.assertIn('climate:precipitation_annual_climatology_mismatch', codes)
        self.assertIn('climate:precipitation_tower_unverified', codes)

    def test_complete_inputs_pass_with_scientific_warnings_and_unused_padding(self):
        report=self.report()
        self.assertEqual(self.errors(report),[])
        self.assertEqual(report['status'],'ready_with_warnings')
        self.assertEqual(report['model_years'],[2001,2002])
        self.assertEqual(len(report['inputs']['grid_file_in']['sha256']),64)

    def test_namelist_typo_and_wrong_types_block(self):
        for extra in ('grid_mod=1','continue_run=1','hist_mfilt=-2'):
            with self.subTest(extra=extra):
                text=self.nml.read_text().replace('continue_run=.false.',extra)
                self.assertEqual(pre.validate(self.nml,text=text)['status'],'invalid')

    def test_strict_unsupported_syntax_blocks(self):
        text=self.nml.read_text().replace("case_name='US-Tst'", "hist_fincl1(1)='ECO_GPP_col'")
        self.assertTrue(self.errors(pre.validate(self.nml,text=text)))

    def test_missing_file_and_unsupported_factor_block(self):
        for key,value in [('pft_file_in','absent.nc'),('clm_factor_in','pft.nc')]:
            text=self.nml.read_text()
            import re
            text=re.sub(key+r"='[^']*'",key+"='"+value+"'",text)
            self.assertEqual(pre.validate(self.nml,text=text)['status'],'invalid')

    def test_full_period_climate_gap_and_short_scope(self):
        self.edit('weather.nc','TMPH',(1,200,0,0),1e30)
        self.assertTrue(self.errors())
        self.assertFalse(self.errors(pre.validate(self.nml,text=self.nml.read_text().replace('stop_n=2','stop_n=1'))))

    def test_ghg_uses_model_year_not_cycled_weather_year(self):
        text=self.nml.read_text().replace("start_date='20010101000000'","start_date='19990101000000'")
        errors=self.errors(pre.validate(self.nml,text=text))
        self.assertTrue(any(f['category']=='greenhouse_gases' for f in errors))

    def test_ghg_wrong_units_and_missing_month_block(self):
        with nc.Dataset(self.root/'ghg.nc','a') as ds:ds['CH4'].units='ppm'
        self.assertTrue(any(f['category']=='greenhouse_gases' for f in self.errors()))
        with nc.Dataset(self.root/'ghg.nc','a') as ds:
            ds['CH4'].units='ppb';ds['year'][10]=2001.5
        self.assertTrue(any(f['category']=='greenhouse_gases' for f in self.errors()))

    def constant_plant_file(self):
        """A single record with a label outside the requested forcing years."""
        source = self.root / 'plant.nc'
        scratch = self.root / 'constant.nc'
        with nc.Dataset(source) as src, nc.Dataset(scratch, 'w') as dst:
            for name, dim in src.dimensions.items():
                dst.createDimension(name, 1 if name == 'year' else len(dim))
            for name, var in src.variables.items():
                out = dst.createVariable(name, var.dtype, var.dimensions,
                                         fill_value=getattr(var, '_FillValue', None))
                out.setncatts({k: var.getncattr(k) for k in var.ncattrs() if k != '_FillValue'})
                out[...] = var[:1] if var.dimensions and var.dimensions[0] == 'year' else var[...]
            dst['pft_dflag'][...] = 0
            dst['year'][:] = [1999]
        scratch.replace(source)

    def test_constant_vegetation_does_not_need_annual_coverage(self):
        self.constant_plant_file()
        self.assertFalse(self.errors())

    def test_constant_vegetation_still_checks_active_pft_and_event_counts(self):
        self.constant_plant_file()
        self.edit('plant.nc', 'nmgnts', (0,0,0), 25)
        self.assertTrue(any(f['category'] == 'plant_management' for f in self.errors()))
        self.edit('plant.nc', 'nmgnts', (0,0,0), 0)
        self.edit('plant.nc', 'pft_type', (0,0,0,slice(0,6)), np.array(list('BADPFT'), dtype='S1'))
        self.assertTrue(any(f['category'] == 'plant_management' for f in self.errors()))

    def test_constant_mode_rejects_ambiguous_extra_records(self):
        self.edit('plant.nc', 'pft_dflag', (), 0)
        self.assertTrue(any('exactly one reusable' in f['message'] for f in self.errors()))

    def test_runtime_planting_layouts_and_groupx_validation(self):
        for suffix in ('', ' 2.0', ' 0 -1', ' 1 12.5'):
            with self.subTest(suffix=suffix):
                value = '01012001 1 0.01' + suffix
                self.edit('plant.nc', 'pft_pltinfo', (0, 0, 0, slice(None)), b' ')
                self.edit('plant.nc', 'pft_pltinfo', (0, 0, 0, slice(0, len(value))),
                          np.array(list(value), dtype='S1'))
                self.assertFalse(self.errors())
        for suffix in (' 2 12', ' 1 -1', ' 1 nan', ' 1 inf', ' 1 12 extra'):
            with self.subTest(suffix=suffix):
                value = '01012001 1 0.01' + suffix
                self.edit('plant.nc', 'pft_pltinfo', (0, 0, 0, slice(None)), b' ')
                self.edit('plant.nc', 'pft_pltinfo', (0, 0, 0, slice(0, len(value))),
                          np.array(list(value), dtype='S1'))
                self.assertTrue(any(f['category'] == 'plant_management' for f in self.errors()))

    def test_annual_mode_still_requires_every_forcing_year(self):
        self.constant_plant_file()
        self.edit('plant.nc', 'pft_dflag', (), 1)
        self.assertTrue(any('Missing requested years' in f['message'] for f in self.errors()))

    def test_active_management_fill_and_excess_count_block(self):
        self.edit('plant.nc','nmgnts',(0,0,0),-9999)
        self.assertTrue(any(f['category']=='plant_management' for f in self.errors()))
        self.edit('plant.nc','nmgnts',(0,0,0),25)
        self.assertTrue(any(f['category']=='plant_management' for f in self.errors()))

    def test_pft_identifier_and_topographic_mismatch_block(self):
        self.edit('pft.nc','pfts',(0,slice(0,4)),np.array(list('TREE'),dtype='S1'))
        self.assertTrue(any(f['category']=='plant_management' for f in self.errors()))
        self.edit('plant.nc','NH2',0,2)
        self.assertTrue(any('bounds' in f['message'] for f in self.errors()))

    def test_missing_soil_selector_target_blocks(self):
        with nc.Dataset(self.root/'soil.nc','a') as ds:
            ds['fertf'][0,0,:]=np.array(list('missing   '),dtype='S1')
        self.assertTrue(any(f['category']=='soil_management' for f in self.errors()))

    def test_input_change_invalidates_fresh_assessment_and_persists_failure(self):
        before=self.report()['inputs']['pft_file_in']['sha256']
        self.edit('pft.nc','VCMX',0,float('nan'))
        report=self.report()
        self.assertNotEqual(before,report['inputs']['pft_file_in']['sha256'])
        with redirect_stdout(io.StringIO()),self.assertRaises(pre.PreflightError):
            pre.enforce(self.nml)
        saved=json.loads(self.nml.with_suffix('.preflight.json').read_text())
        self.assertEqual(saved['status'],'invalid')


if __name__=='__main__':unittest.main()
