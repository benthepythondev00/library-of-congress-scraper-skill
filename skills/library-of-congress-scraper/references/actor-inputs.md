# Actor inputs

The Library of Congress Scraper Actor (`benthepythondev/library-of-congress-scraper`, id `yqNFU81VQyCahkZG8`) accepts three optional keys. None is required in the schema.

| Key | Type | Schema default | Schema prefill | Bounds / notes |
| --- | --- | --- | --- | --- |
| `query` | string | `python` | `python` | Keywords. Blank or missing falls back to `python`. |
| `resourceType` | string enum | `books` | `books` | `books`, `photos`, `audio`, `film-and-videos` or `maps`. Sent as the loc.gov URL path. |
| `maxResults` | integer | `3` | `3` | 1 to 1000; runtime `max(1, min(1000, int(x or 3)))`. Also the loc.gov `c` page size. |

The live input schema matches the repository `.actor/INPUT_SCHEMA.json` (checked 2026-12-26 against build 1.0.11).

## How the source uses each key

1. **`query`**: `clean(inp.get("query")) or "python"` in `handle_loc`. HTML is stripped and whitespace collapsed, so `"  python   books "` becomes `"python books"`.
2. **`resourceType`**: `inp.get("resourceType") or "books"`, interpolated into `https://www.loc.gov/{quote(resource_type)}/`. The source does not validate it against the enum; `books`, `photos`, `audio`, `film-and-videos` and `maps` match the loc.gov format endpoints documented at https://www.loc.gov/apis/json-and-yaml/requests/endpoints/.
3. **`maxResults`**: `max(1, min(1000, int(inp.get("maxResults") or 3)))` in `main()`. Missing or `0` becomes `3`. The value is used for the loc.gov `c` query parameter and as the final slice `[:limit]`.
4. **No other input keys.** There is no `page`, `sp`, `fa`, `sb`, `at` or date filter in the schema; search narrowing happens in `query`, and slicing or filtering happens locally after the run.

## Request flow and fallback

- **loc.gov JSON (primary):** `GET https://www.loc.gov/{resourceType}/?fo=json&c={maxResults}&q={query}` with a 25-second budget (`LOC_JSON_BUDGET`). The HTTP helper retries up to 4 attempts on 408, 425, 429, 500, 502, 503 and 504 and network errors, sleeping `2 * (attempt + 1)` seconds between attempts.
- **Library of Congress Catalog SRU (fallback):** used when the JSON answer is not a dictionary (timeout, non-JSON page such as a challenge, or no answer). It calls `http://lx2.loc.gov:210/lcdb` with `version=1.1`, `operation=searchRetrieve`, `recordSchema=mods`, `maximumRecords=25` and a CQL query built as `"<keywords>"` plus a type keyword for photos (`photographs`), audio (`sound recordings`), film-and-videos (`motion pictures`) or maps (`maps`). Pages advance in 25-record steps until `limit` rows are kept or a 60-second budget runs out; one stale-answer retry sleeps 3 seconds.
- **No results:** when nothing was pushed (and the run did not fail), the Actor pushes `{"status": "no_results", "message": "The run finished and found no results for this input."}` and ends `SUCCEEDED`.
- **Run limits:** build 1.0.11 declares `minMemoryMbytes` 512 and `maxMemoryMbytes` 1024. Run permissions are `datasets.write` only (`LIMITED_PERMISSIONS`). The Store default run options are memory 512 MB and timeout 300 seconds.

## Request mapping

- Recommended call: `POST https://api.apify.com/v2/acts/benthepythondev~library-of-congress-scraper/run-sync-get-dataset-items?timeout=300&maxTotalChargeUsd=0.00465&memory=512` with a JSON body and `Authorization: Bearer $APIFY_TOKEN`.
- `maxTotalChargeUsd` belongs in the query string, never in the JSON body.
- The latest live run `SY0PGG9E69tvVU7os` on build 1.0.11 (512 MB default) billed `apify-actor-start: 1` and `apify-default-dataset-item: 2`, with `usageTotalUsd` `0.0005330189936922657`.

## Cost and cap math

Live pricing checked on 2026-12-26 (`PAY_PER_EVENT`, effective since `2026-08-02T23:07:09.000Z`):

| Event | Free | Bronze | Silver | Gold |
| --- | --- | --- | --- | --- |
| `apify-default-dataset-item` | `$0.0015` | `$0.00135` | `$0.001275` | `$0.0012` |
| `apify-actor-start` (per GB) | `$0.00005` | `$0.000045` | `$0.0000425` | `$0.00004` |

An earlier untiered record (`2026-07-15T11:01:03.467Z`) is superseded. The live markdown twin shows `from $1.20 / 1,000 results` (the Gold rate). Expected Free-plan total is `rows * $0.0015 + $0.00005`; the bundled CLI adds a `$0.0001` buffer because `maxTotalChargeUsd` is a hard stop.

| `maxResults` | Expected worst case (Free) | Cap used by CLI |
| --- | --- | --- |
| 1 | `$0.00155` | `$0.00165` |
| 3 | `$0.00455` | `$0.00465` |
| 5 | `$0.00755` | `$0.00765` |
| 10 | `$0.01505` | `$0.01515` |
| 50 | `$0.07505` | `$0.07515` |
| 1000 | `$1.50005` | `$1.50015` |

A zero-match or fallback-failure run pushes one sentinel row, so it still bills one dataset item (`$0.0015`) plus one start event (`$0.00005`). At 1024 MB the start event is still one event (`ceil(1024 / 1024) = 1`).

## Observed run behavior (live checks on 2026-12-26)

| Run | Input | Result | Notes |
| --- | --- | --- | --- |
| `SY0PGG9E69tvVU7os` | `{"query":"python","resourceType":"books","maxResults":2}` | 2 rows, `SUCCEEDED` | Build 1.0.11; dataset `0l0VohdrdvE9YOU3g`; `source` `Library of Congress`; `online_formats` and `image_url` populated; duration 16.7 s |
| `FT6ZAFA2eI2b66aPb` | same query, `maxResults: 1` | 1 row, `SUCCEEDED` | Build 1.0.11; dataset `zgst141mS19SQFCCJ` |
| `vK2ddUMcVwInsZmZq` | same query, `maxResults: 2` | 2 rows, `SUCCEEDED` | Build 1.0.11; dataset `0hzV0czsEztsP2N6v`; rows use `http://lccn.loc.gov/...`, `source` `Library of Congress`, `online_formats: null`, `image_url: []`; log had no fallback warning |
| `xdJWJsXQeBrHHAUkk` | same query, `maxResults: 3` | 3 rows, `SUCCEEDED` | Build 1.0.11; dataset `3YR4Ye4ItySrWpEwK`; two `www.loc.gov/item/...` rows plus one `lccn.loc.gov` row all with `source` `Library of Congress` |
| `CJlzJdcm8TDBNPbEE` | same query, `maxResults: 3` | 3 rows, `SUCCEEDED` | Build 1.0.10; dataset `iTvUT2YHJ8VTq5jEE`; log shows 25 s JSON timeout then SRU fallback; rows have `source` `Library of Congress Catalog (SRU)`, `item_url` `https://lccn.loc.gov/93980576`, `image_url: null`, `online_formats: []` |
| `NwNmvyzfnhw4jvGbY` | same query, `maxResults: 3` | 3 rows, `SUCCEEDED` | Build 1.0.9; dataset `Qpwm4P7YQ9aDCYBWr`; loc.gov JSON rows |
| `LjY5nFPVSh2lp4xGo` | same query, `maxResults: 3` | 3 rows, `SUCCEEDED` | Build 1.0.9; dataset `HxSHW8wcCQjJIfghw`; mixed `lccn.loc.gov` and `www.loc.gov/item/...` rows |

## Other checks

- The build `LQ09wdSRNPOgWgk4W` (`1.0.11`, finished `2026-12-11T23:10:18.843Z`) input schema equals the repository `INPUT_SCHEMA.json`.
- The Store stats on 2026-12-26 report 181 total runs, 1 total user, and public 30-day run stats of 28 `SUCCEEDED`, 1 `FAILED`, 0 `ABORTED`, 0 `TIMED-OUT` of 29 total.
- See [output-fields.md](output-fields.md) for fields and null rules, and [library-of-congress-data-notes.md](library-of-congress-data-notes.md) for loc.gov endpoints, rate limits and monitoring.
