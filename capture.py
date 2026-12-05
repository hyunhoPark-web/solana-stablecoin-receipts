"""Capture issuer-address and pool evidence from the official public endpoints."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen
import argparse
import json
import re

HERE = Path(__file__).resolve().parent
CG = "https://mcp.api.coingecko.com/mcp"
SOL = "https://api.mainnet.solana.com"
CG_POOL_DOC = "https://docs.coingecko.com/reference/top-pools-contract-address"
CG_SEARCH_DOC = "https://docs.coingecko.com/reference/search-pools"
SOL_DOC = "https://solana.com/developers/docs/rpc/http/gettokensupply"
ASSETS = {
    "USDC": ("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
             "Circle", "https://developers.circle.com/stablecoins/usdc-contract-addresses"),
    "PYUSD": ("2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo",
              "Paxos", "https://docs.paxos.com/guides/stablecoin/pyusd/mainnet"),
}
ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def api_message(url, message, headers):
    with urlopen(Request(url, json.dumps(message).encode(), headers), timeout=22) as response:
        if response.status == 202 and "id" not in message:
            return response.headers, {}
        if "text/event-stream" in response.headers.get("Content-Type", ""):
            lines = []
            for line in response:
                if line.startswith(b"data:"):
                    lines.append(line[5:].lstrip())
                elif not line.strip() and lines:
                    event = json.loads(b"".join(lines))
                    if event.get("id") == message.get("id"):
                        body = event
                        break
                    lines.clear()
            else:
                raise ValueError("Missing matching JSON-RPC response")
        else:
            body = json.load(response)
        if body.get("id") != message.get("id") or "error" in body:
            raise ValueError("Official endpoint did not return the requested result")
        return response.headers, body.get("result")


def request_headers(accept="application/json"):
    return {"Accept": accept, "Content-Type": "application/json", "User-Agent": "StablecoinReceipts/0.1"}


def market_data():
    headers = request_headers("application/json, text/event-stream")
    base = {"jsonrpc": "2.0"}
    response_headers, init = api_message(CG, {**base, "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "stablecoin-receipts", "version": "0.1"}
    }}, headers)
    if response_headers.get("Mcp-Session-Id"):
        headers["Mcp-Session-Id"] = response_headers["Mcp-Session-Id"]
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    api_message(CG, {**base, "method": "notifications/initialized"}, headers)
    known = json.dumps([[symbol, item[0]] for symbol, item in ASSETS.items()])
    js = """async function run(client) {
      const tokens = """ + known + """;
      const common={network:"solana",include:"base_token,quote_token,dex"};
      return await Promise.all(tokens.map(async ([symbol,mint])=>{
        const [byMint,byName]=await Promise.all([
          client.onchain.networks.tokens.pools.get(mint,common),
          client.onchain.search.pools.get({...common,query:symbol})
        ]);
        const compact=response=>({
          data:response.data.map(({id,attributes:a,relationships:r})=>({
            id, address:a.address, name:a.name, reserve:a.reserve_in_usd,
            base_price:a.base_token_price_usd, quote_price:a.quote_token_price_usd,
            volume:a.volume_usd?.h24??null,
            base:r.base_token?.data?.id??null, quote:r.quote_token?.data?.id??null,
            dex:r.dex?.data?.id??null
          })),
          symbols:Object.fromEntries((response.included||[])
            .filter(x=>x.type==="token").map(x=>[x.id,x.attributes?.symbol??null]))
        });
        return {symbol,by_mint:compact(byMint),by_name:compact(byName)};
      }));
    }"""
    _, result = api_message(CG, {**base, "id": 2, "method": "tools/call", "params": {"name": "execute", "arguments": {
        "code": js, "intent": "Retrieve public CoinGecko pool and issuer-mint comparison data for two Solana stablecoins."
    }}}, headers)
    if not isinstance(result, dict) or result.get("isError"):
        raise ValueError("CoinGecko MCP did not return pool data")
    wrapper = next(item["text"] for item in result["content"] if item.get("type") == "text")
    rows = json.loads(wrapper)["result"]
    if not isinstance(rows, list) or {item["symbol"] for item in rows} != set(ASSETS):
        raise ValueError("Unexpected CoinGecko assets")
    return rows


def supply(mint):
    _, result = api_message(SOL, {"jsonrpc": "2.0", "id": 1, "method": "getTokenSupply",
                                  "params": [mint, {"commitment": "finalized"}]}, request_headers())
    data = result["value"]
    amount = data["amount"]
    decimals = data["decimals"]
    slot = result["context"]["slot"]
    if not isinstance(amount, str) or not amount.isascii() or not amount.isdecimal() or not 0 <= decimals <= 18 or slot <= 0:
        raise ValueError("Invalid finalized mint response")
    return {"slot": slot, "raw_amount": amount, "decimals": decimals,
            "amount": format(Decimal(amount).scaleb(-decimals), "f")}


def number(value):
    try:
        out = Decimal(str(value))
    except InvalidOperation:
        return None
    return str(out) if out.is_finite() and Decimal(0) <= out < Decimal("1e20") else None


def normalize(page, mint, symbol):
    result = []
    seen = set()
    if len(page["data"]) > 20:
        raise ValueError("Expected at most one page of 20 entries")
    token = f"solana_{mint}"
    labels = page["symbols"]
    for row in page["data"]:
        address = row["address"]
        if not ADDRESS.fullmatch(address) or row["id"] != f"solana_{address}":
            raise ValueError("Unexpected Solana pool identifier")
        if address in seen:
            continue
        seen.add(address)
        base, quote = row["base"], row["quote"]
        side = "base" if base == token else "quote" if quote == token else None
        named = any((labels.get(ref) or "").upper() == symbol for ref in (base,quote))
        result.append({
            "address":address, "name":str(row["name"])[:140], "dex":str(row["dex"] or "")[:80],
            "base":base, "quote":quote, "matched_side":side, "symbol_match":named,
            "base_symbol": labels.get(base), "quote_symbol": labels.get(quote),
            "reserve_usd":number(row["reserve"]), "volume_24h_usd":number(row["volume"]),
            "matched_price_usd":number(row[f"{side}_price"]) if side else None,
        })
    return result


def receipt(asset, verified_supply):
    symbol = asset["symbol"]
    mint, issuer, issuer_url = ASSETS[symbol]
    by_name = normalize(asset["by_name"], mint, symbol)
    by_mint = normalize(asset["by_mint"], mint, symbol)
    if not by_mint or not all(row["matched_side"] for row in by_mint):
        raise ValueError("The exact-mint endpoint returned non-matching identities")
    counted = [row for row in by_name if row["symbol_match"]]
    matched = [row for row in counted if row["matched_side"]]
    excluded = [row for row in counted if not row["matched_side"]]
    if by_name and not counted:
        raise ValueError("Ticker search did not include usable token-symbol metadata")
    total = lambda rows: str(sum((Decimal(p["reserve_usd"]) for p in rows if p["reserve_usd"] is not None), Decimal(0)))
    by_mint.sort(key=lambda row: Decimal(row["reserve_usd"] or "0"), reverse=True)
    return {"symbol":symbol,"mint":mint,"issuer":issuer,"issuer_url":issuer_url,"solana_supply":verified_supply,
            "issuer_pool_page":by_mint, "name_search_page": by_name,
            "symbol_only_pool_count":len(counted),"verified_pool_count":len(matched),"nonmatching_pool_count":len(excluded),
            "symbol_only_reserves_usd":total(counted),"verified_reserves_usd":total(matched),
            "nonmatching_reserves_usd":total(excluded),
            "unknown_reserve_count":sum(row["reserve_usd"] is None for row in counted)}


def self_test():
    mint=ASSETS["USDC"][0]
    a="9"*44
    b="8"*44
    row={"address":a,"id":"solana_"+a,"name":"USDC / Test","dex":"example","reserve":"100","volume":None,
         "base":"solana_other","quote":"solana_"+mint,"quote_price":"1.012","base_price":"99"}
    wrong={**row,"address":b,"id":"solana_"+b,"quote":"solana_other_usdc","reserve":"5"}
    labels={"solana_"+mint:"USDC","solana_other":"TEST","solana_other_usdc":"USDC"}
    pool=normalize({"data":[row,row,wrong],"symbols":labels},mint,"USDC")
    assert len(pool)==2 and pool[0]["matched_side"]=="quote"
    assert pool[0]["matched_price_usd"]=="1.012" and pool[0]["volume_24h_usd"] is None
    assert pool[1]["symbol_match"] and not pool[1]["matched_side"] and pool[1]["matched_price_usd"] is None
    assert number("Infinity") is None and number("-1") is None
    print("PASS: quote side, duplicate address, same-symbol mismatch, missing and invalid metrics")


def run(out):
    start = utc_now()
    with ThreadPoolExecutor(3) as pool:
        market = pool.submit(market_data)
        supplies = {symbol:pool.submit(supply, metadata[0]) for symbol,metadata in ASSETS.items()}
        assets = {entry["symbol"]:receipt(entry, supplies[entry["symbol"]].result()) for entry in market.result()}
    captured = {"version":1,"network":"Solana mainnet","from_utc":start,"to_utc":utc_now(),
                "sources":{"pools":CG_POOL_DOC,"search":CG_SEARCH_DOC,"supply":SOL_DOC},"assets":assets}
    canonical = json.dumps(captured, ensure_ascii=True, sort_keys=True,separators=(",",":"))
    digest = sha256(canonical.encode()).hexdigest()
    envelope = {"algorithm":"SHA-256","sha256":digest,"canonical_json":canonical}
    doc = (HERE/"template.html").read_text(encoding="utf-8")
    if doc.count("SNAPSHOT_PAYLOAD_MARKER") != 1:
        raise ValueError("Expected one application snapshot placeholder")
    encoded = json.dumps(envelope, ensure_ascii=True).replace("<", "\\u003c")
    out.mkdir(parents=True,exist_ok=False)
    (out/"index.html").write_text(doc.replace("SNAPSHOT_PAYLOAD_MARKER",encoded),encoding="utf-8")
    (out/"receipt.json").write_text(json.dumps(envelope,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({asset:{"pools":len(data["issuer_pool_page"]),"name_matches":data["symbol_only_pool_count"],
                             "verified":data["verified_pool_count"],"mismatches":data["nonmatching_pool_count"],
                             "slot":data["solana_supply"]["slot"]} for asset,data in assets.items()}))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,help="New output directory")
    args=parser.parse_args()
    self_test()
    if args.out:
        run(args.out.resolve())
