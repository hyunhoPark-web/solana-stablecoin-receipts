"""Compare two Solana search receipts. No API calls, wallet or third-party packages."""
import argparse
from datetime import datetime
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path

from capture import ADDRESS, ASSETS

HERE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def number(value):
    if value is None:
        return None
    require(isinstance(value, str) and 0 < len(value) <= 80, "Invalid metric type")
    x = Decimal(value)
    require(x.is_finite() and 0 <= x < Decimal("1e20") and x.as_tuple().exponent >= -60,
            "Out-of-range metric")
    return x


def classify(asset, ticker):
    """Recompute the cohort from both Solana legs, ignoring cached flags and totals."""
    mint = ASSETS[ticker][0]
    require(asset["mint"] == mint and asset["symbol"] == ticker, "Unexpected issuer or symbol")
    rows = asset["name_search_page"]
    require(1 <= len(rows) <= 20, "Expected one nonempty search page")
    pools, seen = {}, set()
    for row in rows:
        pool = row["address"]
        require(ADDRESS.fullmatch(pool) and pool not in seen, "Invalid or duplicate pool")
        seen.add(pool)
        refs = (row["base"], row["quote"])
        require(all(r.startswith("solana_") and ADDRESS.fullmatch(r[7:]) for r in refs),
                "Invalid Solana token reference")
        if not any((row[k] or "").upper() == ticker for k in ("base_symbol", "quote_symbol")):
            continue
        pools[pool] = ("solana_" + mint in refs, number(row["reserve_usd"]),
                       number(row["volume_24h_usd"]))
    require(pools, "No eligible ticker matches")
    return pools


def load(path):
    packet = json.loads(path.read_text(encoding="utf-8"))
    raw = packet["canonical_json"]
    digest = sha256(raw.encode("utf-8")).hexdigest()
    require(packet["algorithm"] == "SHA-256" and digest == packet["sha256"], "Digest mismatch")
    d = json.loads(raw)
    require(d["version"] == 1 and d["network"] == "Solana mainnet", "Unknown receipt format")
    start, end = (datetime.fromisoformat(d[key]) for key in ("from_utc", "to_utc"))
    require(start.tzinfo and end.tzinfo and start <= end and
            start.utcoffset().total_seconds() == end.utcoffset().total_seconds() == 0, "Invalid UTC window")
    return start, end, digest, {t: classify(d["assets"][t], t) for t in ASSETS}


def summarize(pools, keys):
    rows = [pools[k] for k in keys]
    result = {"count": len(rows), "excluded": sum(not r[0] for r in rows)}
    for i, label in enumerate(["reserve", "volume"], 1):
        known = [r for r in rows if r[i] is not None]
        total = sum((r[i] for r in known), Decimal(0))
        removed = sum((r[i] for r in known if not r[0]), Decimal(0))
        result[label] = {
            "known": len(known),
            "share": str((100 * removed / total).quantize(Decimal(".01"))) if total else None,
            "matched": str(total - removed) if any(r[0] for r in known) else None,
            "total": str(total) if known else None,
        }
    return result


def reserve_change(page, paired):
    """Split the observed dollar change without subtracting incompatible percentages."""
    # Totals can exceed the single-row bound enforced by number().
    def total_delta(rows):
        a, b = (r["reserve"]["total"] for r in rows)
        return None if a is None or b is None else Decimal(b) - Decimal(a)

    with localcontext() as ctx:
        ctx.prec = 100
        all_known, common = total_delta(page), total_delta(paired)
        if all_known is None or common is None:
            return None
        return [str(common), str(all_known - common), str(all_known)]


def compare(first, second):
    a, b = load(first), load(second)
    require(a[1] < b[0], "Use two distinct, nonoverlapping observations in chronological order")
    report = {"dates": [item[1].isoformat() for item in (a, b)], "digests": [a[2], b[2]],
              "reserve_change_usd": {}}
    with localcontext() as ctx:
        ctx.prec = 100
        for ticker in ASSETS:
            left, right = a[3][ticker], b[3][ticker]
            shared = left.keys() & right.keys()
            require(all(left[k][0] == right[k][0] for k in shared), "Changed mint match on a shared pool")
            # Like-for-like reserve changes also require a reported value at both times.
            paired = {k for k in shared if left[k][1] is not None and right[k][1] is not None}
            report[ticker] = {
                "page": [summarize(g, g) for g in (left, right)],
                "shared": [summarize(g, shared) for g in (left, right)],
                "paired": [summarize(g, paired) for g in (left, right)],
            }
            report["reserve_change_usd"][ticker] = reserve_change(
                report[ticker]["page"], report[ticker]["paired"])
    return report


def render(report):
    doc = (HERE / "audit.html").read_text(encoding="utf-8")
    require(doc.count("_REPORT_JSON_") == 1, "Expected a single report placeholder")
    return doc.replace("_REPORT_JSON_", json.dumps(report, separators=(",", ":")).replace("<", "\\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--out", type=Path, help="New, standalone HTML file")
    args = parser.parse_args()
    result = compare(args.first, args.second)
    if args.out:
        page = render(result)
        with args.out.open("x", encoding="utf-8") as f:
            f.write(page)
    for symbol in ("PYUSD", "USDC"):
        print(symbol)
        for cohort, pair in result[symbol].items():
            print(" ", cohort, " | ".join(
                f"{v['excluded']}/{v['count']} excluded, reserve % {v['reserve']['share']}, "
                f"24h volume % {v['volume']['share']}" for v in pair))
