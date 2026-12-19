# Tasks

## 1. URL check

- [x] 1.1 Write `website/_check_urls.py` (stdlib only) covering every requirement in `specs/site-url-integrity/spec.md`: sitemap vs HTML files, absolute/unique/normalized `<loc>`, canonical vs sitemap, origin agreement across `_quarto.yml` `site-url`, `docs/CNAME`, `robots.txt`, and sitemap, and `og:image`/`twitter:image` files existing. Verify by running it against the current `docs/`: it reports 225 sitemap entries and 225 pages, and fails only on the five directory-index canonical URLs
- [x] 1.2 Add a `check_urls` target to `website/_Makefile` (runnable from `website/`) and verify `make -f _Makefile check_urls` produces the same output as 1.1
- [x] 1.3 Document the URL check in `website/_gen/README.md` (what it checks, when to run it, the Makefile target) and verify the documented command runs as written

## 2. Canonical URLs for directory index pages

- [x] 2.1 Replace `canonical-url: true` in `website/_gen/office_page.qmd` with an explicit `https://mapoli.us/districts/<office-slug>/` value filled by `generate_pages.py`; verify by running `uv run --project website python website/_gen/generate_pages.py --office "State Senate" --district "First Middlesex"` and checking that `website/districts/state-senate/index.qmd` has the trailing-slash canonical (revert the district file if its diff is not wanted yet)
- [x] 2.2 Set `canonical-url: https://mapoli.us/districts/` in `website/districts/index.qmd` and verify the front matter parses with `quarto inspect website/districts/index.qmd`
- [x] 2.3 Note the explicit canonical URLs in the README's page inventory and verify the README matches the templates

## 3. Retire time-bound primary content

- [x] 3.1 Remove the "September Primaries" section and `primary_2026_summary_table()` call from `website/index.qmd`, replacing them with a one-line link to the primaries page as a past record; verify `grep -n "upcoming\|September Primaries" website/index.qmd` finds nothing
- [x] 3.2 Retitle and reword `website/primaries-2026.qmd` in the past tense, add a sentence pointing to district pages for November 2026 results, and update its `description`; verify the text has no present- or future-tense references to the primary
- [x] 3.3 Update the README page inventory and CLAUDE.md entry for `primaries-2026.qmd` to describe it as an archived record; verify both match the page

## 4. Summary generator

- [x] 4.1 Add `anthropic` (and `pytest` as a dev dependency) to `website/pyproject.toml`, run `uv sync --project website`, and verify `uv run --project website python -c "import anthropic"` succeeds
- [x] 4.2 Create `website/_gen/generate_summaries.py` with the fact-sheet builder (design Decision 1): load the published CSVs and build one fact sheet per district in the current PVI universe. Verify with a `--dry-run` mode that writes `inputs.jsonl` for all 217 districts and prints three fact sheets, including one of the 24 changed seats, for manual inspection
- [x] 4.3 Implement the validation rules of design Decision 5 as a separate function and add pytest tests in `website/_gen/tests/` covering each rule (length, sentence count, markup, winner name, prior-officeholder name, numbers not in the fact sheet, changed-seat flag); verify `uv run --project website pytest website/_gen/tests` passes
- [x] 4.4 Implement batch submission and result handling (design Decision 3): credential check, request count printed before submitting, one Message Batch keyed by `custom_id`, polling, per-result `result.type` and `stop_reason` handling, `--only <office>/<district>` reruns, and output of `summaries.csv` and `validation.csv` under `website/_gen/summaries/<effective_date>/`. Also implement `--provider bedrock` (direct requests through `AnthropicBedrock` on bedrock-runtime, `--aws-profile`, `--workers`, stop on credential or permission errors), with unit tests using a fake client. Verify with `--only` on two districts on the provider in use: two rows written, validation run, non-zero exit when a district is forced to fail
- [x] 4.5 Implement `--append-to <path>` (design Decision 2): refuse when `validation.csv` has unresolved flags or a row duplicates an existing `(office, district, effective_date)`. Verify with tests against a temporary copy of `district_summaries.csv`
- [x] 4.6 Run a sample of about ten districts (several of the 24 changed seats, at least one from each office, one long multi-county name) and tune the system prompt and effort level until every sample passes validation and reads correctly; verify by reviewing the sample `summaries.csv` and keeping the final prompt in the script
- [x] 4.7 Document the summary workflow in `website/_gen/README.md` (generate, review, append, publish, regenerate pages), replacing the manual-edit-only section where it overlaps; verify the documented commands match the script's `--help`
- [x] 4.8 Commit groups 1-4 as code commits, open a PR, and verify it is merged before any step in group 6 writes `docs/`

## 5. Generate, review, and publish the 2026 summaries

- [x] 5.1 Run the full batch for all 217 districts; verify `summaries.csv` has 217 unique rows and the run exits 0 (rerun failed districts with `--only` until it does)
- [x] 5.2 Review every summary, resolving each flagged row in `validation.csv` by accepting, editing, or rerunning, with all 24 changed seats read in full; verify `validation.csv` has no unresolved flags
- [x] 5.3 Commit `website/_gen/summaries/<effective_date>/` (inputs, summaries, validation) in mapoli and verify the files are tracked
- [x] 5.4 In the ma-election-db checkout, run `--append-to ../ma-election-db/data/district_summaries.csv`, then commit and push there; verify `git diff` in ma-election-db shows only 217 added rows with the new `effective_date` and no changed 2023 rows
- [x] 5.5 Wait for the ma-election-db GitHub Pages deploy and verify the published `district_summaries.csv` contains 434 rows and the new `effective_date`

## 6. Site refresh

- [x] 6.1 Run the pre-render check from the README (`Rscript -e 'library(here); source(here("_gen/legislative_info.R"))'` from `website/`) and verify it prints ok; stop here if it does not
- [x] 6.2 Regenerate all `.qmd` files with `uv run --project website python website/_gen/generate_pages.py`; verify `git diff --stat website/districts` shows 217 district files and every fingerprint reads `election=2026-11-03` and the new `summary=` date
- [x] 6.3 Run a full `quarto render` from `website/` in the background; verify it completes without errors and every district page in `docs/` has a 2026-11-03 row in its election table
- [x] 6.4 Explicitly render `index.qmd`, `primaries-2026.qmd`, `districts/index.qmd`, and the four `districts/<office>/index.qmd` pages; verify each office page's political table shows the 2026 winners
- [x] 6.5 Run the URL check and verify it exits 0
- [x] 6.6 Spot-check in a browser at least one page per office plus three of the 24 changed seats: new summary in the description and `og:description`, correct officeholder, map image present
- [x] 6.7 Commit the generated `.qmd`, `website/_freeze/`, and `docs/` changes as one output commit separate from code; verify `git status` is clean afterward

## 7. Integration checks

- [ ] 7.1 After the site deploys, verify `https://mapoli.us/sitemap.xml` and five sampled page URLs (including one office index page) return 200, and the office page's canonical URL returns 200 without a redirect
- [ ] 7.2 Run `openspec validate refresh-2026-general-election --strict` and verify it passes

## Workflow follow-up

- Archive the change with the OpenSpec archive workflow once the deployed site is verified, creating the `district-summaries`, `site-generation`, and `site-url-integrity` specs under `openspec/specs/`.
