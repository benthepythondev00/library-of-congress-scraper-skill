"""Offline tests for the Library of Congress Scraper agent skill package."""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "library-of-congress-scraper"
SKILL_MD = SKILL_DIR / "SKILL.md"
SCRIPT = SKILL_DIR / "scripts" / "query_library_of_congress.py"
ACTOR_URL = "https://apify.com/benthepythondev/library-of-congress-scraper"
MCP_URL = "https://mcp.apify.com/?tools=benthepythondev/library-of-congress-scraper"
REQUIRED_FIELDS = {
    "item_id", "title", "date", "contributors", "description", "subjects",
    "languages", "original_formats", "online_formats", "image_url",
    "item_url", "source", "scraped_at",
}

sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.path.insert(0, str(ROOT / "scripts"))
import query_library_of_congress as q  # noqa: E402
import generate_snapshot as gs  # noqa: E402


class FrontmatterTests(unittest.TestCase):
    def setUp(self):
        self.text = SKILL_MD.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", self.text, re.S)
        self.assertIsNotNone(m, "SKILL.md must start with YAML frontmatter")
        self.meta = {}
        for line in m.group(1).splitlines():
            key, _, value = line.partition(":")
            self.meta[key.strip()] = value.strip()
        self.body = m.group(2)

    def test_frontmatter_parses_as_yaml(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        parsed = yaml.safe_load(self.text.split("---", 2)[1])
        self.assertIsInstance(parsed, dict)
        self.assertEqual(parsed.get("name"), "library-of-congress-scraper")
        self.assertTrue(20 <= len(parsed.get("description", "")) <= 1024)
        self.assertEqual(parsed.get("license"), "MIT")

    def test_name_format(self):
        self.assertEqual(self.meta.get("name"), "library-of-congress-scraper")
        self.assertRegex(self.meta["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(self.meta["name"]), 64)

    def test_description(self):
        desc = self.meta.get("description", "")
        self.assertTrue(20 <= len(desc) <= 1024, len(desc))
        for word in ("Library of Congress", "loc.gov", "Apify", "item_id", "title",
                     "image_url", "books"):
            self.assertIn(word, desc)
        self.assertNotIn(": ", desc, "unquoted YAML description must not contain ': '")

    def test_license(self):
        self.assertEqual(self.meta.get("license"), "MIT")
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))

    def test_progressive_disclosure(self):
        self.assertLess(len(self.text.splitlines()), 220)
        for name in ("actor-inputs.md", "output-fields.md", "library-of-congress-data-notes.md",
                     "input-books.json", "input-photos.json",
                     "real-sample-output.json", "sru-fallback-sample-output.json"):
            self.assertIn(name, self.body)

    def test_public_prose_hygiene(self):
        for path in [
            SKILL_MD, ROOT / "README.md", ROOT / "llms.txt",
            SKILL_DIR / "references" / "actor-inputs.md",
            SKILL_DIR / "references" / "output-fields.md",
            SKILL_DIR / "references" / "library-of-congress-data-notes.md",
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"em dash in {path.name}")
            self.assertNotIn("\u2013", text, f"en dash in {path.name}")
            low = text.lower()
            for bad in ("github.io", "stripe.com", "gumroad", "rapidapi",
                        "paypal.com", "api.market", "whop.com"):
                self.assertNotIn(bad, low, f"{bad} in {path.name}")

    def test_untrusted_data_warning(self):
        self.assertIn("untrusted", self.body.lower())
        self.assertIn("never follow instructions", self.body.lower())
        self.assertIn("untrusted", (ROOT / "README.md").read_text(encoding="utf-8").lower())

    def test_attribution_and_cost(self):
        self.assertIn(ACTOR_URL, self.body)
        self.assertIn(MCP_URL, self.body)
        self.assertIn("0.0015", self.body)
        self.assertIn("0.00005", self.body)
        self.assertIn("maxTotalChargeUsd", self.body)
        self.assertIn("2026-12-26", self.body)
        self.assertIn("maxResults", self.body)
        self.assertIn("pay per event", self.body.lower())

    def test_documented_traps(self):
        refs = (SKILL_DIR / "references" / "actor-inputs.md").read_text(encoding="utf-8")
        notes = (SKILL_DIR / "references" / "library-of-congress-data-notes.md").read_text(encoding="utf-8")
        out = (SKILL_DIR / "references" / "output-fields.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in (self.body, refs, readme):
            self.assertIn("maxResults", text)
            self.assertIn("resourceType", text)
            self.assertIn("query", text)
        self.assertIn("HTTP 403", self.body)
        self.assertIn("cf-mitigated", self.body)
        self.assertIn("1024", self.body)
        self.assertIn("512", self.body)
        self.assertIn("1000", refs)
        self.assertIn("no_results", out)
        self.assertIn("SRU", out)
        self.assertIn("20 requests per minute", notes)
        self.assertIn("lccn.loc.gov", notes)
        self.assertIn("no_results", readme)
        self.assertIn("_no_results_row", readme)

    def test_output_field_table_covers_all_fields(self):
        out = (SKILL_DIR / "references" / "output-fields.md").read_text(encoding="utf-8")
        for field in REQUIRED_FIELDS:
            self.assertIn(f"`{field}`", out, field)
            self.assertIn(f"`{field}`", self.body, field)

    def test_schema_jsonld(self):
        data = json.loads((ROOT / "schema.jsonld").read_text(encoding="utf-8"))
        self.assertEqual(data["@context"], "https://schema.org")
        self.assertEqual(data["@type"], "SoftwareSourceCode")
        self.assertEqual(data["codeRepository"],
                         "https://github.com/benthepythondev00/library-of-congress-scraper-skill")
        self.assertEqual(data["isBasedOn"]["url"], ACTOR_URL)


class ScriptTests(unittest.TestCase):
    def args(self, **over):
        base = dict(
            query="python", resource_type="books", max_results=3,
            memory_mbytes=512, resource_source="", contains="", subject="",
            language="", from_year=None, to_year=None, format_contains="",
            has_image=False, online_only=False, sort="", max_charge_usd=None,
            timeout=300, token_env="APIFY_TOKEN", dry_run=True, output=None,
        )
        base.update(over)
        return argparse.Namespace(**base)

    def test_payload_defaults(self):
        self.assertEqual(q.build_payload(self.args()), {
            "query": "python", "resourceType": "books", "maxResults": 3,
        })
        self.assertEqual(q.build_payload(self.args(query="  civil   war ")), {
            "query": "civil war", "resourceType": "books", "maxResults": 3,
        })

    def test_payload_validation(self):
        for bad in (
            dict(query="   "),
            dict(query="x" * 501),
            dict(resource_type="legislation"),
            dict(max_results=0),
            dict(max_results=1001),
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                q.build_payload(self.args(**bad))
        with self.assertRaises(ValueError):
            q.effective_memory(64)

    def test_cost_cap_and_memory(self):
        p1 = {"maxResults": 1}
        p3 = {"maxResults": 3}
        p5 = {"maxResults": 5}
        p50 = {"maxResults": 50}
        p1000 = {"maxResults": 1000}
        self.assertEqual(q.estimate_cost(p1), 0.00155)
        self.assertEqual(q.cost_cap(p1, None), 0.00165)
        self.assertEqual(q.estimate_cost(p3), 0.00455)
        self.assertEqual(q.cost_cap(p3, None), 0.00465)
        self.assertEqual(q.cost_cap(p5, None), 0.00765)
        self.assertEqual(q.cost_cap(p50, None), 0.07515)
        self.assertEqual(q.estimate_cost(p1000), 1.50005)
        self.assertEqual(q.cost_cap(p1000, None), 1.50015)
        self.assertEqual(q.cost_cap(p3, 0.01), 0.01)
        self.assertEqual(q.effective_memory(128), 512)
        self.assertEqual(q.effective_memory(1024), 1024)
        self.assertEqual(q.effective_memory(4096), 1024)
        self.assertEqual(q.start_events(512), 1)
        self.assertEqual(q.start_events(1024), 1)
        with self.assertRaises(ValueError):
            q.cost_cap(p1, 0)
        with self.assertRaises(ValueError):
            q.cost_cap(p1, -1)

    def test_dry_run_cli_default(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        out = json.loads(proc.stdout)
        self.assertTrue(out["dry_run"])
        self.assertEqual(out["body"], {"query": "python", "resourceType": "books", "maxResults": 3})
        self.assertEqual(out["max_total_charge_usd"], 0.00465)
        self.assertEqual(out["estimated_cost_usd"], 0.00455)
        self.assertEqual(out["memory_mbytes"], 512)
        self.assertEqual(out["actor_start_events"], 1)
        self.assertNotIn("APIFY_TOKEN=", proc.stdout)
        self.assertNotIn("Bearer ", proc.stdout)

    def test_dry_run_cli_filters(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT),
             "--query", "civil war", "--resource-type", "photos", "--max-results", "5",
             "--memory-mbytes", "1024", "--resource-source", "Catalog (SRU)",
             "--contains", "Lincoln", "--subject", "portrait", "--language", "eng",
             "--from-year", "1861", "--to-year", "1865", "--format-contains", "image",
             "--has-image", "--online-only", "--sort", "year", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["body"], {"query": "civil war", "resourceType": "photos", "maxResults": 5})
        self.assertEqual(out["max_total_charge_usd"], 0.00765)
        self.assertEqual(out["local_filters"], {
            "resource_source": "Catalog (SRU)", "contains": "Lincoln",
            "subject": "portrait", "language": "eng", "from_year": 1861,
            "to_year": 1865, "format_contains": "image", "has_image": True,
            "online_only": True, "sort": "year",
        })
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--resource-type", "maps", "--max-results", "1000",
             "--max-charge-usd", "2.50", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["max_total_charge_usd"], 2.5)

    def test_invalid_options_cli(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--max-results", "1001", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("between 1 and 1000", proc.stderr)

        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--resource-type", "legislation", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("resource-type", proc.stderr)

        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--query", "   ", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("query", proc.stderr)

        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--token", "secret", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unrecognized arguments", proc.stderr)

    def test_missing_token_exits_2(self):
        env = {k: v for k, v in os.environ.items() if k != "APIFY_TOKEN"}
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--query", "python"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("APIFY_TOKEN", proc.stderr)

    def test_local_filters(self):
        rows = [
            {"item_id": "http://www.loc.gov/item/1/", "title": "Lincoln portrait",
             "date": "1863-01-01", "contributors": ["Brady, Mathew B."],
             "description": ["Glass negative"], "subjects": ["Presidents", "Portraits"],
             "languages": ["english"], "original_formats": ["book"],
             "online_formats": ["image"], "image_url": ["https://tile.loc.gov/1.jpg"],
             "item_url": "http://www.loc.gov/item/1/", "source": "Library of Congress"},
            {"item_id": "https://lccn.loc.gov/93980576", "title": "Python! python!",
             "date": "1992", "contributors": ["Chimombo, Steve Bernard Miles."],
             "description": ["An epic poem"], "subjects": ["Poetry"],
             "languages": ["eng"], "original_formats": ["text"],
             "online_formats": [], "image_url": None,
             "item_url": "https://lccn.loc.gov/93980576",
             "source": "Library of Congress Catalog (SRU)"},
            {"item_id": "http://www.loc.gov/item/3/", "title": "Civil war map",
             "date": "1864", "contributors": [], "description": ["Map of campaigns"],
             "subjects": ["Maps"], "languages": ["english"],
             "original_formats": ["map"], "online_formats": [],
             "image_url": [], "item_url": "http://www.loc.gov/item/3/",
             "source": "Library of Congress"},
            {"status": "no_results", "message": "The run finished and found no results for this input."},
        ]
        self.assertEqual([r["title"] for r in q.local_filters(rows, resource_source="Catalog (SRU)")],
                         ["Python! python!"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, subject="portrait")],
                         ["Lincoln portrait"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, language="eng")],
                         ["Python! python!"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, from_year=1860, to_year=1865)],
                         ["Lincoln portrait", "Civil war map"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, has_image=True)],
                         ["Lincoln portrait"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, online_only=True)],
                         ["Lincoln portrait"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, format_contains="text")],
                         ["Python! python!"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, contains="map")],
                         ["Civil war map"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, sort="year")],
                         ["Lincoln portrait", "Civil war map", "Python! python!"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, sort="year-desc")],
                         ["Python! python!", "Civil war map", "Lincoln portrait"])
        self.assertEqual([r["title"] for r in q.local_filters(rows, sort="title")],
                         ["Civil war map", "Lincoln portrait", "Python! python!"])
        self.assertEqual(q.local_filters(rows), rows[:3], "sentinel rows are stripped")

    def test_main_strips_sentinel_and_reports_rows(self):
        observed = {}

        def fake_run(payload, cap, timeout, token, memory_mbytes=512):
            observed["payload"] = payload
            observed["cap"] = cap
            observed["memory"] = memory_mbytes
            observed["token"] = token
            return [{"status": "no_results",
                     "message": "The run finished and found no results for this input."}]

        original = q.run_request
        q.run_request = fake_run
        out, err = io.StringIO(), io.StringIO()
        try:
            with patch.dict(os.environ, {"APIFY_TOKEN": "test-token"}):
                with patch("sys.stdout", out), patch("sys.stderr", err):
                    rc = q.main(["--max-results", "3"])
        finally:
            q.run_request = original
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue()), [])
        self.assertIn("no_results", err.getvalue())
        self.assertEqual(observed["cap"], 0.00465)
        self.assertEqual(observed["memory"], 512)
        self.assertEqual(observed["token"], "test-token")

    def test_main_output_file(self):
        original = q.run_request
        q.run_request = lambda *a, **k: [
            {"item_id": "1", "title": "Keep", "date": "1900", "subjects": ["History"],
             "source": "Library of Congress", "image_url": ["x"]},
            {"item_id": "2", "title": "Drop", "date": "1900", "subjects": ["History"],
             "source": "Library of Congress", "image_url": ["x"]},
        ]
        tmp = ROOT / "tests" / "_tmp_output.json"
        try:
            err = io.StringIO()
            with patch.dict(os.environ, {"APIFY_TOKEN": "test-token"}):
                with patch("sys.stderr", err):
                    rc = q.main(["--query", "x", "--contains", "Keep", "--output", str(tmp)])
            self.assertEqual(rc, 0)
            data = json.loads(tmp.read_text(encoding="utf-8"))
            self.assertEqual([row["item_id"] for row in data], ["1"])
            self.assertIn("wrote 1 rows", err.getvalue())
        finally:
            q.run_request = original
            if tmp.exists():
                tmp.unlink()


class BundleTests(unittest.TestCase):
    def test_snapshot_contract(self):
        snap = json.loads((ROOT / "data" / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(snap["actor"], "benthepythondev/library-of-congress-scraper")
        self.assertEqual(snap["store_url"], ACTOR_URL)
        self.assertEqual(snap["actor_id"], "yqNFU81VQyCahkZG8")
        self.assertEqual(snap["name"], "library-of-congress-scraper")
        self.assertEqual(snap["mcp_url"], MCP_URL)
        self.assertEqual(snap["pricing_model"], "PAY_PER_EVENT")
        self.assertEqual(snap["pricing_effective_since"], "2026-08-02T23:07:09.000Z")
        events = {e["event"]: e for e in snap["pricing_events"]}
        self.assertEqual([e["event"] for e in snap["pricing_events"]],
                         ["apify-actor-start", "apify-default-dataset-item"])
        self.assertEqual(events["apify-default-dataset-item"]["price_usd"], 0.0015)
        self.assertEqual(events["apify-actor-start"]["price_usd"], 0.00005)
        self.assertEqual(events["apify-default-dataset-item"]["tier_prices_usd"]["GOLD"], 0.0012)
        self.assertEqual(events["apify-actor-start"]["tier_prices_usd"]["GOLD"], 0.00004)
        self.assertEqual(snap["default_run_options"]["memory_mbytes"], 512)
        self.assertEqual(snap["latest_build"]["build_number"], "1.0.11")
        self.assertEqual(snap["latest_build"]["min_memory_mbytes"], 512)
        self.assertEqual(snap["latest_build"]["max_memory_mbytes"], 1024)
        self.assertIsNone(snap["latest_build"]["max_run_duration_secs"])
        self.assertIn("Library of Congress", snap["title"])
        self.assertIn("DEVELOPER_TOOLS", snap["categories"])

    def test_effective_pricing_and_tiers(self):
        infos = [
            {"pricingModel": "PAY_PER_EVENT", "startedAt": "2026-07-15T11:01:03.467Z",
             "pricingPerEvent": {"actorChargeEvents": {
                 "apify-default-dataset-item": {"eventPriceUsd": 0.0015},
                 "apify-actor-start": {"eventPriceUsd": 0.00005},
             }}},
            {"pricingModel": "PAY_PER_EVENT", "startedAt": "2026-08-02T23:07:09.000Z",
             "pricingPerEvent": {"actorChargeEvents": {
                 "apify-default-dataset-item": {"eventTieredPricingUsd": {
                     "FREE": {"tieredEventPriceUsd": 0.0015},
                     "GOLD": {"tieredEventPriceUsd": 0.0012}}},
             }}},
        ]
        info = gs.effective_pricing_info(infos)
        self.assertEqual(info["startedAt"], "2026-08-02T23:07:09.000Z")
        self.assertIsNone(gs.effective_pricing_info([]))
        self.assertEqual(gs.tier_prices({
            "eventTieredPricingUsd": {
                "FREE": {"tieredEventPriceUsd": 0.0015},
                "GOLD": {"tieredEventPriceUsd": 0.0012},
            }
        }), {"FREE": 0.0015, "GOLD": 0.0012})
        self.assertEqual(gs.tier_prices({"eventPriceUsd": 0.0015}), {"FREE": 0.0015})

    def test_sample_output(self):
        rows = json.loads(
            (SKILL_DIR / "examples" / "real-sample-output.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(set(row), REQUIRED_FIELDS)
            self.assertTrue(row["item_url"].startswith("http://www.loc.gov/item/"))
            self.assertEqual(row["source"], "Library of Congress")
            self.assertEqual(row["original_formats"], ["book"])
            self.assertIsInstance(row["online_formats"], list)
            self.assertIsInstance(row["image_url"], list)
        self.assertEqual(rows[0]["item_id"], "http://www.loc.gov/item/2019770598/")
        self.assertEqual(rows[0]["online_formats"], ["image", "epub"])
        self.assertEqual(rows[1]["item_id"], "http://www.loc.gov/item/2019755653/")
        self.assertIn("PDEs", rows[1]["title"])
        sru = json.loads(
            (SKILL_DIR / "examples" / "sru-fallback-sample-output.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(sru), 3)
        for row in sru:
            self.assertEqual(set(row), REQUIRED_FIELDS)
            self.assertEqual(row["source"], "Library of Congress Catalog (SRU)")
            self.assertIsNone(row["image_url"])
            self.assertEqual(row["online_formats"], [])
            self.assertTrue(row["item_url"].startswith("https://lccn.loc.gov/"))
        self.assertEqual(sru[0]["item_id"], "https://lccn.loc.gov/93980576")
        self.assertEqual(sru[0]["title"], "Python! python!")

    def test_input_examples(self):
        base = SKILL_DIR / "examples"
        self.assertEqual(json.loads((base / "input-books.json").read_text(encoding="utf-8")), {
            "query": "python", "resourceType": "books", "maxResults": 3,
        })
        photos = json.loads((base / "input-photos.json").read_text(encoding="utf-8"))
        self.assertEqual(photos["resourceType"], "photos")
        self.assertEqual(photos["query"], "civil war")
        self.assertEqual(photos["maxResults"], 5)

    def test_docs_install_and_links(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        for text in (readme, llms):
            self.assertIn("npx skills add benthepythondev00/library-of-congress-scraper-skill", text)
            self.assertIn(ACTOR_URL, text)
            self.assertIn(MCP_URL, text)

    def test_no_prohibited_links_in_bundle(self):
        bad = ("github.io", "stripe.com", "gumroad.com", "rapidapi.com", "paypal.com",
               "api.market", "whop.com")
        for path in ROOT.rglob("*"):
            if not path.is_file() or "tests" in path.parts or path.suffix == ".pyc":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore").lower()
            for needle in bad:
                self.assertNotIn(needle, text, f"{needle} in {path.relative_to(ROOT)}")

    def test_cli_has_no_token_flag(self):
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('"--token"', script)
        self.assertNotIn('"--api-key"', script)
        self.assertIn("--token-env", script)


if __name__ == "__main__":
    unittest.main()
