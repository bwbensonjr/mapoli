"""Automated checks for generated district summaries.

Pure functions with no third-party dependencies, so they can be unit tested
without network access. `validate_summary` returns a list of flag strings;
an empty list means the summary passed every automated check. Flags are for
a human reviewer to resolve, not hard errors.
"""

import json
import re

MAX_CHARS = 500
MAX_SENTENCES = 2

# A number in prose: 2026, 47%, 828,000, 2,293, 1.36, 103
_NUMBER_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(\s*%|\s*percent)?")

# Markup that should never appear in a plain-text summary
_MARKUP_RES = [
    (re.compile(r"^\s*#"), "heading"),
    (re.compile(r"\*\*|__|`"), "markdown emphasis or code"),
    (re.compile(r"\[[^\]]*\]\([^)]*\)"), "markdown link"),
    (re.compile(r"<[a-zA-Z/][^>]*>"), "HTML tag"),
]

# Periods that do not end a sentence
_ABBREVIATIONS = ("Jr.", "Sr.", "St.", "Mt.", "Ft.", "Dr.", "No.", "vs.", "approx.")


def count_sentences(text):
    """Approximate sentence count, ignoring initials and common abbreviations."""
    protected = text
    for abbr in _ABBREVIATIONS:
        protected = protected.replace(abbr, abbr.replace(".", "<dot>"))
    # Single capital-letter initials and U.S.-style abbreviations: "M.", "U.S."
    protected = re.sub(r"\b([A-Z])\.", r"\1<dot>", protected)
    # Decimal numbers: 1.36
    protected = re.sub(r"(\d)\.(\d)", r"\1<dot>\2", protected)
    parts = [p for p in re.split(r"[.!?]+(?:\s+|$)", protected.strip()) if p.strip()]
    return len(parts)


def extract_numbers(text):
    """Return (value, is_percent) pairs for each number written in `text`."""
    found = []
    for m in _NUMBER_RE.finditer(text):
        value = float(m.group(1).replace(",", ""))
        found.append((value, bool(m.group(2))))
    return found


def fact_numbers(fact):
    """All numeric values that appear anywhere in a fact sheet.

    Fact-sheet percentages are stored as whole-number percents (e.g. 47 for
    47%), so they compare directly with percentages written in a summary.
    """
    values = []

    def walk(obj):
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            values.append(float(obj))
        elif isinstance(obj, str):
            values.extend(v for v, _ in extract_numbers(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v)

    walk(fact)
    return values


def number_supported(value, is_percent, allowed):
    """True if a number in a summary is backed by some fact-sheet value.

    Years and small counts must match exactly; percentages may differ by one
    point (rounding); small decimals (areas under 10 square miles, written
    to one decimal place) may differ by the rounding, 0.05; other quantities
    (population, area, income) may be rounded to within 2%.
    """
    if 1900 <= value <= 2100 and value == int(value) and not is_percent:
        return value in allowed
    if is_percent:
        return any(abs(value - a) <= 1.0 for a in allowed)
    if value < 100 and value != int(value):
        return any(abs(value - a) <= 0.05 + 1e-9 for a in allowed)
    if value < 100:
        return value in allowed
    return any(a > 0 and abs(value - a) / a <= 0.02 for a in allowed)


def contains_name(text, last_name):
    if not last_name:
        return False
    return re.search(r"\b" + re.escape(last_name) + r"\b", text, re.IGNORECASE) is not None


def validate_summary(summary, fact):
    """Return the list of review flags for one generated summary.

    `fact` is the district fact sheet the summary was generated from (see
    generate_summaries.build_fact_sheets). It must carry
    `officeholder.last_name`, `officeholder.new_in_2026`, and, for changed
    seats, `prior_officeholder.last_name`.
    """
    flags = []
    text = summary or ""
    if not text.strip():
        return ["missing summary"]

    if len(text) > MAX_CHARS:
        flags.append(f"too long ({len(text)} > {MAX_CHARS} characters)")

    n = count_sentences(text)
    if n > MAX_SENTENCES:
        flags.append(f"{n} sentences (max {MAX_SENTENCES})")

    if "\n" in text or "\r" in text:
        flags.append("contains a line break")
    for pattern, label in _MARKUP_RES:
        if pattern.search(text):
            flags.append(f"contains {label}")
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] in "\"'\u201c" and stripped[-1] in "\"'\u201d":
        flags.append("wrapped in quotes")

    holder = fact.get("officeholder") or {}
    if not contains_name(text, holder.get("last_name")):
        flags.append(f"does not name officeholder {holder.get('last_name')!r}")

    prior = fact.get("prior_officeholder") or {}
    prior_name = prior.get("last_name")
    if prior_name and prior_name.lower() == (holder.get("last_name") or "").lower():
        # Same surname as the new officeholder: look for the full name instead
        prior_name = (prior.get("display") or "").split(" (")[0] or None
    if prior_name and contains_name(text, prior_name):
        flags.append(f"mentions prior officeholder {prior_name!r}")

    allowed = fact_numbers(fact)
    unsupported = [
        f"{v:g}{'%' if pct else ''}"
        for v, pct in extract_numbers(text)
        if not number_supported(v, pct, allowed)
    ]
    if unsupported:
        flags.append("numbers not in fact sheet: " + ", ".join(unsupported))

    if holder.get("new_in_2026"):
        flags.append("seat changed hands in 2026: read in full")

    return flags


def flags_to_cell(flags):
    return "; ".join(flags)


def fact_sheet_json(fact):
    """Stable JSON form of a fact sheet, as sent to the model."""
    return json.dumps(fact, indent=2, sort_keys=False, ensure_ascii=False)
