# Output fields

A Library of Congress Scraper run returns one flat JSON row per collection item with 13 keys. A no-match run returns one sentinel row. Live samples from 2026-12-23 and 2026-12-05 are in [../examples/real-sample-output.json](../examples/real-sample-output.json) and [../examples/sru-fallback-sample-output.json](../examples/sru-fallback-sample-output.json).

## Field reference

| Field | Type | Meaning | Example |
| --- | --- | --- | --- |
| `item_id` | string or null | Item identifier from loc.gov JSON (`id`) or the SRU mapper (`item_url` or `lccatalog:<recordIdentifier>`) | `http://www.loc.gov/item/2019770598/` |
| `title` | string or null | Record title. HTML is stripped and whitespace collapsed. SRU joins title and subtitle with ` : ` | `Programming for Computations - Python : A Gentle Introduction to Numerical Simulations with Python` |
| `date` | string or null | Date string from loc.gov (`date`) or the first MODS `dateIssued` | `2016-01-01` |
| `contributors` | array of strings or null | Contributor names as returned (loc.gov `contributor` list) or MODS `name/namePart` joined with `, ` | `["linge, svein", "langtangen, hans petter"]` |
| `description` | array of strings or null | Description text as returned (loc.gov `description`, else MODS abstract, notes and extent) | `["This book presents computer programming..."]` |
| `subjects` | array of strings or null | Subject terms (loc.gov `subject`) or MODS subjects joined with ` -- ` | `["numerical analysis", "computer software"]` |
| `languages` | array of strings or null | Language labels on JSON rows (`english`); MARC codes on SRU rows (`eng`) | `["english"]` |
| `original_formats` | array of strings or null | Original formats on JSON rows (`book`); MODS `typeOfResource` on SRU rows (`text`) | `["book"]` |
| `online_formats` | array of strings or null | Online format labels or formats on JSON rows; `[]` on SRU rows | `["image", "epub"]` |
| `image_url` | array of strings or null | Tile or image URLs on JSON rows; `[]` or `null` on fallback rows | `["https://tile.loc.gov/storage-services/master/.../2019770598.gif"]` |
| `item_url` | string or null | Durable item URL (`http://www.loc.gov/item/...` on JSON rows, `https://lccn.loc.gov/<lccn>` on SRU rows) | `http://www.loc.gov/item/2019770598/` |
| `source` | string | Which interface produced the row | `Library of Congress` or `Library of Congress Catalog (SRU)` |
| `scraped_at` | string | UTC ISO timestamp set when the row is built | `2026-12-23T15:35:44.013217+00:00` |

## Live sample rows (2026-12-23, run `SY0PGG9E69tvVU7os`, dataset `0l0VohdrdvE9YOU3g`)

| `item_id` | `date` | `original_formats` | `online_formats` | `image_url` count |
| --- | --- | --- | --- | --- |
| `http://www.loc.gov/item/2019770598/` | `2016-01-01` | `["book"]` | `["image", "epub"]` | 2 |
| `http://www.loc.gov/item/2019755653/` | `2016-01-01` | `["book"]` | `["image", "pdf"]` | 2 |

## SRU fallback sample rows (2026-12-05, run `CJlzJdcm8TDBNPbEE`, dataset `iTvUT2YHJ8VTq5jEE`)

| `item_id` | `date` | `languages` | `original_formats` | `image_url` | `online_formats` |
| --- | --- | --- | --- | --- | --- |
| `https://lccn.loc.gov/93980576` | `1992` | `["eng"]` | `["text"]` | `null` | `[]` |
| `https://lccn.loc.gov/2009936814` | `2010` | `["eng"]` | `["text"]` | `null` | `[]` |
| `https://lccn.loc.gov/2025398329` | `2005` | `["eng"]` | `["text"]` | `null` | `[]` |

## Sentinel row

When no items are saved, the Actor pushes:

```json
{"status": "no_results", "message": "The run finished and found no results for this input."}
```

The run still ends `SUCCEEDED`, and the row is billed as one dataset item plus one start event. Both a genuine zero-match query and a total loc.gov plus SRU failure can produce it. The bundled CLI strips sentinel rows from its JSON output and prints a warning to stderr.

## Parsing and null rules

- **List fields can be `null` or lists.** A JSON row can have `online_formats: null`, and a fallback row can have `image_url: null` or `image_url: []`. Coerce with `or []` before iterating.
- **HTTP vs HTTPS IDs.** loc.gov JSON returns `http://www.loc.gov/item/...` and `http://lccn.loc.gov/...`; the SRU mapper returns `https://lccn.loc.gov/<lccn>`. Normalize before deduplicating.
- **SRU fallback has no images or online formats.** `image_url` is `null`, `online_formats` is `[]`, `original_formats` holds MODS types (`text`, `still image`, `sound recording`, `moving image`, `cartographic`) and `languages` holds MARC codes (`eng`, `fre`, `ger`).
- **Year filtering.** The bundled CLI reads the first four digits of `date`; a row without a four-digit year is dropped by `--from-year` / `--to-year`.
- **List casing is preserved.** Contributor, subject and language labels are not normalized beyond whitespace and HTML entity cleanup.
- **`scraped_at`** is collection time in UTC, not the item's creation or modification time.
- **No personal contact data by default.** The Actor returns the fields above only; it does not fetch item detail pages or return email addresses or phone numbers.
