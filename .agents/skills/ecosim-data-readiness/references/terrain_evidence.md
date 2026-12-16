# Terrain evidence and inherited grid values

Use before accepting or changing slope, aspect, grid geometry or directional
runoff boundaries. Numerical validity and successful execution do not establish
that reference/template values belong to the site.

## Evidence and spatial support

- Inspect site-filtered BIF terrain records, site/operator descriptions and
  primary field papers before retaining a reference value. Keep source versions,
  locations, units, measurement/derivation methods and footprint support. If the
  task needs terrain beyond published evidence, use a suitable site-scale DEM
  or field survey; record its resolution, vertical datum, method and uncertainty.
- Separate slope magnitude from downslope direction. Text such as "gentle
  slope (<2%)", "flat" or "very little slope" does not establish an aspect.
  Convert grade to angle using `degrees(atan(percent/100))`; an upper bound is
  not an exact measured slope. Distinguish a two-field mean from a tower-point
  or individual-field value before declaring agreement or a contradiction.
- Distinguish field location ("west field"), crop-row orientation, wind direction
  and a generic soil-series type-pedon aspect from the site's downslope aspect.
  Likewise, boundaries configured to allow eastward runoff are not independent
  evidence of an east-facing field.
- Aspect is circular: compare directions modulo 360, not by ordinary arithmetic
  means. For DEM aggregation, state the footprint and method; near-flat/noisy or
  directionally variable terrain may not support one reliable representative
  aspect. Do not turn a DEM flat/no-data code into a physical angle.

## Trace the actual input convention

Read the selected namelist/grid and follow the current reader into terrain,
radiation and runoff consumers. `ASPX` uses clockwise compass degrees from
north; the current `readimod.F90` converts it to geometric east-zero,
counterclockwise degrees before `StartsMod.F90` and `SurfaceRadiationMod.F90`
use it. Check that conversion before diagnosing a 90-degree rotation from
downstream formulas or runtime logs alone. Correct interpretation proves the
code convention, not site correctness. Check the active implementation when
using a different driver or coupling interface.

## Align lateral outlets when preparing a single column

Before generating the grid, put the configured downslope bearing in the site
JSON as `ASPX` (clockwise degrees from north) and the slope angle as `SL0`
(degrees). Record supporting evidence and assumptions under
`_grid_parameter_assumptions.ASPX` and `_grid_parameter_assumptions.SL0`
using `source` and `interpretation`. Preserve an existing case's configured
terrain when regenerating its grid. Check the selected NetCDF for edits that
have not been carried back to the site JSON.

- Let `Tools/create_ecosim_grid_forcing.py` derive the four lateral subsurface
  coefficients and surface gates. For example, 180° drains south. At 225°
  south and west each receive a subsurface coefficient of 0.5 and a surface
  gate of 1. EcoSIM partitions surface runoff internally. Hydraulic gradients,
  boundary distances and conductivity still control actual subsurface flux.
- For `SL0=0`, the generator closes default lateral outlets. Check the lower
  boundary and water balance explicitly. Missing aspect retains the provisional
  eastward template and requires review.
- Preserve intentionally configured groundwater exchange or runoff by supplying
  all four coefficients for that family in the site JSON. Document the rationale.
  Verify that the chosen `grid_mode` permits the required directions.
- After changing terrain in a workbook or NetCDF, recompute derived boundaries
  together with terrain. Review `subsurface_boundary_alignment` and
  `surface_boundary_alignment` in the shared conflict check and case preflight.
  These warnings leave existing files intact. Include aspect, slope, open
  edges, coefficients and overrides in the case HTML.

## Retain uncertainty instead of laundering a reference value

- Identify each supplied parameter as observed, mapped/DEM-derived, fitted,
  explicitly assumed or inherited from a template. A generic `source=site_metadata`
  label is insufficient without the underlying evidence. Document substantive
  sources in variable metadata and the provenance report; keep uncertainty and
  assumptions separate from source identity.
- If no source establishes aspect, flag the existing value as provisional and
  explain what radiation/runoff assumptions it imposes. Do not silently replace
  it with another angle or set slope to zero as a substitute for missing evidence.
  Continue independent preparation with the limitation visible, within the user's
  authorized scope; missing evidence does not create a blanket approval gate.
- The generator's aspect placeholder is tagged `template_default_unverified`.
  The shared conflict tool reports `aspect_unverified` for missing or provisional
  provenance and rejects out-of-range angles. A substantive source string only
  clears this provenance-presence check; it is not scientific verification. Do
  not relabel a default as a field source merely to clear a warning.
- Review slope, aspect, grid dimensions and directional surface/subsurface
  boundaries together before applying a justified correction. Preserve originals,
  regenerate the workbook, verify the reader convention and affected geometry,
  refresh the conflict report/HTML and mark previous runs as historical. Do not
  change site inputs during a literature-only review.

Apply the same source question to other borrowed grid values: identify the
reference ecosystem, parameter meaning, applicable units/domain and site
evidence before accepting them. A reference is a candidate prior, not an
observation of the new site.
