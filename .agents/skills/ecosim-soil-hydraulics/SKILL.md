---
name: ecosim-soil-hydraulics
description: Estimate layerwise van Genuchten–Mualem parameters from existing EcoSIM soil grids with local Rosetta3, reconcile FC/WP with model porosity, and write validated grid copies with provenance. Use for preparing VG hydraulic inputs or comparing pedotransfer estimates; not for climate or plant-trait processing.
---

# EcoSIM soil hydraulic parameters

Use `Tools/derive_van_genuchten.py` from the ecosim-agent root. This is optional
preprocessing; Rosetta is not called by the Fortran model or by ordinary grid
extraction. Install into the selected Python environment with:

```bash
python -m pip install -r requirements-soil-hydraulics.txt
```

The dependency is pinned to `rosetta-soil==0.3.2` (Python >=3.11) because API
versions differ in parameter transformations. Prediction runs locally with
packaged weights. No site data are sent to an external service.

## Inputs and scientific choices

Validate the actual selected soil grid using `ecosim-data-readiness`. Review
[the soil-volume contract](../ameriflux-surgo-grid-extract/references/soil_volume_contract.md)
before declaring the input basis. The command requires the explicit assumption
`--input-volume-basis ecosim-matrix`: existing BKDSI, FC and WP are used as
EcoSIM matrix-domain values. This is not proof that the original measurements
had that support. No automatic density, rock or macropore conversion occurs.
Unresolved source-volume evidence remains visible in the report.

Current support is ordinary mineral-soil profiles with dimensions
`(ntopou,nlevs)`, valid supplied-layer selectors NUI/NJ/NL1/NL2, texture
CSAND/CSILT in kg/Mg, BKDSI in Mg/m3, CORGC in kg C/Mg soil, existing positive
SCNV/SCNH in mm/h, and explicit FC/WP in m3/m3 at -0.033/-1.5 MPa. ROCK, FHOL
and CDPTH are also validated. Organic-soil material (CORGC >=120 kg/Mg),
negative estimation flags, missing/ambiguous units and other FC pressures
need separate preparation; the command fails instead of silently falling back
to a weaker Rosetta model. Padded or model-derived layers are not observations.

Rosetta version 3, model 5 uses texture percentages, bulk density, theta33 and
theta1500. The tool explicitly requests arithmetic/linear predictions and
records raw means and bootstrap standard deviations for all seven outputs.
It fixes Rosetta theta_r, computes initial matrix porosity using the current
EcoSIM constants/mixing rule, and refits alpha/n to both stored FC/WP anchors.
This is a constrained PTF estimate, not an independent retention calibration.
If theta_r is incompatible with WP or porosity, stop and review the inputs;
do not clip theta_r merely to obtain a runnable case.

The report records the complete pressure/head conversion and hashes both
EcoSimConst.F90 and data_const_mod.F90. Resolve mGravAccelerat including its
imported gravity factor, not just the first numeric token of its expression.
Older reports without `gravity_MPa_per_m` need re-derivation. Honor any
`INVALIDATION.json` beside an earlier candidate and do not use that grid.

Output contains VG_THETA_R [m3/m3 matrix], VG_ALPHA [cm-1], VG_N [1] and VG_L
[1]. Default VG_L=0.5 can be changed explicitly with `--ell`; existing
SCNV/SCNH are retained. Rosetta Ksat, K0 and L remain diagnostics. K0 is not
interchangeable with the existing saturated conductivity. Raw PTF uncertainties
are not uncertainties of the refitted parameters. Porosity evolves in EcoSIM,
so the exact FC/WP fit applies to its initial porosity only.

## Run and inspect

Report-only assessment:

```bash
python Tools/derive_van_genuchten.py \
  --grid /path/to/original_grid.nc --input-volume-basis ecosim-matrix \
  --report result/SITE/vg_assessment.json
```

Add `--output result/SITE/grid_vg.nc` to write a new grid copy. Source, report
and output paths must be distinct, and outputs must not exist. For a project
in `work-space`, put candidate inputs/reports in that case's `experiments/`
and comparisons in `evaluations/`, honoring project instructions. Do not edit
historical input copies or switch a live namelist as part of derivation.

Inspect every layer's raw versus fitted parameters, model porosity, anchor
checks, conductivity comparison and warnings. The writer verifies VG readback
and preservation of existing grid variables/attributes (including DMeff).
It leaves padded levels unset; EcoSIM inherits deeper-layer VG parameters
through SetDeepSoil. No measured porosity or new independent conductivity
evidence is created by this workflow. Reconcile wet-end retention and K(theta)
against measurements when available; matching FC/WP alone does not verify K.

To use the candidate, select its grid in a separate case and set
`soil_hydraulic_scheme='van_genuchten'`. Run whole-case preflight and the
normal run-folder smoke workflow before production. The derivation tool
does not modify namelists, run the model or certify restart compatibility.
If maintaining a companion CDL, regenerate it from the new NetCDF using
`ncdump`; never reuse the original grid's CDL for the VG copy.

Sources: [USDA-ARS implementation](https://github.com/usda-ars-ussl/rosetta-soil),
[Rosetta3](https://doi.org/10.1016/j.jhydrol.2017.01.004).
