# EcoSIM Grid Forcing Script

## Overview

`create_ecosim_grid_forcing.py` automatically generates EcoSIM grid forcing NetCDF files for AmeriFlux sites by combining two specialized skills:

1. **ameriflux-site-info**: Extracts site metadata (location, elevation, climate, vegetation)
2. **ameriflux-surgo-grid-extract**: Extracts soil profile data from gSSURGO (CONUS database)

The resulting NetCDF file follows the Blodget template structure and contains all necessary grid-level and soil profile information for EcoSIM biogeochemical simulations.

## Requirements

### Python Packages
- `netCDF4`
- `numpy`
- `pandas`
- `pyproj`
- `shapely`
- `pyogrio`
- `playwright`
- `requests`

### External Resources
- gSSURGO geodatabase: `data/gSSURGO_CONUS.gdb`
- Blodget template: `templates/Blodget_grid_20251115_modified.nc.template`
- Network access to AmeriFlux site pages when cached site metadata is not already available.

### Site Data Requirements
- AmeriFlux site must have a valid site ID (e.g., US-Ha1, US-MMS)
- Site must be located in CONUS (continental United States)
- gSSURGO coverage required for the site location

## Usage

### Basic Usage
```bash
python Tools/create_ecosim_grid_forcing.py <SITE_ID>
```

### Example
```bash
python Tools/create_ecosim_grid_forcing.py US-Ha1
```

## Output

The script generates the following files in the `result/` directory:

1. **`<SITE_ID>_ecosim_grid.nc`**: Main output NetCDF file
   - Contains all grid-level variables (ALATG, ALTIG, ATCAG, IETYPG, etc.)
   - Contains soil profile data (CDPTH, BKDSI, FC, WP, CSAND, CSILT, PH, CEC, CORGC, etc.)
   - Follows CF conventions with proper units and metadata
   - Dimensions: (ntopou=1, nlevs=20) for soil layers

2. **`<SITE_ID>_ecosim_site.json`**: Site metadata (intermediate)
   - Latitude, longitude, elevation
   - Mean annual temperature
   - Koppen-Geiger climate zone code
   - IGBP vegetation type

3. **`profile_<SITE_ID>.json`**: Soil profile data (intermediate)
   - Raw horizon data from gSSURG O
   - Interpolated values at template depths
   - Source information (MUKEY, COKEY)

## Variables

### Grid-Level Variables (ngrid=1)
- **ALATG**: Site latitude (degrees north)
- **ALTIG**: Elevation (m)
- **ATCAG**: Mean annual temperature (°C)
- **IETYPG**: Koppen climate zone (integer code)
- **IDTBLG**: Water table flag (default: 1 = natural stationary)
- **DHI, DVI**: Grid dimensions

### Lateral drainage and runoff

Set `ASPX` and `SL0` in `<SITE_ID>_ecosim_site.json` before generating a
single-column grid. The grid and derivation report record the resulting
boundary coefficients. Missing terrain values retain the unverified template
defaults. A slope magnitude alone gives no evidence of the actual bearing.

For positive slopes, the default subsurface coefficients are the positive
components of `(cos A, sin A, -cos A, -sin A)` divided by their sum, where
`A` is the compass bearing in radians. This keeps the combined coefficient at
one when two faces are open. Actual discharge depends on the hydraulic state.
Surface gates are one on each downslope edge because EcoSIM applies its own
directional weights. A specified zero slope closes all default lateral edges.
Review the lower outlet in that case. Bottom drainage, water-table depth and
edge distances remain independent of this calculation.

| Bearing | Subsurface coefficients (N, E, S, W) | Open surface edges |
| --- | --- | --- |
| 0° or 360° | 1, 0, 0, 0 | N |
| 90° | 0, 1, 0, 0 | E |
| 180° | 0, 0, 1, 0 | S |
| 225° | 0, 0, 0.5, 0.5 | S and W |
| 270° | 0, 0, 0, 1 | W |

To override either family, supply all four corresponding JSON keys with
values from zero to one. Subsurface uses `RCHGNUG`, `RCHGEUG`, `RCHGSUG`,
`RCHGWUG`. Surface uses `RCHQNG`, `RCHQEG`, `RCHQSG`, `RCHQWG`.
Preflight warns about inconsistent outlets without changing the input.
See the [terrain evidence guidance](../.agents/skills/ecosim-data-readiness/references/terrain_evidence.md).

### Topographic Unit Variables (ntopou=1)
- **IXTYP1**: Vegetation type (IGBP code)
- **NJ**: Maximum rooting layer (default: 15)
- **ASPX**: Downslope bearing clockwise from north (unverified default 90°)
- **SL0**: Slope angle in degrees (unverified default 10°)
- **PH0**: Surface litter pH (default: 5.0)
- Surface litter pools (RSCf, RSNf, RSPf, etc.)

### Soil Profile Variables (with nlevs=20 depth layers)
#### From gSSURGO (where available)
- **CDPTH**: Depth to bottom of soil layer (m)
- **BKDSI**: Bulk density (Mg m⁻³)
- **FC**: Field capacity (m³ m⁻³)
- **WP**: Wilting point (m³ m⁻³)
- **SCNV, SCNH**: Hydraulic conductivity (mm h⁻¹)
- **CSAND**: Sand content (kg Mg⁻¹)
- **CSILT**: Silt content (kg Mg⁻¹)
- **ROCK**: Rock fraction (0-1)
- **PH**: Soil pH
- **CEC**: Cation exchange capacity (cmol kg⁻¹)
- **CORGC**: Soil organic carbon (kg C/Mg soil)

#### From Template Defaults (not in gSSURGO)
- **CORGN**: Soil organic nitrogen (set to -1 = no data)
- **CORGP**: Soil organic phosphorus (set to -1 = no data)
- **CNH4, CNO3, CPO4**: Nutrient pools (template defaults)
- **CA, CFE, CCA, CMG, CNA, CKA, CSO4, CCL**: Cations/anions (template defaults)
- **Phosphate minerals**: CALPO, CFEPO, CCAPD, CCAPH (template defaults)
- **Hydroxides**: CALOH, CFEOH (template defaults)
- **Carbonates**: CCACO, CCASO (template defaults)
- **Gapon coefficients**: GKC4, GKCH, GKCA, GKCM, GKCN, GKCK (template defaults)

## Data Processing Workflow

### Step 1: Site Information Extraction
- Captures or uses a rendered AmeriFlux site page screenshot and extracts site metadata with a vision-capable workflow
- Supports native agent vision, hosted multimodal models, or the bundled local Ollama path
- Creates `<SITE_ID>_ecosim_site.json` with:
  - Latitude, longitude, elevation
  - Mean annual temperature
  - Koppen climate classification

### Step 2: Soil Profile Extraction
- Queries gSSURGO geodatabase using site coordinates
- Performs spatial lookup to find grid cell (MUKEY)
- Selects dominant soil component (by COMPPCT_R)
- Extracts all soil horizons from CHORIZON table
- Vertically interpolates to template depth structure
- Applies log-interpolation for organic matter (CORGC)
- Exports to `profile_<SITE_ID>.json`

### Step 3: NetCDF Creation
- Creates NetCDF4 file with proper dimensions
- Populates grid-level variables from site_info
- Populates soil variables from gSSURGO data (with defaults as fallback)
- Uses -999.9 as fill value for missing data
- Adds CF conventions metadata (units, long_name, etc.)

## Handling Missing Data

### Incomplete gSSURGO Data
If certain soil variables are not available from gSSURGO:
- Use template default values as fallback
- Mark with `-999.9` fill value where appropriate
- Document in processing log

### Incomplete Site Information
If structured site metadata extraction fails:
- Check network connectivity for AmeriFlux site pages.
- Inspect or reuse `result/<SITE_ID>/<SITE_ID>_ecosim_site.json` if cached metadata exists.
- As a fallback, manually enter values in intermediate JSON files.

### gSSURGO Database Issues
If spatial query returns no data:
- Verify site coordinates are in CONUS
- Check gSSURGO geodatabase path is correct
- Ensure geodatabase contains required tables (MUPOLYGON, COMPONENT, CHORIZON)

## Template Structure

The Blodget template (`templates/Blodget_grid_20251115_modified.nc.template`) defines:
- Dimension sizes: ngrid=1, ntopou=1, nlevs=20, nrow=1, ncol=1
- Variable names and attributes from EcoSIM model requirements
- Default values for parameters not obtainable from data sources
- Depth structure for soil layers (down to 10 m)

## Processing Notes

1. **Vertical Interpolation**: 
   - Most variables use overlap-weighted averaging across depth layers
   - Organic carbon (CORGC) uses log-space interpolation to preserve exponential trends

2. **Data Units**:
   - All depths in meters
   - Bulk density in Mg m⁻³ (megagrams per cubic meter)
   - Hydraulic conductivity converted from µm/s to mm/h
   - Texture content in kg Mg⁻¹
   - pH unitless; CEC in cmol/kg

3. **Layer Extension**:
   - With `--extend-last`, deepest horizon is extended downward to cover deeper template layers
   - Prevents gaps in deep soil profiles

4. **Fill Values**:
   - Set to -999.9 for missing data
   - NetCDF file includes FillValue attribute for each variable
   - Users should treat these as "no data"

## Example: Creating Grid Files for Multiple Sites

```bash
for site in US-Ha1 US-Ha3 US-MMS; do
  python Tools/create_ecosim_grid_forcing.py $site
done
```

## References

- AmeriFlux: https://ameriflux.lbl.gov/
- gSSURGO: https://sdmdataaccess.sc.egov.usda.gov/
- Blodget Forest site: https://ameriflux.lbl.gov/sites/siteinfo/US-Ha1
- EcoSIM Model: https://agsci.oregonstate.edu/npp/research/ecosim

## Troubleshooting

### Script hangs after "Extracting site information..."
- Check network connectivity for website access
- Check whether the AmeriFlux site page is reachable and contains the standard metadata table.

### "No MUPOLYGON features found"
- Site coordinates outside CONUS
- gSSURGO database doesn't have coverage for that location
- Verify coordinates are correct

### NetCDF file created but incomplete
- Check `result/profile_<SITE_ID>.json` for soil data
- If missing, SURGO extraction failed; check error log
- Use template defaults for missing variables

### Memory issues with large gSSURGO database
- The pyogrio library reads entire GDB into memory
- Optimize by querying smaller geographic extents
- Consider extracting profiles in batches

## Contact & Support

For questions about:
- **Site information extraction**: See `../.agents/skills/ameriflux-site-info/SKILL.md`
- **SURGO data extraction**: See `../.agents/skills/ameriflux-surgo-grid-extract/SKILL.md`
- **NetCDF structure**: See template file documentation in `templates/`
