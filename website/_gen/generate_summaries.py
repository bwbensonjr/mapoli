"""Generate per-district summaries with Claude from structured election data.

Summaries are short (one or two sentence) descriptions shown on each district
page and in its search/social metadata. They are generated from a fact sheet
built from the published ma-election-db datasets (no rendered pages needed),
checked automatically, reviewed by a person, and then appended to
ma-election-db's data/district_summaries.csv as new versioned rows.

Run from the repo root:

    # 1. Build fact sheets only (no API calls); print a few for inspection
    uv run --project website python website/_gen/generate_summaries.py build --show 3

    # 2. Generate summaries for every district with one Message Batch
    uv run --project website python website/_gen/generate_summaries.py run

    #    ... or for specific districts (also used to rerun failures)
    uv run --project website python website/_gen/generate_summaries.py run \
        --only state-rep/third-suffolk --only us-house/sixth

    #    ... or on Amazon Bedrock (no Message Batches there, so requests are
    #    sent individually, a few at a time)
    uv run --project website python website/_gen/generate_summaries.py run \
        --provider bedrock --aws-profile genai-dev --only us-house/sixth

    # 3. After editing summaries.csv by hand, recheck it
    uv run --project website python website/_gen/generate_summaries.py validate

    # 4. Append reviewed summaries to ma-election-db
    uv run --project website python website/_gen/generate_summaries.py append \
        --to ../ma-election-db/data/district_summaries.csv

Every subcommand takes --effective-date (default: today). Output goes to
website/_gen/summaries/<effective-date>/.

Credentials for `run`: `ant auth login`, or set ANTHROPIC_API_KEY. With
`--provider bedrock`, AWS credentials: `aws sso login --profile <name>` and
pass `--aws-profile <name>`, or the default AWS credential chain.
"""

import argparse
import csv
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from generate_pages import (  # noqa: E402
    MA_ELECTION_DB_URL,
    OFFICE_SLUG,
    district_slug,
    fix_district,
)
from summary_checks import fact_sheet_json, flags_to_cell, validate_summary  # noqa: E402

MODEL = "claude-opus-5-5"
EFFORT = "medium"
MAX_TOKENS = 8000
# bedrock-runtime serves Opus 5.5 only through an inference profile
BEDROCK_MODEL = "us.anthropic." + MODEL
BEDROCK_WORKERS = 4
BEDROCK_MAX_RETRIES = 6
SUMMARIES_DIR = Path(__file__).parent / "summaries"
LATEST_GENERAL = "2026-11-03"
REDISTRICTING_START = "2022-01-01"  # first elections under the 2021 maps
HISTORY_LIMIT = 10

# The office column in the precinct-to-district mapping
PRECINCT_COLUMN = {
    "State Representative": "state_rep",
    "State Senate": "state_senate",
    "U.S. House": "us_house",
    "Governor's Council": "gov_council",
}

OFFICE_PHRASE = {
    "State Representative": "State Representative district",
    "State Senate": "State Senate district",
    "U.S. House": "U.S. House (congressional) district",
    "Governor's Council": "Governor's Council district",
}

SYSTEM_PROMPT = """\
You write the short description that appears at the top of a Massachusetts \
legislative district's page on an atlas website and in its search-engine \
snippet. You are given a JSON fact sheet about one district.

Write one or two sentences of plain text, at most 450 characters, that:
- names the district and office, for example "The Third Suffolk State \
Representative District", "The Eighth Governor's Council District" or \
"Massachusetts' Sixth Congressional District" (always with a capital D);
- names the officeholder exactly as `officeholder.display` gives it, with \
the party letter and hometown in parentheses;
- says where the district is, using the municipalities listed. List the \
municipalities whose `whole` is true first and those whose `whole` is false \
last, behind a single "parts of" that applies only to that final group, as \
in "Dartmouth and parts of New Bedford" or "Somerville, Medford and parts \
of Cambridge and Winchester". If every listed municipality is partial, one \
"parts of" covers them all: "parts of Andover, Tewksbury and Boxford". For \
districts with many \
municipalities, name the largest few and give `municipality_count`. You may use \
a well-known regional name (such as Cape Cod, the North Shore, or western \
Massachusetts) only when the listed municipalities are plainly in it.

You may add one more fact from the fact sheet if it fits naturally: the 2026 \
result, how long the officeholder has served, the partisan lean (PVI), or \
the population or area.

Wording rules. New terms begin in January 2027, and the text must stay true \
both before and after that date:
- If `officeholder.new_in_2026` is true, say the person "won the seat in \
November 2026" (or "was elected in November 2026"). Do not call them the \
incumbent, member-elect, or current representative, do not say the \
district "is represented by" them or that they "represent" it, and do not \
say when they take office.
- Otherwise, say when the person "first won the seat" using `first_won` \
(the year of the election, not the year the term began), or that they \
"were re-elected in 2026". Do not write "has represented the district \
since" a year. Avoid "currently".
- Do not mention the previous officeholder.

Accuracy rules:
- Use only facts in the fact sheet. Do not name counties, landmarks, \
committees, or leadership roles that the fact sheet does not contain.
- Round population to the nearest thousand and area to whole square miles \
(one decimal place under 10 square miles); write percentages as whole \
numbers with a % sign, such as 62%.
- Election history before 2022 was under different district boundaries; do \
not describe it as this district's history unless the same person held the \
seat continuously.

Output only the description: no heading, no quotation marks, no Markdown, \
no line breaks, no preamble."""


# --- Paths and IDs ---------------------------------------------------------

def output_dir(effective_date):
    return SUMMARIES_DIR / effective_date


def custom_id(office, district):
    cid = f"{OFFICE_SLUG[office]}__{district_slug(district)}"
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cid), cid
    return cid


def parse_only(values):
    """--only accepts 'state-rep/third-suffolk' (or the custom_id form)."""
    return {v.replace("/", "__") for v in values or []}


# --- Fact sheets -----------------------------------------------------------

def load_datasets():
    print(f"Loading datasets from {MA_ELECTION_DB_URL} ...")
    pvi = pd.read_csv(MA_ELECTION_DB_URL + "pvi/ma_district_pvi.csv.gz")
    elec = pd.read_csv(MA_ELECTION_DB_URL + "ma_general_election_summaries.csv.gz")
    cands = pd.read_csv(
        MA_ELECTION_DB_URL + "ma_general_election_candidates.csv.gz",
        usecols=["candidate_id", "last_name"],
    ).drop_duplicates("candidate_id")
    demo = pd.read_csv(MA_ELECTION_DB_URL + "demographics/ma_district_demographics.csv.gz")
    prec = pd.read_csv(MA_ELECTION_DB_URL + "precinct/ma_precinct_district.csv.gz")
    summ = pd.read_csv(MA_ELECTION_DB_URL + "district_summaries.csv")
    return pvi, elec, cands, demo, prec, summ


def _pct(x):
    return None if pd.isna(x) else int(round(float(x) * 100))


def _int(x):
    return None if pd.isna(x) else int(x)


def _str(x):
    return None if pd.isna(x) else str(x)


def _candidates(row):
    """Candidates in a general election row, largest share first."""
    out = []
    for role in ("dem", "gop", "third_party", "write_in"):
        name = row.get(f"display_{role}")
        if pd.notna(name):
            out.append({"name": name, "percent": _pct(row.get(f"percent_{role}"))})
    return sorted(out, key=lambda c: -(c["percent"] or 0))


def _first_won(history, winner_id):
    """First year of the current officeholder's unbroken run of wins."""
    since = None
    for _, row in history.sort_values("election_date", ascending=False).iterrows():
        if row["id_winner"] != winner_id:
            break
        since = int(str(row["election_date"])[:4])
    return since


def _municipalities(prec, office, district):
    col = PRECINCT_COLUMN[office]
    p = prec[prec["redistricting_year"] == prec["redistricting_year"].max()].copy()
    p["district_norm"] = p[col].astype(str).map(fix_district)
    town_totals = p.groupby("city_town").size()
    mine = p[p["district_norm"] == district].groupby("city_town").size()
    out = [
        {"name": town, "whole": bool(n == town_totals[town]), "precincts": int(n)}
        for town, n in mine.sort_values(ascending=False).items()
    ]
    return out


def build_fact_sheets(datasets):
    pvi, elec, cands, demo, prec, summ = datasets
    last_names = dict(zip(cands["candidate_id"], cands["last_name"]))

    pvi_year = int(pvi["pvi_year"].max())
    current = pvi[pvi["pvi_year"] == pvi_year].copy()
    current["district_norm"] = current["district"].map(fix_district)
    # Older PVI years have unreliable district names; match them by display name.
    by_display = pvi.set_index(["office", "district_display", "pvi_year"])["pvi"]

    elec = elec.copy()
    elec["district_norm"] = elec["district"].astype(str).map(fix_district)
    demo = demo[demo["census_year"] == demo["census_year"].max()].copy()
    demo["district_norm"] = demo["district"].map(fix_district)

    facts = []
    for _, d in current.sort_values(["office", "district_norm"]).iterrows():
        office, district = d["office"], d["district_norm"]
        hist = elec[(elec["office"] == office) & (elec["district_norm"] == district)]
        hist = hist.sort_values("election_date")
        latest = hist.iloc[-1]
        winner_id = latest["id_winner"]

        new_in_2026 = (
            latest["election_date"] == LATEST_GENERAL
            and latest["id_winner"] != latest["id_incumbent"]
        )
        prior = None
        if new_in_2026:
            if pd.notna(latest["id_incumbent"]):
                prior_id = latest["id_incumbent"]
                prior_name = latest["display_incumbent"]
                how = "lost the 2026 general election"
            else:
                before = hist[hist["election_date"] < LATEST_GENERAL]
                prev = before.iloc[-1] if len(before) else None
                prior_id = prev["id_winner"] if prev is not None else None
                prior_name = prev["display_winner"] if prev is not None else None
                how = "was not on the 2026 general election ballot"
            if prior_id is not None:
                prior = {
                    "display": prior_name,
                    "last_name": last_names.get(prior_id),
                    "how_left": how,
                }

        pvi_trend = {}
        for year in sorted(pvi["pvi_year"].unique()):
            key = (office, d["district_display"], year)
            if key in by_display.index:
                val = by_display.loc[key]
                pvi_trend[str(int(year))] = val if isinstance(val, str) else val.iloc[0]

        dm = demo[(demo["office"] == office) & (demo["district_norm"] == district)]
        dm = dm.iloc[0] if len(dm) else None
        area_sq_mi = None
        if dm is not None and pd.notna(dm["area_m2"]):
            area = float(dm["area_m2"]) / 2_589_988.11
            area_sq_mi = round(area, 2) if area < 10 else int(round(area))

        history = [
            {
                "date": r["election_date"],
                "special_election": bool(r["is_special"]),
                "winner": r["display_winner"],
                "candidates": _candidates(r),
                "boundaries": "current" if r["election_date"] >= REDISTRICTING_START else "previous",
            }
            for _, r in hist.iloc[::-1].head(HISTORY_LIMIT).iterrows()
        ]

        facts.append({
            "custom_id": custom_id(office, district),
            "office": office,
            "office_phrase": OFFICE_PHRASE[office],
            "district": district,
            "district_display": d["district_display"],
            "officeholder": {
                "display": latest["display_winner"],
                "last_name": last_names.get(winner_id),
                "party": _str(latest["party_winner"]),
                "hometown": _str(latest["city_town_winner"]),
                "first_won": _first_won(hist, winner_id),
                "new_in_2026": bool(new_in_2026),
            },
            "prior_officeholder": prior,
            "latest_election": {
                "date": latest["election_date"],
                "special_election": bool(latest["is_special"]),
                "uncontested": _int(latest["num_candidates"]) == 1,
                "candidates": _candidates(latest),
            },
            "election_history": history,
            "pvi": {"latest_year": pvi_year, "latest": d["pvi"], "by_year": pvi_trend},
            "demographics": None if dm is None else {
                "population": _int(round(dm["total_population"])),
                "area_sq_mi": area_sq_mi,
                "density": _str(dm["density_type"]),
                "median_household_income": _int(round(dm["median_household_income"], -2)),
                "median_age": _int(round(dm["median_age"])),
                "white_pct": _pct(dm["race_white_pct"]),
                "black_pct": _pct(dm["race_black_pct"]),
                "asian_pct": _pct(dm["race_asian_pct"]),
                "hispanic_pct": _pct(dm["race_hispanic_pct"]),
                "college_degree_pct": _pct(dm["ed_college_degree_pct"]),
            },
            "municipality_count": len(munis := _municipalities(prec, office, district)),
            "municipalities": munis,
        })

    # Canonical key form for publication: reuse each district's existing
    # spelling in district_summaries.csv (e.g. "&" vs "and").
    key_form = {
        (r["office"], fix_district(r["district"])): r["district"]
        for _, r in summ.iterrows()
    }
    for f in facts:
        f["summary_key"] = key_form.get((f["office"], f["district"]), f["district"])
    return facts


def write_inputs(facts, out):
    out.mkdir(parents=True, exist_ok=True)
    path = out / "inputs.jsonl"
    with open(path, "w") as fh:
        for f in facts:
            fh.write(json.dumps(f, ensure_ascii=False) + "\n")
    return path


def read_inputs(out):
    with open(out / "inputs.jsonl") as fh:
        return [json.loads(line) for line in fh]


# --- Generation ------------------------------------------------------------

def request_params(fact, model=MODEL):
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming

    return MessageCreateParamsNonStreaming(
        model=model,
        max_tokens=MAX_TOKENS,
        output_config={"effort": EFFORT},
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": "District fact sheet:\n\n" + fact_sheet_json(fact),
        }],
    )


def run_batch(facts, poll_seconds=30):
    """Submit one Message Batch; return {custom_id: (summary or None, error)}."""
    import anthropic
    from anthropic.types.messages.batch_create_params import Request

    client = anthropic.Anthropic()
    requests = [Request(custom_id=f["custom_id"], params=request_params(f)) for f in facts]
    print(f"Submitting {len(requests)} requests to {MODEL} (effort={EFFORT}) as one batch...")
    batch = client.messages.batches.create(requests=requests)
    print(f"Batch {batch.id} created")

    while True:
        batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status == "ended":
            break
        c = batch.request_counts
        print(f"  {batch.processing_status}: {c.processing} processing, "
              f"{c.succeeded} succeeded, {c.errored} errored")
        time.sleep(poll_seconds)

    return {item.custom_id: parse_batch_result(item)
            for item in client.messages.batches.results(batch.id)}


def parse_batch_result(item):
    """Return (summary text, None) for a usable result, else (None, reason)."""
    r = item.result
    if r.type != "succeeded":
        detail = r.error.error.type if r.type == "errored" else r.type
        return None, f"batch result {detail}"
    return parse_message(r.message)


def make_bedrock_client(aws_profile=None, aws_region=None):
    """Claude on Amazon Bedrock through the bedrock-runtime endpoint (IAM
    action bedrock:InvokeModel), SigV4-signed with boto3 credentials. The
    Messages API endpoint (AnthropicBedrockMantle) needs a separate
    bedrock-mantle:CreateInference permission that roles often lack."""
    from anthropic import AnthropicBedrock

    return AnthropicBedrock(
        aws_profile=aws_profile,
        aws_region=aws_region,
        max_retries=BEDROCK_MAX_RETRIES,
    )


# Errors that will repeat for every request (credentials, permissions, model
# access), so the remaining requests are skipped instead of sent.
FATAL_STATUS = {401, 403, 404}


def run_direct(facts, client, model, workers=BEDROCK_WORKERS):
    """Send one request per district, a few at a time, for platforms without
    Message Batches. Returns {custom_id: (summary or None, error)}."""
    import anthropic

    stop = threading.Event()

    def one(fact):
        if stop.is_set():
            return None, "skipped after an earlier fatal error"
        try:
            msg = client.messages.create(**request_params(fact, model))
        except anthropic.APIStatusError as e:
            if e.status_code in FATAL_STATUS:
                stop.set()
            return None, f"HTTP {e.status_code} {type(e).__name__}: {e.message}"
        except anthropic.APIError as e:
            return None, f"{type(e).__name__}: {e}"
        except Exception as e:  # e.g. expired SSO credentials raised by botocore
            stop.set()
            return None, f"{type(e).__name__}: {e}"
        return parse_message(msg)

    print(f"Sending {len(facts)} requests to {model} (effort={EFFORT}), "
          f"{workers} at a time...")
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, f): f["custom_id"] for f in facts}
        for n, fut in enumerate(as_completed(futures), 1):
            results[futures[fut]] = fut.result()
            if n % 10 == 0 or n == len(facts):
                failed = sum(1 for text, _ in results.values() if not text)
                print(f"  {n}/{len(facts)} done, {failed} failed")
    return results


def parse_message(msg):
    """Return (summary text, None) for a usable message, else (None, reason)."""
    if msg.stop_reason != "end_turn":
        reason = f"stop_reason {msg.stop_reason}"
        details = getattr(msg, "stop_details", None)
        if msg.stop_reason == "refusal" and details is not None:
            reason += f" ({getattr(details, 'category', None)})"
        return None, reason
    text = " ".join(b.text for b in msg.content if b.type == "text").strip()
    return (text, None) if text else (None, "no text in response")


# --- Output files ----------------------------------------------------------

SUMMARY_FIELDS = ["office", "district", "effective_date", "summary"]
VALIDATION_FIELDS = ["custom_id", "office", "district", "flagged", "flags", "resolved", "summary"]


def read_csv_rows(path):
    if not path.exists():
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv_rows(path, fields, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def write_summaries(out, facts, new_summaries, effective_date):
    """Merge new summaries (custom_id -> text) into summaries.csv."""
    path = out / "summaries.csv"
    by_key = {(r["office"], r["district"]): r for r in read_csv_rows(path)}
    for f in facts:
        if f["custom_id"] in new_summaries:
            by_key[(f["office"], f["summary_key"])] = {
                "office": f["office"],
                "district": f["summary_key"],
                "effective_date": effective_date,
                "summary": new_summaries[f["custom_id"]],
            }
    order = [(f["office"], f["summary_key"]) for f in facts]
    rows = [by_key[k] for k in order if k in by_key]
    write_csv_rows(path, SUMMARY_FIELDS, rows)
    return rows


def write_validation(out, facts):
    """Validate every row of summaries.csv; keep `resolved` for unchanged text."""
    summaries = {(r["office"], r["district"]): r["summary"]
                 for r in read_csv_rows(out / "summaries.csv")}
    previous = {r["custom_id"]: r for r in read_csv_rows(out / "validation.csv")}
    rows = []
    for f in facts:
        text = summaries.get((f["office"], f["summary_key"]))
        if text is None:
            continue
        flags = validate_summary(text, f)
        prev = previous.get(f["custom_id"])
        resolved = prev["resolved"] if prev and prev["summary"] == text else ""
        rows.append({
            "custom_id": f["custom_id"],
            "office": f["office"],
            "district": f["summary_key"],
            "flagged": "yes" if flags else "",
            "flags": flags_to_cell(flags),
            "resolved": resolved if flags else "",
            "summary": text,
        })
    write_csv_rows(out / "validation.csv", VALIDATION_FIELDS, rows)
    return rows


# --- Append to ma-election-db ---------------------------------------------

RESOLVED_VALUES = {"yes", "y", "x", "true", "1", "ok"}


class AppendError(Exception):
    pass


def check_ready_to_append(summaries, validation, expected_count=None):
    """Raise AppendError unless reviewed summaries are ready to publish."""
    if expected_count is not None and len(summaries) != expected_count:
        raise AppendError(f"summaries.csv has {len(summaries)} rows, expected {expected_count}")
    keys = [(r["office"], r["district"]) for r in summaries]
    if len(set(keys)) != len(keys):
        raise AppendError("summaries.csv has duplicate (office, district) rows")
    validated = {(r["office"], r["district"]): r["summary"] for r in validation}
    stale = [(r["office"], r["district"]) for r in summaries
             if validated.get((r["office"], r["district"])) != r["summary"]]
    if stale:
        raise AppendError(
            f"validation.csv is out of date for {len(stale)} row(s); run `validate` first"
        )
    unresolved = [r for r in validation
                  if r["flagged"] and r["resolved"].strip().lower() not in RESOLVED_VALUES]
    if unresolved:
        names = ", ".join(f"{r['office']} {r['district']}" for r in unresolved[:5])
        raise AppendError(f"{len(unresolved)} flagged row(s) unresolved in validation.csv: {names}")


def append_rows(target, summaries):
    """Append summary rows to district_summaries.csv after key checks."""
    existing = read_csv_rows(target)
    if not existing:
        raise AppendError(f"{target} is missing or empty")
    known = {(r["office"], r["district"]) for r in existing}
    present = {(r["office"], r["district"], r["effective_date"]) for r in existing}
    for r in summaries:
        if (r["office"], r["district"]) not in known:
            raise AppendError(f"unknown district key {r['office']!r}, {r['district']!r}")
        if (r["office"], r["district"], r["effective_date"]) in present:
            raise AppendError(
                f"{r['office']} {r['district']} already has a row for {r['effective_date']}"
            )
    raw = target.read_bytes()
    with open(target, "a", newline="") as fh:
        if raw and not raw.endswith(b"\n"):
            fh.write("\n")
        w = csv.DictWriter(fh, fieldnames=SUMMARY_FIELDS, lineterminator="\n")
        w.writerows({k: r[k] for k in SUMMARY_FIELDS} for r in summaries)
    return len(summaries)


# --- CLI -------------------------------------------------------------------

def cmd_build(args):
    out = output_dir(args.effective_date)
    facts = build_fact_sheets(load_datasets())
    path = write_inputs(facts, out)
    changed = sum(f["officeholder"]["new_in_2026"] for f in facts)
    print(f"Wrote {len(facts)} fact sheets to {path} ({changed} seats changed hands in 2026)")
    shown = [f for f in facts if f["custom_id"] in parse_only(args.only)] if args.only else []
    if not shown and args.show:
        changed_seats = [f for f in facts if f["officeholder"]["new_in_2026"]]
        shown = (changed_seats[:1] + [f for f in facts if f not in changed_seats[:1]])[: args.show]
    for f in shown:
        print("\n" + fact_sheet_json(f))
    return 0


def cmd_run(args):
    out = output_dir(args.effective_date)
    facts = build_fact_sheets(load_datasets())
    write_inputs(facts, out)
    wanted = parse_only(args.only)
    todo = [f for f in facts if not wanted or f["custom_id"] in wanted]
    unknown = wanted - {f["custom_id"] for f in facts}
    if unknown:
        print(f"Unknown district(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2
    if args.provider == "bedrock":
        client = make_bedrock_client(args.aws_profile, args.aws_region)
        results = run_direct(todo, client, BEDROCK_MODEL, workers=args.workers)
    else:
        results = run_batch(todo)
    ok = {cid: text for cid, (text, _err) in results.items() if text}
    failed = {cid: err for cid, (text, err) in results.items() if not text}
    missing = {f["custom_id"] for f in todo} - set(results)
    for cid in missing:
        failed[cid] = "no result returned"
    rows = write_summaries(out, facts, ok, args.effective_date)
    validation = write_validation(out, facts)
    flagged = sum(1 for r in validation if r["flagged"])
    print(f"\n{len(ok)} summaries written ({len(rows)} rows in {out / 'summaries.csv'})")
    print(f"{flagged} row(s) flagged for review in {out / 'validation.csv'}")
    if failed:
        print(f"\n{len(failed)} district(s) failed; rerun with --only:")
        for cid, err in sorted(failed.items()):
            print(f"  {cid.replace('__', '/')}: {err}")
        return 1
    return 0


def cmd_validate(args):
    out = output_dir(args.effective_date)
    facts = read_inputs(out)
    validation = write_validation(out, facts)
    flagged = [r for r in validation if r["flagged"]]
    unresolved = [r for r in flagged if r["resolved"].strip().lower() not in RESOLVED_VALUES]
    print(f"{len(validation)} rows validated; {len(flagged)} flagged; {len(unresolved)} unresolved")
    return 1 if unresolved else 0


def cmd_append(args):
    out = output_dir(args.effective_date)
    facts = read_inputs(out)
    summaries = read_csv_rows(out / "summaries.csv")
    validation = read_csv_rows(out / "validation.csv")
    try:
        check_ready_to_append(summaries, validation, expected_count=len(facts))
        n = append_rows(Path(args.to), summaries)
    except AppendError as e:
        print(f"Not appended: {e}", file=sys.stderr)
        return 1
    print(f"Appended {n} rows with effective_date {args.effective_date} to {args.to}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate district summaries with Claude from ma-election-db data."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--effective-date", default=date.today().isoformat(),
                        help="effective_date for the new rows and output folder name")

    p = sub.add_parser("build", parents=[common], help="build fact sheets only (no API calls)")
    p.add_argument("--show", type=int, default=0, help="print this many fact sheets")
    p.add_argument("--only", action="append", help="print these districts (office-slug/district-slug)")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("run", parents=[common],
                       help="generate summaries (one Message Batch, or direct requests on Bedrock)")
    p.add_argument("--only", action="append",
                   help="limit to districts, e.g. state-rep/third-suffolk (repeatable)")
    p.add_argument("--provider", choices=["anthropic", "bedrock"], default="anthropic",
                   help="Claude API with a Message Batch (default), or Amazon Bedrock")
    p.add_argument("--aws-profile", help="AWS profile for --provider bedrock (e.g. an SSO profile)")
    p.add_argument("--aws-region",
                   help="AWS region for --provider bedrock (default: from env or the profile)")
    p.add_argument("--workers", type=int, default=BEDROCK_WORKERS,
                   help=f"concurrent requests for --provider bedrock (default {BEDROCK_WORKERS})")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("validate", parents=[common], help="recheck summaries.csv after edits")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("append", parents=[common],
                       help="append reviewed summaries to district_summaries.csv")
    p.add_argument("--to", required=True, help="path to ma-election-db data/district_summaries.csv")
    p.set_defaults(func=cmd_append)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
