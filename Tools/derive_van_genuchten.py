#!/usr/bin/env python3
"""Estimate ordinary-soil VG profiles with Rosetta3, preserving EcoSIM FC/WP.

Report-only unless --output is supplied. Never modifies the source grid or
namelist. The caller explicitly declares that stored inputs use EcoSIM's matrix
volume basis; this is an assumption, not independent field verification.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile

import netCDF4 as nc
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Tools.soil_volume_checks import CONSTANTS, particle_density

ROSETTA_VERSION = '0.3.2'
PARAMETERS = ('theta_r', 'theta_s', 'alpha_cm-1', 'n', 'Ksat_cm_day-1',
              'K0_cm_day-1', 'L')
VG_FIELDS = {
    'VG_THETA_R': ('m3 m-3', 'van Genuchten residual matrix water content'),
    'VG_ALPHA': ('cm-1', 'van Genuchten inverse suction-head scale'),
    'VG_N': ('1', 'van Genuchten retention shape exponent'),
    'VG_L': ('1', 'Mualem pore-connectivity exponent'),
}
REFERENCES = ['https://github.com/usda-ars-ussl/rosetta-soil',
              'https://doi.org/10.1016/j.jhydrol.2017.01.004']


def model_gravity_mpa_per_m(constants=CONSTANTS):
    """Resolve the model gravity expression, including its imported constant.

    Reject unfamiliar declarations instead of accepting a numeric RHS prefix.
    mGravAccelerat is a product, not a literal 1.e-3 MPa/m.
    """
    constants = Path(constants)
    text = constants.read_text()
    data_constants = constants.with_name('data_const_mod.F90')
    number = r'([\d.Ee+-]+)_(?:r8|R8)'
    scale = re.search(r'\bmGravAccelerat\s*=\s*'+number+r'\s*\*\s*GravAcceleration\s*(?:!.*)?$', text, re.I | re.M)
    gravity = re.search(r'\bDAT_CONST_G\s*=\s*'+number+r'\s*(?:!.*)?$', data_constants.read_text(), re.I | re.M)
    alias = re.search(r'\bGravAcceleration\s*=>\s*DAT_CONST_G\b', text, re.I)
    if not scale or not gravity or not alias:
        raise ValueError('Cannot resolve complete model gravity expression and import')
    return float(scale[1])*float(gravity[1])


def sha256(path):
    """Hash an input or generated artifact without reading it all into memory."""
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def same_values(a, b):
    """Compare raw values exactly, treating preserved NaNs as identical."""
    a, b = np.asarray(a), np.asarray(b)
    if a.dtype.kind in 'fc' and b.dtype.kind in 'fc':
        return np.array_equal(a, b, equal_nan=True)
    return np.array_equal(a, b)


def water_content(head_cm, theta_r, theta_s, alpha, n):
    """Evaluate constrained-m VG retention for nonnegative suction head [cm]."""
    head = np.asarray(head_cm, dtype=float)
    if np.any(head < 0):
        raise ValueError('Suction head must be nonnegative')
    with np.errstate(divide='ignore'):
        log_term = np.logaddexp(0, n*(math.log(alpha)+np.log(head)))
    return theta_r+(theta_s-theta_r)*np.exp(-(1-1/n)*log_term)


def relative_conductivity(se, n, ell=.5):
    """Evaluate normalized Mualem conductivity, including exact endpoints."""
    se = np.asarray(se, dtype=float)
    if np.any((se < 0) | (se > 1)):
        raise ValueError('Effective saturation must be in [0,1]')
    m = 1-1/n
    with np.errstate(divide='ignore', invalid='ignore'):
        log_se = np.log(se)
        inner = -np.expm1(m*np.log1p(-np.exp(log_se/m)))
        result = np.exp(ell*log_se)*inner**2
    return np.where(se == 0, 0., np.where(se == 1, 1., result))


def fit_anchors(theta_r, phi, fc, wp, heads_cm):
    """Keep theta_r and model porosity fixed; solve alpha,n from two anchors.

    Bisection in n avoids a SciPy dependency. Logarithms prevent overflow near
    n=1. Bounds are numerical limits, not claimed biological prior ranges.
    """
    h1, h2 = heads_cm
    if not (0 <= theta_r < wp < fc < phi < 1 and 0 < h1 < h2):
        raise ValueError('Need 0 <= theta_r < WP < FC < model porosity < 1 and ordered heads')
    a = -math.log((fc-theta_r)/(phi-theta_r))
    b = -math.log((wp-theta_r)/(phi-theta_r))

    def logexpm1(x):
        return x+math.log(-math.expm1(-x))

    def residual(n):
        m = 1-1/n
        return (logexpm1(b/m)-logexpm1(a/m))/n-math.log(h2/h1)

    lo, hi = 1+1.e-8, 1000.
    if not (residual(lo) > 0 > residual(hi)):
        raise ValueError('No resolvable constrained-m VG fit within 1 < n <= 1000')
    for _ in range(100):
        mid = (lo+hi)/2
        if residual(mid) > 0:
            lo = mid
        else:
            hi = mid
    n = (lo+hi)/2
    alpha = math.exp(logexpm1(a/(1-1/n))/n-math.log(h1))
    fitted = water_content(np.array(heads_cm), theta_r, phi, alpha, n)
    if not np.allclose(fitted, [fc, wp], rtol=0, atol=1.e-8):
        raise ValueError('VG anchor fit failed its water-content check')
    return alpha, n


def read_values(ds, name, dimensions, allowed_units=None):
    """Reject ambiguous dimensions/units rather than guessing conversion factors."""
    if name not in ds.variables:
        raise ValueError(f'Missing grid variable {name}')
    v = ds[name]
    if v.dimensions != dimensions:
        raise ValueError(f'{name} must have dimensions {dimensions}, got {v.dimensions}')
    if allowed_units and getattr(v, 'units', '').strip() not in allowed_units:
        raise ValueError(f'{name}: expected units in {sorted(allowed_units)}, got {getattr(v, "units", None)!r}')
    return np.ma.filled(v[:].astype(float), np.nan)


def predict(inputs):
    """Run the pinned API explicitly in arithmetic/linear output space."""
    try:
        from rosetta import rosetta
    except ImportError as exc:
        raise ValueError('Install optional dependencies: python -m pip install -r requirements-soil-hydraulics.txt') from exc
    installed = version('rosetta-soil')
    if installed != ROSETTA_VERSION:
        raise ValueError(f'Expected rosetta-soil=={ROSETTA_VERSION}, found {installed}; API output conventions can differ')
    mean, std, codes = rosetta(3, inputs, estimate_type='arith')
    if (np.shape(mean) != (len(inputs), 7) or np.shape(std) != (len(inputs), 7)
            or not np.all(np.asarray(codes) == 5)
            or not np.all(np.isfinite(mean)) or not np.all(np.isfinite(std))):
        raise ValueError('Rosetta did not return finite model-5 predictions for every supplied layer')
    return mean, std, codes


def derive(grid, input_volume_basis, ell=.5):
    """Validate supplied layers, predict priors and reconcile the retention curve."""
    if input_volume_basis != 'ecosim-matrix':
        raise ValueError('Declare input_volume_basis=ecosim-matrix; this tool performs no bulk-to-matrix conversion')
    if not np.isfinite(ell):
        raise ValueError('VG_L must be finite')
    grid = Path(grid).resolve()
    records, inputs, warnings = [], [], []
    dims = ('ntopou', 'nlevs')
    with nc.Dataset(grid) as ds:
        if not all(name in ds.dimensions for name in dims):
            raise ValueError('Grid requires ntopou and nlevs dimensions')
        selectors = {n: read_values(ds, n, ('ntopou',)) for n in ('NUI', 'NJ', 'NL1', 'NL2')}
        units = {
            'CSAND': {'kg Mg-1', 'g kg-1'}, 'CSILT': {'kg Mg-1', 'g kg-1'},
            'BKDSI': {'Mg m-3', 'g cm-3'}, 'CORGC': {'kg C/Mg soil', 'kg Mg-1', 'g kg-1'},
            'FC': {'m3 m-3'}, 'WP': {'m3 m-3'}, 'CDPTH': {'m'},
            'SCNV': {'mm h-1'}, 'SCNH': {'mm h-1'}, 'FHOL': {'m3 m-3', 'none', '1'},
            'ROCK': {'m3 m-3', 'none', '1'},
        }
        data = {n: read_values(ds, n, dims, u) for n, u in units.items()}
        pressure = {n: read_values(ds, n, ('ntopou',), {'MPa'}) for n in ('PSIFC', 'PSIWP')}
        # Same pressure/head conversion as readimod, resolving the full RHS.
        gravity = model_gravity_mpa_per_m()
        for unit in range(len(ds.dimensions['ntopou'])):
            sel = [selectors[n][unit] for n in ('NUI', 'NJ', 'NL1', 'NL2')]
            if not np.all(np.isfinite(sel)) or any(x != int(x) for x in sel):
                raise ValueError(f'Invalid layer selectors in topographic unit {unit+1}')
            first, nj, nl1, nl2 = map(int, sel)
            last = nj+nl1
            if not (1 <= first <= nj <= last <= len(ds.dimensions['nlevs'])) or min(nl1, nl2) < 0:
                raise ValueError(f'Invalid supplied-layer range in topographic unit {unit+1}')
            if not (np.isclose(pressure['PSIFC'][unit], -.033, atol=1.e-7, rtol=0)
                    and np.isclose(pressure['PSIWP'][unit], -1.5, atol=1.e-7, rtol=0)):
                raise ValueError('Rosetta model 5 requires FC at -0.033 MPa and WP at -1.5 MPa')
            heads = [-100*pressure[n][unit]/gravity for n in ('PSIFC', 'PSIWP')]
            previous_depth = 0.
            for layer in range(first-1, last):
                row = {n: float(v[unit, layer]) for n, v in data.items()}
                context = f'unit {unit+1}, layer {layer+1}'
                if not all(np.isfinite(x) for x in row.values()):
                    raise ValueError(f'{context}: missing/nonfinite supplied soil inputs')
                if not (0 <= row['CSAND'] <= 1000 and 0 <= row['CSILT'] <= 1000
                        and row['CSAND']+row['CSILT'] <= 1000 and .5 <= row['BKDSI'] <= 2
                        and row['CORGC'] >= 0 and 0 <= row['FHOL'] < 1 and 0 <= row['ROCK'] < 1
                        and row['CDPTH'] > previous_depth and min(row['SCNV'], row['SCNH']) > 0):
                    raise ValueError(f'{context}: invalid texture, density, carbon, geometry, pore fractions or Ksat')
                phi = float(1-row['BKDSI']/particle_density(row['CORGC']))
                if not 0 < row['WP'] < row['FC'] < phi < 1:
                    raise ValueError(f'{context}: require 0 < WP < FC < model porosity < 1; porosity={phi}')
                if row['CORGC'] >= 120:
                    raise ValueError(f'{context}: organic-soil material needs a separate hydraulic parameterization review')
                if row['FHOL'] > 0 or row['ROCK'] > 0:
                    warnings.append(f'{context}: matrix-basis inputs assumed; source rock/macropore measurement support remains unverified')
                inputs.append([row['CSAND']/10, row['CSILT']/10,
                               (1000-row['CSAND']-row['CSILT'])/10,
                               row['BKDSI'], row['FC'], row['WP']])
                records.append(dict(topographic_unit=unit+1, layer=layer+1,
                                    bottom_m=row['CDPTH'], model_porosity=phi,
                                    grid_inputs=row, heads_cm=heads))
                previous_depth = row['CDPTH']
    mean, std, codes = predict(inputs)
    for row, sample, avg, sd, code in zip(records, inputs, mean, std, codes):
        tr = float(avg[0])
        a, n = fit_anchors(tr, row['model_porosity'], sample[4], sample[5], row['heads_cm'])
        if ell <= -2/(1-1/n):
            raise ValueError('VG_L must exceed -2/m for every fitted layer')
        head = np.geomspace(.01, 1.e8, 200)
        theta = water_content(head, tr, row['model_porosity'], a, n)
        kr = relative_conductivity(np.linspace(0, 1, 201), n, ell)
        if (not np.all(np.isfinite(theta)) or np.any(np.diff(theta) > 1.e-12)
                or not np.all(np.isfinite(kr)) or np.any(np.diff(kr) < -1.e-12)
                or np.any((kr < 0) | (kr > 1))):
            raise ValueError('Fitted retention/conductivity failed monotonicity/range checks')
        row.update(rosetta_input=sample, rosetta_model=int(code),
                   rosetta_mean=dict(zip(PARAMETERS, map(float, avg))),
                   rosetta_bootstrap_std=dict(zip(PARAMETERS, map(float, sd))),
                   fitted=dict(VG_THETA_R=tr, VG_ALPHA=a, VG_N=n, VG_L=ell),
                   anchor_water_content=water_content(row['heads_cm'], tr, row['model_porosity'], a, n).tolist(),
                   rosetta_Ksat_mm_h=float(avg[4]*10/24))
    return dict(status='estimated_not_field_validated', created_utc=datetime.now(timezone.utc).isoformat(),
                source_grid=str(grid), source_sha256=sha256(grid),
                model_constants=str(CONSTANTS), model_constants_sha256=sha256(CONSTANTS),
                model_data_constants=str(CONSTANTS.with_name('data_const_mod.F90')),
                model_data_constants_sha256=sha256(CONSTANTS.with_name('data_const_mod.F90')),
                gravity_MPa_per_m=gravity,
                tool_sha256=sha256(__file__), rosetta_package_version=ROSETTA_VERSION,
                rosetta_version=3, estimate_type='arith', input_volume_basis=input_volume_basis,
                method='Fix Rosetta3 theta_r and current model porosity; refit alpha,n to stored FC/WP; retain SCNV/SCNH',
                uncertainty='Raw Rosetta bootstrap standard deviations only; not propagated through the constrained refit or a site confidence interval',
                warnings=warnings+['Pedotransfer estimates are not independent validation of FC/WP or conductivity.',
                    'K0 and fitted Rosetta L are diagnostic only; output uses existing Ksat and the specified VG_L.',
                    'Porosity is a cold-start estimate and evolves in EcoSIM; the exact anchor fit applies to this initial porosity.'],
                references=REFERENCES, layers=records)


def write_grid(source, output, report):
    """Append only VG profiles/metadata to a new copy and verify readback."""
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output or output.exists():
        raise ValueError('Output must be a new file distinct from the source grid')
    if sha256(source) != report['source_sha256']:
        raise ValueError('Source grid changed after parameter derivation')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        scratch = Path(tmp)/'grid.nc'
        shutil.copy2(source, scratch)
        with nc.Dataset(scratch, 'a') as ds:
            for name, (units, long_name) in VG_FIELDS.items():
                if name in ds.variables:
                    raise ValueError('Source already has VG fields; use its original pre-VG grid for a new derivation')
                v = ds.createVariable(name, 'f8', ('ntopou', 'nlevs'), fill_value=-999.9)
                v.units, v.long_name = units, long_name
                v.source = 'Rosetta3 prior constrained to EcoSIM FC/WP and initial matrix porosity'
                v.volume_basis = 'EcoSIM micropore-domain soil volume (matrix including solids and matrix pores)'
                for row in report['layers']:
                    v[row['topographic_unit']-1, row['layer']-1] = row['fitted'][name]
            ds.rosetta_source_sha256 = report['source_sha256']
            ds.rosetta_package_version = ROSETTA_VERSION
            ds.rosetta_method = report['method']
            ds.history = getattr(ds, 'history', '')+'\n'+report['created_utc']+' derive_van_genuchten.py: added VG profiles'
        with nc.Dataset(source) as before, nc.Dataset(scratch) as after:
            for name in before.variables:
                a, b = before[name], after[name]
                # Compare storage values, including padding/NaNs, rather than
                # treating equal masked fill cells as an apparent difference.
                a.set_auto_maskandscale(False)
                b.set_auto_maskandscale(False)
                if (a.dimensions != b.dimensions or a.dtype != b.dtype
                        or a.ncattrs() != b.ncattrs()
                        or any(not same_values(a.getncattr(k), b.getncattr(k)) for k in a.ncattrs())
                        or not same_values(a[:], b[:])):
                    raise ValueError(f'Unexpected change to existing variable {name}')
            for row in report['layers']:
                for name, value in row['fitted'].items():
                    if after[name][row['topographic_unit']-1, row['layer']-1] != value:
                        raise ValueError(f'VG readback mismatch: {name}')
        # Exclusive creation also protects an output created concurrently.
        with output.open('xb') as dest, scratch.open('rb') as src:
            shutil.copyfileobj(src, dest)
    report['output_grid'] = str(output)
    report['output_sha256'] = sha256(output)
    report['readback'] = 'passed: existing variables/attributes preserved; supplied-layer VG values exact'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grid', type=Path, required=True)
    parser.add_argument('--input-volume-basis', choices=['ecosim-matrix'], required=True,
                        help='Explicitly assume stored density/FC/WP use the model matrix basis; no conversion is performed')
    parser.add_argument('--ell', type=float, default=.5, help='Output VG_L (default: 0.5)')
    parser.add_argument('--report', type=Path, required=True, help='New JSON provenance/report path')
    parser.add_argument('--output', type=Path, help='Optional new grid copy; omission is report-only')
    args = parser.parse_args()
    try:
        if args.report.exists() or args.report.resolve() == args.grid.resolve():
            raise ValueError('Report must be a new file distinct from the source grid')
        if args.output and (args.output.exists() or args.output.resolve() in (args.grid.resolve(), args.report.resolve())):
            raise ValueError('Output, report and source must be distinct; outputs must not already exist')
        report = derive(args.grid, args.input_volume_basis, args.ell)
        if args.output:
            write_grid(args.grid, args.output, report)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x') as handle:
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write('\n')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f'Estimated {len(report["layers"])} supplied layers; report: {args.report}')
    if args.output:
        print(f'Grid copy: {args.output}; select soil_hydraulic_scheme="van_genuchten" in a separate case to use it.')


if __name__ == '__main__':
    main()
