# district-summaries Specification

## Purpose

Produces the short narrative description shown on each district page and in
its search and social metadata, generated from structured election data,
checked and reviewed before publication, and versioned so earlier text is
kept as history.

## Requirements

### Requirement: Summaries are generated from structured data
Summary generation SHALL take its facts only from the published ma-election-db
datasets (general election results, PVI, demographics, precinct-to-district
mapping) and SHALL NOT require a rendered copy of the site.

#### Scenario: Generation on a clean checkout
- **GIVEN** a checkout with no rendered `docs/` pages for the current data
- **WHEN** summary generation runs
- **THEN** it produces summaries for every district using only the published datasets

#### Scenario: Facts trace to inputs
- **WHEN** a generated summary states an officeholder, vote share, year, municipality, or population
- **THEN** that fact appears in the structured input supplied for that district

### Requirement: Every district gets exactly one new summary
A generation run SHALL produce one summary per district in the current page
universe (217 districts across the four legislative offices) and SHALL report
any district it could not summarize.

#### Scenario: Complete run
- **WHEN** a generation run finishes without errors
- **THEN** the output holds 217 rows, one per (office, district), with no duplicates

#### Scenario: Partial failure
- **WHEN** the model declines or errors for some districts
- **THEN** the run lists those districts, writes no row for them, and exits with a non-zero status

### Requirement: Summary content and form
Each summary SHALL be plain text of one or two sentences that names the
district, identifies its current officeholder or member-elect with party and
hometown as recorded in the data, and describes where the district is.

#### Scenario: Plain text only
- **WHEN** a summary is produced
- **THEN** it contains no headings, Markdown, HTML, line breaks, or surrounding quotes

#### Scenario: Length bound
- **WHEN** a summary is produced
- **THEN** it is at most 500 characters

### Requirement: Officeholder accuracy after an election
After a general election, each summary SHALL name the winner of that
district's most recent general or special election, and SHALL describe a
winner who has not yet taken office as elected rather than as the incumbent.

#### Scenario: Seat changed hands in 2026
- **GIVEN** a district whose 2026-11-03 winner differs from the prior officeholder
- **WHEN** its summary is generated
- **THEN** the summary names the 2026 winner and does not describe the prior officeholder as the current representative

#### Scenario: Automated name check
- **WHEN** generated summaries are validated
- **THEN** any summary whose text does not contain the recorded winner's last name is flagged for review

### Requirement: Human review before publication
Generated summaries SHALL be reviewed by a person before they are published,
with every row flagged by automated validation resolved (accepted, edited, or
regenerated).

#### Scenario: Flagged rows block publication
- **WHEN** any flagged row is unresolved
- **THEN** the summaries are not appended to the published dataset

### Requirement: Versioned publication
New summaries SHALL be published as new rows in ma-election-db's
`data/district_summaries.csv` with a shared `effective_date`, leaving all
earlier rows unchanged, so the site selects the newest row on or before the
current date.

#### Scenario: Prior text preserved
- **WHEN** the 2026 summaries are published
- **THEN** each district has its `2023-01-04` row unchanged and one new row with the new `effective_date`

#### Scenario: Site picks up the new text
- **GIVEN** the new rows are published and deployed and their `effective_date` is on or before today
- **WHEN** the district `.qmd` files are regenerated
- **THEN** each file's description is the new summary and its fingerprint shows the new `summary=` date

#### Scenario: Canonical keys
- **WHEN** new rows are published
- **THEN** every (office, district) pair matches the form already used in `district_summaries.csv` and in the PVI dataset
