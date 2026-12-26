// One PAPER session for the already repaired original CORE/M30, M21-23,
// M36-38, M41, M43, M59 and binary data gate. No exchange transport.
export function qaUnifiedBotFactory(original,multi,mixer,{budget=40000,mode='consensus',direction='mixed',entryFeePct=.04,exitFeePct=.04}={}){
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
}
