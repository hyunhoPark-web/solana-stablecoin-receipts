# Solana stablecoin receipts

A pool search for a stablecoin symbol can return assets from different issuers. Verify the exact Solana mint before publishing reserve figures, then save a source receipt with the observation time, query methods and SHA-256 digest.

## Try the report

[Open the verified browser demo](https://stablecoin-receipts-demo.saju-day-studio.pages.dev/).

**[Compare two dates in the interactive audit →](https://mint-audit.saju-day-studio.pages.dev/)** The reported reserve total on the first PYUSD search page fell 72.59%. What happens if the list of pools is held fixed? [Reproduce the comparison](#compare).

Powered by [CoinGecko API](https://www.coingecko.com/en/api/).

Open \`snapshot-01/index.html\` in a current browser. Select PYUSD, inspect pools whose two sides omit the issuer's mint, and download the source receipt. The recorded observation is from December 5, 2026 UTC. The sums cover both sides of pools with reported reserves on the single search page shown. The report is designed for research and does not generate swap quotes.

## Reproduce an observation

1. Use Python 3.14 (verified). No packages or credentials are required. The optional environment file is documented in \`.env.example\`.
2. Run \`python -B capture.py\` to test parsing against synthetic records without calling an API.
3. Run \`python -B capture.py --out snapshot-02\` to record a new observation from the official public endpoints. Open \`snapshot-02/index.html\` in your browser.
4. Run \`node verify-browser.mjs snapshot-01 release-check\` on Windows with Node.js 22+ and Chrome installed in Program Files to exercise the packaged observation. The script verifies mobile layout, comparison results and the receipt download.
5. Check a saved receipt independently by hashing its \`canonical_json\` string as UTF-8 with SHA-256 and comparing it to \`sha256\`.

## Compare

The second view compares two observations ending at 13:17 UTC on 5 December and 18:43 UTC on 12 December 2026. On each PYUSD page, 19 of 20 pools reported a reserve value. Only 17 pool addresses appeared on both pages, and one of those omitted the reserve on both dates.

| What went into the total? | Earlier sample | Later sample | Change in reported USD reserves |
| --- | ---: | ---: | ---: |
| All ticker hits with a value on that date | 19 | 19 | −72.59% |
| Identical pool addresses with both values | 16 | 16 | +0.19% |
| Those same pools containing the Paxos mint | 15 | 15 | −0.21% |

Powered by [CoinGecko API](https://www.coingecko.com/en/api/).

The largest excluded pool from the earlier page did not appear on the later page. A change in page membership alone cannot show withdrawals or explain why a result disappeared. In the USDC comparison every pool matched Circle’s mint, yet using identical pools also reversed the sign of the change. Always check both the sample and the mint.

Run the offline tests, capture your own second observation, then open the generated HTML file.

```sh
python -B -m unittest -v test_audit
python -B capture.py --out local-second
python -B audit.py snapshot-01/receipt.json local-second/receipt.json --out local-audit.html
```

Use fresh output names for each run. Input receipts must have non-overlapping UTC windows, earliest first. The capture needs network access. The audit runs offline and reads no credentials. It checks each SHA-256 digest, re-derives identifiers independently of cached flags, and compares known amounts with decimal arithmetic. The browser rounds for display. The menu restricts the two lower cards. For the final sample it also restricts volume to pools with both reserve values.

Only derived comparisons and fingerprints from the follow-up are published. Its raw receipt stays local. The two-date view preserves the example outcome. A fresh capture tests the method on a new page, so it will produce different numbers. A digest detects changes against a known copy and cannot prove origin. Neither snapshot measures network-wide liquidity, asset backing, or the amount available to trade.

## How CoinGecko API is used

The capture queries CoinGecko's public MCP for Solana pool search results and for pools tied to a specific token address. Exact mint comparison is against the issued-token addresses published by Circle for USDC and by Paxos for PYUSD. Search and address-based observations are recorded as separate lists with their sources.

## How Solana is used

The capture queries Solana mainnet's finalized \`getTokenSupply\` for the issuer-published mint. It shows the finalized slot and the supply alongside the address so readers can reproduce the identity check.

Built during the Long Tail hackathon in December 2026. The project uses read-only public data.

## Screenshots

[Desktop issuer comparison](screenshots/desktop.png) · [Mobile pool comparison](screenshots/mobile.png)
