# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

mapoli is a Massachusetts Legislative District Atlas that provides interactive maps and demographic data for all 217 Massachusetts legislative districts. The project generates static and interactive web pages for State Representative, State Senate, Governor's Council, and U.S. House districts.

## Architecture

This is a multi-language data science project with the following main components:

- **R**: Data processing, demographic analysis, map generation, and statistical modeling
- **Python**: Data processing, web scraping, geospatial data management, and page generation
- **Quarto**: Document generation and website rendering
- **JavaScript/HTML**: Interactive maps and web components

### Key Directories

- `R/`: **Shared R modules** for working with Massachusetts legislative district data
- `demographics/`: R scripts for census data processing and demographic analysis
- `districts/`: Contains a definition list of Massachusetts election districts
- `gis/`: Geospatial data (GeoJSON, shapefiles) and conversion scripts
- `pvi/`: Partisan Voting Index calculations and political analysis
- `results/`: Election results data and analysis scripts
- `model/`: Statistical modeling of legislative elections
- `website/`: Quarto website source files and generated content
- `docs/`: Final rendered website (output directory)

## R API for District Data

The `R/` directory contains shared modules for working with Massachusetts legislative district data. These can be used from any R script in the repository.

### Quick Start

```r
library(here)
source(here("R/ma_district_data.R"))
source(here("R/ma_district_query.R"))

# Load all data at once
data <- load_all_district_data()

# Query a district
get_district_incumbent(data$district_info, "State Representative", "First Suffolk")
get_district_pvi(data$district_info, "State Senate", "First Middlesex")
```

### R Modules

| Module | Purpose |
|--------|---------|
| `R/ma_district_data.R` | Data loading functions |
| `R/ma_district_query.R` | Query and lookup functions |
| `R/district_utils.R` | District name formatting and conversion |
| `R/precinct_utils.R` | Precinct data manipulation |
| `R/pvi_utils.R` | PVI calculation utilities |
| `R/geo_utils.R` | Compass direction abbreviation |
| `pvi/ma_pvi_maps.R` | Precinct-level PVI mapping |

### Data Loading Functions (`ma_district_data.R`)

```r
# Load all data (convenience function)
data <- load_all_district_data()
# Returns: list with prec_dist, pvi, elections, summaries, district_info

# Load specific datasets
prec_dist <- load_precinct_districts()      # Precinct-to-district mapping
pvi <- load_district_pvi()                   # District PVI data
elections <- load_legislative_elections()   # Election history since 1990
summaries <- load_district_summaries()      # District text descriptions
primaries <- load_primary_2026_candidates() # Sept 1, 2026 primary candidates

# Build combined district info
district_info <- build_district_info()      # Joins elections + PVI + summaries

# Demographics and geometry
demographics <- load_office_demographics("State Representative")
district_demo <- load_district_demographics("State Senate", "First Middlesex")
geometry <- load_office_geometry("State Senate")  # Returns sf object
precinct_geom <- load_precinct_geometry()         # Returns sf object
```

### Query Functions (`ma_district_query.R`)

**District Information:**
```r
# Get info for a specific district
info <- get_district_info(district_info, "State Representative", "First Suffolk")
get_district_summary(district_info, office, district)      # Text description
get_district_display_name(district_info, office, district) # e.g., "1st Suffolk"
get_district_incumbent(district_info, office, district)    # Legislator name
get_district_pvi(district_info, office, district)          # e.g., "D+15"
get_district_pvi_n(district_info, office, district)        # Numeric PVI

# Get all districts for an office
districts <- get_office_districts(district_info, "State Senate")
```

**Election History:**
```r
# Get election history for a district
history <- get_district_election_history(elections, office, district)
latest <- get_district_latest_election(elections, office, district)
```

**Primary Election Queries:**
```r
# Contested primaries (more than one candidate of the same party)
contested <- get_contested_primaries(primaries)
# Returns: office, district, district_id, party, num_candidates

# Districts with a contested primary for one office, in district_id order
districts <- get_contested_primary_districts(primaries, "State Senate")

# All candidates in a district, both parties, Democrats first
cands <- get_district_primary_candidates(primaries, office, district)
```

Candidate rows carry `is_incumbent` and `incumbent_running` resolved upstream
in ma-election-db, so no name matching is needed here.

**Precinct Queries:**
```r
# Get precincts in a district
precincts <- get_district_precincts(prec_dist, office, district)
by_city <- get_district_precincts_by_city_town(prec_dist, office, district)

# Get districts serving a city/town
representation <- get_city_town_representation(prec_dist, "Boston")
districts_by_town <- get_city_town_districts(prec_dist, "State Representative")
```

**Geometry Queries:**
```r
# Get district geometry with info joined
geom <- get_office_geometry_with_info(office_geom, district_info, office)

# Build district boundary from precincts
dist_geom <- get_district_geometry(precinct_geom, prec_dist, office, district)
```

**Listing Functions:**
```r
list_offices()                              # All 4 legislative offices
list_districts(district_info, office)       # All districts for an office
list_city_towns(prec_dist)                  # All 351 MA municipalities
```

### Utility Functions

**District Name Formatting (`district_utils.R`):**
```r
fix_district("1st Bristol")                 # "First Bristol"
word_to_numeric_ordinal("First Bristol")    # "1st Bristol"
numeric_to_word_ordinal("1st Bristol")      # "First Bristol"
normalize_ampersand("Norfolk & Plymouth")   # "Norfolk and Plymouth"
office_slug("State Representative")         # "state-rep"
district_slug("First Bristol")              # "first-bristol"
office_column("State Representative")       # "State_Rep"
```

**PVI Calculations (`pvi_utils.R`):**
```r
dem_percent(dem_2024, gop_2024, dem_2020, gop_2020)  # Two-election average
pvi_string(15.3)                                     # "D+15"
add_pvi_24(df)                                       # Add PVI columns to data frame
add_calculations(df)                                 # Add all PVI and shift columns
```

### PVI Mapping Functions (`pvi/ma_pvi_maps.R`)

Interactive maps showing precinct-level Partisan Voting Index within legislative districts.

```r
library(here)
source(here("pvi/ma_pvi_maps.R"))

# Create interactive map of precinct-level PVI for a district
district_pvi_map("State Representative", "First Suffolk")
district_pvi_map("State Senate", "First Middlesex")
district_pvi_map("U.S. House", "Seventh")
district_pvi_map("Governor's Council", "Fourth")

# Load precinct geometry with PVI data (used internally)
prec_pvi <- load_precinct_pvi_data()
```

**Color Scheme:**
- Blue shading indicates Democratic lean (positive PVI)
- Red shading indicates Republican lean (negative PVI)
- White indicates EVEN (PVI near 0)
- Values beyond ±15 are clamped to darkest colors for better visibility of small differences

**Popup Information:**
- City/Town
- Precinct (e.g., "3-1" or "5")
- PVI (e.g., "D+15", "R+3", "EVEN")
- Harris 2024 vote total
- Trump 2024 vote total

### Example: Analyze a District

```r
library(here)
source(here("R/ma_district_data.R"))
source(here("R/ma_district_query.R"))

data <- load_all_district_data()

# Get First Suffolk info
office <- "State Representative"
district <- "First Suffolk"

cat("District:", get_district_display_name(data$district_info, office, district), "\n")
cat("Incumbent:", get_district_incumbent(data$district_info, office, district), "\n")
cat("PVI:", get_district_pvi(data$district_info, office, district), "\n")
cat("Summary:", get_district_summary(data$district_info, office, district), "\n")

# Get precincts
precincts <- get_district_precincts_by_city_town(data$prec_dist, office, district)
print(precincts)

# Get election history
history <- get_district_election_history(data$elections, office, district)
print(history |> select(election_date, display_winner, percent_winner))
```

### Example: Find City/Town Representation

```r
# What districts represent Boston?
boston_reps <- get_city_town_representation(data$prec_dist, "Boston")
print(boston_reps)

# Which State Rep districts include Brookline?
brookline_districts <- data$prec_dist |>
    filter(city_town == "Brookline") |>
    pull(State_Rep) |>
    unique()
print(brookline_districts)
```

## Common Development Commands

### Website Generation

**Read `website/_gen/README.md` before changing or running site generation.**
It is the full reference: page inventory, the data fingerprint, freeze
behavior, `here()` roots, workflows, and known issues.

In short, there are two levels:

1. **Level 1, `website/_gen/generate_pages.py`** (Python, run from the repo
   root) fills `%(name)s` placeholders in `website/_gen/district_page.qmd` and
   `office_page.qmd` and writes 217 thin district `.qmd` files plus 4 office
   `index.qmd` files under `website/districts/`. The district universe,
   summaries, and a per-district data fingerprint come from the **published**
   ma-election-db over HTTP, not from local CSVs.
2. **Level 2, `quarto render`** (run from `website/`) executes each page's R
   chunks, which source `website/_gen/legislative_info.R` and load all data
   from the published ma-election-db (geometry from local `gis/geojson/`).
   Output goes to `docs/`.

```bash
# From the repo root: regenerate .qmd files (all, one office, or one district)
uv run --project website python website/_gen/generate_pages.py
uv run --project website python website/_gen/generate_pages.py \
    --office "State Senate" --district "First Middlesex"

# From website/: full-project render (freeze re-executes only changed .qmd files)
cd website && quarto render

# From website/: render one page (always re-executes, ignores freeze)
quarto render districts/state-senate/first-middlesex.qmd
```

Freeze (`execute: freeze: auto`) applies only to a full-project `quarto
render`; rendering a single file or a subdirectory always re-executes. Office,
directory, home, and primaries pages have no data fingerprint and must be
rendered explicitly after a data change. `website/_Makefile` targets mix
working directories (`generate_qmd_pages` and `render_html` expect the repo
root) and `render_html` renders file by file, bypassing freeze.

The `districts/` directory's `generate_pages.py` and
`ma_leg_dists_w_summary.csv` are legacy and not used by the website.

### Data Processing
From the `demographics/` directory:
```bash
# Generate demographic data
make generate_data
Rscript ma_census.R
```

From the `pvi/` directory:
```bash
# Calculate Partisan Voting Index
Rscript ma_pvi_2024.R
```

### Python Environment
The `districts/` directory uses uv for dependency management:
```bash
# Install dependencies
uv sync

# Run scripts with uv
uv run python generate_pages.py
```

## Data Sources and Dependencies

### R Dependencies
- Uses `renv` for package management at the **project root**
- Restore packages with `renv::restore()` from the project root
- `website/.Rprofile` activates the same renv library for Quarto renders, which start R in `website/` (see `website/_gen/README.md`, "R environment")
- Key packages: tidyverse, sf, tmap, gt, quarto, tidycensus, tigris, here

### Python Dependencies
- Website generation: `website/pyproject.toml` (pandas, pyprojroot); run with `uv run --project website`
- Legacy `districts/`: `districts/pyproject.toml` (pandas, langchain, html2text)

### External Data Sources
- Census data via R census APIs
- Election results from Massachusetts Secretary of State
- GIS data from MassGIS
- Legislative district shapefiles

## Key Files for Understanding the System

### Shared R Modules
- `R/ma_district_data.R`: Data loading functions for districts, elections, demographics, geometry
- `R/ma_district_query.R`: Query functions for looking up district info, precincts, elections
- `R/district_utils.R`: District name formatting and conversion utilities
- `R/precinct_utils.R`: Precinct data manipulation utilities
- `R/pvi_utils.R`: PVI calculation functions
- `R/geo_utils.R`: Compass direction abbreviation utilities

### Website Generation
- `website/_gen/README.md`: Full reference for the site generation process
- `website/_quarto.yml`: Main website configuration (render list, `output-dir: ../docs`, freeze, post-render sitemap fix)
- `website/_Makefile`: Makefile for website generation workflow
- `website/_fix_sitemap.sh`: Post-render cleanup of `docs/sitemap.xml`
- `website/_check_urls.py`: Offline check that sitemap, canonical URLs, robots.txt, CNAME, and social images agree with `docs/`
- `website/_gen/generate_summaries.py`: Generates per-district summaries with Claude (Message Batches, or direct requests on Amazon Bedrock) from published ma-election-db data, validates them (`summary_checks.py`), and appends reviewed rows to ma-election-db's `district_summaries.csv`; tests in `website/_gen/tests/`
- `website/_gen/generate_pages.py`: Python script that creates .qmd files from templates, reading the published ma-election-db
- `website/_gen/district_page.qmd`: Template for individual district pages
- `website/_gen/office_page.qmd`: Template for office summary pages
- `website/_gen/legislative_info.R`: Website-specific gt tables and tmap maps (uses shared R modules)
- `website/primaries-2026.qmd`: Hand-maintained, archived record of the contested September 1, 2026 primaries by office and district (not template-generated; linked from a one-line note on the home page)

### Data Processing
- `districts/generate_pages.py`: Legacy district page generation logic (not used by the website)
- `districts/ma_leg_dists_w_summary.csv`: Legacy district summaries (superseded by ma-election-db `district_summaries.csv`)
- `pvi/ma_legislative_district_pvi_2024.csv`: Current district PVI data
- `pvi/ma_pvi_2024.R`: PVI calculation script (uses shared R modules)
- `pvi/ma_pvi_maps.R`: Precinct-level PVI mapping functions

## Development Workflow

1. Update data in ma-election-db (elections, PVI, demographics, `data/district_summaries.csv`), then push it and wait for its GitHub Pages deploy; mapoli reads the published copy
2. From the repo root, regenerate `.qmd` files: `uv run --project website python website/_gen/generate_pages.py`
3. From `website/`, run `quarto render`, then explicitly render the pages without fingerprints (home, primaries, district directory, office index pages)
4. Final output appears in `docs/` directory for GitHub Pages hosting

See `website/_gen/README.md` for details and known issues.

### Code Organization

- **Shared R modules** (`R/`): Reusable functions for loading and querying district data
- **Website rendering** (`website/_gen/`): gt tables and tmap maps that use the shared modules
- **Data processing** (`pvi/`, `demographics/`): Scripts that generate underlying data files

## Testing and Quality Control

No formal test suite exists. Quality control relies on:
- Visual inspection of generated maps and data tables
- Validation of district boundaries and demographic data
- Cross-referencing with official sources

## Notes

- District names must be consistently formatted across all data sources
- The system processes 160 State Rep + 40 State Senate + 9 U.S. House + 8 Governor's Council = 217 total districts
- Geographic data uses Massachusetts State Plane coordinate system
- Website uses freeze mode in Quarto to cache expensive computations; it only takes effect on a full-project `quarto render`
