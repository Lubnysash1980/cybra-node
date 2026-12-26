// V80. Original module integrations through a serial PAPER-only controller.
export function qaBotMultiFactory(original,{budget=40000,mode='consensus',direction='mixed',entryFeePct=.04,exitFeePct=.04,strictPortfolio=false}={}){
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
}
