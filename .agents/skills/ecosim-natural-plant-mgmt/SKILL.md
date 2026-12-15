---
name: ecosim-natural-plant-mgmt
description: "Derive natural plant population densities from literature for EcoSIM site cases and document them in the case HTML. Use for preparing, validating, editing or converting pft_mgmt_in NetCDF, Excel and PlantMgmtWriter.py JSON, including pft_type, pft_pltinfo and pft_mgmt."
---

# EcoSIM Natural Plant Management

## Overview

Use this skill to build, validate, or edit EcoSIM `pft_mgmt_in` inputs for natural ecosystems. Natural PFTs normally need planting information; tree PFTs also receive an annual 1% thinning rate spread uniformly over 12 monthly events. Existing NetCDF files can be exported to an Excel workbook for editing, then converted back to JSON or NetCDF.

Read `references/plant_mgmt_contract.md` when you need exact NetCDF dimensions, Excel sheet columns, variable names, string formats, thinning event fields, or JSON examples.

## Workflow

1. Before selecting PFTs for new or revised site vegetation data, deliberately
   search site literature **and site modeling studies** for significant
   nitrogen-fixing vegetation. Follow the required
   [N-fixer evidence review](references/nitrogen_fixer_review.md), even when the
   land-cover label or existing template contains only grass or non-fixing trees.
   Record the evidence and the inclusion/omission decision; distinguish species
   presence, ecological importance, measured fixation and model assumptions.
   Then identify active PFTs for each topo unit and validate EcoSIM vegetation
   codes with `$ecosim-vegetation-code` against the selected parameter table.
2. Choose the editing path:
   - For an existing `.nc`, export to Excel, edit the workbook, then convert the edited workbook back to JSON or NetCDF.
   - For a new file, create either JSON directly or an Excel workbook matching the contract schema.
3. Set `pft_dflag = 0` for constant natural vegetation unless year-specific PFT composition or management is needed. With `pft_dflag = 0`, EcoSIM uses record 1. Store one reusable record (with a valid placeholder year for the JSON/Excel bridge), rather than duplicating it for each forcing year. This is constant management, not constant biomass, species shares, or an imposed ecosystem equilibrium. In the current reader, initial planting is read at initialization and management events are reread from record 1; subsequent annual regeneration is a model process. With `pft_dflag = 1`, the selected `PlantInfoMod.F90` matches the forcing year (`yeari`) to the NetCDF `year` record.
4. Set each topo unit `NZ` to the active PFT count. Do not exceed `maxpfts = 5`; only the first `NZ` PFT entries matter.
5. For each PFT, set `pft_type` to the validated six-character EcoSIM code. EcoSIM will use the first four characters plus the grid Koppen code when `KoppenClimZone_col > 0`, but keep the full validated code for clarity.
6. For planting, use `DDMMYYYY = "01019999"` unless the user provides a site-specific date. Apply the [density evidence rules](#density-evidence-rules) to every active PFT, including when starting a new case from an existing file. Express `Planting_depth` in meters and cite the field or literature basis for its selection. Label assumed depths explicitly.
7. For non-tree natural PFTs, set `mgmt` empty. For tree PFTs, add 12 monthly thinning events using `FractionCut = 0.01 / 12 = 0.0008333333`.

## Conversion Commands

Use the bundled bridge for NetCDF, Excel, and JSON conversions:

```bash
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py nc-to-xlsx pft-mngt.nc pft-mngt.xlsx
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py xlsx-to-json pft-mngt.xlsx pft-mngt.json
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py xlsx-to-nc pft-mngt.xlsx pft-mngt-edited.nc --json-output pft-mngt-edited.json
```

JSON remains supported. To create NetCDF directly from JSON, use either the bridge or `PlantMgmtWriter.py`:

```bash
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py json-to-nc input.json output.nc
.venv-cmip6/bin/python applications/notebooks/scripts/PlantMgmtWriter.py input.json output.nc
```

## Density evidence rules

1. For new cases and changes to community composition, search site publications,
   supplements and field inventories for each PFT's density at the modeled
   establishment stage. Recheck retained PFTs when moving from a single species
   to a mixture. Trace any template or benchmark number to its original evidence
   before adopting it. A simulation input alone is a model assumption.
2. Prefer measured site counts. Where missing, use published counts for comparable
   species or functional groups in similar stands, climate, season, age and
   management. Explain the transfer and the choice within the reported range.
   Keep contrasting studies and uncertainty visible. Avoid summing pure-stand
   densities or assigning the same community total to multiple PFTs.
3. Preserve the counted unit and sampling area. Use the [unit conversions](references/plant_mgmt_contract.md#unit-conversions)
   and show the arithmetic per m². Grass tillers can share one plant and EcoSIM
   models branching separately. Convert using documented tillers per plant at
   the same stage or label the proxy and uncertainty. Cover, LAI, biomass,
   seed-bank counts and sown seeds alone cannot establish plant counts.
4. Honor explicit user values or ratios and label them as prescribed. Derive
   any unspecified base density from evidence and show the calculation. Keep
   documented crop planting records and preserve values during file conversion
   or controlled experiments. Never promote these choices to other sites.
5. If no defensible estimate is available, record the search, remaining gap
   and any supported sensitivity range. Flag an inherited value as unverified.
   If a required density remains unknown, report it as unresolved and continue
   independent setup work. Do not invent a default.

Save the derivations in `<SITE_ID>_management_provenance.json` alongside the
management files, preserving existing provenance. Identify each PFT, topo unit
and applicable years. Record the source link/DOI and table, page or dataset
record, species, site, stage, original count or range and units, conversion,
chosen `Planting_population`, evidence type and limitations. For a prescribed
value, cite the instruction. Reconcile the values with the active NetCDF
records after writing. Include the results in the [case HTML](../ameriflux-namelist-generator/references/runfolder_workflow.md#document-plant-density)
immediately after case creation.

## Tree Thinning Convention

Apply monthly thinning only to tree PFTs such as `ndlf`, `ndld`, `bdlf`, `bdln`, `bdlw`, `bspr`, `dfir`, `jpin`, `lpin`, `tasp`, and `woak`. Treat `bush`, `busn`, and `shru` as non-tree woody PFTs unless the user asks to include woody shrub thinning.

Use these monthly event dates with year `0000`:

```text
31010000 28020000 31030000 30040000 31050000 30060000
31070000 31080000 30090000 31100000 30110000 31120000
```

Each thinning event should use:

```json
{
  "iHarvType": 0,
  "jHarvType": 0,
  "CutHeight": 1000.0,
  "FractionCut": 0.0008333333,
  "FineFractionLeafHarvested_pft": 1,
  "FineFractionNonleafHarvested_pft": 1,
  "StalkFractionHarvested_pft": 1,
  "StandeadFractionHarvested_pft": 0,
  "FineFractionLeafHarvested_col": 0,
  "FineFractionNonleafHarvested_col": 0,
  "StalkFractionHarvested_col": 0,
  "StandeadFractionHarvested_col": 0
}
```

This represents natural mortality/thinning without ecosystem biomass export. Flag the mass-flow assumption if changing ecosystem-level export fractions.

For harvested biomass, the ecosystem-level harvest fraction applies to the harvested component, not to the original component pool. Litter return is:

```text
component_pool * pft_harvest_fraction * (1 - ecosystem_harvest_fraction)
```

For transient yearly schedules, prefer actual calendar years in `DDMMYYYY` if exact day-of-year alignment matters. The selected `PlantInfoMod.F90` treats year `0000` as a leap year when converting dates to ordinal day.

## Crop harvest and legacy files

For managed crops, check the consuming branch's `PlantDisturbsMod.F90` as well
as the reader. A grain-harvest flag with zero PFT removal or zero ecosystem
fine-nonleaf export does not encode intended grain export. Check these fractions
separately from termination, cutting height, and population fraction. Record
any benchmark convention adopted; 0.95 grain export is not a universal default.

The bridge accepts comma-separated, whitespace-separated, and mixed planting
strings, matching Fortran list-directed input. Preserve dates and values during
normalization and verify NetCDF readback. Validate legacy crop identifiers
against the active catalog and grid climate before migrating them.

## Validation

Run the bridge round trip on a scratch path and inspect the decoded JSON:

```bash
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py nc-to-json input.nc /tmp/pft-mgmt.json
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py nc-to-xlsx input.nc /tmp/pft-mgmt.xlsx
.venv-cmip6/bin/python .agents/skills/ecosim-natural-plant-mgmt/scripts/plant_mgmt_excel_bridge.py xlsx-to-nc /tmp/pft-mgmt.xlsx /tmp/pft-mgmt-roundtrip.nc --json-output /tmp/pft-mgmt-roundtrip.json
```

For fixed-width character fields, inspect raw bytes with automatic masking
disabled in addition to decoded JSON. Populate active PFT names, planting
strings and management rows with space padding compatible with Fortran; verify
only the slots/events selected by NZ and nmgnts when auditing an existing file.
Unused fill slots are not active management errors. Refer to
`../ecosim-soil-mgmt/references/soil_mgmt_contract.md` under "Fixed-width string
compatibility" for the NUL-padding failure mechanism and repair validation.

Verify that `pft_dflag`, `year`, `NH1/NV1/NH2/NV2/NZ`, `pft_type`, `pft_pltinfo`, `nmgnts`, and `pft_mgmt` exist; `NZ` equals active PFT count; `nmgnts` equals populated management rows; non-tree PFTs have zero management events unless explicitly managed; tree PFTs have 12 thinning events when using the natural-tree convention.
