await (async function qaTradeNodeProgram(model,original,multi,unified,mixer){
 const fs=await import('node:fs/promises'),path=await import('node:path'),os=await import('node:os'),rl=await import('node:readline/promises'),m=model(),args=process.argv.slice(2),script=await fs.readFile(process.argv[1]),pin=await m.sha(script),dir=path.join(os.homedir(),'.cybra-trade-qa-v94');
 async function out(name,data){await fs.mkdir(dir,{recursive:true,mode:0o700});const st=await fs.lstat(dir);if(!st.isDirectory()||st.isSymbolicLink())throw Error('UNSAFE_DIR');await fs.chmod(dir,0o700);const f=path.join(dir,name);await fs.writeFile(f,JSON.stringify(data,null,2)+'\n',{flag:'wx',mode:0o600});return f;}
 async function readJson(p,limit=32768){const st=await fs.lstat(p);if(!st.isFile()||st.isSymbolicLink()||st.size>limit)throw Error('FILE_FORMAT');return JSON.parse(await fs.readFile(p,'utf8'));}
 async function hidden(prompt){if(!process.stdin.isTTY)throw Error('LOCAL_TTY_REQUIRED');const input=process.stdin;process.stdout.write(prompt);let s='';input.setRawMode(true);input.resume();try{return await new Promise((resolve,reject)=>{const on=b=>{for(const ch of b.toString()){if(ch==='\r'||ch==='\n'){input.off('data',on);return resolve(s);}if(ch==='\u0003'){input.off('data',on);return reject(Error('CANCELLED'));}if(ch==='\u007f')s=s.slice(0,-1);else if(s.length<512&&ch>=' ')s+=ch;}};input.on('data',on);});}finally{input.setRawMode(false);input.pause();process.stdout.write('\n');}}
 async function paper(pair='DOGEUSDT',ticks=180){if(!m.pairs.includes(pair))throw Error('PAIR');const bot=unified(original,multi,mixer,{mode:'core'}),p0={DOGEUSDT:.15,BTCUSDT:100000,ETHUSDT:3500,SOLUSDT:140},base=1798240000000;let halt=false;const sig=()=>{halt=true;};process.once('SIGINT',sig);process.once('SIGTERM',sig);try{for(let i=1;i<=ticks&&!halt;i++){const t=base+i*1000;if(i%20===1)await bot.checkpointFixture(1000+i,t,{mismatch:i%100===81});const p=p0[pair]*(1+.014*Math.sin(i/8)+.004*Math.sin(i*17));await bot.submit({symbol:pair,id:i,ts:t,a:p,b:i%23===0?p*1.1:p*(1+.0001*Math.sin(i)),volume:i%8<4?90000:310000});}const z=bot.stop();if(!z.stopped||z.rows.some(r=>r.paper.open!==null||r.paper.opened!==r.paper.closed)||Math.abs(z.combined_cash-(40000+z.trader_net))>1e-6)throw Error('RECONCILIATION');return {pair,scope:'SYNTHETIC_FIXTURE',cash:z.combined_cash,pnl:z.combined_clean_pnl,pool:z.combined_pool,seen:z.seen,halt,full_legacy_bot_executed:false,live_order:false,financial_posting:false};}finally{process.off('SIGINT',sig);process.off('SIGTERM',sig);}}
 async function selfTest(){const p=await paper(),q=await paper();if(JSON.stringify(p)!==JSON.stringify(q)||p.seen<1)throw Error('PAPER_RETEST');const v={venue:'binance',pair:'DOGEUSDT',apiKey:'fixture',apiSecret:'fixture',token:'',passphrase:''},pw='fixture-only-password-94',e=await m.seal(v,pw);if(JSON.stringify(await m.open(e,pw))!==JSON.stringify(v))throw Error('VAULT');const r=await m.receipt('environment','PASS','NODE_SELF_TEST',pin);if(await m.verify(r)!=='GREEN')throw Error('RECEIPT');return {result:'PASS',node:process.versions.node,script_sha256:pin,paper:p,receipt:r};}
 async function link(p){const c=await readJson(p);if(!m.validChallenge(c,pin))throw Error('CHALLENGE_EXPIRED_OR_SOURCE_MISMATCH');await selfTest();if(!m.validChallenge(c,pin))throw Error('CHALLENGE_EXPIRED');const r=await m.receipt('link','REVIEW','NODE_LOCAL_SELF_TEST',c.nonce+':'+pin.slice(0,32));const file=await out('link-'+c.nonce+'.json',r);console.log(JSON.stringify(r));console.log('Receipt: '+file);}
 async function setup(p){const x=await readJson(p),pw=await hidden('Пароль TEST vault (не показується): '),v=await m.open(x,pw);console.log(JSON.stringify(m.profileStatus(v)));console.log('Encrypted file: '+await out('vault-'+crypto.randomUUID()+'.json',x));}
 const major=Number(process.versions.node.split('.')[0]);if(major<22)throw Error('NODE_22_OR_NEWER_REQUIRED');
 if(args[0]==='--self-test'&&args.length===1){console.log(JSON.stringify(await selfTest()));return;}
 if(args[0]==='--link'&&args.length===2){await link(args[1]);return;}
 if(args[0]==='--import-vault'&&args.length===2){await setup(args[1]);return;}
 if(args[0]==='--paper'&&args.length===2){const p=await paper(args[1]);const r=await m.receipt('paper','PASS','PAPER_TEST_RECONCILED',await m.sha(JSON.stringify(p)));console.log(JSON.stringify({p,r}));console.log('Receipt: '+await out('paper-'+crypto.randomUUID()+'.json',{p,r}));return;}
 if(args.length!==0)throw Error('ONLY_TEST_COMMANDS');
 console.log('CYBRA V1 · Trading Node QA · MAIN BLOCKED\n1 Self-test  2 Import encrypted vault  3 Link challenge  4 PAPER  0 Exit');
 const term=rl.createInterface({input:process.stdin,output:process.stdout});const choice=await term.question('> ');let value='';if(['2','3','4'].includes(choice))value=await term.question(choice==='4'?'Pair DOGEUSDT/BTCUSDT/ETHUSDT/SOLUSDT: ':'JSON file path: ');term.close();
 if(choice==='1')console.log(JSON.stringify(await selfTest()));else if(choice==='2')await setup(value);else if(choice==='3')await link(value);else if(choice==='4'){const p=await paper(value);const r=await m.receipt('paper','PASS','PAPER_TEST_RECONCILED',await m.sha(JSON.stringify(p)));console.log(JSON.stringify({p,r}));console.log(await out('paper-'+crypto.randomUUID()+'.json',{p,r}));}else if(choice!=='0')throw Error('MENU');
})(function qaTradingLedgerModel(){
 const enc=new TextEncoder(),dec=new TextDecoder('utf-8',{fatal:true}),hex=b=>Array.from(new Uint8Array(b),n=>n.toString(16).padStart(2,'0')).join(''),raw=s=>Uint8Array.from(s.match(/../g)||[],x=>parseInt(x,16)),sha=async s=>hex(await crypto.subtle.digest('SHA-256',typeof s==='string'?enc.encode(s):s)),rand=n=>hex(crypto.getRandomValues(new Uint8Array(n))),exact=(x,k)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===k.slice().sort().join(','),ishex=(x,n)=>typeof x==='string'&&x.length===n&&/^[a-f0-9]+$/.test(x);
 const venues=['binance','bybit','okx','kraken','coinbase','kucoin','gate','bitget','mexc','htx','whitebit','gemini','bitfinex','upbit','bitstamp','cryptocom'],pairs=['DOGEUSDT','BTCUSDT','ETHUSDT','SOLUSDT'],checks=['environment','profile','vault','link','paper','balance','security'];
 function config(x){if(!exact(x,['venue','pair','apiKey','apiSecret','token','passphrase'])||!venues.includes(x.venue)||!pairs.includes(x.pair)||!['apiKey','apiSecret','token','passphrase'].every(k=>typeof x[k]==='string'&&x[k].length<=512&&!/[\x00-\x1f\x7f]/.test(x[k])))throw Error('PROFILE_FORMAT');return {...x};}
 function profileStatus(x){x=config(x);return {venue:x.venue,pair:x.pair,key_present:!!x.apiKey,secret_present:!!x.apiSecret,token_present:!!x.token,passphrase_present:!!x.passphrase,status:!x.apiKey||!x.apiSecret||(['okx','kucoin','bitget','coinbase'].includes(x.venue)&&!x.passphrase)?'RED':'YELLOW',reason:'CREDENTIALS_NOT_AUTHENTICATED',main:'BLOCKED'};}
 async function key(password,salt){if(typeof password!=='string'||password.length<16||password.length>256)throw Error('PASSPHRASE_LENGTH');const material=await crypto.subtle.importKey('raw',enc.encode(password),'PBKDF2',false,['deriveKey']);return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt:raw(salt),iterations:600000},material,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);}
 async function seal(x,password){const body=JSON.stringify(config(x)),header={format:'CYBRA_TRADING_VAULT_V1',mode:'TEST_ONLY',salt:rand(16),iv:rand(12),iterations:600000},k=await key(password,header.salt),cipher=hex(await crypto.subtle.encrypt({name:'AES-GCM',iv:raw(header.iv),additionalData:enc.encode(JSON.stringify(header))},k,enc.encode(body)));const out={...header,cipher,sha256:await sha(JSON.stringify({...header,cipher}))};if(JSON.stringify(await open(out,password))!==body)throw Error('VAULT_READBACK');return out;}
 async function open(x,password){if(!exact(x,['format','mode','salt','iv','iterations','cipher','sha256'])||x.format!=='CYBRA_TRADING_VAULT_V1'||x.mode!=='TEST_ONLY'||x.iterations!==600000||!ishex(x.salt,32)||!ishex(x.iv,24)||typeof x.cipher!=='string'||x.cipher.length<32||x.cipher.length>16384||x.cipher.length%2||!ishex(x.cipher,x.cipher.length)||!ishex(x.sha256,64))throw Error('VAULT_FORMAT');const {sha256,cipher,...header}=x;if(await sha(JSON.stringify({...header,cipher}))!==sha256)throw Error('VAULT_SHA');const k=await key(password,header.salt);return config(JSON.parse(dec.decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:raw(header.iv),additionalData:enc.encode(JSON.stringify(header))},k,raw(cipher)))));}
 function challenge(scriptSha,now=Date.now()){if(!ishex(scriptSha,64))throw Error('SCRIPT_SHA');return {format:'CYBRA_TRADE_LINK_V94',nonce:rand(32),script_sha256:scriptSha,issued_ms:now,expires_ms:now+300000};}
 function validChallenge(x,scriptSha,now=Date.now()){return exact(x,['format','nonce','script_sha256','issued_ms','expires_ms'])&&x.format==='CYBRA_TRADE_LINK_V94'&&ishex(x.nonce,64)&&x.script_sha256===scriptSha&&Number.isSafeInteger(x.issued_ms)&&x.issued_ms<=now&&x.expires_ms===x.issued_ms+300000&&now<x.expires_ms;}
 async function receipt(section,status,code,context='',now=Date.now()){if(!checks.includes(section)||!['PASS','REVIEW','BLOCKED'].includes(status)||!/^([A-Z0-9_]{1,80})$/.test(code)||typeof context!=='string'||context.length>128||!(/^[a-zA-Z0-9_.:-]*$/).test(context)||!Number.isSafeInteger(now))throw Error('RECEIPT_FIELDS');const b={format:'CYBRA_TRADE_RECEIPT_V94',section,status,code,context,issued_ms:now,scope:'TEST_ONLY',live_order:false,financial_posting:false};return {...b,sha256:await sha(JSON.stringify(b))};}
 async function verify(r,now=Date.now()){try{if(!exact(r,['format','section','status','code','context','issued_ms','scope','live_order','financial_posting','sha256'])||r.format!=='CYBRA_TRADE_RECEIPT_V94'||r.scope!=='TEST_ONLY'||r.live_order!==false||r.financial_posting!==false||r.issued_ms>now+30000||!ishex(r.sha256,64))return 'RED';const e=await receipt(r.section,r.status,r.code,r.context,r.issued_ms);if(e.sha256!==r.sha256)return 'RED';return now-r.issued_ms>300000||r.status==='REVIEW'?'YELLOW':r.status==='PASS'?'GREEN':'RED';}catch{return 'RED';}}
 return {venues,pairs,checks,sha,config,profileStatus,seal,open,challenge,validChallenge,receipt,verify};
},function qaOriginalBotFactory(opts={}){
 const {budget=10000,direction='mixed',mode='consensus',entryFeePct=.04,exitFeePct=.04,ownerFeePolicy='per_positive_close_v1'}=opts;
 if(!['per_positive_close_v1','deferred_portfolio_v1'].includes(ownerFeePolicy))throw Error('OWNER_POLICY');
 if(!Number.isSafeInteger(budget)||budget<100||budget>100000||!['mixed','long','short'].includes(direction)||!['core','consensus'].includes(mode)||![entryFeePct,exitFeePct].every(x=>Number.isFinite(x)&&x>=0&&x<=10))throw Error('INPUT');
 let time=1798240000000,step=0,closed=0,opened=0,dailyLoss=0,pool=0,fees=0,realized=0,stopped=false,riskLocked=false,cooldownUntil=0,lastSide=null,events=[],ticks=[],lastVote=null,lastReason='WARMUP',lastPrice=.15;
 const console={log(){}},Date={now:()=>time},global={},CONFIG={signal:{WINDOW:30,TIME_WINDOW:10000,CONFIRM_TICKS:3},risk:{TAKE_PROFIT:.2,STOP_LOSS:.35},cooldown:{ENABLED:true,MIN_MS:5000,MULTIPLIER:.5,SWING_LOOKBACK:14,SWING_THRESHOLD_PERCENT:.3}};
 const SIM_CFG={SPREAD:0,SLIPPAGE_FACTOR:0,FEE_TAKER:entryFeePct/100},simState={balance:budget,positions:[],trades:[]},state={status:'IDLE',entry:null,side:null},adaptiveState={get:()=>({deviation:.001,volatility:.0005,volume:1.3})};
 class RingBuffer {
  constructor(size) {
    this.size = size;
    this.prices = [];
    this.volumes = [];
  }
  push(price, volume) {
    this.prices.push(price);
    this.volumes.push(volume);
    if (this.prices.length > this.size) this.prices.shift();
    if (this.volumes.length > this.size) this.volumes.shift();
  }
  get length() { return this.prices.length; }
  getPrices() { return [...this.prices]; }
  getVolumes() { return [...this.volumes]; }
}
 const buffers=new RingBuffer(30);let tsQueue=[],tsHead=0,volStats={n:0,mean:0,M2:0},cachedVolumeSpike=1;
 const avg = arr => arr.length ? arr.reduce((a,b)=>a+b,0)/arr.length : 0;

function addTimestamp(ts) { tsQueue.push(ts); }
function pruneTimestamps(now) {
  const limit = now - CONFIG.signal.TIME_WINDOW;
  while (tsHead < tsQueue.length && tsQueue[tsHead] < limit) tsHead++;
}
function getRecentCount() { return tsQueue.length - tsHead; }

function updateVolStats(x) {
  volStats.n++;
  const delta = x - volStats.mean;
  volStats.mean += delta / volStats.n;
  const delta2 = x - volStats.mean;
  volStats.M2 += delta * delta2;
}
function volatility() { return volStats.n < 2 ? 0 : Math.sqrt(volStats.M2 / (volStats.n - 1)); }
function deviation(price) {
  if (buffers.length < 5) return 0;
  const prices = buffers.getPrices();
  const mean = avg(prices);
  return mean === 0 ? 0 : (price - mean) / mean;
}
function volumeSpike() { return buffers.length < 5 ? 1 : cachedVolumeSpike; }

function getAverageSwingPercent() {
  const prices = buffers.getPrices();
  if (prices.length < CONFIG.cooldown.SWING_LOOKBACK) return 0;
  const recent = prices.slice(-CONFIG.cooldown.SWING_LOOKBACK);
  let swings = [];
  for (let i = 1; i < recent.length; i++) {
    const change = Math.abs((recent[i] - recent[i-1]) / recent[i-1]) * 100;
    if (change >= CONFIG.cooldown.SWING_THRESHOLD_PERCENT) swings.push(change);
  }
  if (swings.length === 0) return 0;
  return swings.reduce((a,b)=>a+b,0) / swings.length;
}

function calculateCooldownDuration() {
  if (!CONFIG.cooldown.ENABLED) return 0;
  const swing = getAverageSwingPercent();
  if (swing === 0) return CONFIG.cooldown.MIN_MS;
  const dynamicMs = swing * CONFIG.cooldown.MULTIPLIER * 1000;
  return Math.max(CONFIG.cooldown.MIN_MS, dynamicMs);
}
 function checkDeviation(price) {
  const dev = deviation(price);
  const threshold = adaptiveState.get().deviation;
  return Math.abs(dev) > threshold ? dev : null;
}
function checkVolatility() { return volatility() > adaptiveState.get().volatility; }
function checkVolume() { return volumeSpike() > adaptiveState.get().volume; }
function buildSignal(price) {
  const dev = checkDeviation(price);
  if (!dev) return null;
  if (!checkVolatility()) return null;
  if (!checkVolume()) return null;
  return { side: dev > 0 ? "short" : "long", dev, vol: volatility(), volSpike: volumeSpike(), ts: Date.now() };
}
function tripleCheck() {
  const now = Date.now();
  addTimestamp(now);
  pruneTimestamps(now);
  return getRecentCount() >= CONFIG.signal.CONFIRM_TICKS;
}
function detectManipulation() {
  if (buffers.length < 10) return false;
  const prices = buffers.getPrices();
  const recent = prices.slice(-10);
  const last = recent[recent.length-1];
  const mean = avg(recent);
  const variance = avg(recent.map(p => Math.pow(p-mean,2)));
  const std = Math.sqrt(variance);
  if (std === 0) return false;
  const z = (last - mean) / std;
  const volSpike = volumeSpike();
  if (Math.abs(z) > 2.5 && volSpike > 2.5) {
    console.log("\n[MANIPULATION]");
    return true;
  }
  return false;
}
 function exitSignal(price) {
  if (state.status !== "IN_TRADE") return null;
  const tpPrice = state.side === "long"
    ? state.entry * (1 + CONFIG.risk.TAKE_PROFIT / 100)
    : state.entry * (1 - CONFIG.risk.TAKE_PROFIT / 100);
  const slPrice = state.side === "long"
    ? state.entry * (1 - CONFIG.risk.STOP_LOSS / 100)
    : state.entry * (1 + CONFIG.risk.STOP_LOSS / 100);
  let exit = null;
  if (state.side === "long") {
    if (price >= tpPrice) exit = "TP";
    if (price <= slPrice) exit = "SL";
  } else {
    if (price <= tpPrice) exit = "TP";
    if (price >= slPrice) exit = "SL";
  }
  return exit;
}
global.getTrend = function(price) {
  const prices = buffers.getPrices();
  if (prices.length < 10) return "SIDEWAYS";
  const short = avg(prices.slice(-5));
  const long = avg(prices.slice(-10));
  if (short > long * 1.001) return "UP";
  if (short < long * 0.999) return "DOWN";
  return "SIDEWAYS";
};
global.getMomentum = function(price) {
  const prices = buffers.getPrices();
  if (prices.length < 3) return 0;
  return (prices.at(-1) - prices.at(-3)) / prices.at(-3);
};
global.getATR = function(price) {
  const prices = buffers.getPrices();
  if (prices.length < 14) return price * 0.01;
  let tr = 0;
  for (let i = 1; i < 14; i++) {
    tr += Math.abs(prices.at(-i) - prices.at(-i-1));
  }
  return tr / 14;
};
 // Exact original decision module IIFEs; only a local object can be written.
 (function initSmartTrading() {
  if (global.__MODULE_12__) return;
  global.__MODULE_12__ = true;
  console.log("🧠 MODULE 12 ACTIVE");

  const cfg = {
    impulse: 0.004,
    fakeThreshold: 0.002,
    minMove: 0.003
  };
  const st = { lastPrice: null, lastHigh: null, lastLow: null, direction: null, entry: null, peak: 0 };

  global.smartTrade = function(price) {
    if (!st.lastPrice) {
      st.lastPrice = price;
      st.lastHigh = price;
      st.lastLow = price;
      return { action: "WAIT" };
    }
    const change = (price - st.lastPrice) / st.lastPrice;
    if (price > st.lastHigh) st.lastHigh = price;
    if (price < st.lastLow) st.lastLow = price;
    const fakeUp = price < st.lastHigh * (1 - cfg.fakeThreshold);
    const fakeDown = price > st.lastLow * (1 + cfg.fakeThreshold);
    if (fakeUp || fakeDown) {
      console.log("🚫 FAKE BREAKOUT");
      return { action: "HOLD", reason: "fake" };
    }
    if (Math.abs(change) < cfg.impulse) return { action: "HOLD", reason: "no_impulse" };
    const direction = change > 0 ? "LONG" : "SHORT";
    console.log("📊 SIGNAL:", direction, change);
    st.lastPrice = price;
    return { action: direction, confidence: Math.abs(change) };
  };

  global.managePosition = function(price) {
    if (!st.entry) return;
    const profit = (price - st.entry) / st.entry;
    if (profit > st.peak) st.peak = profit;
    if (profit < st.peak - 0.002) {
      console.log("💰 TAKE PROFIT (dynamic)");
      st.entry = null; st.peak = 0;
      return "CLOSE";
    }
    return "HOLD";
  };

  global.openPosition = function(price, direction) {
    st.entry = price;
    st.direction = direction;
    st.peak = 0;
    console.log("🚀 OPEN", direction, "at", price);
  };
})();
(function initModule13() {
  if (global.__MODULE_13__) return;
  global.__MODULE_13__ = true;
  console.log("⚖️ MODULE 13 ACTIVE");
  const bs = { lastTrade: null, streak: 0 };
  global.balanceFilter = function(signal) {
    if (!signal || signal.action === "HOLD") return signal;
    if (bs.lastTrade === signal.action) bs.streak++;
    else bs.streak = 0;
    if (bs.streak >= 2) {
      console.log("⚖️ BLOCKED OVERBIAS:", signal.action);
      return { action: "HOLD", reason: "overbias" };
    }
    bs.lastTrade = signal.action;
    return signal;
  };
})();
(function initModule15() {
  if (global.__MODULE_15__) return;
  global.__MODULE_15__ = true;
  console.log("⚡ MODULE 15 ACTIVE (з перевіркою ціни)");

  const vf = { prices: [] };
  const vcfg = {
    window: 20,
    minVolatility: 0.02,     // %
    maxVolatility: 5,        // %
    minPrice: 0.0001,        // мінімальна реальна ціна (DOGE ~0.15)
    maxPrice: 1000           // максимальна реальна ціна
  };

  global.volatilityCheck = function(price) {
    // 1. ВІДСІЧЕННЯ НЕКОРЕКТНИХ ЦІН
    if (!price || !Number.isFinite(price) || price <= 0) {
      return { action: "WAIT", reason: "invalid_price" };
    }
    if (price < vcfg.minPrice || price > vcfg.maxPrice) {
      // тихо ігноруємо – не спамимо в лог
      return { action: "WAIT", reason: "price_out_of_range" };
    }

    // 2. Накопичення тільки чистих цін
    vf.prices.push(price);
    if (vf.prices.length > vcfg.window) vf.prices.shift();
    if (vf.prices.length < vcfg.window) {
      return { action: "WAIT", reason: "collecting" };
    }

    // 3. Обчислення волатильності (min > 0 гарантовано)
    const min = Math.min(...vf.prices);
    const max = Math.max(...vf.prices);
    const volPercent = ((max - min) / min) * 100;

    // 4. Захист від аномалій (хоча їх вже не буде)
    if (!Number.isFinite(volPercent) || volPercent > 100) {
      return { action: "HOLD", reason: "vol_out_of_range" };
    }
    if (volPercent < vcfg.minVolatility) return { action: "HOLD", reason: "low_vol" };
    if (volPercent > vcfg.maxVolatility) return { action: "HOLD", reason: "high_vol" };

    return { action: "TRADE", volatility: volPercent };
  };
})();
(function initModule14() {
  if (global.__MODULE_14__) return;
  global.__MODULE_14__ = true;
  console.log("📈 MODULE 14 ACTIVE");
  const at = { entry: null, peak: 0, direction: null };
  global.adaptiveTrade = function(price, action) {
    if (action === "LONG" || action === "SHORT") {
      at.entry = price;
      at.peak = 0;
      at.direction = action;
      console.log("🚀 ENTRY:", action, price);
      return;
    }
    if (!at.entry) return;
    let profit = 0;
    if (at.direction === "LONG") profit = (price - at.entry) / at.entry;
    else profit = (at.entry - price) / at.entry;
    if (profit > at.peak) at.peak = profit;
    if (profit < at.peak - 0.003) {
      console.log("💰 ADAPTIVE CLOSE:", profit);
      at.entry = null; at.peak = 0;
      return "CLOSE";
    }
  };
})();
(function initModule16() {
  if (global.__MODULE_16__) return;
  global.__MODULE_16__ = true;
  console.log("🤖 MODULE 16 ACTIVE");
  const aa = { history: [], lastUpdate: Date.now() };
  const aacfg = { window: 50, adaptInterval: 10000 };
  global.autoAdapt = function(price) {
    aa.history.push(price);
    if (aa.history.length > aacfg.window) aa.history.shift();
    if (aa.history.length < aacfg.window) return;
    const now = Date.now();
    if (now - aa.lastUpdate < aacfg.adaptInterval) return;
    const max = Math.max(...aa.history);
    const min = Math.min(...aa.history);
    const vol = (max - min) / min;
    if (vol < 0.002) {
      console.log("🤖 ADAPT: LOW MARKET");
    } else if (vol < 0.005) {
      console.log("🤖 ADAPT: NORMAL MARKET");
    } else {
      console.log("🤖 ADAPT: HIGH VOL MARKET");
    }
    aa.lastUpdate = now;
  };
})();
(function initModule17() {
  if (global.__MODULE_17__) return;
  global.__MODULE_17__ = true;
  console.log("🔁 MODULE 17 ACTIVE");
  const ar = { history: [] };
  const arcfg = { window: 10, reversalThreshold: 0.002 };
  global.antiReversalCheck = function(price) {
    ar.history.push(price);
    if (ar.history.length > arcfg.window) ar.history.shift();
    if (ar.history.length < arcfg.window) return true;
    const first = ar.history[0];
    const last = ar.history[ar.history.length - 1];
    const move = (last - first) / first;
    if (Math.abs(move) > arcfg.reversalThreshold) {
      console.log("⚠️ POSSIBLE REVERSAL");
      return false;
    }
    return true;
  };
})();
(function initModule18() {
  if (global.__MODULE_18__) return;
  global.__MODULE_18__ = true;
  console.log("🛑 MODULE 18 ACTIVE");
  const lc = { losses: 0 };
  global.lossControl = function(result) {
    if (result === "LOSS") {
      lc.losses++;
      console.log("📉 LOSS COUNT:", lc.losses);
    }
    if (result === "PROFIT") lc.losses = 0;
    if (lc.losses >= 3) {
      console.log("🛑 STOP TRADING (LOSS LIMIT)");
      return false;
    }
    return true;
  };
})();
(function initModule19() {
  if (global.__MODULE_19__) return;
  global.__MODULE_19__ = true;
  console.log("💰 MODULE 19 ACTIVE");
  const rp = { entry: null, direction: null };
  global.setEntry = function(price, direction) { rp.entry = price; rp.direction = direction; };
  global.calculatePnL = function(price) {
    if (!rp.entry || !rp.direction) return null;
    let pnl = 0;
    if (rp.direction === "LONG") pnl = (price - rp.entry) / rp.entry;
    else pnl = (rp.entry - price) / rp.entry;
    return pnl;
  };
  global.closeTrade = function(price) {
    const pnl = global.calculatePnL(price);
    if (pnl === null) return null;
    console.log("💰 PnL:", (pnl * 100).toFixed(3) + "%");
    const result = pnl > 0 ? "PROFIT" : "LOSS";
    rp.entry = null; rp.direction = null;
    return result;
  };
})();
(function initModule26_27() {

  if (global.__MODULE_26_27__) return;
  global.__MODULE_26_27__ = true;

  console.log("🧠 MODULE 26 + 27 ACTIVE");

  // ================= MODULE 27: LIQUIDITY FILTER =================
  global.liquidityFilter = function(price) {
    try {
      const orderBook = global.getOrderBook?.();

      if (!orderBook) return true;

      const bids = orderBook.bids || [];
      const asks = orderBook.asks || [];

      const bidVolume = bids.reduce((sum, b) => sum + parseFloat(b[1] || 0), 0);
      const askVolume = asks.reduce((sum, a) => sum + parseFloat(a[1] || 0), 0);

      const imbalance = bidVolume - askVolume;

      // ❌ avoid low liquidity
      if (bidVolume + askVolume < 100) return false;

      // ❌ avoid extreme imbalance (manipulation zones)
      if (Math.abs(imbalance) > (bidVolume + askVolume) * 0.8) return false;

      return true;

    } catch (e) {
      console.log("❌ LIQUIDITY ERROR:", e.message);
      return true;
    }
  };

  // ================= MODULE 26: ENTRY =================
  global.optimizeEntry = function(price, signal) {
    try {
      if (!signal || !signal.action) return null;

      // liquidity check (MODULE 27)
      if (!global.liquidityFilter(price)) return null;

      const trend = global.getTrend?.(price);
      const momentum = global.getMomentum?.(price);

      // avoid sideways market
      if (trend === "SIDEWAYS") return null;

      // momentum confirmation
      if (signal.action === "LONG" && momentum < 0) return null;
      if (signal.action === "SHORT" && momentum > 0) return null;

      return {
        action: signal.action,
        strength: Math.abs(momentum || 0)
      };

    } catch (e) {
      console.log("❌ ENTRY ERROR:", e.message);
      return null;
    }
  };

  // ================= MODULE 26: EXIT =================
  global.optimizeExit = function(price, position) {
    try {
      if (!position) return "HOLD";

      const pnl = global.calculatePnL?.(price) || 0;
      const atr = global.getATR?.(price) || 0;

      // take profit
      if (pnl > atr * 2) {
        return "TAKE_PROFIT";
      }

      // stop loss
      if (pnl < -atr * 1.5) {
        return "STOP_LOSS";
      }

      // trailing
      if (pnl > atr) {
        return "TRAIL";
      }

      return "HOLD";

    } catch (e) {
      console.log("❌ EXIT ERROR:", e.message);
      return "HOLD";
    }
  };

})();
  async function simulatePlaceOrder(side, quantity, price) {
    // PAPER only: reject invalid inputs and charge the entry fee for both sides.
    if (!['long','short'].includes(side) || !Number.isFinite(quantity) || quantity <= 0 ||
        !Number.isFinite(price) || price <= 0 || !Number.isFinite(simState.balance) || simState.balance <= 0) return null;
    const spreadCost = price * SIM_CFG.SPREAD;
    const slippage = price * SIM_CFG.SLIPPAGE_FACTOR * (Math.random() - 0.5);
    const executionPrice = Math.max(side === 'long' ? price + spreadCost / 2 + slippage : price - spreadCost / 2 + slippage, 1e-8);
    const notional = executionPrice * quantity;
    const fee = notional * SIM_CFG.FEE_TAKER;
    const margin = side === 'short' ? notional * 0.05 : 0;
    const debit = side === 'long' ? notional + fee : margin + fee;
    if (![executionPrice,notional,fee,margin,debit].every(Number.isFinite) || fee < 0 || debit <= 0 || simState.balance < debit) {
      console.log("SIM: insufficient or invalid paper collateral");
      return null;
    }
    simState.balance -= debit;
    simState.positions.push({side,entryPrice:executionPrice,quantity,timestamp:Date.now(),fee,margin,closed:false});
    return {price:executionPrice,quantity,fee};
  }

  function closePosition(position, currentPrice, reason = 'MANUAL') {
    // PAPER only: principal/margin returned once; both entry and exit fees accounted once.
    if (!position || position.closed || !simState.positions.includes(position) ||
        !['long','short'].includes(position.side) || !Number.isFinite(currentPrice) || currentPrice <= 0) return null;
    const {side,entryPrice,quantity,fee:entryFee,margin} = position;
    if (![entryPrice,quantity,entryFee,margin,simState.balance].every(Number.isFinite) ||
        entryPrice <= 0 || quantity <= 0 || entryFee < 0 || margin < 0) return null;
    const pnl = (side === 'long' ? currentPrice-entryPrice : entryPrice-currentPrice) * quantity;
    const exitFee = currentPrice * quantity * SIM_CFG.FEE_TAKER;
    const credit = side === 'long' ? currentPrice*quantity-exitFee : margin+pnl-exitFee;
    const totalPnL = pnl-entryFee-exitFee;
    const nextBalance = simState.balance+credit;
    if (![pnl,exitFee,credit,totalPnL,nextBalance].every(Number.isFinite) || exitFee < 0) return null;
    simState.balance = nextBalance;
    position.closed = true;
    simState.trades.push({side,entryPrice,exitPrice:currentPrice,quantity,pnl:totalPnL,timestamp:Date.now(),reason});
    return totalPnL;
  }
 // Pinned Module 30 weights; collect once per tick, rather than mutating smartTrade three times.
 // Original fallback could bypass core risk checks; here consensus cannot override them.
 const weights=[1.5,1.2,1,1.2,2,1.3];let recentConfirm=0;
 const event=(type,detail={})=>{events.push({step,ts:time,type,...detail});if(events.length>240)events.shift();};
 const pos=()=>simState.positions.find(p=>!p.closed);
 function snapshot(){const p=pos();return {step,ts:time,price:lastPrice,cash:simState.balance,open:p?{side:p.side,price:p.entryPrice,qty:p.quantity}:null,opened,closed,clean_pnl:realized,owner_pool:pool,fees,risk_locked:riskLocked,stopped,lastReason,lastVote,confirmations:recentConfirm,events:[...events],ticks:[...ticks],financial_posting:false,live_order:false};}
 function close(price,why){const p=pos();if(!p)return;SIM_CFG.FEE_TAKER=exitFeePct/100;let pnl;try{pnl=closePosition(p,price,why);}finally{SIM_CFG.FEE_TAKER=entryFeePct/100;}if(pnl===null)throw Error('PAPER_CLOSE');const owner=ownerFeePolicy==='per_positive_close_v1'&&pnl>0?pnl/2:0;simState.balance-=owner;pool+=owner;realized+=pnl;fees+=price*p.quantity*exitFeePct/100;closed++;if(pnl<0)dailyLoss-=pnl;global.lossControl(pnl>0?'PROFIT':'LOSS');global.closeTrade(price);state.status='IDLE';state.entry=null;state.side=null;simState.positions=[];simState.trades=[];cooldownUntil=time+calculateCooldownDuration();event('CLOSE',{side:p.side,reason:why,pnl,owner_fee:owner});}
 let busy=false;
 async function tick(price,volume,ts,book=null,gate={allowEntry:true}){
  if(stopped||busy)throw Error('STOPPED_OR_BUSY');if(!Number.isFinite(price)||price<=0||price>1e8||!Number.isFinite(volume)||volume<0||volume>1e15||!Number.isSafeInteger(ts)||ts<=time||ts-time>3600000)throw Error('BAD_TICK');
  if(book!==null&&(!Array.isArray(book.bids)||!Array.isArray(book.asks)||book.bids.length>20||book.asks.length>20||[...book.bids,...book.asks].some(x=>!Array.isArray(x)||x.length!==2||!x.every(n=>Number.isFinite(n)&&n>=0))))throw Error('BOOK');
  busy=true;try{
   time=ts;step++;lastPrice=price;buffers.push(price,volume);updateVolStats(price);const vols=buffers.getVolumes();cachedVolumeSpike=avg(vols)===0?1:volume/avg(vols);global.getOrderBook=()=>book;
   const vol=global.volatilityCheck(price),smart=global.smartTrade(price),filtered=global.balanceFilter(smart),anti=global.antiReversalCheck(price),loss=global.lossControl('CHECK'),liquidity=book!==null&&global.liquidityFilter(price);
   global.autoAdapt(price);const votes=[vol?.action==='TRADE',smart?.action==='LONG'||smart?.action==='SHORT',filtered?.action!=='HOLD'&&filtered?.action!=='WAIT',anti,loss,liquidity],ratio=votes.reduce((a,v,i)=>a+(v?weights[i]:0),0)/weights.reduce((a,b)=>a+b,0);
   const signal=buildSignal(price),manip=detectManipulation();const directionCheck=signal&&global.optimizeEntry(price,{action:signal.side.toUpperCase()});lastVote={votes,ratio,smart:smart?.reason??smart?.action,volatility:vol?.reason??vol?.action,book:book===null?'UNKNOWN':'FIXTURE',signal:signal?.side??null,entry26:directionCheck?.action??null,loss_guard:loss,manipulation:manip};
   // Always evaluate exits before entry locks, fixing the original riskCheck-before-exit ordering.
   if(pos()){const e=exitSignal(price),adaptive=global.adaptiveTrade(price,'HOLD');if(e)close(price,e);else if(mode==='consensus'&&adaptive==='CLOSE')close(price,'M14_TRAILING');}
   if(dailyLoss>=budget*.05||!loss||simState.balance<=0){riskLocked=true;if(pos())close(price,'RISK_STOP');}
   if(riskLocked)lastReason='RISK_LOCK';else if(pos())lastReason='IN_POSITION';else if(gate.allowEntry!==true){invalidateConfirmations();lastReason='EXTERNAL_ENTRY_GATE';}else if(opened>=10)lastReason='DAILY_TRADE_LIMIT';else if(time<cooldownUntil)lastReason='COOLDOWN';else if(manip)lastReason='MANIPULATION';else if(!signal)lastReason='NO_CORE_SIGNAL';else if(direction!=='mixed'&&direction!==signal.side)lastReason='DIRECTION_FILTER';else if(mode==='consensus'&&(!liquidity||ratio<.55))lastReason='M30_CONSENSUS_BLOCK';else{
    // Same original 10-second time window; additional same-side reset avoids mixing opposing signals.
    if(lastSide!==signal.side){lastSide=signal.side;tsQueue=[];tsHead=0;}
    const confirmed=tripleCheck();recentConfirm=getRecentCount();lastReason=confirmed?'PAPER_ENTRY':'WAIT_3_IN_10_SECONDS';
    if(confirmed){const qty=Math.floor(Math.min(simState.balance*.01/(price*.0035),simState.balance*.1/price)*1000)/1000;
     const out=qty>0?await simulatePlaceOrder(signal.side,qty,price):null;
     if(out){state.status='IN_TRADE';state.entry=out.price;state.side=signal.side;opened++;fees+=out.fee;global.setEntry(out.price,signal.side.toUpperCase());global.adaptiveTrade(out.price,signal.side.toUpperCase());event('OPEN',{side:signal.side,price:out.price,qty:out.quantity,reason:mode==='consensus'?'CORE_AND_M30':'CORE',votes:ratio});}else lastReason='COLLATERAL_BLOCK';
     tsQueue=[];tsHead=0;recentConfirm=0;
    }
   }
   // Keep time queue bounded without altering the active window.
   pruneTimestamps(time);if(tsHead>64){tsQueue=tsQueue.slice(tsHead);tsHead=0;}recentConfirm=getRecentCount();
   ticks.push({step,price,reason:lastReason});if(ticks.length>120)ticks.shift();return snapshot();
  }finally{busy=false;}
 }
 function stop(){if(busy)throw Error('BUSY');if(!stopped){if(pos())close(lastPrice,'SAFE_STOP');stopped=true;}return snapshot();}
 function invalidateConfirmations(){tsQueue=[];tsHead=0;recentConfirm=0;lastSide=null;}
 return {tick,stop,snapshot,invalidateConfirmations};
},function qaBotMultiFactory(original,{budget=40000,mode='consensus',direction='mixed',entryFeePct=.04,exitFeePct=.04,strictPortfolio=false}={}){
 const symbols=['DOGEUSDT','BTCUSDT','ETHUSDT','SOLUSDT'],base=1798240000000;
 if(!Number.isSafeInteger(budget)||budget<400||budget>100000||typeof original!=='function')throw Error('BUDGET');
 // M21: independent indicator, position and loss state per symbol; never reuse one global position.
 const partition=Math.floor(budget/symbols.length),engines=new Map(symbols.map((s,i)=>[s,original({budget:partition+(i===0?budget%4:0),mode,direction,entryFeePct,exitFeePct,...(strictPortfolio?{ownerFeePolicy:'deferred_portfolio_v1'}:{})})]));
 const state=Object.fromEntries(symbols.map(s=>[s,{lastTs:base,lastId:-1,lastPrice:null,invalid:0,blocked:false,candle:null,completed:[],lastAnalysis:null,volume:{long:0,short:0},exposure:{long:0,short:0},trades:0,wins:0,losses:0,flat:0,pnl:0,seenClosed:0,accepted:0,rejected:0,lastReason:'READY'}]));
 let stopped=false,queue=[],active=false,seen=0,failures=0,heartbeat=base;
 // M36 original candle shape, preserving original classification and no random logging or network.
 function analyzeCandle(candle){
  const body=Math.abs(candle.close-candle.open);
  const upperWick=candle.high-Math.max(candle.open,candle.close);
  const lowerWick=Math.min(candle.open,candle.close)-candle.low;
  const bodyPercent=(body/(candle.high-candle.low||1))*100;
  let candleType='NEUTRAL';
  if(candle.close>candle.open){if(upperWick>body*1.5)candleType='SHOOTING_STAR';else if(lowerWick>body*1.5)candleType='HAMMER';else if(bodyPercent>60)candleType='STRONG_BULLISH';else candleType='BULLISH';}
  else if(candle.close<candle.open){if(lowerWick>body*1.5)candleType='INVERTED_HAMMER';else if(upperWick>body*1.5)candleType='HANGING_MAN';else if(bodyPercent>60)candleType='STRONG_BEARISH';else candleType='BEARISH';}
  return {timestamp:candle.time,type:candleType,bodyPercent,volume:candle.volume,high:candle.high,low:candle.low,close:candle.close,isReversal:['HAMMER','SHOOTING_STAR','INVERTED_HAMMER','HANGING_MAN'].includes(candleType)};
 }
 // M22/M59: actual fixture schema, exact symbol/id/time, bounded price/volume, no fallback clock or fabricated price.
 function decode(raw,now,serverTime){
  if(typeof raw!=='string'||raw.length>2048||!Number.isSafeInteger(now)||!Number.isSafeInteger(serverTime)||Math.abs(now-serverTime)>1000)throw Error('CLOCK_UNVERIFIED');
  const e=JSON.parse(raw),d=e?.data;
  if(!d||typeof e.stream!=='string'||!symbols.includes(d.s)||e.stream!==d.s.toLowerCase()+'@trade'||!Number.isSafeInteger(d.t)||d.t<0||!Number.isSafeInteger(d.T))throw Error('BAD_STREAM');
  const x=state[d.s],decimal=v=>typeof v==='string'&&/^(0|[1-9]\d{0,13})(\.\d{1,12})?$/.test(v)?Number(v):NaN,p=decimal(d.p),v=decimal(d.q);
  if(!Number.isFinite(p)||p<=0||p>1e8||!Number.isFinite(v)||v<0||v>1e15)throw Error('BAD_PRICE_VOLUME');
  if(d.T<now-5000||d.T>now+1000||d.T<=x.lastTs||d.t<=x.lastId)throw Error('STALE_DUPLICATE');
  if(d.T-x.lastTs<200&&p===x.lastPrice)throw Error('RATE_LIMIT');
  if(!strictPortfolio&&x.lastPrice!==null&&Math.abs((p-x.lastPrice)/x.lastPrice)>.05)throw Error('PRICE_SPIKE');
  if(d.T-x.lastTs>3600000)throw Error('GAP_REQUIRES_REVIEW');
  return {symbol:d.s,price:p,volume:v,ts:d.T,id:d.t};
 }
 function updateCandle(x,t){const min=t.ts-t.ts%60000;if(x.candle&&x.candle.time!==min){x.completed.push(x.candle);if(x.completed.length>200)x.completed.shift();x.lastAnalysis=analyzeCandle(x.candle);x.candle=null;}if(!x.candle)x.candle={time:min,open:t.price,high:t.price,low:t.price,close:t.price,volume:0};const c=x.candle;c.high=Math.max(c.high,t.price);c.low=Math.min(c.low,t.price);c.close=t.price;c.volume+=t.volume;}
 // M23 and M37/38: close uses the actual entry exposure, not exit price × quantity.
 // A single independent position has one entry and exit; count each closure exactly once.
 function metrics(x,before,after){
  if(after.opened>before.opened){const e=after.events.filter(y=>y.type==='OPEN').at(-1);if(e){const val=e.price*e.qty;x.volume[e.side]+=val;}}
  x.exposure={long:0,short:0};if(after.open)x.exposure[after.open.side]=after.open.price*after.open.qty;
  if(after.closed>x.seenClosed){const cs=after.events.filter(y=>y.type==='CLOSE').slice(-(after.closed-x.seenClosed));for(const c of cs){x.trades++;x.pnl+=c.pnl;if(c.pnl>0)x.wins++;else if(c.pnl<0)x.losses++;else x.flat++;}x.seenClosed=after.closed;}
 }
 function snapshot(){const rows=symbols.map(symbol=>{const x=state[symbol],b=engines.get(symbol).snapshot();return {symbol,accepted:x.accepted,rejected:x.rejected,blocked:x.blocked,lastReason:x.lastReason,candle:x.lastAnalysis,completedCandles:x.completed.length,volume:{...x.volume},exposure:{...x.exposure},stats:{trades:x.trades,wins:x.wins,losses:x.losses,flat:x.flat,pnl:x.pnl,winrate:x.trades?100*x.wins/x.trades:0},paper:b};});return {rows,seen,failures,queue:queue.length,heartbeat,stopped,combined_cash:rows.reduce((a,b)=>a+b.paper.cash,0),combined_pool:rows.reduce((a,b)=>a+b.paper.owner_pool,0),combined_clean_pnl:rows.reduce((a,b)=>a+b.paper.clean_pnl,0),financial_posting:false,live_order:false};}
 // M43 bounded queue: every enqueue resolves or rejects; no silently dropped promises.
 async function drain(){if(active)return;active=true;try{while(queue.length){const job=queue.shift();if(stopped){job.reject(Error('SAFE_STOP'));continue;}try{const t=decode(job.raw,job.now,job.clock),x=state[t.symbol];if(x.blocked&&!strictPortfolio)throw Error('SYMBOL_QUARANTINED');const bot=engines.get(t.symbol),before=bot.snapshot();const after=await bot.tick(t.price,t.volume,t.ts,job.book,strictPortfolio?{allowEntry:!x.blocked&&job.gate===true}:undefined);x.lastTs=t.ts;x.lastId=t.id;x.lastPrice=t.price;x.accepted++;x.invalid=0;x.lastReason=after.lastReason;heartbeat=Math.max(heartbeat,t.ts);updateCandle(x,t);metrics(x,before,after);seen++;job.resolve(snapshot());}catch(e){failures++;let sym;try{sym=JSON.parse(job.raw)?.data?.s;}catch{}if(symbols.includes(sym)){const x=state[sym];x.rejected++;x.lastReason=e.message;if(strictPortfolio)engines.get(sym).invalidateConfirmations();if(++x.invalid>=5&&!x.blocked){x.blocked=true;if(!strictPortfolio){const b=engines.get(sym),before=b.snapshot(),after=b.stop();metrics(x,before,after);}x.lastReason='QUARANTINE_AFTER_5_INVALID';}}job.reject(e);}}}finally{active=false;}}
 function submit(raw,now,clock,book,gate){return new Promise((resolve,reject)=>{if(stopped||queue.length>=100){reject(Error(stopped?'SAFE_STOP':'QUEUE_FULL'));return;}queue.push({raw,now,clock,book,gate,resolve,reject});void drain();});}
 function safeStop(){if(active)throw Error('QUEUE_BUSY');stopped=true;for(const symbol of symbols){const b=engines.get(symbol),before=b.snapshot(),after=b.stop();metrics(state[symbol],before,after);}return snapshot();}
 function fixture(symbol,price,volume,ts,id){return JSON.stringify({stream:symbol.toLowerCase()+'@trade',data:{s:symbol,p:price.toFixed(8),q:volume.toFixed(6),T:ts,t:id}});}
 function rejectQuote(symbol){if(!strictPortfolio||stopped||active||!symbols.includes(symbol))throw Error('QUOTE_STATE');const x=state[symbol];failures++;x.rejected++;engines.get(symbol).invalidateConfirmations();if(++x.invalid>=5)x.blocked=true;x.lastReason=x.blocked?'QUARANTINE_AFTER_5_INVALID':'DUAL_QUOTE_REJECTED';return snapshot();}
 return {symbols,submit,snapshot,safeStop,fixture,analyzeCandle,rejectQuote};
},function qaUnifiedBotFactory(original,multi,mixer,{budget=40000,mode='consensus',direction='mixed',entryFeePct=.04,exitFeePct=.04}={}){
 const base=1798240000000,b=multi(original,{budget,mode,direction,entryFeePct,exitFeePct,strictPortfolio:true}),bin=mixer();
 let checkpoint=null,checked=0,noise=0,held=0,busy=false,stopped=false;
 const symbols=[...b.symbols],seq=Object.fromEntries(symbols.map(s=>[s,0])),health=Object.fromEntries(symbols.map(s=>[s,null]));
 const hex=n=>'0x'+n.toString(16).padStart(64,'0');
 // A test-only dual read with exact ordered binary digests. No fabricated external proof.
 async function checkpointFixture(index,now,{mismatch=false}={}){
  if(busy||stopped||!Number.isSafeInteger(index)||index<2||!Number.isSafeInteger(now)||now<base)throw Error('CHECKPOINT_INPUT');
  busy=true;checkpoint=null;try{
   const h={height:index,timestamp_ms:now,gas_used:21000,gas_limit:30000000,hash:hex(index),parent_hash:hex(index-1),transaction_count:1};
   const tx=[hex(index+10000)],other=mismatch?[hex(index+10001)]:tx;
   const [a,c,r]=await bin.batch([tx,other,tx],x=>bin.block(h,x),3);checked++;
   if(a.sha256!==c.sha256||a.sha256!==r.sha256)return {status:'BLOCKED',scope:'FIXTURE',reason:'BINARY_DISAGREEMENT'};
   checkpoint={status:'PASS',scope:'FIXTURE',sha256:a.sha256,checked_ms:now,expires_ms:now+60000};
   return {...checkpoint};
  }finally{busy=false;}
 }
 const valid=x=>typeof x==='number'&&Number.isFinite(x)&&x>0&&x<=1e8;
 function snapshot(now=base){
  const x=b.snapshot(),net=x.combined_clean_pnl,positiveCents=Math.max(0,Math.round(net*100)),pool=Math.floor(positiveCents/2)/100;
  return {...x,mode:'PAPER_ONLY',policy:'portfolio_net_session_v2',scope:'SYNTHETIC_FIXTURE',pool_provisional:!stopped,
   gross_cash_before_pool:x.combined_cash,combined_pool:pool,combined_cash:x.combined_cash-pool,distributable_profit:Math.max(0,net),trader_net:net-pool,
   session_net_loss:Math.max(0,-net),noise_rejected:noise,entry_gate_held:held,checkpoint_tests:checked,checkpoint:checkpoint?{...checkpoint}:null,
   health:Object.fromEntries(symbols.map(s=>[s,{last_accepted_ms:health[s],status:stopped?'STOPPED':health[s]===null?'WAITING':now-health[s]>30000?'STALE':'ACTIVE'}])),
   full_legacy_bot_executed:false,financial_posting:false,live_order:false,production_ready:false};
 }
 async function submit({symbol,id,ts,a,b:other,volume}){
  if(busy||stopped)throw Error('BUSY_OR_STOPPED');if(!symbols.includes(symbol))throw Error('SYMBOL');
  busy=true;try{
   const last=seq[symbol],price=(a+other)/2;
   if(!Number.isSafeInteger(id)||id<=last||!Number.isSafeInteger(ts)||ts<=base||!valid(a)||!valid(other)||!Number.isFinite(volume)||volume<0||volume>1e15||Math.abs(a-other)/price>.0015){noise++;b.rejectQuote(symbol);return snapshot(Number.isSafeInteger(ts)?ts:base);}
   seq[symbol]=id;
   const allow=checkpoint?.status==='PASS'&&checkpoint.checked_ms<=ts&&ts<checkpoint.expires_ms;
   if(!allow)held++;
   await b.submit(b.fixture(symbol,price,volume,ts,id),ts,ts,{bids:[[price,150]],asks:[[price,150]]},allow);
   health[symbol]=ts;
   return snapshot(ts);
  }finally{busy=false;}
 }
 function stop(){if(busy)throw Error('BUSY');if(!stopped){b.safeStop();stopped=true;}return snapshot(Math.max(base,...Object.values(health).filter(x=>x!==null)));}
 return {symbols,checkpointFixture,submit,snapshot,stop};
},function qaBinaryMixerFactory(){
 const bytes=(s,n)=>{if(typeof s!=='string'||!new RegExp('^0x[0-9a-fA-F]{'+(n*2)+'}$').test(s))throw Error('BINARY_HEX');return Uint8Array.from(s.slice(2).match(/../g),x=>parseInt(x,16));},sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('');
 const integer=n=>{if(!Number.isSafeInteger(n)||n<0)throw Error('BINARY_INT');return BigInt(n);};
 async function block(x,txHashes){
  if(!Array.isArray(txHashes)||txHashes.length>10000||x.transaction_count!==txHashes.length)throw Error('BINARY_TX_COUNT');
  const out=new Uint8Array(1+8*4+32*2+4+txHashes.length*32),dv=new DataView(out.buffer);out[0]=1;
  const nums=[x.height,x.timestamp_ms,x.gas_used,x.gas_limit];for(let i=0;i<nums.length;i++)dv.setBigUint64(1+i*8,integer(nums[i]));out.set(bytes(x.hash,32),33);out.set(bytes(x.parent_hash,32),65);dv.setUint32(97,txHashes.length);for(let i=0;i<txHashes.length;i++)out.set(bytes(txHashes[i],32),101+i*32);
  return {sha256:await sha(out),bytes:out.length,records:txHashes.length};
 }
 async function transactions(x){
  if(!Array.isArray(x.txs)||x.txs.length>10000)throw Error('BINARY_TX_COUNT');
  const out=new Uint8Array(1+64+4+x.txs.length*105),dv=new DataView(out.buffer);out[0]=2;out.set(bytes(x.hash,32),1);out.set(bytes(x.parent_hash,32),33);dv.setUint32(65,x.txs.length);
  let o=69;for(const t of x.txs){out.set(bytes(t.hash,32),o);out.set(bytes(t.from,20),o+32);out[o+52]=t.to===null?0:1;if(t.to!==null)out.set(bytes(t.to,20),o+53);if(typeof t.value!=='string'||!/^(0|[1-9][0-9]{0,77})$/.test(t.value))throw Error('BINARY_VALUE');const n=BigInt(t.value);if(n>=1n<<256n)throw Error('BINARY_VALUE');out.set(bytes('0x'+n.toString(16).padStart(64,'0'),32),o+73);o+=105;}
  return {sha256:await sha(out),bytes:out.length,records:x.txs.length};
 }
 async function batch(items,fn,limit=3){
  if(!Array.isArray(items)||items.length>32||!Number.isInteger(limit)||limit<1||limit>3)throw Error('BINARY_BATCH_LIMIT');
  let cursor=0,error=null;const result=new Array(items.length);
  async function lane(){while(!error&&cursor<items.length){const i=cursor++;try{result[i]=await fn(items[i],i);}catch(e){error=e;}}}
  await Promise.all(Array.from({length:Math.min(limit,items.length)},lane));if(error)throw error;return result;
 }
 return {block,transactions,batch,sha};
}).catch(e=>{console.error("BLOCKED:",/^([A-Z0-9_]+)$/.test(e.message)?e.message:"LOCAL_CHECK_FAILED");process.exitCode=1;});
