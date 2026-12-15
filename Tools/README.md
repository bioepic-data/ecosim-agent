# EcoSIM Tools

This directory contains various Python tools that support the EcoSIM biogeochemical modeling framework. These tools assist with data processing, visualization, and integration with the EcoSIM model.

## Available Tools

### derive_van_genuchten.py

Optional local Rosetta3 preprocessing of an existing EcoSIM grid. Requires
Python >=3.11 and `python -m pip install -r requirements-soil-hydraulics.txt`.
Run from the ecosim-agent root:

```bash
python Tools/derive_van_genuchten.py --grid /path/to/grid.nc \
  --input-volume-basis ecosim-matrix \
  --report result/SITE/vg_report.json --output result/SITE/grid_vg.nc
```

Omit `--output` for report-only mode. Writes new files only. The explicit matrix
basis is a modeling assumption, not verification of measurement support.
Uses Rosetta3/model 5, fixes predicted theta_r and refits alpha/n to existing
FC/WP with EcoSIM porosity. Preserves existing Ksat and DMeff. Records raw PTF
uncertainties and hashes; does not switch a namelist or launch a simulation.
See the [soil hydraulics skill](../.agents/skills/ecosim-soil-hydraulics/SKILL.md)
for supported inputs, scientific limits and candidate-run checks.

### vision_tool.py
A tool for querying vision models (specifically Qwen2.5-VL) to extract information from images.

**Purpose:**
- Extract text or information from images using local vision models
- Intended for processing images related to soil profiles, climate data visualizations, or other scientific imagery

**Usage:**
```bash
python vision_tool.py path/to/image.png "What text is in this image?"
```

**Requirements:**
- Local vision model running at `http://localhost:11434/api/chat`
- Python packages: requests, base64, sys

**Note:** This tool requires a local Ollama instance running with the Qwen2.5-VL model to function properly.

## Contributing

When adding new tools to this directory:
1. Document the tool's purpose and usage
2. Include necessary installation or setup instructions
3. Follow the existing code style and conventions
4. Ensure tools are compatible with the EcoSIM framework

## License

This directory's contents are part of the EcoSIM research framework and are subject to the project's licensing terms.
