"""Offline checks for the comparison, including misleading cached flags."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit import ASSETS, HERE, classify, compare, load, render, reserve_change, summarize


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.path = HERE / "snapshot-01" / "receipt.json"
        self.raw = json.loads(json.loads(self.path.read_text())["canonical_json"])
        self.asset = self.raw["assets"]["PYUSD"]
        files = TemporaryDirectory()
        self.addCleanup(files.cleanup)
        self.temp = Path(files.name) / "test-receipt.json"

    def later(self, corrupt=False):
        self.raw.update(from_utc="2030-02-01T00:00:00+00:00", to_utc="2030-02-01T00:01:00+00:00")
        value = json.dumps(self.raw)
        self.temp.write_text(json.dumps(dict(algorithm="SHA-256", canonical_json=value,
                                             sha256="bad" if corrupt else sha256(value.encode()).hexdigest())))
        return self.temp

    def test_reference(self):
        for symbol, expected in [("PYUSD", (20, 2, 19, "99.24", "0.37")), ("USDC", (20, 0, 20, "0.00", "0.00"))]:
            pools = load(self.path)[3][symbol]
            stats = summarize(pools, pools)
            self.assertEqual((stats["count"], stats["excluded"], stats["reserve"]["known"],
                              stats["reserve"]["share"], stats["volume"]["share"]), expected)

    def test_digest(self):
        with self.assertRaisesRegex(ValueError, "Digest"):
            load(self.later(corrupt=True))

    def test_repeated_and_reversed(self):
        with self.assertRaisesRegex(ValueError, "chronological"):
            compare(self.path, self.path)
        with self.assertRaisesRegex(ValueError, "chronological"):
            compare(self.later(), self.path)

    def test_duplicate(self):
        rows = self.asset["name_search_page"]
        rows[-1] = rows[0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            classify(self.asset, "PYUSD")

    def test_wrong_mint(self):
        self.asset["mint"] = ASSETS["USDC"][0]
        with self.assertRaisesRegex(ValueError, "issuer"):
            classify(self.asset, "PYUSD")

    def test_poisoned_flag_and_quote(self):
        row = self.asset["name_search_page"][0]
        row.update(matched_side=None, symbol_match=False, base=row["quote"],
                   quote="solana_" + ASSETS["PYUSD"][0], base_symbol="USDC", quote_symbol="PYUSD")
        pools = classify(self.asset, "PYUSD")
        self.assertTrue(pools[row["address"]][0])
        self.assertEqual(summarize(pools, pools)["excluded"], 2)

    def test_churn_missing_and_zero(self):
        rows = self.asset["name_search_page"]
        rows.pop(2)
        rows[0]["reserve_usd"] = None
        rows[1]["reserve_usd"] = "0"
        result = compare(self.path, self.later())
        pyusd = result["PYUSD"]
        self.assertEqual([v["count"] for v in pyusd["page"]], [20, 19])
        self.assertEqual([v["count"] for v in pyusd["shared"]], [19, 19])
        self.assertEqual([v["count"] for v in pyusd["paired"]], [17, 17])
        self.assertNotIn(rows[0]["address"], render(result))
        self.assertNotIn("_REPORT_JSON_", render(result))

    def test_missing_metrics(self):
        for row in self.asset["name_search_page"]:
            row.update(reserve_usd=None, volume_24h_usd="0")
        pools = classify(self.asset, "PYUSD")
        stats = summarize(pools, pools)
        self.assertIsNone(stats["volume"]["share"])
        self.assertIsNone(stats["reserve"]["total"])
        self.assertEqual(stats["volume"]["total"], "0")

    def test_page_and_same_pools_move_opposite_ways(self):
        def pair(a, b):
            return [{"reserve": {"total": n}} for n in (a, b)]
        page = pair("200.02", "122.01")
        self.assertEqual(reserve_change(page, pair("99.99", "100.01")),
                         ["0.02", "-78.03", "-78.01"])
        self.assertIsNone(reserve_change(page, pair(None, None)))
        self.assertIsNone(reserve_change(pair(None, "100"), pair("1", "1")))
        self.assertEqual(reserve_change(page, pair("0", "0")), ["0", "-78.01", "-78.01"])

    def test_no_shared_reserve_pair(self):
        for row in self.asset["name_search_page"]:
            row["reserve_usd"] = None
        result = compare(self.path, self.later())
        self.assertIsNone(result["reserve_change_usd"]["PYUSD"])
        self.assertIn('"PYUSD":null', render(result))

    def test_published_comparison_links_to_first_receipt(self):
        published = HERE / "snapshot-01"
        receipt = json.loads(self.path.read_text(encoding="utf-8"))
        page = (published / "index.html").read_text(encoding="utf-8")
        self.assertIn('packet.sha256 === "' + receipt["sha256"] + '"', page)
        self.assertIn('./compare/index.html#', page)
        comparison = (published / "compare" / "index.html").read_text(encoding="utf-8")
        self.assertIn(receipt["sha256"], comparison)
        self.assertNotIn("_REPORT_JSON_", comparison)
        self.assertNotIn("canonical_json", comparison)

    def test_invalid_metrics(self):
        for amount in ["NaN", "Infinity", "-5"]:
            self.asset["name_search_page"][0]["reserve_usd"] = amount
            with self.assertRaises(ValueError):
                classify(self.asset, "PYUSD")


if __name__ == "__main__":
    unittest.main()
