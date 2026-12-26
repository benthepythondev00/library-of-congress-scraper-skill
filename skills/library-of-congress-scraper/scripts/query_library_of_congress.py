#!/usr/bin/env python3
"""Run the Library of Congress Scraper Apify Actor and filter its rows locally.

Standard library only. The Actor searches loc.gov collections (and falls back to
the Library of Congress Catalog SRU service when the loc.gov JSON API is
unavailable) and returns one flat JSON row per item. Use --dry-run to see the
exact request and charge cap without making a paid call. Local filters run
after the Actor returns rows and do not add cost.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ACTOR = "benthepythondev~library-of-congress-scraper"
API_BASE = "https://api.apify.com/v2"
# Live Store pricing checked 2026-12-26: PAY_PER_EVENT effective 2026-08-02
# with the Apify Free plan at $0.0015 per saved row and $0.00005 per Actor
# Start event (one event per GB of memory, minimum one). Build 1.0.11
# declares minMemoryMbytes 512 and maxMemoryMbytes 1024, so every run on that
# build bills one start event. Bronze, Silver and Gold plans pay less per event.
# shortcut: fixed Free-plan rates and build memory limits, refresh when the live pricing or build record changes.
PRICE_PER_RESULT_USD = 0.0015
START_PRICE_USD = 0.00005
# The default cap keeps a small buffer above the worst-case event total
# (maxResults rows plus one start event), because maxTotalChargeUsd is a hard stop.
CAP_BUFFER_USD = 0.0001
MAX_RESULTS_LIMIT = 1000
MIN_RESULTS = 1
DEFAULT_MAX_RESULTS = 3
DEFAULT_MEMORY_MBYTES = 512
MIN_MEMORY_MBYTES = 512
MAX_MEMORY_MBYTES = 1024
RESOURCE_TYPES = ("books", "photos", "audio", "film-and-videos", "maps")
DEFAULT_QUERY = "python"
DEFAULT_RESOURCE_TYPE = "books"

NOTICE = (
    "Live Store pricing checked 2026-12-26: PAY_PER_EVENT since "
    "2026-08-02T23:07:09.000Z. On the Apify Free plan each saved item costs "
    "$0.0015 and each Actor Start event costs $0.00005; build 1.0.11 allows "
    "512 to 1024 MB, so each run bills one start event. maxTotalChargeUsd is a "
    "hard stop, so the default cap adds a $0.0001 buffer above maxResults rows "
    "plus one start event. A zero-result or failed run pushes one no_results "
    "sentinel row and still bills one dataset item plus one start event. Local "
    "filters run after the paid Actor call and do not add cost."
)


def clean_query(query: str | None) -> str:
    value = " ".join((query or "").split())
    if not value:
        raise ValueError("--query must not be blank")
    if len(value) > 500:
        raise ValueError("--query must be at most 500 characters")
    return value


def build_payload(args: argparse.Namespace) -> dict:
    query = clean_query(args.query)
    resource_type = args.resource_type
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(
            f"--resource-type must be one of {', '.join(RESOURCE_TYPES)}: {resource_type!r}"
        )
    if not MIN_RESULTS <= args.max_results <= MAX_RESULTS_LIMIT:
        raise ValueError(
            f"--max-results must be between {MIN_RESULTS} and {MAX_RESULTS_LIMIT}; "
            "the Actor source clamps values to that range"
        )
    return {
        "query": query,
        "resourceType": resource_type,
        "maxResults": int(args.max_results),
    }


def effective_memory(memory_mbytes: int) -> int:
    if memory_mbytes < 128:
        raise ValueError("--memory-mbytes must be at least 128")
    # Build 1.0.11 declares minMemoryMbytes 512 and maxMemoryMbytes 1024, so
    # Apify runs the Actor inside that range and bills one start event per GB
    # (minimum one), which is one event at both 512 MB and 1024 MB.
    return max(MIN_MEMORY_MBYTES, min(MAX_MEMORY_MBYTES, int(memory_mbytes)))


def start_events(memory_mbytes: int) -> int:
    effective = effective_memory(memory_mbytes)
    return max(1, math.ceil(effective / 1024))


def estimate_cost(payload: dict, memory_mbytes: int = DEFAULT_MEMORY_MBYTES) -> float:
    items = payload["maxResults"]
    estimate = items * PRICE_PER_RESULT_USD
    estimate += start_events(memory_mbytes) * START_PRICE_USD
    return round(estimate, 6)


def cost_cap(payload: dict, max_charge_usd: float | None,
             memory_mbytes: int = DEFAULT_MEMORY_MBYTES) -> float:
    if max_charge_usd is not None:
        if max_charge_usd <= 0:
            raise ValueError("--max-charge-usd must be greater than 0")
        return round(max_charge_usd, 6)
    return round(estimate_cost(payload, memory_mbytes) + CAP_BUFFER_USD, 6)


def is_sentinel(row: dict) -> bool:
    return isinstance(row, dict) and row.get("status") == "no_results"


def _list_or_empty(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _year(value) -> int | None:
    text = str(value or "")
    # loc.gov dates are often YYYY-MM-DD; SRU dates are often a bare year.
    head = text[:4]
    if len(head) == 4 and head.isdigit():
        return int(head)
    return None


def _haystack(row: dict, keys: tuple[str, ...]) -> str:
    parts = []
    for key in keys:
        value = row.get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value)
        elif value is not None:
            parts.append(str(value))
    return " ".join(parts).lower()


def local_filters(
    rows: list,
    resource_source: str = "",
    contains: str = "",
    subject: str = "",
    language: str = "",
    from_year: int | None = None,
    to_year: int | None = None,
    format_contains: str = "",
    has_image: bool = False,
    online_only: bool = False,
    sort: str = "",
) -> list:
    needle = (contains or "").strip().lower()
    subject_needle = (subject or "").strip().lower()
    language_needle = (language or "").strip().lower()
    format_needle = (format_contains or "").strip().lower()
    kept = []
    for row in rows:
        if not isinstance(row, dict) or is_sentinel(row):
            continue
        if resource_source and resource_source not in str(row.get("source") or ""):
            continue
        if needle and needle not in _haystack(
            row, ("title", "description", "subjects", "contributors", "item_id", "item_url")
        ):
            continue
        if subject_needle and subject_needle not in _haystack(row, ("subjects",)):
            continue
        if language_needle and language_needle not in [
            str(item).lower() for item in _list_or_empty(row.get("languages"))
        ]:
            continue
        year = _year(row.get("date"))
        if from_year is not None and (year is None or year < from_year):
            continue
        if to_year is not None and (year is None or year > to_year):
            continue
        if format_needle and format_needle not in _haystack(
            row, ("original_formats", "online_formats")
        ):
            continue
        images = _list_or_empty(row.get("image_url"))
        if has_image and not images:
            continue
        online = _list_or_empty(row.get("online_formats"))
        if online_only and not online:
            continue
        kept.append(row)
    if sort:
        kept = sorted(kept, key=lambda row: _sort_metric(row, sort))
    return kept


def _sort_metric(row: dict, sort: str):
    if sort == "year":
        year = _year(row.get("date"))
        return (year is None, year or 0)
    if sort == "year-desc":
        year = _year(row.get("date"))
        return (year is None, -(year or 0))
    if sort == "title":
        return (not bool(row.get("title")), str(row.get("title") or "").lower())
    return (True, 0)


def run_request(
    payload: dict,
    cap: float,
    timeout: int,
    token: str,
    memory_mbytes: int = DEFAULT_MEMORY_MBYTES,
    base: str = API_BASE,
) -> list:
    query = urllib.parse.urlencode({
        "timeout": timeout,
        "maxTotalChargeUsd": cap,
        "memory": effective_memory(memory_mbytes),
    })
    url = f"{base}/acts/{ACTOR}/run-sync-get-dataset-items?{query}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "library-of-congress-scraper-skill/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout + 30) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:600]
        raise RuntimeError(f"Apify API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Apify API request failed: {exc.reason}") from exc
    data = json.loads(body) if body.strip() else []
    if not isinstance(data, list):
        raise RuntimeError(f"unexpected Apify response: {body[:400]}")
    return data


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "Run the Library of Congress Scraper Apify Actor and print JSON "
            "collection item rows."
        ),
        epilog=(
            "Cost checked live 2026-12-26: pay per event since 2026-08-02. On "
            "the Apify Free plan each saved item costs $0.0015 and each Actor "
            "Start event costs $0.00005; build 1.0.11 caps memory at 1024 MB, "
            "so each run bills one start event. A run returns at most "
            "maxResults items (1 to 1000) and costs at most maxResults * "
            "$0.0015 + $0.00005. A zero-result run pushes a no_results "
            "sentinel row and bills one dataset item plus one start event. "
            "Local filters run after the paid Actor call and do not add cost."
        ),
    )
    p.add_argument("--query", default=DEFAULT_QUERY,
                   help="Library of Congress search keywords (default python).")
    p.add_argument("--resource-type", default=DEFAULT_RESOURCE_TYPE,
                   choices=RESOURCE_TYPES,
                   help="Collection: books (default), photos, audio, film-and-videos or maps.")
    p.add_argument("--max-results", type=int, default=DEFAULT_MAX_RESULTS,
                   help="Maximum records saved to the dataset (1-1000, default 3).")
    p.add_argument("--memory-mbytes", type=int, default=DEFAULT_MEMORY_MBYTES,
                   help="Actor memory in MB; build 1.0.11 allows 512 to 1024 (default 512).")
    p.add_argument("--resource-source", default="",
                   help="Local filter: keep rows whose source contains this text, for example 'Catalog (SRU)'.")
    p.add_argument("--contains", default="",
                   help="Local filter: keep rows whose text fields contain this text.")
    p.add_argument("--subject", default="",
                   help="Local filter: keep rows whose subjects contain this text.")
    p.add_argument("--language", default="",
                   help="Local filter: keep rows with this exact language label, for example english or eng.")
    p.add_argument("--from-year", type=int, default=None,
                   help="Local filter: keep rows whose date starts with a year at or after this value.")
    p.add_argument("--to-year", type=int, default=None,
                   help="Local filter: keep rows whose date starts with a year at or before this value.")
    p.add_argument("--format-contains", default="",
                   help="Local filter: keep rows whose original or online formats contain this text.")
    p.add_argument("--has-image", action="store_true",
                   help="Local filter: keep rows where image_url is a non-empty list.")
    p.add_argument("--online-only", action="store_true",
                   help="Local filter: keep rows where online_formats is a non-empty list.")
    p.add_argument("--sort", default="", choices=["", "year", "year-desc", "title"],
                   help="Local sort: year, year-desc or title.")
    p.add_argument("--max-charge-usd", type=float,
                   help=(
                       "Explicit maxTotalChargeUsd cap. Default is maxResults * "
                       "$0.0015 + one $0.00005 start event plus a $0.0001 buffer."
                   ))
    p.add_argument("--timeout", type=int, default=300,
                   help="Apify run timeout in seconds (default 300, the Actor's default run timeout).")
    p.add_argument("--token-env", default="APIFY_TOKEN",
                   help=(
                       "Environment variable holding the Apify API token (default "
                       "APIFY_TOKEN). Pass secrets through the environment, never "
                       "as a command line flag."
                   ))
    p.add_argument("--dry-run", action="store_true",
                   help="Print the request body and cost cap without calling Apify.")
    p.add_argument("--output", default=None,
                   help="Write the returned JSON rows to this file.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        payload = build_payload(args)
        cap = cost_cap(payload, args.max_charge_usd, args.memory_mbytes)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    estimate = estimate_cost(payload, args.memory_mbytes)

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "actor": ACTOR,
            "body": payload,
            "memory_mbytes": effective_memory(args.memory_mbytes),
            "actor_start_events": start_events(args.memory_mbytes),
            "max_total_charge_usd": cap,
            "estimated_cost_usd": estimate,
            "local_filters": {
                "resource_source": (args.resource_source or "").strip(),
                "contains": (args.contains or "").strip(),
                "subject": (args.subject or "").strip(),
                "language": (args.language or "").strip(),
                "from_year": args.from_year,
                "to_year": args.to_year,
                "format_contains": (args.format_contains or "").strip(),
                "has_image": bool(args.has_image),
                "online_only": bool(args.online_only),
                "sort": args.sort,
            },
            "note": NOTICE,
        }, indent=2))
        return 0

    token = os.environ.get(args.token_env)
    if not token:
        print(f"error: set {args.token_env} to the Apify API token", file=sys.stderr)
        return 2
    try:
        rows = run_request(payload, cap, args.timeout, token, args.memory_mbytes)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    raw_count = len(rows)
    sentinel = [row for row in rows if is_sentinel(row)]
    items = [row for row in rows if not is_sentinel(row)]
    if sentinel:
        print(
            "warning: the Actor returned a no_results sentinel row (no matching "
            "records, or both the loc.gov JSON API and the Catalog SRU fallback "
            "failed). One dataset item and one start event were still billed.",
            file=sys.stderr,
        )
    rows = local_filters(
        items,
        resource_source=args.resource_source,
        contains=args.contains,
        subject=args.subject,
        language=args.language,
        from_year=args.from_year,
        to_year=args.to_year,
        format_contains=args.format_contains,
        has_image=args.has_image,
        online_only=args.online_only,
        sort=args.sort,
    )
    if raw_count == 0:
        print(
            "warning: the Actor returned 0 rows; a no-match run normally returns "
            "the no_results sentinel row instead",
            file=sys.stderr,
        )
    text = json.dumps(rows, indent=2, ensure_ascii=False)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"wrote {len(rows)} rows to {args.output}", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
