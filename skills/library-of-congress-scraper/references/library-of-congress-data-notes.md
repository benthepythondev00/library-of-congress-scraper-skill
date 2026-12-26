# Library of Congress data notes

The Library of Congress (loc.gov) publishes collection search results through its official JSON interface and the older Online Catalog SRU service. The Actor calls the JSON format endpoints first and falls back to SRU MODS XML when the JSON API does not answer. It requires no API key, login or proxy configuration.

## loc.gov endpoints the Actor uses

- **Primary JSON search:** `https://www.loc.gov/{resourceType}/?fo=json&c={maxResults}&q={query}`.
- **Format paths (`resourceType`):** `books`, `photos`, `audio`, `film-and-videos`, `maps`. The full loc.gov path list documented on 2026-12-26 also includes `legislation`, `manuscripts`, `newspapers`, `notated-music` and `web-archives`, but the Actor input enum accepts only the five listed values.
- **API docs:** https://www.loc.gov/apis/, https://www.loc.gov/apis/json-and-yaml/requests/endpoints/ and https://www.loc.gov/apis/json-and-yaml/requests/parameters/ answered HTTP 200 on 2026-12-26.
- **SRU fallback:** `http://lx2.loc.gov:210/lcdb` with `version=1.1`, `operation=searchRetrieve`, `recordSchema=mods`, `maximumRecords=25`, `startRecord` advancing by 25 and a CQL query in the form `"<query>"` or `"<query>" and "<type hint>"`.

## Working within loc.gov limits (from the loc.gov docs checked 2026-12-26)

- **No key required.** The public API allows anonymous access.
- **Rate limits:** JSON/YAML API 20 requests per minute (1-hour block when exceeded); Search/Retrieval via URL 30 requests per minute (72-hour block when exceeded, and any request during the block resets the countdown); text, image and media services 150 per minute; streaming 60 per minute.
- **Page limits:** deep paging past the 100,000th item of a query is not supported. Loc.gov recommends at most 1,000 items per page and using facets or narrow queries instead of paging deep.
- **When overloaded:** loc.gov may answer HTTP 429 or return an HTML CAPTCHA page even below the listed rate. The Actor retries 429 and server errors, and a non-JSON answer triggers the SRU fallback.
- **`robots.txt`:** `https://www.loc.gov/robots.txt` answered HTTP 200 on 2026-12-26 and disallows `/search`, `/cgi-bin/`, `/web_arch/`, `/myloc`, `/fedsearch`, `/pictures/search`, `/pictures/related` and a few staff paths for `User-agent: *`, with `Crawl-Delay: 5`. Format endpoints starting `/books/`, `/photos/`, `/audio/`, `/film-and-videos/` and `/maps/` and `/apis/` docs are not listed as disallowed. Review the live `robots.txt` and legal page before a high-volume or commercial redistribution job.

## How the scrape works

1. Read `query` (default `python`), `resourceType` (default `books`) and `maxResults` (clamped 1 to 1000).
2. Request `https://www.loc.gov/{resourceType}/?fo=json&c={maxResults}&q={query}` with the Actor user agent and a 25-second timeout.
3. If the response is a JSON object with `results`, map each item to the 13 flat fields with `source: "Library of Congress"`.
4. Otherwise log a warning and run the SRU fallback over `lx2.loc.gov:210/lcdb`, mapping MODS records to the same 13 keys with `source: "Library of Congress Catalog (SRU)"`, until `maxResults` rows are collected or 60 seconds pass.
5. Push rows to the default dataset. If none were pushed, push the `no_results` sentinel row.
6. On a non-empty, non-aborted run set the terminal status message to a review link (`https://apify.com/benthepythondev/library-of-congress-scraper/reviews`).

## Live observations (2026-11-29 to 2026-12-26)

- **JSON path works on Apify cloud:** run `SY0PGG9E69tvVU7os` (2026-12-23, build 1.0.11, 512 MB) returned 2 `Library of Congress` rows in 16.7 s with populated `online_formats` and `image_url`.
- **SRU fallback works and is visible in the log:** run `CJlzJdcm8TDBNPbEE` (2026-12-05, build 1.0.10) logged `Library of Congress JSON search did not answer within 25 s`, then `Library of Congress catalog fallback returned 3 record(s)`, and returned 3 `Library of Congress Catalog (SRU)` rows in 29.4 s.
- **Some 1.0.11 runs already contain `lccn.loc.gov` rows labelled `Library of Congress`:** `vK2ddUMcVwInsZmZq` (2026-12-18) has two rows with `http://lccn.loc.gov/...`, `online_formats: null`, `image_url: []` and `source: "Library of Congress"`, with no fallback warning in the log. Treat `source` as the only reliable signal for which mapper produced a row.
- **Mixed rows in one run:** `xdJWJsXQeBrHHAUkk` (2026-12-11, build 1.0.11) returned two `www.loc.gov/item/...` rows and one `lccn.loc.gov` row, all with `source: "Library of Congress"`.
- **Direct probe from this host:** `https://www.loc.gov/books/?fo=json&c=3&q=python` answered HTTP 403 with a Cloudflare challenge on 2026-12-26, while `/apis/` documentation and `/robots.txt` answered HTTP 200. Run the Actor rather than direct curl for data pulls.
- **Store stats (2026-12-26):** 181 total runs, 1 total user, public 30-day run stats 28 `SUCCEEDED` and 1 `FAILED` of 29.

## Monitoring recipe

1. Save the query input as an Apify Task and attach a Schedule.
2. Diff each dataset by `item_id` after normalizing `http://` to `https://`.
3. Watch `source` to confirm whether a run used the SRU fallback, and check the count of rows with non-empty `image_url` or `online_formats`.
4. If you need several formats or queries, run them as separate Tasks rather than raising `maxResults` on one broad query; loc.gov caps at 1,000 items per page and rate-limits at 20 requests per minute.
5. Alert when a run returns only the `no_results` sentinel row, especially if the prior run for the same input returned rows.

## Rights and attribution

Rights vary by collection item. Loc.gov item pages include rights and access statements; consult the `item_url` before reusing images, audio or text. Preserve `item_url` and `item_id` so downstream users can verify each record against the Library of Congress. This is an independent Apify Actor and is not an official Library of Congress product.

## Related Actors

Checked live on 2026-12-26 (HTTP 200):

- [Art Museum Collection Intelligence](https://apify.com/benthepythondev/art-museum-intelligence): museum collection search across the Met and Art Institute of Chicago.
- [Openverse Media Scraper](https://apify.com/benthepythondev/openverse-media-scraper): openly licensed media search.
- [Google News Scraper](https://apify.com/benthepythondev/google-news-scraper): news article search rows.
- [BLS Labor Statistics Scraper](https://apify.com/benthepythondev/bls-labor-statistics-scraper): US BLS time series.
- [Monarch Disease Ontology Scraper](https://apify.com/benthepythondev/monarch-disease-ontology-scraper): biomedical ontology search.
