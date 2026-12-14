"""Pay Me in Any Token - a one-screen crypto checkout for small shops.

A merchant types a price in their own currency. The app shows exactly how much of each Solana token the
customer would pay (CoinGecko API prices, cross-checked with the onchain Solana price), gives each token a
plain-language "easy to swap?" label from its biggest Solana pools, then builds a Solana Pay transfer
request (QR + wallet link) and watches the chain for the payment through a unique reference key.

The CoinGecko key is read from the environment, used server-side only, and never sent to the browser,
logged or returned.
"""
from __future__ import annotations

import asyncio
import math
import os
import secrets
import time
from datetime import datetime, timezone
from decimal import ROUND_UP, Decimal
from pathlib import Path
from urllib.parse import quote

import httpx
import segno
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
API = "https://pro-api.coingecko.com/api/v3"
RPCS = [u for u in os.environ.get("SOLANA_RPC_URLS", "https://api.mainnet-beta.solana.com,https://solana-rpc.publicnode.com").split(",") if u]
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
WSOL = "So11111111111111111111111111111111111111112"

FIATS = {
    "eur": ("Euro", "€"), "usd": ("US dollar", "$"), "gbp": ("British pound", "£"), "cad": ("Canadian dollar", "C$"),
    "aud": ("Australian dollar", "A$"), "myr": ("Malaysian ringgit", "RM"), "ngn": ("Nigerian naira", "₦"),
    "php": ("Philippine peso", "₱"), "inr": ("Indian rupee", "₹"), "pkr": ("Pakistani rupee", "Rs"),
}
TOKENS = [
    {"symbol": "USDC", "name": "USD Coin", "id": "usd-coin", "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "stable": True},
    {"symbol": "USDT", "name": "Tether", "id": "tether", "mint": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", "stable": True},
    {"symbol": "SOL", "name": "Solana", "id": "solana", "mint": WSOL, "native": True},
    {"symbol": "JUP", "name": "Jupiter", "id": "jupiter-exchange-solana", "mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"},
    {"symbol": "BONK", "name": "Bonk", "id": "bonk", "mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"},
    {"symbol": "WIF", "name": "dogwifhat", "id": "dogwifcoin", "mint": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"},
    {"symbol": "POPCAT", "name": "Popcat", "id": "popcat", "mint": "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr"},
    {"symbol": "MEW", "name": "cat in a dogs world", "id": "cat-in-a-dogs-world", "mint": "MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5"},
    {"symbol": "PYTH", "name": "Pyth Network", "id": "pyth-network", "mint": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3"},
]
BY_SYM = {t["symbol"]: t for t in TOKENS}
DEX_NAMES = {"orca": "Orca", "raydium": "Raydium", "raydium-clmm": "Raydium", "raydium-cp": "Raydium", "meteora-dlmm": "Meteora", "pump-fun-amm": "PumpSwap", "meteora": "Meteora", "meteora-damm-v2": "Meteora",
             "pumpswap": "PumpSwap", "zerofi": "ZeroFi", "phoenix": "Phoenix", "lifinity-v2": "Lifinity", "fluxbeam": "FluxBeam",
             "solfi": "SolFi", "humidifi": "HumidiFi", "obric-v2": "Obric", "tessera-v": "Tessera V", "goonfi": "GoonFi"}


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() and v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


_load_dotenv()
KEY = os.environ.get("COINGECKO_API_KEY", "").strip()
app = FastAPI(title="Pay Me in Any Token", docs_url=None, redoc_url=None)
_cache: dict[str, tuple[float, object]] = {}


class UpstreamError(Exception):
    def __init__(self, status: int):
        self.status = status


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def b58decode(s: str) -> bytes | None:
    n = 0
    for ch in s:
        i = B58.find(ch)
        if i < 0:
            return None
        n = n * 58 + i
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * (len(s) - len(s.lstrip("1"))) + raw


def b58encode(b: bytes) -> str:
    n = int.from_bytes(b, "big"); out = ""
    while n:
        n, r = divmod(n, 58); out = B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + out


def valid_pubkey(s: str) -> bool:
    if not s or not (32 <= len(s) <= 44):
        return False
    d = b58decode(s)
    return d is not None and len(d) == 32


def money(x: float) -> str:
    a = abs(x)
    if a >= 1e9: return f"${x/1e9:.2f}B"
    if a >= 1e6: return f"${x/1e6:.2f}M"
    if a >= 1e3: return f"${x/1e3:.0f}K"
    return f"${x:,.0f}"


def cached(k: str, ttl: float):
    v = _cache.get(k)
    return v[1] if v and time.time() - v[0] < ttl else None


def put(k: str, v):
    _cache[k] = (time.time(), v); return v


async def cg(c: httpx.AsyncClient, path: str, params: dict | None = None, ttl: float = 45):
    shown = path + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
    hit = cached("cg:" + shown, ttl)
    if hit is not None:
        return hit
    status = 429
    for attempt in range(3):
        r = await c.get(API + path, params=params, headers={"x-cg-pro-api-key": KEY, "accept": "application/json"})
        status = r.status_code
        if status == 429:
            await asyncio.sleep(1.0 * (attempt + 1)); continue
        if status >= 400:
            break
        return put("cg:" + shown, (r.json(), now_iso()))
    raise UpstreamError(status)


async def rpc(c: httpx.AsyncClient, method: str, params: list):
    last = None
    for url in RPCS:
        try:
            r = await c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            j = r.json()
            if "result" in j:
                return j["result"]
            last = j.get("error")
        except Exception as e:  # noqa: BLE001
            last = str(e)
    raise RuntimeError(f"rpc {method} failed: {last}")


async def decimals(c: httpx.AsyncClient, mint: str) -> int:
    hit = cached("dec:" + mint, 86400)
    if hit is not None:
        return hit
    if mint == WSOL:
        return put("dec:" + mint, 9)
    res = await rpc(c, "getAccountInfo", [mint, {"encoding": "jsonParsed"}])
    return put("dec:" + mint, int(res["value"]["data"]["parsed"]["info"]["decimals"]))


KNOWN_DEX = {"Orca", "Raydium", "Meteora", "PumpSwap", "Phoenix", "Lifinity"}
QUOTES = {WSOL, "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}


def liquidity(pools: list, pay_usd: float, mint: str) -> dict:
    """Only count pools that pair the token with SOL, USDC or USDT (the swaps a merchant would actually use).
    This also drops spoofed pools (e.g. fake-token/USDC pools that report billions in reserves)."""
    rows = []
    for p in pools[:20]:
        a = p.get("attributes", {})
        rel = p.get("relationships") or {}
        side = lambda k: (((rel.get(k) or {}).get("data") or {}).get("id", "")).split("_", 1)[-1]
        b, q = side("base_token"), side("quote_token")
        other = q if b == mint else b if q == mint else None
        if other is None or other not in QUOTES or other == mint:
            continue
        try:
            res = float(a.get("reserve_in_usd") or 0); vol = float((a.get("volume_usd") or {}).get("h24") or 0)
        except (TypeError, ValueError):
            continue
        dex = (((p.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id", "")
        rows.append({"name": a.get("name", ""), "dex": DEX_NAMES.get(dex, dex.replace("-", " ").title()), "reserve": res, "vol24": vol})
    # sanity: drop pools whose reserve is far out of line with real trading (likely spoofed or dead)
    rows = [r for r in rows if not (r["reserve"] > 1000 * max(r["vol24"], 1))]
    known = [r for r in rows if r["dex"] in KNOWN_DEX]
    rows = known or rows
    if not rows:
        return {"level": "thin", "label": "Thin: you may lose value converting", "reason": "No active Solana pools against SOL, USDC or USDT found.", "pools": 0}
    top = max(rows, key=lambda r: r["reserve"])
    vol = sum(r["vol24"] for r in rows)
    real = [r for r in rows if r["reserve"] >= 10_000]
    if top["reserve"] >= 1_000_000 and vol >= 250_000:
        level, label = "easy", "Easy to swap"
    elif top["reserve"] >= 100_000 and vol >= 25_000:
        level, label = "ok", "OK"
    else:
        level, label = "thin", "Thin: you may lose value converting"
    share = pay_usd / top["reserve"] * 100 if top["reserve"] else 100
    reason = (f"Biggest pool ({top['name']} on {top['dex']}) holds {money(top['reserve'])}; "
              f"{money(vol)} traded in the last 24h across {len(rows)} SOL/USDC/USDT pool{'s' if len(rows) != 1 else ''} on major DEXes.")
    return {"level": level, "label": label, "reason": reason, "top_pool": top, "vol24": vol,
            "pools": len(rows), "real_pools": len(real), "share_of_top_pool_pct": share}


async def market(c: httpx.AsyncClient, fiat: str):
    ids = ",".join(t["id"] for t in TOKENS)
    vs = "usd" if fiat == "usd" else f"usd,{fiat}"
    sp, at = await cg(c, "/simple/price", {"ids": ids, "vs_currencies": vs, "include_24hr_change": "true", "include_last_updated_at": "true"})
    mints = ",".join(t["mint"] for t in TOKENS)
    oc, oc_at = await cg(c, f"/onchain/simple/networks/solana/token_price/{mints}")
    ocp = (((oc or {}).get("data") or {}).get("attributes") or {}).get("token_prices") or {}
    pools = await asyncio.gather(*[cg(c, f"/onchain/networks/solana/tokens/{t['mint']}/pools", {"page": 1}, ttl=300) for t in TOKENS],
                                 return_exceptions=True)
    pools = [p if isinstance(p, tuple) else ({}, now_iso()) for p in pools]
    return sp, at, ocp, oc_at, pools


def round_amount(x: float, dec: int) -> str:
    """Round UP (the merchant is never short) to ~6 significant digits, never past the mint's decimals."""
    if x <= 0:
        return "0"
    places = min(dec, max(2, 6 - int(math.floor(math.log10(x))) - 1))
    q = Decimal(1).scaleb(-places)
    v = Decimal(repr(x)).quantize(q, rounding=ROUND_UP)
    s = format(v, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


async def build_quote(fiat: str, amount: float):
    async with httpx.AsyncClient(timeout=20) as c:
        sp, at, ocp, oc_at, pools = await market(c, fiat)
        decs = await asyncio.gather(*[decimals(c, t["mint"]) for t in TOKENS], return_exceptions=True)
    out = []
    for t, (pl, pl_at), dec in zip(TOKENS, pools, decs):
        row = sp.get(t["id"]) or {}
        pf, pu = row.get(fiat), row.get("usd")
        if not pf or not pu:
            continue
        dec = dec if isinstance(dec, int) else (9 if t.get("native") else 6)
        amt = round_amount(amount / pf, dec)
        pay_usd = amount / pf * pu
        onchain = float(ocp.get(t["mint"]) or 0) or None
        diff = (onchain / pu - 1) * 100 if onchain else None
        ch = row.get(f"{fiat}_24h_change") or row.get("usd_24h_change") or 0
        if t.get("stable"):
            move = "Stablecoin: worth about 1 US dollar, so the value stays steady."
        else:
            move = f"Price {'rose' if ch >= 0 else 'fell'} {abs(ch):.1f}% in the last 24h, so the amount can change. It's locked for 60 seconds."
        out.append({
            "symbol": t["symbol"], "name": t["name"], "mint": t["mint"], "native": bool(t.get("native")), "stable": bool(t.get("stable")),
            "decimals": dec, "amount": amt, "price_fiat": pf, "price_usd": pu, "change24h": ch, "pay_usd": pay_usd,
            "onchain_usd": onchain, "onchain_diff_pct": diff, "move_note": move,
            "liquidity": liquidity((pl or {}).get("data") or [], pay_usd, t["mint"]), "pools_at": pl_at,
        })
    order = {"easy": 0, "ok": 1, "thin": 2}
    out.sort(key=lambda r: (not r["stable"], order[r["liquidity"]["level"]]))
    return {"fiat": fiat, "fiat_name": FIATS[fiat][0], "symbol": FIATS[fiat][1], "amount": amount, "tokens": out,
            "prices_at": at, "onchain_at": oc_at, "quoted_at": now_iso(), "lock_seconds": 60,
            "endpoints": ["/simple/price", "/onchain/simple/networks/solana/token_price/{mints}", "/onchain/networks/solana/tokens/{mint}/pools"]}


@app.get("/api/quote")
async def quote_ep(fiat: str = Query("eur"), amount: float = Query(..., gt=0, lt=1e9)):
    fiat = fiat.lower()
    if fiat not in FIATS:
        return JSONResponse({"error": "Unsupported currency"}, 400)
    if not KEY:
        return JSONResponse({"error": "Prices are not configured on this server yet (missing COINGECKO_API_KEY)."}, 503)
    try:
        return await build_quote(fiat, amount)
    except UpstreamError as e:
        return JSONResponse({"error": f"Price service unavailable (CoinGecko status {e.status}). Try again in a moment."}, 502)


@app.get("/api/pay")
async def pay_ep(recipient: str, token: str, fiat: str = "eur", amount: float = Query(..., gt=0, lt=1e9), shop: str = "My shop",
                 reference: str | None = None):
    if not valid_pubkey(recipient):
        return JSONResponse({"error": "That doesn't look like a Solana wallet address."}, 400)
    t = BY_SYM.get(token.upper())
    if not t or fiat.lower() not in FIATS:
        return JSONResponse({"error": "Unknown token or currency"}, 400)
    try:
        q = await build_quote(fiat.lower(), amount)
    except UpstreamError as e:
        return JSONResponse({"error": f"Price service unavailable (CoinGecko status {e.status})."}, 502)
    row = next((r for r in q["tokens"] if r["symbol"] == t["symbol"]), None)
    if not row:
        return JSONResponse({"error": "No price for that token right now"}, 502)
    # a fresh random public key per checkout; reused when the 60s price lock refreshes the amount
    reference = reference if reference and valid_pubkey(reference) else b58encode(secrets.token_bytes(32))
    shop = (shop or "My shop").strip()[:40]
    sym = FIATS[fiat.lower()][1]
    msg = f"{sym}{amount:,.2f} paid in {t['symbol']}"
    url = f"solana:{recipient}?amount={row['amount']}"
    if not t.get("native"):
        url += f"&spl-token={t['mint']}"
    url += f"&reference={reference}&label={quote(shop)}&message={quote(msg)}"
    qr = segno.make(url, error="m").svg_inline(scale=6, border=2, dark="#0b0f14", light="#ffffff")
    return {"url": url, "qr_svg": qr, "reference": reference, "recipient": recipient, "token": row, "fiat": q["fiat"],
            "fiat_symbol": sym, "fiat_amount": amount, "quoted_at": q["quoted_at"], "prices_at": q["prices_at"], "lock_seconds": 60}


def _received(tx: dict, recipient: str, t: dict) -> float:
    meta = tx.get("meta") or {}
    if t.get("native"):
        keys = [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
        if recipient not in keys:
            return 0.0
        i = keys.index(recipient)
        return (meta["postBalances"][i] - meta["preBalances"][i]) / 1e9
    def tot(rows):
        return sum(float(r["uiTokenAmount"]["uiAmountString"] or 0) for r in rows or [] if r.get("owner") == recipient and r.get("mint") == t["mint"])
    return tot(meta.get("postTokenBalances")) - tot(meta.get("preTokenBalances"))


@app.get("/api/status")
async def status_ep(reference: str, recipient: str, token: str, amount: str):
    if not (valid_pubkey(reference) and valid_pubkey(recipient)) or token.upper() not in BY_SYM:
        return JSONResponse({"error": "bad request"}, 400)
    t = BY_SYM[token.upper()]
    async with httpx.AsyncClient(timeout=15) as c:
        try:
            sigs = await rpc(c, "getSignaturesForAddress", [reference, {"limit": 5, "commitment": "confirmed"}])
        except RuntimeError:
            return {"status": "waiting", "checked_at": now_iso(), "note": "RPC busy, retrying"}
        sigs = [s for s in sigs or [] if not s.get("err")]
        if not sigs:
            return {"status": "waiting", "checked_at": now_iso()}
        sig = sigs[-1]["signature"]
        try:
            tx = await rpc(c, "getTransaction", [sig, {"encoding": "jsonParsed", "commitment": "confirmed", "maxSupportedTransactionVersion": 0}])
            got = _received(tx, recipient, t) if tx else 0.0
        except Exception:  # noqa: BLE001
            got = None
    want = float(amount)
    ok = got is not None and got + 1e-12 >= want * 0.999
    return {"status": "paid" if ok else "found", "signature": sig, "received": got, "expected": want, "verified": ok,
            "solscan": f"https://solscan.io/tx/{sig}", "checked_at": now_iso()}


@app.get("/api/meta")
async def meta_ep():
    return {"fiats": [{"code": k, "name": v[0], "symbol": v[1]} for k, v in FIATS.items()],
            "tokens": [{"symbol": t["symbol"], "name": t["name"]} for t in TOKENS]}


@app.get("/api/health")
async def health(check: int = 0):
    out = {"ok": True, "key_configured": bool(KEY)}
    if check and KEY:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get(API + "/ping", headers={"x-cg-pro-api-key": KEY})
        err = {}
        try:
            err = r.json().get("status") or {}
        except Exception:  # noqa: BLE001
            pass
        out["upstream"] = {"status": r.status_code, "error_code": err.get("error_code")}
    return out


@app.get("/")
async def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
