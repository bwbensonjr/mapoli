# site-url-integrity Specification

## Purpose

Keeps the URLs the site advertises to search engines and social platforms
(sitemap, canonical links, robots.txt, custom domain) consistent with each
other and with the pages that actually exist.

## Requirements

### Requirement: Sitemap lists exactly the published pages
`docs/sitemap.xml` SHALL contain one entry for every HTML page published in
`docs/` (excluding `site_libs/` and `*_files/` support files) and no entry for
a page that does not exist.

#### Scenario: Missing page
- **WHEN** a rendered page has no sitemap entry
- **THEN** the URL check reports it and fails

#### Scenario: Stale entry
- **WHEN** a sitemap entry points to a path with no HTML file in `docs/`
- **THEN** the URL check reports it and fails

### Requirement: Sitemap URLs are absolute, unique, and normalized
Every sitemap `<loc>` SHALL be an absolute URL on the site's configured origin
(`https://mapoli.us`), SHALL appear once, and SHALL use the trailing-slash form
for directory index pages instead of `/index.html`.

#### Scenario: Relative or foreign URL
- **WHEN** a `<loc>` is relative or on another host
- **THEN** the URL check reports it and fails

#### Scenario: Index page form
- **WHEN** the sitemap lists an office index page
- **THEN** its `<loc>` ends in `/districts/<office-slug>/`, not `/index.html`

### Requirement: Canonical URLs agree with the sitemap
Every page that declares a canonical URL SHALL declare the same URL its
sitemap entry uses.

#### Scenario: Directory index canonical
- **WHEN** the district directory or an office index page is rendered
- **THEN** its `<link rel="canonical">` ends in a trailing slash (`https://mapoli.us/districts/` or `https://mapoli.us/districts/<office-slug>/`), matching the sitemap and not a URL that redirects

#### Scenario: Mismatch detected
- **WHEN** a page's canonical URL differs from its sitemap `<loc>`
- **THEN** the URL check reports both values and fails

### Requirement: Site origin is consistent across URL sources
The site origin SHALL be the same in the Quarto `site-url`, `docs/CNAME`, the
`Sitemap:` line of `robots.txt`, and the sitemap entries.

#### Scenario: Origin drift
- **WHEN** any of these sources names a different host or scheme
- **THEN** the URL check reports the differing source and fails

### Requirement: Social image URLs resolve
Every page's Open Graph and Twitter card image URL SHALL point to an image
file that exists in `docs/`.

#### Scenario: Missing map image
- **WHEN** a district page's `og:image` names a PNG not present in `docs/`
- **THEN** the URL check reports it and fails

### Requirement: URL check is repeatable
The URL check SHALL run against a local `docs/` without network access, print
a summary of pages and entries checked, and exit non-zero on any failure.

#### Scenario: Clean site
- **WHEN** the check runs on a consistent `docs/`
- **THEN** it reports the counts checked and exits with status 0
