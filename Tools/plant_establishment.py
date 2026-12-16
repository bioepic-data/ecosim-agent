"""Warn about establishment failures in existing smoke-run output (no model launch)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import netCDF4 as nc
import numpy as np


FIELDS = ('Growth_Stage_pft', 'EmergHeight_pft', 'CAN_GPP_pft',
          'SHOOT_C_pft', 'Root_C_pft', 'LEAF_C_pft', 'SHOOT_NONSTC_pft')


def assess(fields, failure_records=(), planted_slots=()):
    """Separate planting evidence, emergence, activity and unresolved coverage.

    Inputs are masked arrays indexed (record, PFT). A positive population or a
    selected management slot alone does not demonstrate that planting happened.
    No generic deadline or minimum canopy size is imposed on different PFTs.
    """
    warnings = [str(line) for line in failure_records]
    if not fields:
        return {'status': 'warning', 'warnings': warnings + [
            'Establishment unverified: no usable PFT establishment diagnostics.'], 'pfts': []}
    n = next(iter(fields.values())).shape[1]
    result = []
    for j in range(n):
        maxima = {}
        for name, values in fields.items():
            a = np.ma.asarray(values[:, j]).compressed()
            a = a[np.isfinite(a)]
            if len(a):
                maxima[name] = float(a.max())
        if not maxima:  # masked inactive padding
            continue
        pools = ('SHOOT_C_pft', 'Root_C_pft', 'LEAF_C_pft', 'SHOOT_NONSTC_pft')
        biomass = any(maxima.get(k, 0) > 1.e-12 for k in pools)
        confirmed = j+1 in planted_slots
        started = biomass or confirmed
        emerged = maxima.get('Growth_Stage_pft', 0) > 0 or maxima.get('EmergHeight_pft', 0) > 0
        active = maxima.get('CAN_GPP_pft', 0) > 1.e-12
        if active:
            status = 'activity_observed'
        elif started and not emerged:
            status = 'warning'
            warnings.append(f'PFT slot {j+1}: planting or plant biomass/reserves was confirmed, but no emergence '
                            'or positive canopy GPP was observed. Establishment was not '
                            'demonstrated within this run; check planting date, growing-season '
                            'coverage and failure/reset logs before calling it a dead seedling.')
        elif started or emerged:
            status = 'warning'
            warnings.append(f'PFT slot {j+1}: plant/emergence evidence is present, but positive '
                            'canopy GPP is absent or unverified; inspect establishment and '
                            'diagnostic coverage.')
        else:
            status = 'planting_not_observed'
        result.append({'pft_slot': j+1, 'status': status, 'biomass_or_reserves_observed': biomass,
                       'planting_confirmed_by_caller': confirmed,
                       'emergence_observed': emerged, 'positive_GPP_observed': active,
                       'maxima': maxima})
    if not any(k in fields for k in ('Growth_Stage_pft', 'EmergHeight_pft', 'CAN_GPP_pft')):
        warnings.append('Establishment unverified: emergence and canopy-GPP fields are missing.')
    for slot in sorted(set(planted_slots) - {r['pft_slot'] for r in result}):
        warnings.append(f'PFT slot {slot}: planting was confirmed but usable history '
                        'diagnostics are unavailable; establishment remains unverified.')
    return {'status': 'warning' if warnings else ('observed' if any(
                r['positive_GPP_observed'] for r in result) else 'not_observed'),
            'warnings': warnings, 'pfts': result,
            'scope': 'PFT-slot history screen, not a per-cohort or rotation-year certification; '
                     'population alone is not proof of planting. Missing fields and short/late '
                     'planting windows cannot establish biological failure.'}


def check(smoke_dir: Path, case: str, log: Path | None = None, planted_slots=()):
    """Read all h0 splits and explicit failure logs without modifying raw output."""
    smoke_dir = Path(smoke_dir)
    paths = sorted(smoke_dir.glob(f'{case}.ecosim.h0.*.nc'))
    parts = {k: [] for k in FIELDS}
    missing = set()
    failure_records = []
    if log is not None and Path(log).is_file():
        with Path(log).open(errors='replace') as stream:
            failure_records = [line.strip() for line in stream if 'Failed emergence:' in line]
    try:
        for path in paths:
            with nc.Dataset(path) as d:
                for name in FIELDS:
                    if name not in d.variables:
                        missing.add(name)
                        continue
                    var = d[name]
                    if var.dimensions != ('time', 'pft'):
                        missing.add(name)
                        continue
                    parts[name].append(np.ma.asarray(var[:]))
        # Do not mistake a subset of split files for coverage over the whole run.
        fields = {k: np.ma.concatenate(v) for k, v in parts.items()
                  if paths and len(v) == len(paths)}
        report = assess(fields, failure_records, planted_slots)
    except (OSError, ValueError, IndexError) as exc:
        report = {'status': 'warning', 'warnings': failure_records + [
            f'Establishment unverified: history diagnostic read failed: {exc}'], 'pfts': []}
    report.update(history_files=[str(p) for p in paths], log=str(log) if log else None,
                  missing_fields=sorted(missing), failed_emergence_records=failure_records)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--case', required=True)
    parser.add_argument('--log', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--planted-slot', action='append', type=int, default=[],
                        help='1-based history PFT slot with independently confirmed planting '
                             'inside this run; repeat for several slots, not future scheduled plants')
    args = parser.parse_args()
    result = check(args.run_dir, args.case, args.log, args.planted_slot)
    body = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(body)
    print(body, end='')
    # Scientific warnings do not turn a numerically successful run into a crash.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
