// CYBRA V90 Module41 local PAPER training projection; no exchange, credentials, or financial posting.
export function qaNodeModule41Factory(){
 const SIM_CFG={SPREAD:0,SLIPPAGE_FACTOR:0,FEE_TAKER:0.001};
 const simState={balance:1000,positions:[],trades:[]};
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

 function training({budget=10000,seed=41,scenario='mixed',direction='mixed',pair='DOGE/USDT',continuous=false,entryFeePct='0.04',exitFeePct='0.04',settleOwnerFee=false,ownerFeePolicy='per_positive_close_v1'}={}){
  const fee=x=>typeof x==='string'&&/^(0|[1-9]\d?)(\.\d{1,8})?$/.test(x)&&Number(x)<=10?Number(x)/100:null,entryRate=fee(entryFeePct),exitRate=fee(exitFeePct);if(!['DOGE/USDT','BTC/USDT','ETH/USDT'].includes(pair)||!['mixed','long','short'].includes(direction)||entryRate===null||exitRate===null||!['per_positive_close_v1','net_session_v2'].includes(ownerFeePolicy)||typeof settleOwnerFee!=='boolean'||typeof continuous!=='boolean'||!Number.isSafeInteger(budget)||budget<100||budget>100000||!Number.isSafeInteger(seed)||seed<1||seed>4294967295||!['mixed','up','down'].includes(scenario))throw Error('TRAINING_INPUT');
  const netSession=ownerFeePolicy==='net_session_v2';
  simState.balance=budget;simState.positions=[];simState.trades=[];
  Object.assign(SIM_CFG,{SPREAD:.001,SLIPPAGE_FACTOR:0,FEE_TAKER:entryRate});
  let rng=seed>>>0,price=pair==='BTC/USDT'?100000:pair==='ETH/USDT'?3500:.15,step=0,halted=false,busy=false,cooldown=0,confirm=[],prices=[],volumes=[],n=0,mean=0,m2=0,negative=0,pool=0,opened=0,events=[],series=[],realizedSum=0,closedCount=0,wins=0,losses=0,roundOpened=0,riskLocked=false,stopReason=null,venueFeesPaid=0,closedVenueFees=0,grossRealized=0,directionBlocks=0,sideStats={long:{opened:0,closed:0,clean_pnl:0},short:{opened:0,closed:0,clean_pnl:0}};
  const random=()=>{rng=(Math.imul(1664525,rng)+1013904223)>>>0;return rng/4294967296;};
  const avg=a=>a.reduce((x,y)=>x+y,0)/a.length;
  const pos=()=>simState.positions.find(p=>!p.closed);
  function snapshot(){const p=pos(),unrealized=p?(p.side==='long'?price-p.entryPrice:p.entryPrice-price)*p.quantity-price*p.quantity*exitRate-p.fee:0,realized=realizedSum;return {format:netSession?'CYBRA_MODULE41_TRAINING_V2':'CYBRA_MODULE41_TRAINING_V1',...(netSession?{owner_fee_policy:'net_session_v2',owner_fee_rounding:'round_session_net_to_QA_cents_then_floor_half',distributable_profit:Math.max(0,realized),session_net_loss:Math.max(0,-realized),pool_provisional:!halted}:{}),scope:'synthetic_base_signal_and_exact_paper_execution_not_full_bot',seed,scenario,pair,direction,direction_blocks:directionBlocks,side_stats:{long:{...sideStats.long},short:{...sideStats.short}},continuous,entry_fee_pct:entryFeePct,exit_fee_pct:exitFeePct,owner_fee_settled_paper:settleOwnerFee,venue_fees_paid:venueFeesPaid,closed_venue_fees:closedVenueFees,gross_realized:grossRealized,round:Math.max(1,Math.ceil(step/120)),round_step:step?((step-1)%120)+1:0,round_opened:roundOpened,risk_locked:riskLocked,stop_reason:stopReason,step,price,budget,free:simState.balance,position:p?{side:p.side,entry:p.entryPrice,quantity:p.quantity}:null,unrealized,realized,owner_pool_projection:pool,net_realized:realized-pool,equity:budget+realized+unrealized-(settleOwnerFee?pool:0),combined_equity:budget+realized+unrealized,opened,closed:closedCount,wins,losses,halted,events:events.map(x=>({...x})),series:series.map(x=>({...x})),financial_posting:false,live_order:false,full_bot_executed:false};}
  function event(action,detail){events.push({step,price,action,...detail});if(events.length>240)events.shift();}
  function close(reason){const p=pos();if(!p)return;let pnl;SIM_CFG.FEE_TAKER=exitRate;try{pnl=closePosition(p,price,reason);}finally{SIM_CFG.FEE_TAKER=entryRate;}if(pnl===null)throw Error('PAPER_CLOSE');const exitFee=price*p.quantity*exitRate,previousPool=pool;let ownerFee=pnl>0?pnl/2:0;venueFeesPaid+=exitFee;closedVenueFees+=p.fee+exitFee;grossRealized+=pnl+p.fee+exitFee;realizedSum+=pnl;closedCount++;sideStats[p.side].closed++;sideStats[p.side].clean_pnl+=pnl;if(pnl<0){negative-=pnl;losses++;}else if(pnl>0){wins++;}if(netSession){pool=Math.floor(Math.round(Math.max(0,realizedSum)*100)/2)/100;ownerFee=pool-previousPool;if(settleOwnerFee)simState.balance-=ownerFee;}else if(pnl>0){pool+=ownerFee;if(settleOwnerFee)simState.balance-=ownerFee;}simState.positions=simState.positions.filter(x=>!x.closed);simState.trades=[];cooldown=step+5;event('CLOSE',{side:p.side,pnl,gross_pnl:pnl+p.fee+exitFee,entry_fee:p.fee,exit_fee:exitFee,owner_fee:ownerFee,trader_pnl:pnl-ownerFee,...(netSession?{pool_adjustment:ownerFee,pool_after:pool,session_realized_after:realizedSum}:{}),reason});}
  async function tick(){
   if(halted||busy)return snapshot();busy=true;
   try{
    step++;if(continuous&&step>1&&(step-1)%120===0){roundOpened=0;event('ROUND',{reason:'CONTINUE_SAME_BALANCE'});}const change=(random()-.5)*.04+(scenario==='up'?.004:scenario==='down'?-.004:.0001);
    price=Math.max(1e-8,price*(1+Math.max(-.1,Math.min(.1,change))));
    if(random()<.01)price*=random()>.5?1.05:.95;
    const volume=random()*1000000+10000;prices.push(price);volumes.push(volume);if(prices.length>30){prices.shift();volumes.shift();}
    n++;const delta=price-mean;mean+=delta/n;m2+=delta*(price-mean);
    const dev=prices.length>=5?(price-avg(prices))/avg(prices):0,vol=n>1?Math.sqrt(m2/(n-1)):0,spike=prices.length>=5?volume/avg(volumes):1;
    let p=pos();if(p){const move=(p.side==='long'?price-p.entryPrice:p.entryPrice-price)/p.entryPrice;if(move>=.002)close('TP');else if(move<=-.0035)close('SL');}
    if(!riskLocked&&(negative>=budget*.05||simState.balance<=0)){close('RISK_STOP');riskLocked=true;event('RISK_LOCK',{reason:'RISK_LIMIT'});if(!continuous){halted=true;stopReason='RISK_LIMIT';}}
    if((!continuous&&step>=120)||(continuous&&step>=86400)){close('END');halted=true;stopReason='SESSION_LIMIT';event('STOP',{reason:'SESSION_LIMIT'});}
    if(!halted&&!riskLocked&&!pos()&&step>=cooldown&&(continuous?roundOpened<10:opened<10)){
     const recent=prices.slice(-10),m=avg(recent),std=Math.sqrt(avg(recent.map(x=>(x-m)**2))),manip=recent.length===10&&std>0&&Math.abs((price-m)/std)>2.5&&spike>2.5;
     if(Math.abs(dev)>.001&&vol>.0005&&spike>1.3&&!manip){
      const side=dev>0?'short':'long';
      if(direction!=='mixed'&&direction!==side){directionBlocks++;confirm=[];}
      else{confirm=confirm.filter(x=>x>=step-10);confirm.push(step);
       if(confirm.length>=3){
        // Original 1% risk/0.35% SL formula, additionally cap training notional at 10% available cash.
        const qty=Math.floor(Math.min(simState.balance*.01/(price*.0035),simState.balance*.1/price)*1000)/1000;
        if(qty>0){const r=await simulatePlaceOrder(side,qty,price);if(r){venueFeesPaid+=r.fee;opened++;roundOpened++;sideStats[side].opened++;event('OPEN',{side,entry:r.price,quantity:r.quantity,fee:r.fee});confirm=[];}}
       }
      }
     }
    }
    const x=snapshot();series.push({step,price,equity:x.equity,realized:x.realized});if(series.length>120)series.shift();return snapshot();
   }finally{busy=false;}
  }
  function stop(){if(busy)throw Error('TICK_BUSY');if(!halted){close('SAFE_STOP');halted=true;stopReason='USER_STOP';event('STOP',{reason:'USER_STOP'});if(series.length){const x=snapshot();series[series.length-1]={step,price,equity:x.equity,realized:x.realized};}}return snapshot();}
  return {tick,snapshot,stop};
 }
 return {training};
}
