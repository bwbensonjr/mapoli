# Website generation

This document describes how the mapoli site (https://mapoli.us) is built: what
is generated from what, which tool runs at which level, when a page actually
re-executes, and the workflows for common updates. It reflects the code as of
December 2026; see [Known issues](#known-issues-and-gotchas) for places where
the code and the intended workflow disagree.

## The big picture

The site is built in two levels, and there is a third, invisible level of
caching that decides how much work the second level does.

```
 ma-election-db (published over HTTP)        mapoli repo (local files)
 https://bwbensonjr.github.io/                gis/geojson/*.geojson
   ma-election-db/data/...                    R/*.R  (shared data modules)
          |                                   website/_gen/*.qmd (templates)
          |                                           |
          v                                           v
 +--------------------------------------------------------------------+
 | Level 1: page generation (Python)                                  |
 |   website/_gen/generate_pages.py                                   |
 |   reads: PVI, summaries, election dates, vintage keys (HTTP)       |
 |   writes: website/districts/<office>/<district>.qmd   (217 files)  |
 |           website/districts/<office>/index.qmd        (4 files)    |
 +--------------------------------------------------------------------+
          |
          v
 +--------------------------------------------------------------------+
 | Level 2: rendering (Quarto + R)                                    |
 |   quarto render  (run from website/)                               |
 |   each page sources website/_gen/legislative_info.R, which         |
 |   sources R/*.R and loads every dataset (HTTP + local GeoJSON)     |
 |   writes: docs/**/*.html, docs/**/*.png, docs/sitemap.xml          |
 +--------------------------------------------------------------------+
          |                        ^
          |      Level 2.5: freeze | (website/_freeze/, freeze: auto)
          |      skips execution of pages whose .qmd is unchanged,
          |      but only on a full-project render
          v
 docs/  ->  GitHub Pages  ->  mapoli.us   (docs/CNAME)
```

Level 1 is a plain string-substitution step: the templates are Quarto
documents with Python `%(name)s` placeholders. Its output is a set of thin
`.qmd` files that hold almost no content: front matter, a description, a data
fingerprint, and R chunks that call into `legislative_info.R`. Everything you
see on a district page (maps, tables, incumbent) is computed by R at Level 2.

## Page inventory

| Page(s) | Source `.qmd` | How the `.qmd` is produced | Data fingerprint? |
|---|---|---|---|
| 217 district pages | `website/districts/<office>/<district>.qmd` | `generate_pages.py` from `_gen/district_page.qmd` | Yes |
| 4 office pages | `website/districts/<office>/index.qmd` | `generate_pages.py` from `_gen/office_page.qmd` | No |
| District directory | `website/districts/index.qmd` | Hand-maintained | No |
| Home page | `website/index.qmd` | Hand-maintained | No |
| 2026 primaries | `website/primaries-2026.qmd` | Hand-maintained; archived record of the September 1, 2026 primary | No |
| About | `website/about.qmd` | Hand-maintained, no R code | n/a |

Office slugs (directory names) are `state-rep`, `state-senate`, `gov-council`,
`us-house`. The district slug is the district name lowercased, spaces to `-`,
`&` to `and`, commas removed (e.g. `first`, `sixth-middlesex`,
`barnstable-dukes-and-nantucket`). `generate_pages.py:district_slug()` and
`R/district_utils.R:district_slug()` must agree, because the R side builds the
links between pages.

Directory index pages (`districts/index.qmd` and the four office
`index.qmd` files) set an explicit trailing-slash `canonical-url`, e.g.
`https://mapoli.us/districts/state-rep/`. Quarto's `canonical-url: true`
would emit the URL without the slash, which GitHub Pages answers with a 301
redirect and which would not match the sitemap. For office pages the value
is filled by `generate_pages.py` (`SITE_URL`, which must match `site-url` in
`_quarto.yml`).

The set of files Quarto renders is listed explicitly under `project.render` in
`website/_quarto.yml`. A new top-level page must be added there.

Not in use: `_gen/city_town_page.qmd` and `_gen/generate_muni_pages.py` are an
unfinished start on per-municipality pages. The generator never writes a file,
and the R functions the template calls (`city_town_map()`,
`save_city_town_map_image()`, `city_town_districts()`) do not exist in
`legislative_info.R`.

## Level 1: `generate_pages.py`

Run from the repo root (the script locates files with `pyprojroot`, but `uv`
needs `--project website` to find `website/pyproject.toml`):

```bash
uv run --project website python website/_gen/generate_pages.py
uv run --project website python website/_gen/generate_pages.py --office "State Senate"
uv run --project website python website/_gen/generate_pages.py \
    --office "U.S. House" --district "First"
```

`--district` requires `--office` and takes the canonical district name
(ordinal words: `First`, not `1`).

What it does:

1. **Builds the district universe** from the most recent `pvi_year` in
   `pvi/ma_district_pvi.csv.gz`. Every row there becomes a page, so the PVI
   file, not a district list in this repo, decides which 217 pages exist.
2. **Picks each district's summary** from `district_summaries.csv`: the row
   with the latest `effective_date` on or before today. A district with no
   summary gets an empty description.
3. **Computes a data fingerprint** per district (see below).
4. **Writes the office `index.qmd`** for each office it touches, from
   `office_page.qmd`, filling `office_name` and a fixed description from
   `OFFICE_DESCRIPTION`.
5. **Writes each district `.qmd`** from `district_page.qmd`, filling
   `office_name`, `district_name`, `description` (the summary),
   `image_name` (`<district-slug>.png`) and `data_fingerprint`.

District names coming from the dataset are normalized with `fix_district()`,
a port of `R/district_utils.R:fix_district()` (`&` to `and`, digits to
ordinal words). Keep the two in sync.

The `districts/` directory at the repo root contains an older, unrelated
`generate_pages.py` that reads `districts/ma_leg_dists_w_summary.csv`. The
website does not use it.

### The data fingerprint

Each district `.qmd` carries a comment in its first R chunk:

```r
# data-fingerprint: pvi=2024 election=2024-11-05 census=2024 redistricting=2021 summary=2023-01-04
```

| Key | Source | Scope |
|---|---|---|
| `pvi` | max `pvi_year` in `pvi/ma_district_pvi.csv.gz` | all districts |
| `election` | latest `election_date` for the district in `ma_general_election_summaries.csv.gz` | per district |
| `census` | max `census_year` in `demographics/ma_district_demographics.csv.gz` | all districts |
| `redistricting` | max `redistricting_year` in `precinct/ma_precinct_district.csv.gz` | all districts |
| `summary` | `effective_date` of the summary in effect | per district |

The fingerprint exists to change the `.qmd` text when the data behind a page
changes, because freeze (below) only watches the `.qmd`. Being readable, it
also makes a `git diff` of a regenerated `.qmd` say why the page will
re-render.

It captures the keys only, not the values. Data that changes without moving
one of these keys does not change the fingerprint. Examples: correcting vote
counts in an existing election, a demographic revision within the same
`census_year`, or editing a summary in place without a new `effective_date`
(that last case still changes the `.qmd`, because the summary text itself is
embedded as the description).

## Level 2: Quarto render

`website/` is the Quarto project (`_quarto.yml`), with `output-dir: ../docs`.
Every page with R code starts with:

```r
library(here)
source(here("_gen/legislative_info.R"))
```

### R environment

Quarto starts the R process in the project directory, `website/`, and R reads
the `.Rprofile` in its starting directory. The repo-root `.Rprofile` (which
activates renv) therefore never runs during a render. `website/.Rprofile`
fills that gap: it sets `RENV_PROJECT` to the repo root and sources
`renv/activate.R`, so renders use the packages locked in the repo-root
`renv.lock`. Code chunks still run with each page's own directory as the
working directory.

Check that the environment can render before a big refresh:

```bash
cd website
Rscript -e 'library(here); source(here("_gen/legislative_info.R")); cat("ok\n")'
```

If `sf` or `terra` fails to load with a missing `libgdal.*.dylib`, they were
built from source against a Homebrew GDAL that has since been upgraded.
Reinstall them from the repo root. renv takes Posit Package Manager binaries
when available; these bundle their own GDAL and do not depend on Homebrew:

```bash
Rscript -e 'renv::rebuild(c("sf", "terra"), recursive = FALSE, prompt = FALSE)'
```

To find any other compiled package linked to a missing Homebrew library:

```bash
for so in renv/library/*/R-*/*/*/libs/*.so; do
  otool -L "$so" | awk 'NR>1 {print $1}' | grep '^/opt/homebrew' |
    while read d; do [ -e "$d" ] || echo "$so -> $d"; done
done
```

### Two `here()` roots

R's `here()` resolves differently depending on where it is called:

- Inside a `.qmd`, `here()` starts at `website/`, because `here` 1.0.2 treats
  a directory containing `_quarto.yml` as a project root. So
  `here("_gen/legislative_info.R")` is `website/_gen/legislative_info.R`.
- `legislative_info.R` then calls
  `here::i_am("website/_gen/legislative_info.R")`, which resets the root to
  the repo root. From that point on, `here("R/...")`, `here("gis/...")` and
  `here("docs/...")` refer to repo-root paths.

Any new hand-written page must source `legislative_info.R` the same way, and
code that runs before that `source()` sees `website/` as the root.

### What `legislative_info.R` loads

Sourcing it loads all data once per page (each page is a separate R
session, so every page re-downloads the datasets):

| Data | Loader (in `R/ma_district_data.R`) | Source |
|---|---|---|
| Precinct-to-district map | `load_precinct_districts()` | `precinct/ma_precinct_district.csv.gz` |
| District PVI (all years) | `load_district_pvi()` | `pvi/ma_district_pvi.csv.gz` |
| General election summaries | `load_legislative_elections()` | `ma_general_election_summaries.csv.gz` |
| District summaries | `load_district_summaries()` | `district_summaries.csv` |
| Precinct demographics | `load_precinct_demographics()` | `demographics/ma_precinct_demographics.csv.gz` |
| District demographics | `load_office_demographics()` (called by tables) | `demographics/ma_district_demographics.csv.gz` |
| 2026 primary candidates | `load_primary_2026_candidates()` | `ap_results/primary_2026/ma_primary_2026_candidates.csv.gz` |
| District boundaries | `load_office_geometry()` | local `gis/geojson/{house2021,senate2021,govcouncil2021,congressma118}.geojson` |
| Precinct boundaries | `load_precinct_geometry()` | local `gis/geojson/wards_pcts_subs_2022.geojson` |

CSV paths are relative to `MA_ELECTION_DB_URL`
(`https://bwbensonjr.github.io/ma-election-db/data/`), so the site reads the
**published** ma-election-db, never the sibling checkout. A change in
ma-election-db is invisible to mapoli until it is pushed and GitHub Pages has
deployed it. Geometry is the exception: it comes from this repo's `gis/`.

`legislative_info.R` joins these into `legislative_district_info` with
`build_district_info()` and defines the functions the templates call:
`district_map()`, `district_demographics()`, `district_precincts()`,
`district_elections()`, `office_map()`, `office_table_political()`,
`office_table_demographic()`, `office_district_links()`,
`simple_office_table()`, and the `primary_2026_*` functions used by the
primaries page.

### Side effect: social-card images

District and office pages have a hidden chunk that renders the map to a PNG
with `htmlwidgets::saveWidget()` and `webshot2::webshot()` (headless Chrome).
The PNG is written straight into `docs/` with `here("docs/districts", ...)`,
outside Quarto's control:

- district: `docs/districts/<office>/<district-slug>.png`
- office: `docs/districts/<office>/statewide-map.png`

The front matter's `open-graph.image` / `twitter-card.image` point at those
files. Because they are written only when the chunk executes, a frozen page
keeps whatever PNG is already in `docs/`.

### Post-render: sitemap cleanup

`_quarto.yml` runs `./_fix_sitemap.sh` after rendering. It rewrites
`docs/sitemap.xml` to drop entries with relative URLs, change `/index.html`
to `/`, and remove duplicates. It also runs after single-file renders. It can
be run on its own:

```bash
cd website && ./_fix_sitemap.sh ../docs
```

### URL check

`website/_check_urls.py` (Python standard library only, no network) checks
that the URLs the site advertises agree with each other and with the pages
in `docs/`:

- `docs/sitemap.xml` lists every published HTML page (excluding `site_libs/`
  and `*_files/`) and nothing else
- every sitemap URL is absolute on the site origin, appears once, and uses
  the trailing-slash form for directory index pages
- every `<link rel="canonical">` matches the page's sitemap URL
- the origin agrees across `site-url` in `_quarto.yml`, `docs/CNAME`, and the
  `Sitemap:` line in `robots.txt`
- every `og:image` / `twitter:image` points to a file that exists in `docs/`

Run it after any render that changes which pages exist or how they are
linked, and always after a full refresh. It prints counts and exits 1 on any
problem:

```bash
cd website
python3 _check_urls.py            # or: make -f _Makefile check_urls
```

## Level 2.5: freeze

`_quarto.yml` sets `execute: freeze: auto`. Quarto stores each page's
computed output under `website/_freeze/<path>/` (committed to git) and, on a
later render, reuses it instead of re-running R if the page's `.qmd` has not
changed.

**Freeze only applies to a full-project render.** From the Quarto docs: an
incremental render "of either a single document or a project sub-directory"
always executes code. So:

| Command (from `website/`) | Executes R for |
|---|---|
| `quarto render` | only pages whose `.qmd` changed since they were frozen |
| `quarto render districts/us-house/first.qmd` | that page, always |
| `quarto render districts/us-house/` | every page in that directory, always |
| `find districts -name "*.qmd" -exec quarto render {} \;` | every page, always (217+ separate renders) |

Consequences:

- The fingerprint scheme pays off only with a plain `quarto render` from
  `website/`. That is the command to use after regenerating `.qmd` files.
- Pages without a fingerprint (the four office pages, `districts/index.qmd`,
  `index.qmd`, `primaries-2026.qmd`) never re-execute on a full render when
  only data changes. Refresh them with a targeted render, e.g.
  `quarto render districts/state-rep/index.qmd`, or by changing their
  `.qmd`.
- Changes to `legislative_info.R` or `R/*.R` do not invalidate freeze either.
  After changing how pages are computed, render the affected pages
  explicitly, or delete `website/_freeze/` (or the relevant subdirectory)
  and run a full `quarto render`.

## The `_Makefile`

`website/_Makefile` has four targets, written for two different working
directories:

| Target | Command | Works from |
|---|---|---|
| `generate_qmd_pages` | `uv run --project website python website/_gen/generate_pages.py` | repo root |
| `render_html` | `find website/districts -name "*.qmd" -exec quarto render {} \;` | repo root |
| `fix_sitemap` | `./_fix_sitemap.sh ../docs` | `website/` |
| `check_urls` | `python3 _check_urls.py` | `website/` |

So from the repo root: `make -f website/_Makefile generate_qmd_pages`. Note
that `render_html` renders file by file, which bypasses freeze and
re-executes every district and office page.

## Workflows

### Regenerate summaries after an election

After a general election (or any event that changes many officeholders),
regenerate every district's short description with Claude using
`website/_gen/generate_summaries.py`. It builds a fact sheet per district
from the published ma-election-db data (officeholder, election history, PVI,
demographics, municipalities), so it needs no rendered pages. Results go to
`website/_gen/summaries/<effective-date>/`:

| File | Contents |
|---|---|
| `inputs.jsonl` | the fact sheet sent for each district |
| `summaries.csv` | `office, district, effective_date, summary`, ready to append |
| `validation.csv` | automated check results per district, with a `resolved` column for the reviewer |

Credentials: run `ant auth login` (or set `ANTHROPIC_API_KEY`). The model,
effort level, and prompt are constants at the top of the script.

To use Claude on Amazon Bedrock instead, add `--provider bedrock` to `run`,
with `--aws-profile <profile>` (run `aws sso login --profile <profile>`
first for an SSO profile). It calls the `bedrock-runtime` endpoint with the
US inference profile `us.anthropic.claude-opus-5-5`, so the role needs
`bedrock:InvokeModel` and model access to Claude Opus 5.5 in the Bedrock
console. Bedrock has no Message Batches, so the
requests go out individually, `--workers` at a time (default 4), at Bedrock
prices. A credential or permission error stops the run on the first request
instead of failing all 217.

**1. Check the fact sheets** (no API calls):

```bash
uv run --project website python website/_gen/generate_summaries.py build --show 3
```

**2. Generate.** One Message Batch for all 217 districts (half the price of
individual requests; usually done within an hour). Try a sample first with
`--only`, which takes `office-slug/district-slug` and can repeat:

```bash
uv run --project website python website/_gen/generate_summaries.py run \
    --only state-rep/eighteenth-essex --only us-house/sixth
uv run --project website python website/_gen/generate_summaries.py run

# Same, on Bedrock
uv run --project website python website/_gen/generate_summaries.py run \
    --provider bedrock --aws-profile genai-dev --only us-house/sixth
```

A district whose request errors or is declined is listed at the end and the
command exits 1; rerun just those with `--only`. Later runs merge into the
same `summaries.csv`.

**3. Review.** Read `summaries.csv`. `validation.csv` flags a row when the
summary is over 500 characters or more than two sentences, contains markup
or line breaks, omits the officeholder's last name, mentions the previous
officeholder, or uses a number not in the fact sheet (percentages within
one point and other quantities within 2% count as supported). Every seat
that changed hands in the latest election is always flagged so it gets read
in full. Fix a summary by editing `summaries.csv` or rerunning the district,
then recheck, and mark each flagged row as reviewed by putting `yes` in its
`resolved` column:

```bash
uv run --project website python website/_gen/generate_summaries.py validate
```

Editing a summary clears its `resolved` mark, so recheck after the last edit.

**4. Append to ma-election-db.** Refuses to run while a flagged row is
unresolved, while `validation.csv` is out of date, if the row count does not
match the districts, or if a district already has a row for this date:

```bash
uv run --project website python website/_gen/generate_summaries.py append \
    --to ../ma-election-db/data/district_summaries.csv
```

All subcommands take `--effective-date` (default: today); use the same value
for every step. It must be on or before the date the pages are regenerated.
The summaries are worded to stay true across swearing-in ("won the seat in
November 2026"), so the date can be any day after the election.

**5. Publish and refresh.** Commit and push `data/district_summaries.csv` in
ma-election-db, wait for its GitHub Pages deploy, confirm the published file
has the new date, then follow [Refresh the site](#refresh-the-site-after-a-dataset-wide-update).
Commit the `website/_gen/summaries/<effective-date>/` folder in mapoli as the
record of what was generated and reviewed.

### Change one district's short description

For a correction to one district, edit the data directly rather than
regenerating. The short description ("summary") lives in **ma-election-db**,
not here, so this spans both repos.

**1. Edit the summary in ma-election-db.** The source of truth is
`data/district_summaries.csv` in the sibling `ma-election-db` checkout, keyed
by `(office, district, effective_date)` with ISO dates. Two ways to change it:

- **Correction** (fix wording, no need to keep the old text): edit the
  `summary` cell of the existing row in place, leaving `effective_date`
  as-is.
- **Versioned update** (the district materially changed: redistricting,
  special election, new incumbent): add a **new row** for that
  `(office, district)` with a later `effective_date`. The newer row wins and
  the old one stays as history.

`office` / `district` must use canonical values, e.g. office `U.S. House` with
district `First`, or `State Representative` with `Sixth Middlesex`.

**2. Publish ma-election-db.** mapoli reads the published CSV over HTTP:

```bash
cd ../ma-election-db
git add data/district_summaries.csv
git commit -m "Update <office> <district> summary"
git push
```

Wait for the GitHub Pages deploy to finish (usually under a minute), or the
generator will read the old text.

**3. Regenerate that district's `.qmd`:**

```bash
cd ../mapoli
uv run --project website python website/_gen/generate_pages.py \
    --office "U.S. House" --district "First"
```

`git diff website/districts/us-house/first.qmd` should show the new
description, and a new `summary=` key if you added a versioned row. This also
rewrites `website/districts/us-house/index.qmd` (normally with no diff).

**4. Render the page:**

```bash
cd website
quarto render districts/us-house/first.qmd
```

Output goes to `docs/districts/us-house/first.html` (plus `first.png`).

**5. Commit** the `.qmd`, the updated `_freeze` entry, and the output:

```bash
cd ..
git add website/districts/us-house/first.qmd website/_freeze/districts/us-house/first \
    docs/districts/us-house/
git commit -m "Re-render U.S. House First district page"
git push
```

### Refresh the site after a dataset-wide update

After new election results, a new PVI year, new demographics, or a batch of
new summaries land in the published ma-election-db:

```bash
# 1. From the repo root: regenerate all 217 district .qmd files and 4 office pages
uv run --project website python website/_gen/generate_pages.py
git diff --stat website/districts     # which fingerprints/descriptions changed

# 2. From website/: full-project render; freeze re-executes only changed pages
cd website
quarto render

# 3. Pages with no fingerprint do not pick up data changes on their own
quarto render index.qmd
quarto render primaries-2026.qmd
quarto render districts/index.qmd
for o in state-rep state-senate gov-council us-house; do
    quarto render districts/$o/index.qmd
done
```

If the change is in how pages are computed (`legislative_info.R`, `R/*.R`,
templates' R chunks) rather than in data keys, the fingerprints will not
move; delete `website/_freeze/districts` and run `quarto render` to
re-execute every district page.

Before committing, run the URL check (`python3 _check_urls.py` from
`website/`) and spot-check a few changed pages in `docs/`.

## Known issues and gotchas

- **Every page depends on every dataset.** `legislative_info.R` calls all
  of its loaders when sourced, so a moved or missing file in the published
  ma-election-db breaks every page that executes R, not just the pages that
  use that file. (This happened when ma-election-db moved `primary_2026/` to
  `ap_results/primary_2026/` in November 2026.) A quick check that a path is
  live: `curl -sI <MA_ELECTION_DB_URL><path> | head -1`.
- **Time-bound content.** Pages about a specific election go stale once it
  passes. After the September 1, 2026 primary, the home page section was
  removed and `primaries-2026.qmd` was kept as a past-tense record. Check the
  home page for similar content (including the officeholders named under
  "Fun Facts") after each election.
- **Freeze vs. per-file rendering.** `make render_html` and the older advice
  to `find ... -exec quarto render` re-execute every page; use a plain
  `quarto render` to get the benefit of the fingerprints.
- **Pages without fingerprints** (office, directory, home, primaries) go
  stale silently on a full render. See the refresh workflow.
- **Fingerprints track keys, not values.** A revision inside an existing
  election, census year, or PVI year needs an explicit re-render.
- **Duplicated logic across languages.** `fix_district()` and
  `district_slug()` exist in both `generate_pages.py` and
  `R/district_utils.R`; a change to one must be made in the other.
- **Network dependency.** Both levels download data at run time from
  `bwbensonjr.github.io`; rendering fails offline, and each page re-downloads
  the datasets.
- **Headless Chrome.** The PNG step needs a Chrome that `webshot2` (via
  `chromote`) can find.
- **Source-built spatial packages break on Homebrew upgrades.** An `sf` or
  `terra` compiled from source links against Homebrew's GDAL and stops
  loading when `brew upgrade` bumps GDAL's library version (this happened in
  December 2026, `libgdal.38` to `libgdal.39`). See
  [R environment](#r-environment) for the fix.
