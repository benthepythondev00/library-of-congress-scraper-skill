#!/usr/bin/env python3
"""Fetch the public Apify Store metadata and write or check data/actor.json."""
from __future__ import annotations

import argparse
import json
import pathlib
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "actor.json"
API_URL = "https://api.apify.com/v2/acts/benthepythondev~library-of-congress-scraper"
BUILD_URL = "https://api.apify.com/v2/acts/benthepythondev~library-of-congress-scraper/builds/{build_id}"
ACTOR_URL = "https://apify.com/benthepythondev/library-of-congress-scraper"
CHECK_KEYS = (
    "actor",
    "actor_id",
    "name",
    "title",
    "description",
    "categories",
    "store_url",
    "markdown_url",
    "mcp_url",
    "pricing_model",
    "pricing_effective_since",
    "pricing_events",
    "default_run_options",
    "latest_build",
)


def event_price(ev: dict):
    if ev.get("eventPriceUsd") is not None:
        return ev["eventPriceUsd"]
    tiers = ev.get("eventTieredPricingUsd") or {}
    for plan in ("FREE", "BRONZE", "SILVER", "GOLD", "PLATINUM", "DIAMOND"):
        if plan in tiers:
            return tiers[plan].get("tieredEventPriceUsd")
    return None


def tier_prices(ev: dict) -> dict:
    """Return every plan tier price when the event uses tiered pricing."""
    tiers = ev.get("eventTieredPricingUsd") or {}
    if not tiers:
        price = event_price(ev)
        return {"FREE": price} if price is not None else {}
    out = {}
    for plan in ("FREE", "BRONZE", "SILVER", "GOLD", "PLATINUM", "DIAMOND"):
        if plan in tiers:
            value = tiers[plan].get("tieredEventPriceUsd")
            if value is not None:
                out[plan] = value
    return out


def parse_ts(value: str | None):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def effective_pricing_info(pricing_infos: list[dict]) -> dict | None:
    infos = [info for info in pricing_infos if info.get("pricingModel")]
    if not infos:
        return None
    now = datetime.now(timezone.utc)
    effective = []
    for info in infos:
        started = parse_ts(info.get("startedAt"))
        if started is None or started <= now:
            effective.append(info)
    pool = effective or infos
    return max(pool, key=lambda info: info.get("startedAt") or info.get("createdAt") or "")


def _get_json(url: str, user_agent: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "X-IE-Probe": "1",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def fetch_build_limits(build_id: str | None) -> dict:
    """Read min and max memory and max duration from the latest build definition."""
    if not build_id:
        return {}
    try:
        build = _get_json(BUILD_URL.format(build_id=build_id), "library-of-congress-scraper-skill/1.0")
    except Exception:  # noqa: BLE001 - the build endpoint is optional for a snapshot
        return {}
    definition = (build.get("data") or {}).get("actorDefinition") or {}
    return {
        "min_memory_mbytes": definition.get("minMemoryMbytes"),
        "max_memory_mbytes": definition.get("maxMemoryMbytes"),
        "max_run_duration_secs": definition.get("maxRunDurationSecs"),
    }


def fetch_actor() -> dict:
    data = _get_json(API_URL, "library-of-congress-scraper-skill/1.0").get("data") or {}

    info = effective_pricing_info(data.get("pricingInfos") or [])
    pricing_model = info.get("pricingModel") if info else None
    events: dict[str, dict] = {}
    if info and pricing_model == "PAY_PER_EVENT":
        charge_events = (info.get("pricingPerEvent") or {}).get("actorChargeEvents") or {}
        for name, ev in charge_events.items():
            price = event_price(ev)
            if price is not None:
                events[name] = {
                    "event": name,
                    "price_usd": price,
                    "tier_prices_usd": tier_prices(ev),
                    "title": ev.get("eventTitle"),
                }
    pricing_events = [events[name] for name in sorted(events)]

    latest = (data.get("taggedBuilds") or {}).get("latest") or {}
    limits = fetch_build_limits(latest.get("buildId"))
    stats = data.get("stats") or {}

    return {
        "actor": "benthepythondev/library-of-congress-scraper",
        "actor_id": data.get("id"),
        "name": data.get("name"),
        "title": data.get("title"),
        "description": data.get("description"),
        "categories": data.get("categories") or [],
        "store_url": ACTOR_URL,
        "markdown_url": ACTOR_URL + ".md",
        "mcp_url": "https://mcp.apify.com/?tools=benthepythondev/library-of-congress-scraper",
        "pricing_model": pricing_model,
        "pricing_effective_since": info.get("startedAt") if info else None,
        "pricing_events": pricing_events,
        "default_run_options": {
            "memory_mbytes": (data.get("defaultRunOptions") or {}).get("memoryMbytes"),
            "timeout_secs": (data.get("defaultRunOptions") or {}).get("timeoutSecs"),
        },
        "latest_build": {
            "build_id": latest.get("buildId"),
            "build_number": latest.get("buildNumber"),
            "finished_at": latest.get("finishedAt"),
            **limits,
        },
        "stats": {
            "total_runs": stats.get("totalRuns"),
            "total_users": stats.get("totalUsers"),
            "total_users_30_days": stats.get("totalUsers30Days"),
        },
        "generated_from": API_URL,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    snapshot = fetch_actor()
    text = json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not OUT.is_file():
            print("missing data/actor.json")
            return 1
        current = json.loads(OUT.read_text(encoding="utf-8"))
        for key in CHECK_KEYS:
            if current.get(key) != snapshot[key]:
                print(
                    f"drift in {key}: committed={current.get(key)!r} live={snapshot[key]!r}"
                )
                return 1
        build = snapshot["latest_build"]
        print(
            f"ok: {snapshot['title']} matches the committed snapshot "
            f"({snapshot['actor_id']}, pricing {snapshot['pricing_model']}, "
            f"build {build['build_number']}, memory {build.get('min_memory_mbytes')}-"
            f"{build.get('max_memory_mbytes')} MB)"
        )
        return 0
    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text, encoding="utf-8")
        print(f"wrote {OUT}")
        return 0
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
