# Pay Me in Any Token

**Set your price in your own money. Your customer pays in crypto. No exchange-rate math.**

A one-screen crypto checkout for small shops, built on **CoinGecko API** prices and **Solana Pay**.

- **Live app:** https://pay-me-in-any-token.vercel.app
- **Demo video:** _coming soon (YouTube link)_
- Built for the **Superteam × CoinGecko Long Tail hackathon**, Consumer Apps track. Built during the hackathon, starting Dec 14, 2026.

![Price entry in Nigerian naira](docs/screenshots/01-price-entry.png)

## The problem

A café in Lagos, a stall in Manila or a barber in Vienna wants to accept crypto. But they think in naira, pesos or euros, not in SOL or BONK. Today they have to look up a price, do the math, guess whether a token is easy to turn back into cash, and then check their wallet by hand to see if the money arrived.

## What it does

1. **Type your price** in your own currency: EUR, USD, GBP, NGN, PHP, INR, PKR, MYR, CAD or AUD.
2. **See every way the customer can pay.** USDC, USDT, SOL, JUP, BONK, WIF, POPCAT, MEW and PYTH, each with the exact token amount.
3. **Know which tokens are easy to cash out.** Each token gets a plain label from its real Solana trading pools:
   - **Easy to swap**: biggest SOL/USDC/USDT pool holds $1M+ and $250K+ traded in 24h.
   - **OK**: biggest pool holds $100K+ and $25K+ traded in 24h.
   - **Thin: you may lose value converting**: anything below that.
   Tap a token to read the one-line reason (pool, DEX, reserve, 24h volume), how much the price moved today, and how close the onchain price is.
4. **Show the QR code.** Picking a token builds a standard **Solana Pay** request (QR + "Open in wallet" link) any Solana wallet can scan. The price is locked for 60 seconds, then refreshes automatically.
5. **See "Paid ✓".** The app watches the Solana network for that checkout's one-time reference key and checks how much landed in your wallet, with a Solscan link.

![Token list with amounts and liquidity labels](docs/screenshots/02-token-list.png)

![Solana Pay QR checkout](docs/screenshots/03-qr-checkout.png)

## How CoinGecko API is used

All calls go through the FastAPI backend with the Pro key kept server-side (never sent to the browser), with short caching.

| Endpoint | Used for |
|---|---|
| `/simple/price?ids=…&vs_currencies=usd,<fiat>&include_24hr_change=true` | The token amount for the merchant's price in their own currency, plus the 24h move shown as "price may move" |
| `/onchain/simple/networks/solana/token_price/{mints}` | Cross-checks each token against its onchain Solana price ("Onchain Solana price agrees within 0.18%") |
| `/onchain/networks/solana/tokens/{mint}/pools` | The "Easy to swap / OK / Thin" label: biggest SOL/USDC/USDT pool on a major DEX, its reserve and 24h volume |
| `/simple/supported_vs_currencies` | Checked when choosing the fiat list (NGN, PHP, INR, PKR, MYR are supported) |

Spam filter for pools: only pools that pair the token with SOL, USDC or USDT count, pools whose reserve is more than 1000× their 24h volume are dropped (spoofed or dead pools can report billions), and pools on well-known DEXes (Orca, Raydium, Meteora, PumpSwap, Phoenix, Lifinity) are preferred.

## How Solana is used

- **Solana Pay transfer requests**: `solana:<merchant>?amount=<amt>&spl-token=<mint>&reference=<one-time key>&label=<shop>&message=<price>` (no `spl-token` for SOL). Rendered as a QR code and an "Open in wallet" deep link.
- **Onchain decimals**: each mint's decimals are read from Solana RPC (`getAccountInfo`, jsonParsed) so amounts never have more decimals than the token allows. Amounts are rounded **up**, so the merchant is never short.
- **Payment detection**: the browser polls `/api/status`; the server calls `getSignaturesForAddress(reference)` on public Solana RPC, then `getTransaction` (jsonParsed) and checks the merchant's SOL balance change or SPL token balance change for that mint. Only then does it show **Paid ✓** with a Solscan link. If a signature is found but the amount is short, it says "Payment seen onchain, checking the amount…".
- **Wallet address check**: base58 decode to exactly 32 bytes before any QR is made.

## Run locally

```bash
cp .env.example .env        # add your own CoinGecko Pro API key
uv venv && uv pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
# open http://127.0.0.1:8000
```

Environment variables:

- `COINGECKO_API_KEY` (required): CoinGecko Pro API key.
- `SOLANA_RPC_URLS` (optional): comma-separated RPC URLs. Defaults to public mainnet RPCs.

Health check: `/api/health?check=1` returns the upstream status code only (never the key).

## API

- `GET /api/quote?fiat=eur&amount=12`: token amounts, liquidity labels and reasons, timestamps.
- `GET /api/pay?recipient=<wallet>&token=SOL&fiat=eur&amount=12&shop=…`: Solana Pay URL, QR (SVG) and reference.
- `GET /api/status?reference=…&recipient=…&token=SOL&amount=…`: `waiting`, `found` or `paid`.

## Stack

FastAPI (Python) + a static HTML/CSS/JS front end on Vercel. QR codes by [segno](https://github.com/heuer/segno). No wallet connection needed for the merchant.

## Next steps

- Auto-convert each payment to USDC (Jupiter swap) so merchants hold a stable balance.
- Printable "pay here" stand with a fixed price, and a daily sales summary in the merchant's own currency.

## Notes

- The demo wallet in the app (`4LMc…5ybY`) is a throwaway address for testing. Don't send funds to it.
- Prices by CoinGecko API. Not financial advice. Crypto prices move.
