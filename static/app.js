(function(){
var $=function(id){return document.getElementById(id)};
var DEMO="4LMc5pYPHk2PTYQNg1vUhkE84U9Ft8RDEL28tWk45ybY";
var B58=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
var COLORS={USDC:"#2775ca",USDT:"#26a17b",SOL:"#9945ff",JUP:"#c7f284",BONK:"#f7a531",WIF:"#c9a27e",POPCAT:"#f2d29b",MEW:"#e8b48c",PYTH:"#7a5af8"};
var state={fiat:"eur",sym:"€",quote:null,sel:null,pay:null,lock:0,timer:null,poll:null,refreshes:0};
var fiats=[["eur","€","EUR"],["usd","$","USD"],["gbp","£","GBP"],["ngn","₦","NGN"],["php","₱","PHP"],["inr","₹","INR"],["pkr","Rs","PKR"],["myr","RM","MYR"],["cad","C$","CAD"],["aud","A$","AUD"]];
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
function fmtAmt(a){var p=String(a).split(".");p[0]=p[0].replace(/\B(?=(\d{3})+(?!\d))/g,",");return p.join(".")}
function fmtFiat(sym,v){return sym+Number(v).toLocaleString("en-US",{minimumFractionDigits:v%1?2:0,maximumFractionDigits:2})}
function utc(iso){return iso?iso.slice(11,16)+" UTC":""}
var cur=$("cur");
fiats.forEach(function(f){var b=document.createElement("button");b.type="button";b.textContent=f[1]+" "+f[2];b.dataset.code=f[0];b.dataset.sym=f[1];
  b.onclick=function(){setFiat(f[0],f[1])};cur.appendChild(b)});
function setFiat(code,sym){state.fiat=code;state.sym=sym;$("sym").textContent=sym;
  [].forEach.call(cur.children,function(b){b.classList.toggle("on",b.dataset.code===code)});}
setFiat("eur","€");
function checkWallet(){var w=$("wallet").value.trim(),h=$("wallet-hint");
  if(!w){h.className="hint";h.textContent="This is public, like a bank account number. Never share your secret phrase.";return false}
  if(!B58.test(w)){h.className="hint bad";h.textContent="That doesn't look like a Solana wallet address.";return false}
  h.className="hint good";h.textContent=(w===DEMO?"Demo address (for testing only). ":"")+"Looks like a valid Solana address ✓";return true}
$("wallet").addEventListener("input",checkWallet);
$("demo").onclick=function(){$("wallet").value=DEMO;checkWallet()};
function price(){return parseFloat(String($("price").value).replace(/,/g,""))}
async function getQuote(){
  $("err").textContent="";var p=price();
  if(!(p>0)){$("err").textContent="Type a price first.";return}
  if(!checkWallet()){$("err").textContent="Add your Solana wallet address (or tap Use demo).";return}
  $("go").textContent="Getting live prices…";
  try{var r=await fetch("/api/quote?fiat="+state.fiat+"&amount="+p);var d=await r.json();
    if(!r.ok)throw new Error(d.error||"Something went wrong");state.quote=d;renderList();
  }catch(e){$("err").textContent=e.message}
  $("go").textContent="Show payment options";
}
$("go").onclick=getQuote;$("price").addEventListener("keydown",function(e){if(e.key==="Enter")getQuote()});
function badge(l){return '<span class="badge b-'+l.level+'">'+esc(l.label)+'</span>'}
function renderList(){var d=state.quote;
  $("list-meta").innerHTML="For <b>"+esc(fmtFiat(d.symbol,d.amount))+"</b> ("+esc(d.fiat_name)+") · live prices "+utc(d.prices_at)+". Tap a token to see why.";
  $("tokens").innerHTML=d.tokens.map(function(t){
    return '<div class="tok'+(state.sel===t.symbol?" sel":"")+'" data-s="'+t.symbol+'">'+
      '<div class="ic" style="color:'+(COLORS[t.symbol]||"#fff")+'">'+t.symbol.slice(0,4)+'</div>'+
      '<div class="nm">'+t.symbol+'<small>'+esc(t.name)+'</small></div>'+
      '<div class="amt">'+fmtAmt(t.amount)+' <small class="muted">'+t.symbol+'</small></div>'+
      '<div class="sub">'+badge(t.liquidity)+'<span>'+(t.stable?"Stable · about $1":(t.change24h>=0?"▲ ":"▼ ")+Math.abs(t.change24h).toFixed(1)+"% today")+'</span></div>'+
      '<div class="why">'+esc(t.liquidity.reason)+'<br>'+esc(t.move_note)+
      (t.onchain_diff_pct!=null?'<br>Onchain Solana price agrees within '+Math.abs(t.onchain_diff_pct).toFixed(2)+'%.':'')+'</div></div>'}).join("");
  [].forEach.call(document.querySelectorAll(".tok"),function(el){el.onclick=function(){pick(el.dataset.s)}});
}
async function pick(sym,refresh){
  state.sel=sym;if(!refresh){state.pay=null;stopPoll()}
  [].forEach.call(document.querySelectorAll(".tok"),function(el){el.classList.toggle("sel",el.dataset.s===sym)});
  var p=price(),w=$("wallet").value.trim();
  var q="/api/pay?recipient="+encodeURIComponent(w)+"&token="+sym+"&fiat="+state.fiat+"&amount="+p+"&shop="+encodeURIComponent($("shop").value||"My shop");
  if(refresh&&state.pay)q+="&reference="+state.pay.reference;
  try{var r=await fetch(q);var d=await r.json();if(!r.ok)throw new Error(d.error||"Error");}
  catch(e){$("err").textContent=e.message;return}
  state.pay=d;
  $("co-empty").classList.add("hidden");$("co").classList.remove("hidden");
  $("co-amount").textContent=fmtAmt(d.token.amount)+" "+sym;
  $("co-fiat").textContent="= "+fmtFiat(d.fiat_symbol,d.fiat_amount)+" at "+utc(d.quoted_at)+" · "+d.token.liquidity.label;
  $("qr").innerHTML=d.qr_svg;$("open").href=d.url;
  $("co-ref").textContent="Solana Pay request · one-time reference "+d.reference.slice(0,6)+"…"+d.reference.slice(-4);
  if(refresh){$("co").classList.remove("flash");void $("co").offsetWidth;$("co").classList.add("flash")}
  else{setStatus("wait","Waiting for payment…")}
  startLock();if(!state.poll)startPoll();
}
function startLock(){clearInterval(state.timer);state.lock=60;tick();state.timer=setInterval(tick,1000)}
function tick(){$("lock-txt").textContent=state.lock>0?"Price locked for "+state.lock+"s":"Refreshing price…";
  $("bar").style.width=(state.lock/60*100)+"%";
  if(state.lock<=0){clearInterval(state.timer);if(state.sel)refreshAll();return}state.lock--}
async function refreshAll(){state.refreshes++;
  try{var r=await fetch("/api/quote?fiat="+state.fiat+"&amount="+price());var d=await r.json();if(r.ok){state.quote=d;renderList()}}catch(e){}
  pick(state.sel,true)}
function setStatus(k,t,link){var s=$("status");s.className="status "+k;
  s.innerHTML=(k==="wait"?'<span class="spin"></span>':"")+'<span id="status-txt">'+esc(t)+'</span>'+(link?' <a href="'+link+'" target="_blank" rel="noopener" style="color:inherit">View on Solscan ↗</a>':"")}
function stopPoll(){clearInterval(state.poll);state.poll=null}
function startPoll(){state.poll=setInterval(async function(){var p=state.pay;if(!p)return;
  try{var r=await fetch("/api/status?reference="+p.reference+"&recipient="+p.recipient+"&token="+p.token.symbol+"&amount="+p.token.amount);var d=await r.json();
    if(d.status==="paid"){stopPoll();clearInterval(state.timer);$("lock-txt").textContent="Payment received";setStatus("paid","Paid ✓ "+d.received+" "+p.token.symbol,d.solscan)}
    else if(d.status==="found"){setStatus("wait","Payment seen onchain, checking the amount…",d.solscan)}
    else{$("status-txt").textContent="Waiting for payment… (checked "+utc(d.checked_at)+")"}
  }catch(e){}},4000)}
window.__pm={pick:pick,setFiat:setFiat,getQuote:getQuote,state:state};
})();
