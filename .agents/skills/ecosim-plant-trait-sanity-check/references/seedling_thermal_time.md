# Seedling thermal-time traits: HYP_TB, HYP_RTT and thermal zone

Use this reference when interpreting or selecting seedling-axis emergence
traits, diagnosing delayed/early emergence, or transferring maize traits
between thermal zones. Implementation checked on 2026-11-30 against EcoSIM
HEAD `5c1f500b` plus local working-tree edits. Verify the selected model source
before applying these equations to another revision or an older executable.

## Implemented meaning and defaults

| Trait | Meaning | Units | Current reader fallback |
|---|---|---|---|
| `HYP_TB` | Base seed-zone soil temperature for axis elongation | degrees C | 0 when absent; zero is a valid value |
| `HYP_RTT` | Potential axis elongation per degree-day above `HYP_TB` | m (degrees C day)-1 | 0.00031 when absent or nonpositive |
| `HYP_SLM` | Axis length per unit axis structural C per plant | m gC-1 | 8 when absent or nonpositive |

These are reader fallbacks, not species-specific recommendations. The checked
shared maize parameter record uses `HYP_TB=10` and `HYP_RTT` approximately
0.00083; inspect the actual selected parameter file and loaded traits for a case.
The reader accepts `HYP_TB` between -20 and 30 degrees C. Numerical admission
is not biological validation; do not treat that interval as a maize evidence range.

In `PlantBranchMod.F90`, `ComputeRAutoB4Emergence` passes actual seed-layer
soil temperature in degrees C to `SeedlingAxisGrowth`. For one hourly call:

```text
degree_days = max(0, min(Tseed, 30) - HYP_TB) / 24
f_water = min(1, max(0, (psi_seed - psi_base) / (-psi_base)))
potential_dH = HYP_RTT * degree_days * f_water
axis_C_demand = potential_dH * live_population / HYP_SLM
```

The checked water-potential base is -1.5 MPa. The 30 degrees C temperature
plateau is a shared model constant (`SeedlingTempPlateau`), not a PFT trait.
Above it the potential thermal response is flat, with no high-temperature
inhibition in this equation. Actual structural C growth is capped by available
growth respiration after maintenance and by available nonstructural N and P.
The thermal-time equation supplies a potential demand, not guaranteed elongation.

## Relationship to ZTYPI

EcoSIM defines thermal zones 1 arctic/boreal, 2 cool temperate, 3 warm temperate,
4 subtropical and 5 tropical. The initialization uses:

```text
TempOffset = 2.667 * (2.5 - ZTYPI)
```

`SeedlingAxisGrowth` does not use `TempOffset`, `ZTYPI`, or the current
thermal-adaptation-zone state directly. `HYP_TB` and `HYP_RTT` are loaded from
the PFT trait record, without automatic zone scaling. At identical seed-zone
temperature and traits, changing only the zone leaves potential axis demand
unchanged. Realized growth can nevertheless change: the reserve-mobilization
and maintenance temperature functions include the zone offset, affecting
the carbon available to fund the axis. Different site soil temperatures also
change demand without any trait adaptation.

Keep base temperature explicit per PFT. Do not silently apply the full existing
zone offset to `HYP_TB` or seed temperature; that is a model change requiring
separate justification. Lowering the base permits growth at cooler temperatures;
it does not introduce chilling injury or cold-damage recovery.

## Maize evidence and provisional calibration guidance

Literature does not establish a universal monotonic mapping from EcoSIM zone
to maize axis base temperature. Distinguish the biological process and endpoint:

- *Corn Growth Response to Temperature and Photoperiod I. Seedling Emergence,
  Tassel Initiation, and Anthesis* (1983) estimated 9 degrees C for germination
  and emergence, with 62.5 degree-days for that stage.
  [Primary study](https://doi.org/10.2134/agronj1983.00021962007500050008x).
- *Examining the Corn Seedling Emergence–Temperature Relationship for Recent
  Hybrids* (2023) used a 10 degrees C base in its GDD model and found a larger
  thermal requirement for the tested recent hybrids than the older reference.
  Its GDD model uses air temperature; do not transfer its stage requirement
  directly to EcoSIM's soil-temperature-driven axis coefficient.
  [Primary study](https://www.mdpi.com/2223-7747/12/21/3699).
- *Effects of Temperature, Soil Water Status and Depth of Planting on
  Germination and Emergence of Maize Adapted to Semi-Arid Eastern Kenya*
  (1993) estimated a germination base of 6.1 degrees C. This is evidence of
  process/cultivar variability, not a recommendation to assign 6.1 to tropical
  axis elongation.
  [Primary study](https://www.cambridge.org/core/journals/experimental-agriculture/article/8E424F5433FCD5BB4525EABD0ECE1C9B).

For maize, retain 10 degrees C as the working default. The following are
**provisional calibration priors from the project discussion on 2026-11-30**,
not literature-validated zone ranges, required settings, or automatic corrections:

| EcoSIM zone | Initial maize HYP_TB choice to investigate |
|---|---|
| 1: arctic/boreal | Require cultivar-specific emergence evidence |
| 2: cool temperate | 8-9 degrees C for cultivars adapted to cool conditions |
| 3: warm temperate | 9-10 degrees C |
| 4-5: subtropical/tropical | 10 degrees C initially; revise with cultivar evidence |

For US-Ne1/US-Ne2, a 9 versus 10 degrees C comparison is a suggested first
sensitivity, not a completed experiment or authorization to launch one. Use
observed planting/emergence dates and seed-depth soil temperature to choose
between them. Keep deliberate user sensitivities intact. Record provisional
choices as model/project priors; do not encode the table as sourced numeric
evidence bounds or promote deviations to ecological errors. No deterministic
checker or correction-script rule was added with this documentation.

## Calibrate the base and elongation coefficient together

Lowering `HYP_TB` with `HYP_RTT` fixed increases potential elongation even in
warm soil. Distinguish two experiments: a base-only sensitivity that measures
that full effect, and a paired calibration that holds a chosen warm reference
rate constant. Do not silently replace the user's base-only experiment with
paired changes.

To preserve the potential rate at a reference temperature above both bases,
with the same water factor, use:

```text
q = min(Tref, 30)
HYP_RTT_new = HYP_RTT_old * (q - TB_old) / (q - TB_new)
```

Require `q > max(TB_old, TB_new)`. This preserves only the potential thermal
rate at that reference, not actual growth under resource limitation or the
complete emergence date under varying conditions. For an illustrative
`Tref=20 degrees C`, `TB_old=10`, and `HYP_RTT_old=0.00083`:

| New HYP_TB (degrees C) | Reference-matched HYP_RTT, m (degrees C day)-1 |
|---|---|
| 10 | 0.0008300 |
| 9 | 0.0007545 |
| 8 | 0.0006917 |

The 20 degrees C reference is an illustrative calibration choice, not a fitted
optimum. Evaluate emergence across cool and warm planting conditions with
known sowing depth, moisture, seed reserves and cultivar. Whole-stage GDD
requirements include processes beyond axis extension and are not direct
substitutes for `HYP_RTT`.

For authorized input changes, use `ecosim-pftpar-editor` and `ParEditor` on
the selected NetCDF, retain the change log, and read values back. Trait `.desc`
files remain read-only. Parameter guidance alone does not request a model run.

## Source anchors to recheck

- EcoSIM `f90src/Plant_bgc/PlantBranchMod.F90`:
  `ComputeRAutoB4Emergence`, `SeedlingAxisGrowth`, `ElongateHypocotyl`.
- `f90src/Modelpars/PlantBGCPars.F90`:
  `SeedlingTempPlateau` and `SeedlingPSIBase`.
- `f90src/IOutils/PlantInfoMod.F90`:
  `ReadPlantTraitTable`, `ReadFloralTrait`, `SetPlantTraits`, and hypocotyl defaults.
- `f90src/Plant_bgc/InitPlantMod.F90`: `PFTThermalAcclimation`.
- `f90src/Plant_bgc/UptakesMod.F90`: root growth temperature factor.
- `f90src/Plant_bgc/GrosubsMod.F90`: maintenance temperature factor.
