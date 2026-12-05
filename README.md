# Solana stablecoin receipts

A pool search for a stablecoin symbol can return assets from different issuers. Verify the exact Solana mint before publishing reserve figures, then save a source receipt with the observation time, query methods and SHA-256 digest.

## Try the report

[Open the verified browser demo](https://stablecoin-receipts-demo.saju-day-studio.pages.dev/).

Open \`snapshot-01/index.html\` in a current browser. Select PYUSD, inspect pools whose two sides omit the issuer's mint, and download the source receipt. The recorded observation is from December 5, 2026 UTC. The sums cover both sides of pools with reported reserves on the single search page shown. The report is designed for research and does not generate swap quotes.

## Reproduce an observation

1. Use Python 3.14 (verified). No packages or credentials are required. The optional environment file is documented in \`.env.example\`.
2. Run \`python -B capture.py\` to test parsing against synthetic records without calling an API.
3. Run \`python -B capture.py --out snapshot-02\` to record a new observation from the official public endpoints. Open \`snapshot-02/index.html\` in your browser.
4. Run \`node verify-browser.mjs snapshot-01 release-check\` on Windows with Node.js 22+ and Chrome installed in Program Files to exercise the packaged observation. The script verifies mobile layout, comparison results and the receipt download.
5. Check a saved receipt independently by hashing its \`canonical_json\` string as UTF-8 with SHA-256 and comparing it to \`sha256\`.

## How CoinGecko API is used

The capture queries CoinGecko's public MCP for Solana pool search results and for pools tied to a specific token address. Exact mint comparison is against the issued-token addresses published by Circle for USDC and by Paxos for PYUSD. Search and address-based observations are recorded as separate lists with their sources.

## How Solana is used

The capture queries Solana mainnet's finalized \`getTokenSupply\` for the issuer-published mint. It shows the finalized slot and the supply alongside the address so readers can reproduce the identity check.

Built during the Long Tail hackathon in December 2026. The project uses read-only public data.

## Screenshots

[Desktop issuer comparison](screenshots/desktop.png) · [Mobile pool comparison](screenshots/mobile.png)
