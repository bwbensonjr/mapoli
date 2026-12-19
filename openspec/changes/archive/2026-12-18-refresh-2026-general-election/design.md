# Design

## Context

See `proposal.md` for motivation and `website/_gen/README.md` for how the
site is built. State that shapes this design:

- The published ma-election-db already has certified 2026-11-03 results
  (commit `aea8a49` there), and local `main` matches `origin/main`. A
  dry-run of `generate_pages.py` shows all 217 fingerprints moving to
  `election=2026-11-03`, so every district page will re-execute.
- `data/district_summaries.csv` has 217 rows, all `effective_date =
  2023-01-04`, averaging about 320 characters. The site picks the newest row
  on or before today (`generate_pages.py` and `load_district_summaries()`).
- The previous generator (`districts/district_summary.py`, deleted in
  January 2026) converted rendered `docs/` HTML to Markdown and sent it to
  Claude 3.7 Sonnet on Bedrock through langchain. It needed a full render
  first, and it put whatever the page showed into the prompt.
- This change's edit root is the mapoli repo. ma-election-db is a sibling
  checkout that mapoli reads only through its published GitHub Pages copy.
- The render environment works as of the `website/.Rprofile` fix (PR #4); a
  single district page renders in about 17 seconds, so a full render of 217
  district pages is roughly an hour.

## Goals / Non-Goals

**Goals:**

- A summary generator that can be rerun after any future election or
  special election without a prior render.
- Inputs and outputs saved so a reviewer can check every fact in a summary
  against the data it came from.
- A refresh order where nothing is rendered until the data it depends on is
  published.
- A URL check that runs offline against `docs/`.

**Non-Goals:**

- Changing what district pages compute or how they look, apart from the
  description text and the five canonical URLs.
- Recomputing PVI or demographics (ma-election-db owns those).
- Changing the "Incumbent:" label on district pages, which shows the latest
  winner even before swearing-in (see Open Questions).
- Building per-municipality pages.
- Automating the ma-election-db commit and deploy.

## Decisions

### 1. Summary inputs come from structured data, not rendered pages

The generator builds a compact per-district fact sheet from the published
CSVs: the latest PVI and the 2008-2024 trend from `district_pvi`; the full
general-election history for the district (winner, party, hometown, vote
shares, specials) from `ma_general_election_summaries`; population, area,
density type, and a few headline demographics from
`ma_district_demographics`; and the member municipalities, with precinct
counts, from `ma_precinct_district` (2021 redistricting).

*Why:* removes the render-first dependency, keeps the prompt small (a few
thousand tokens), and limits the model to facts we can check.
*Alternative considered:* keep scraping `docs/` HTML. Rejected: it needs a
render with the new data before summaries exist, then a second render to show
them, and the page text includes navigation and tables that add noise.
*Alternative considered:* include the 2023 summary as a style example.
Rejected: it carries stale officeholder facts that the model may repeat.

### 2. Generator lives in mapoli, writes a reviewable file, appends on request

New script `website/_gen/generate_summaries.py` in the existing uv project
(`website/pyproject.toml`, adding the `anthropic` package). It writes to
`website/_gen/summaries/<effective_date>/`:

- `inputs.jsonl`: the fact sheet sent for each district
- `summaries.csv`: `office, district, effective_date, summary` (ready to append)
- `validation.csv`: one row per district with each automated check and a `flagged` column

A separate `--append-to <path>` mode appends a reviewed `summaries.csv` to
ma-election-db's `data/district_summaries.csv` after checking that no row
duplicates an existing `(office, district, effective_date)`.

*Why:* keeps code in this change's repo, and keeps the published dataset free
of unreviewed text. Committing the inputs and outputs in mapoli gives an
audit trail.
*Alternative considered:* put the generator in ma-election-db, which owns the
data. Reasonable, and it could move there later; it is kept here because the
summaries exist for the site and this change's edit root is mapoli.

### 3. Claude Opus 5.5 via the Anthropic Python SDK and the Message Batches API

Use `claude-opus-5-5` with adaptive thinking at `effort: "medium"`, one
request per district, submitted as a single Message Batch (217 requests);
poll until the batch ends, and key results by `custom_id`
(`<office-slug>__<district-slug>`; batch IDs allow only letters, digits, `_`
and `-`).
The system prompt carries the style rules and the time-robust wording rule
(Decision 4); the user message carries the fact sheet. Credentials come from
`ant auth login` or `ANTHROPIC_API_KEY`.

Handle each result by `result.type` and `stop_reason`: anything other than a
successful `end_turn` with a text block is a failed district, reported and
rerunnable with `--only <office-slug>/<district-slug>`. Batch requests cannot
set the server-side `fallbacks` parameter, so a refusal is handled by that
rerun (the report includes the refusal category).

**Bedrock provider.** `run --provider bedrock` sends the same requests to
Claude on Amazon Bedrock through the SDK's `AnthropicBedrock` client
(`bedrock-runtime` endpoint, IAM action `bedrock:InvokeModel`, SigV4), with
the US inference profile `us.anthropic.claude-opus-5-5` (the bare model ID
is rejected for on-demand use) and credentials from `--aws-profile` (an SSO
profile works once `aws sso login` has run) or the default AWS credential
chain. The newer Messages API endpoint (`AnthropicBedrockMantle`) was tried
first, but it needs `bedrock-mantle:CreateInference`, which the available
SSO role does not grant. Bedrock has no Message Batches,
so requests go out individually from a small thread pool (`--workers`,
default 4) with SDK retries raised for throttling. Prompt, effort, result
parsing, output files, and validation are shared with the batch path. An
HTTP 401, 403, or 404, or a credential error, will repeat for every
district, so the first one stops the run and the remaining districts are
reported as skipped. Bedrock does not offer the server-side `fallbacks`
parameter either; refusals are reported and rerun the same way.

*Why:* batches cost half as much and the job has no latency need; Opus 5.5 is
the current default model, and at about 217 short requests the total cost is
a few dollars. The direct SDK replaces langchain, which added nothing here.
The Bedrock provider exists because the machine running the generator may
have AWS access to Claude and no Claude Console organization; it costs more
per request (no batch discount, Bedrock pricing) but the job is small.
*Alternative considered:* Bedrock batch inference jobs. Different interface
(S3 input and output), more setup than a one-off needs.

### 4. Time-robust wording and the effective date

New rows use one `effective_date`: the day they are appended to
ma-election-db, which must be on or before the render date. The prompt
tells the model to describe officeholders in terms that stay true across
swearing-in ("X (D-Town) won the seat in November 2026", "has represented
the district since 2019 and was re-elected in 2026") and to avoid
"incumbent", "member-elect", and "takes office" for 2026 winners.

*Why:* new terms begin in early January 2027 (U.S. House January 3, state
legislature January 6). Wording that is true both before and after avoids a
second regeneration in January.
*Alternative considered:* `effective_date = 2027-01-06` so the text flips at
swearing-in. Rejected: the site would keep the 2023 text until someone
re-renders on or after that date, and federal and state start dates differ.

### 5. Validation rules (automated), then human review

`validation.csv` flags a district when any of these fail: summary present;
at most 500 characters; one or two sentences; no newline, Markdown, HTML, or
wrapping quotes; contains the district's latest winner's last name; does not
contain the last name of a prior officeholder who lost or left in 2026
(unless it says so explicitly); every number in the text appears in the fact
sheet. The 24 seats with a new 2026 winner are always flagged for a
read-through. The reviewer edits `summaries.csv` directly or reruns
districts; appending refuses to run while `validation.csv` has unresolved
flags (a `resolved` column the reviewer sets).

### 6. Refresh order

Pre-render check, then summaries generated, reviewed, appended, pushed, and
deployed in ma-election-db, then `generate_pages.py` (all), then a full
`quarto render` from `website/`, then explicit renders of the pages without a
fingerprint, then the URL check, then one commit of `.qmd`, `_freeze`, and
`docs/`. Rendering before the summaries are deployed would bake the 2023
text into every page and require a second full render.

### 7. Primary content: keep the page as a record, retire the home section

`primaries-2026.qmd` stays (it is in the sitemap and may be linked from
elsewhere), retitled and reworded in the past tense, with a sentence pointing
to the district pages for the November results. The home page's "September
Primaries" section and its summary table are removed, and the link to the
primaries page moves to a short line in the list of pages. The
`primary_2026_*` functions stay in `legislative_info.R` for that page.

*Alternative considered:* delete the page. Rejected: breaks inbound links
and loses a record that is cheap to keep.

### 8. Canonical URLs set explicitly for directory index pages

`canonical-url: true` makes Quarto emit `https://mapoli.us/districts/state-rep`
(no trailing slash), which GitHub Pages redirects with a 301. Set an
explicit trailing-slash canonical URL in `office_page.qmd` (filled per
office by `generate_pages.py`) and in `website/districts/index.qmd`.

*Alternative considered:* change `_fix_sitemap.sh` to emit no trailing slash.
Rejected: the slash form is the one that serves a 200.

### 9. URL check as a standalone, stdlib-only script

`website/_check_urls.py` parses `docs/sitemap.xml`, walks `docs/` for HTML
(excluding `site_libs/` and `*_files/`), reads each page's canonical and
`og:image`/`twitter:image`, and compares against `site-url` in
`_quarto.yml`, `docs/CNAME`, and `robots.txt`. It exits non-zero on any
mismatch and gets a `check_urls` target in `website/_Makefile`.

*Why:* runs offline in seconds and can be run after any render.
*Alternative considered:* add it as a second Quarto post-render step.
Deferred: a failing post-render step would make every single-page render
fail too; revisit once it has run clean for a while.

## Risks / Trade-offs

- [Model states a fact not in the fact sheet, or gets one wrong] -> facts
  limited to the fact sheet, number check and name checks in validation, and
  a human read-through of every summary.
- [Rendering before the summaries deploy] -> the refresh order puts the
  deploy check (fetch the published CSV and confirm the new `effective_date`)
  immediately before `generate_pages.py`.
- [Full render takes about an hour and can fail partway] -> run it in the
  background; freeze keeps finished pages, so a rerun of `quarto render`
  resumes with only the unfinished pages.
- [The commit is very large (most of `docs/`)] -> one commit for generated
  output, separate from code commits, so code review is not buried.
- [Batch results arrive out of order or partly fail] -> key by `custom_id`;
  rerun failed districts individually.
- [Bedrock throttles concurrent requests] -> SDK retries with backoff, a low
  default worker count, and `--only` reruns for anything still failing.
- [Search engines see five canonical URLs change] -> the new values are the
  URLs that already serve the pages, so this removes a redirect rather than
  moving content.
- [API cost or credentials missing on the render machine] -> the generator
  checks credentials before submitting and prints the request count first.

## Migration Plan

1. Merge the code changes (generator, URL check, canonical fix, primary
   content) before running anything that writes `docs/`.
2. Run the refresh in the order of Decision 6.
3. Rollback: revert the single generated-output commit in mapoli; in
   ma-election-db, delete the new `effective_date` rows (or give them a
   future date) and push, which returns the site to the 2023 text on the
   next regeneration.

## Open Questions

- Should district pages label a 2026 winner who has not yet been sworn in
  as "Incumbent"? Out of scope here; after January 2027 the question goes
  away.
- Exact prompt wording and effort level are tuned on a sample of about ten
  districts (including several of the 24 changed seats) before the full
  batch; this does not change the approach.
