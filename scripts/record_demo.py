"""Record the demo video -> media/pay-me-in-any-token-demo.mp4 (1920x1080, H.264 yuv420p, 30 fps, no audio).
Chrome DevTools screencast frames with real timestamps; ffmpeg builds the video. Writes media/src/scenes.json with the
text that was on screen (amounts, labels, reasons, timestamps) so the post and submission numbers match the video.
usage: python scripts/record_demo.py [base_url]
"""
import asyncio, base64, json, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "https://pay-me-in-any-token.vercel.app"
LIVE = "pay-me-in-any-token.vercel.app"
REPO = "github.com/flokiweb3/pay-me-in-any-token"
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "media" / "raw"; SRC = ROOT / "media" / "src"
RAW.mkdir(parents=True, exist_ok=True); SRC.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "media" / "pay-me-in-any-token-demo.mp4"
ZOOM = "1.12"
PACE = 1150

CURSOR_JS = """
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('__cur')) return;
  const c = document.createElement('div'); c.id='__cur';
  Object.assign(c.style,{position:'fixed',left:'0',top:'0',width:'22px',height:'22px',margin:'-11px 0 0 -11px',
    borderRadius:'50%',border:'2px solid rgba(233,238,245,.9)',background:'rgba(56,217,245,.22)',
    boxShadow:'0 0 0 6px rgba(56,217,245,.08)',pointerEvents:'none',zIndex:99999,opacity:'0'});
  document.documentElement.appendChild(c);
  addEventListener('mousemove', e => { c.style.opacity='1'; c.style.transform='translate('+e.clientX+'px,'+e.clientY+'px)'; }, true);
});
"""
CARD_JS = """
([html, show]) => {
  let o = document.getElementById('__card');
  if (!o) { o = document.createElement('div'); o.id='__card';
    Object.assign(o.style,{position:'fixed',inset:'0',zIndex:99998,display:'flex',alignItems:'center',justifyContent:'center',
      background:'radial-gradient(900px 500px at 70% 10%,rgba(20,241,149,.14),transparent 60%),#07090cf7',transition:'opacity .6s',opacity:'0',
      fontFamily:'Inter,system-ui',color:'#e9eef5',textAlign:'center'});
    document.documentElement.appendChild(o); }
  if (html !== null) o.innerHTML = html;
  o.style.pointerEvents = show ? 'auto' : 'none';
  requestAnimationFrame(() => o.style.opacity = show ? '1' : '0');
}
"""
SCROLL_JS = """
async ([sel, offset, ms]) => {
  const el = typeof sel === 'number' ? null : document.querySelector(sel);
  const z = parseFloat(getComputedStyle(document.body).zoom || '1') || 1;
  const start = scrollY;
  let target = el ? (start + el.getBoundingClientRect().top * 1 - offset) : sel;
  target = Math.max(0, Math.min(target, document.documentElement.scrollHeight - innerHeight));
  const t0 = performance.now();
  const ease = t => t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2;
  await new Promise(res => { const step = now => { const t = Math.min(1,(now-t0)/ms);
    scrollTo(0, start + (target-start)*ease(t)); t < 1 ? requestAnimationFrame(step) : res(); }; requestAnimationFrame(step); });
}
"""
HIDE = "html{scrollbar-width:none}::-webkit-scrollbar{display:none}"
SCENES = {}

def card(title, sub="", foot=""):
    return ('<div style="max-width:1300px;padding:40px">'
            '<div style="font-family:JetBrains Mono,monospace;letter-spacing:.14em;color:#14f195;font-size:22px;margin-bottom:26px">PAY ME IN ANY TOKEN</div>'
            f'<div style="font-size:64px;font-weight:800;line-height:1.12;letter-spacing:-.02em">{title}</div>'
            f'<div style="font-size:28px;color:#9fabbb;margin-top:28px;line-height:1.5">{sub}</div>'
            f'<div style="font-family:JetBrains Mono,monospace;font-size:24px;color:#14f195;margin-top:40px;line-height:1.7">{foot}</div></div>')

async def rect(page, sel, nth=0):
    return await page.evaluate("""([s,n]) => { const e=document.querySelectorAll(s)[n]; if(!e) return null;
      e.scrollIntoViewIfNeeded && 0; const r=e.getBoundingClientRect(); const z=parseFloat(getComputedStyle(document.body).zoom||'1')||1;
      return [r.left,r.top,r.width,r.height]; }""", [sel, nth])

async def hover(page, sel, nth=0, steps=30, fx=.5, fy=.5):
    r = await rect(page, sel, nth)
    if r: await page.mouse.move(r[0] + r[2]*fx, r[1] + r[3]*fy, steps=steps)
    return r

async def click(page, sel, nth=0, steps=28):
    await hover(page, sel, nth, steps); await page.wait_for_timeout(260)
    await page.mouse.down(); await page.wait_for_timeout(70); await page.mouse.up()

async def scroll(page, sel, offset=110, ms=1200):
    await page.evaluate(SCROLL_JS, [sel, offset, ms])

async def snap(page, label):
    SCENES[label] = await page.evaluate("""() => { const T = e => (e && e.innerText || '').replace(/\\s+/g,' ').trim();
      return {at_utc: new Date().toISOString(), meta: T(document.querySelector('#list-meta')),
              tokens: [...document.querySelectorAll('.tok')].map(T), checkout: T(document.querySelector('#co')),
              url: (document.querySelector('#open')||{}).href || ''}; }""")
    (SRC / "scenes.json").write_text(json.dumps(SCENES, indent=1))

CAP_JS = """
(t) => {
  let o = document.getElementById('__cap');
  if (!o) { o = document.createElement('div'); o.id='__cap';
    Object.assign(o.style,{position:'fixed',left:'50%',bottom:'34px',transform:'translateX(-50%)',zIndex:99997,maxWidth:'1500px',
      padding:'16px 30px',borderRadius:'16px',background:'rgba(7,9,12,.92)',border:'1px solid rgba(20,241,149,.45)',
      boxShadow:'0 10px 40px rgba(0,0,0,.5)',font:'600 27px/1.4 Inter,system-ui',color:'#eef2f7',textAlign:'center',
      transition:'opacity .45s',opacity:'0',pointerEvents:'none'});
    document.documentElement.appendChild(o); }
  if (!t) { o.style.opacity = '0'; return; }
  o.innerHTML = t; requestAnimationFrame(() => o.style.opacity = '1');
}
"""

SCALE = float(__import__("os").environ.get("WAIT_SCALE", "0.85"))

async def cap(page, text, wait=0):
    await page.evaluate(CAP_JS, text)
    if wait: await page.wait_for_timeout(int(wait * SCALE))

class Rec:
    def __init__(self, page): self.page = page
    async def start(self):
        self.frames = []
        self.cdp = await self.page.context.new_cdp_session(self.page)
        def on(p):
            self.frames.append((p["metadata"]["timestamp"], p["data"]))
            asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]}))
        self.cdp.on("Page.screencastFrame", on)
        self.t0 = time.time()
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 95, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    async def stop(self):
        t1 = time.time()
        await self.cdp.send("Page.stopScreencast"); await asyncio.sleep(0.2)
        d = RAW / "demo"; d.mkdir(exist_ok=True)
        for f in d.glob("*.jpg"): f.unlink()
        fr = sorted(self.frames); lines = ["ffconcat version 1.0"]
        for i, (ts, data) in enumerate(fr):
            p = d / f"{i:05d}.jpg"; p.write_bytes(base64.b64decode(data))
            nxt = fr[i + 1][0] if i + 1 < len(fr) else t1
            start = max(ts, self.t0) if i == 0 else ts
            lines += [f"file '{p.name}'", f"duration {max(0.001, nxt - start):.4f}"]
        lines.append(f"file '{(len(fr)-1):05d}.jpg'")
        (d / "list.ffconcat").write_text("\n".join(lines) + "\n")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(d / "list.ffconcat"),
                        "-vf", "fps=30,scale=1920:1080:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                        "-an", "-movflags", "+faststart", "-t", f"{t1 - self.t0:.3f}", str(OUT)], check=True)
        print(f"{len(fr)} frames over {t1 - self.t0:.1f}s -> {OUT}", flush=True)

async def tok(page, sym, text, wait=4200, open_only=True):
    sel = f".tok[data-s={sym}]"
    await scroll(page, sel, 330, 700)
    await hover(page, sel, 0, steps=26, fx=.3, fy=.3)
    await page.evaluate("s => document.querySelectorAll('.tok').forEach(e => e.classList.toggle('open', e.dataset.s === s))", sym)
    await cap(page, text, wait)

async def quote(page, code, price, label):
    await scroll(page, 0, 0, 700)
    await click(page, f"#cur button[data-code={code}]", steps=26); await page.wait_for_timeout(500)
    await click(page, "#price", steps=20); await page.keyboard.press("Control+A")
    await page.keyboard.type(price, delay=110); await page.wait_for_timeout(500)
    await click(page, "#go", steps=24)
    await page.wait_for_function("t => document.querySelector('#list-meta').innerText.includes(t)", arg=label, timeout=60000)
    await page.wait_for_timeout(700)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await ctx.add_init_script(CURSOR_JS)
        page = await ctx.new_page(); r = Rec(page)
        await page.goto(BASE + "/")
        for q in ("eur&amount=12", "ngn&amount=18000", "php&amount=750"):   # warm the server cache
            await page.evaluate("q => fetch('/api/quote?fiat='+q).then(r=>r.json())", q)
        await page.add_style_tag(content=HIDE + "body{zoom:" + ZOOM + "}")
        await page.mouse.move(1700, 900); await page.wait_for_timeout(500)
        await page.evaluate(CARD_JS, [card("A small shop wants to accept crypto.<br>Without the exchange-rate math.",
            "They price in euros, naira or pesos. Customers hold SOL, USDC or BONK.<br>How much is a €12 coffee in BONK? Can you even cash it out? Did the money arrive?",
            "One screen: your price in your money → the exact token amount → a Solana Pay QR → Paid ✓"), True])
        await page.wait_for_timeout(600)
        await r.start()
        await page.wait_for_timeout(7000)
        await page.evaluate(CARD_JS, [None, False]); await page.wait_for_timeout(800)
        # 1. overview
        await cap(page, "Three steps, one screen: <b style='color:#14f195'>your price</b> → <b style='color:#14f195'>what the customer can pay with</b> → <b style='color:#14f195'>scan to pay</b>")
        await hover(page, "#setup .step", 0, steps=24); await page.wait_for_timeout(800)
        await hover(page, "#list .step", 0, steps=24); await page.wait_for_timeout(800)
        await hover(page, "#checkout .step", 0, steps=24); await page.wait_for_timeout(1000)
        await hover(page, ".cg", 0, steps=30); await cap(page, "Live prices come from the <b style='color:#14f195'>CoinGecko API</b>", 2600)
        # 2. wallet
        await cap(page, "The shop pastes its Solana wallet address. It's public, like a bank account number.")
        await hover(page, "#wallet", 0, steps=22); await page.wait_for_timeout(800)
        await click(page, "#demo", steps=20); await page.wait_for_timeout(600)
        await hover(page, "#wallet-hint", 0, steps=20, fx=.3)
        await cap(page, "The app checks it's a real Solana address before it makes any QR code. (This one is a throwaway demo address.)", 4200)
        # 3. EUR
        await cap(page, "Now the price, in the shop's own money: <b style='color:#14f195'>€12</b>")
        await quote(page, "eur", "12", "€12")
        await snap(page, "eur_12")
        await cap(page, "Every token the customer could pay with, with the exact amount for €12, from live CoinGecko prices.", 3800)
        await hover(page, "#list-meta", 0, steps=24, fx=.4)
        await cap(page, "Each one also gets a plain label: <b style='color:#14f195'>Easy to swap</b>, <b style='color:#ffc542'>OK</b>, or <b style='color:#ff6b6b'>Thin</b>, so the shop knows what it can turn back into cash. Prices are cross-checked with the onchain Solana price.", 5000)
        await tok(page, "USDC", "<b>USDC</b> is a stablecoin worth about $1. The amount barely moves, and its main SOL/USDC pool on Orca is deep.", 5200)
        await tok(page, "SOL", "<b>SOL</b>: biggest pool SOL/USDC on Orca with millions in reserve and tens of millions traded today → <b style='color:#14f195'>Easy to swap</b>", 5400)
        await tok(page, "JUP", "<b>JUP</b>: its biggest SOL pool on Meteora holds over $1M and trades over $1M a day → still <b style='color:#14f195'>Easy to swap</b>", 5000)
        await tok(page, "BONK", "<b>BONK</b>: its biggest pool, Bonk/SOL on Orca, holds about $180K → <b style='color:#ffc542'>OK</b>. Fine for a coffee, but less room to cash out big amounts.", 5800)
        await tok(page, "WIF", "<b>WIF</b> has a deep pool but less trading today → <b style='color:#ffc542'>OK</b>. Volatile tokens also show today's price move.", 5000)
        await hover(page, ".tok[data-s=WIF] .why", 0, steps=20, fx=.4)
        await cap(page, "Spam pools are filtered out: only SOL, USDC or USDT pairs on major DEXes count, and fake pools with huge reserves but no trading are dropped.", 4800)
        # 4. NGN, PHP
        await cap(page, "Same shop in Lagos? Switch to <b style='color:#14f195'>Nigerian naira</b>: ₦18,000")
        await quote(page, "ngn", "18000", "₦18,000")
        await snap(page, "ngn_18000")
        await scroll(page, "#list", 140, 700)
        await hover(page, ".tok[data-s=SOL] .amt", 0, steps=26)
        await cap(page, "Amounts update instantly, straight from CoinGecko's naira prices. No calculator.", 4200)
        await hover(page, ".tok[data-s=BONK] .amt", 0, steps=20); await page.wait_for_timeout(1000)
        await cap(page, "Or Manila, in <b style='color:#14f195'>Philippine pesos</b>: ₱750")
        await quote(page, "php", "750", "₱750")
        await snap(page, "php_750")
        await scroll(page, "#list", 140, 700)
        await hover(page, ".tok[data-s=USDC] .amt", 0, steps=26)
        await cap(page, "Works for EUR, USD, GBP, NGN, PHP, INR, PKR, MYR, CAD and AUD.", 4000)
        # 5. back to EUR, checkout with SOL
        await cap(page, "Back to the €12 coffee. The customer wants to pay in <b style='color:#9945ff'>SOL</b>.")
        await quote(page, "eur", "12", "€12")
        await scroll(page, ".tok[data-s=SOL]", 330, 700)
        await click(page, ".tok[data-s=SOL]", steps=26)
        await page.wait_for_selector("#co:not(.hidden)", timeout=30000); await page.wait_for_timeout(900)
        await snap(page, "checkout_sol")
        await scroll(page, 0, 0, 700)
        await hover(page, "#co-amount", 0, steps=26)
        await cap(page, "A <b style='color:#14f195'>Solana Pay</b> request for exactly that amount of SOL, paid straight to the shop's wallet.", 4600)
        await hover(page, "#qr", 0, steps=26)
        await cap(page, "The customer scans this QR with any Solana wallet: Phantom, Solflare, Backpack…", 4400)
        await hover(page, "#open", 0, steps=26)
        url = await page.evaluate("() => document.querySelector('#open').href")
        short = url.split("&reference=")[0]
        await cap(page, "Or taps <b>Open in wallet</b> on the same phone.<br><span style='font:500 19px JetBrains Mono,monospace;color:#9fabbb'>" + short + "&amp;reference=…</span>", 5600)
        # 6. BONK
        await cap(page, "Changes their mind and wants to pay in <b style='color:#f7a531'>BONK</b> instead…")
        await scroll(page, ".tok[data-s=BONK]", 330, 700)
        await click(page, ".tok[data-s=BONK]", steps=26)
        await page.wait_for_function("() => document.querySelector('#co-amount').innerText.includes('BONK')", timeout=30000)
        await page.wait_for_timeout(900)
        await snap(page, "checkout_bonk")
        await scroll(page, 0, 0, 700)
        await hover(page, "#co-fiat", 0, steps=26)
        await cap(page, "New QR, new amount, and the label changes: BONK is <b style='color:#ffc542'>OK</b> rather than <b style='color:#14f195'>Easy to swap</b>.", 5000)
        await hover(page, ".lock", 0, steps=26)
        await cap(page, "Crypto prices move, so the amount is <b style='color:#14f195'>locked for 60 seconds</b>, then refreshes by itself.", 5000)
        await hover(page, "#status", 0, steps=26)
        await cap(page, "Meanwhile the app is <b>waiting for payment</b>: every few seconds it asks the Solana network about this checkout's one-time reference key.", 5600)
        await hover(page, "#co-ref", 0, steps=20, fx=.4)
        await cap(page, "When a payment with that reference lands, it checks the amount that reached the shop's wallet and shows <b style='color:#14f195'>Paid ✓</b> with a Solscan link.", 5400)
        # 7. how it works while the lock runs down; pace it so we're back at the checkout ~9s before the refresh
        ref0 = await page.evaluate("() => window.__pm.state.refreshes")
        left = await page.evaluate("() => window.__pm.state.lock")
        per = max(3600, int((left - 10) * 1000 / 4))
        await scroll(page, ".how", 300, 1300)
        await hover(page, ".how li", 0, steps=26, fx=.3)
        await cap(page, "How it works: 1. <b style='color:#14f195'>CoinGecko API</b> prices turn the shop's price into each token, double-checked against the onchain price.", 0); await page.wait_for_timeout(per)
        await hover(page, ".how li", 1, steps=24, fx=.3)
        await cap(page, "2. CoinGecko's onchain pool data (reserves and 24h volume) drives the <b>Easy to swap / OK / Thin</b> labels.", 0); await page.wait_for_timeout(per)
        await hover(page, ".how li", 2, steps=24, fx=.3)
        await cap(page, "3. A standard <b style='color:#9945ff'>Solana Pay</b> request. Token decimals are read onchain, and amounts round up so the shop is never short.", 0); await page.wait_for_timeout(per)
        await hover(page, ".how li", 3, steps=24, fx=.3)
        await cap(page, "4. Payment detection over Solana RPC: <span style='font-family:JetBrains Mono,monospace;font-size:22px'>getSignaturesForAddress(reference)</span> → <span style='font-family:JetBrains Mono,monospace;font-size:22px'>getTransaction</span>", 0); await page.wait_for_timeout(per)
        await scroll(page, 0, 0, 1100)
        await hover(page, ".lock", 0, steps=24)
        await cap(page, "Back at the checkout, the price lock is running down…")
        await page.wait_for_function("n => window.__pm.state.refreshes > n && window.__pm.state.lock >= 57", arg=ref0, timeout=70000, polling=200)
        await page.wait_for_timeout(1200)
        await snap(page, "checkout_bonk_refreshed")
        await cap(page, "…and it refreshes: a fresh live price, the same QR reference, another 60 seconds.<br>(No real payment is sent in this demo, so it stays on <b>Waiting for payment…</b>)", 6400)
        await cap(page, None)
        await page.evaluate(CARD_JS, [card("Pay Me in Any Token",
            "Price in your own money · exact amounts in 9 Solana tokens · plain “easy to swap?” labels · Solana Pay QR · Paid ✓ detection",
            "Live: " + LIVE + "<br>Code: " + REPO + "<br><span style='color:#6f7c8e;font-size:19px'>Prices by CoinGecko API · Solana Pay · Not financial advice</span>"), True])
        await page.wait_for_timeout(6500)
        await r.stop()
        await b.close()

asyncio.run(main())
