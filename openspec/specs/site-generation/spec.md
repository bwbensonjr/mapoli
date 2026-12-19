# site-generation Specification

## Purpose

Defines what a refresh of the mapoli site guarantees: which pages exist,
that each reflects the latest published data and summary, and that no page
presents expired time-bound content.

## Requirements

### Requirement: Page universe
The site SHALL have one district page for every district in the most recent
PVI cycle of the published dataset, plus one index page per office, a district
directory, a home page, and an about page.

#### Scenario: District count
- **WHEN** a full refresh completes
- **THEN** `docs/districts/` holds 160 State Representative, 40 State Senate, 9 U.S. House, and 8 Governor's Council district pages

#### Scenario: No orphan pages
- **WHEN** a full refresh completes
- **THEN** no district page exists in `docs/` for a district outside the current page universe

### Requirement: District pages reflect the latest published data
After a refresh, every district page SHALL show the latest general election
result, officeholder, and summary in effect from the published dataset at the
time of the refresh.

#### Scenario: 2026 results shown
- **GIVEN** the published dataset contains 2026-11-03 results
- **WHEN** a full refresh completes
- **THEN** every district page's election table lists the 2026-11-03 race as its most recent row

#### Scenario: Fingerprint matches data
- **WHEN** a full refresh completes
- **THEN** every district `.qmd` fingerprint reports the published dataset's current pvi, election, census, redistricting, and summary keys for that district

### Requirement: Pages without a fingerprint are refreshed explicitly
A full refresh SHALL re-execute every page that computes data but carries no
data fingerprint (home, district directory, the four office index pages, and
any hand-maintained data page), not rely on the freeze cache for them.

#### Scenario: Office tables current
- **WHEN** a full refresh completes
- **THEN** each office index page's political table shows the 2026 winners

### Requirement: Render environment is verified first
A refresh SHALL confirm that the render environment can load all page data
before regenerating or rendering pages, and SHALL stop without changing
`docs/` if it cannot.

#### Scenario: Broken environment
- **WHEN** the pre-render check fails (missing package, broken library, unreachable dataset)
- **THEN** the refresh stops and `docs/` is unchanged

### Requirement: No expired time-bound content
The site SHALL NOT present a past election as upcoming. Pages about a past
election SHALL either be removed or describe it in the past tense.

#### Scenario: September primary after the fact
- **GIVEN** the current date is after September 1, 2026
- **WHEN** the home page is rendered
- **THEN** it does not describe the September 1, 2026 primary as upcoming

#### Scenario: Primary page disposition
- **WHEN** a refresh completes
- **THEN** `primaries-2026.html` is either absent from the site and its links, or present and framed as a record of a past primary
