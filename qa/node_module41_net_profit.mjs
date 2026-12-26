// Isolated owner-invoked Node PAPER runtime for the V90 net-session policy.
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {qaNodeModule41Factory} from './node_module41_net_training.mjs';
const hash=x=>createHash('sha256').update(x).digest('hex');
export async function runNetSession({ticks=213,seed=41,scenario='mixed',pair='DOGE/USDT',direction='mixed',budget=10000,entryFeePct='0.04',exitFeePct='0.04'}={}){
 if(!Number.isSafeInteger(ticks)||ticks<1||ticks>86400)throw Error('TICK_LIMIT');
 const session=qaNodeModule41Factory().training({seed,scenario,pair,direction,budget,continuous:true,entryFeePct,exitFeePct,settleOwnerFee:true,ownerFeePolicy:'net_session_v2'});
 let decreases=0,zeroedAfterProfit=false,prior=0;
 for(let i=0;i<ticks;i++){const x=await session.tick();
  const expect=Math.floor(Math.round(Math.max(0,x.realized)*100)/2)/100;
  if(x.owner_pool_projection!==expect||Math.abs(x.net_realized+x.owner_pool_projection-x.realized)>1e-7||x.financial_posting!==false||x.live_order!==false)throw Error('POLICY_INVARIANT');
  if(x.owner_pool_projection<prior)decreases++;
  if(prior>0&&x.realized<=0&&x.owner_pool_projection===0)zeroedAfterProfit=true;
  prior=x.owner_pool_projection;
  if(x.halted)break;
 }
 const x=session.stop(),n=v=>Number(v).toFixed(8);
 if(x.opened!==x.closed||x.position!==null||!x.halted||x.pool_provisional||Math.abs(x.free-x.budget-x.net_realized)>1e-7)throw Error('SAFE_STOP_INVARIANT');
 const core={format:'CYBRA_NODE_NET_SESSION_PAPER_V2',mode:'PAPER_ONLY',policy:'net_session_v2',seed,scenario,pair,direction,budget,ticks_requested:ticks,ticks_processed:x.step,entry_fee_pct:entryFeePct,exit_fee_pct:exitFeePct,opened:x.opened,closed:x.closed,wins:x.wins,losses:x.losses,gross_realized:n(x.gross_realized),venue_fees:n(x.closed_venue_fees),clean_realized:n(x.realized),distributable_profit:n(x.distributable_profit),net_loss:n(x.session_net_loss),owner_pool:n(x.owner_pool_projection),trader_net:n(x.net_realized),balance:n(x.free),pool_decrease_count:decreases,zeroed_after_profit:zeroedAfterProfit,safe_stop:true,position:null,financial_posting:false,live_order:false,production_ready:false,full_legacy_bot_executed:false,pm2_verified:false};
 return {...core,sha256:hash(JSON.stringify(core))};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 try{const args=process.argv.slice(2);if(args.shift()!=='--paper-only')throw Error('PAPER_ONLY_REQUIRED');if(args.length%2)throw Error('ARGUMENTS');
 const opts={},seen=new Set(),keys={'--ticks':'ticks','--seed':'seed','--budget':'budget','--scenario':'scenario','--pair':'pair','--direction':'direction','--entry-fee':'entryFeePct','--exit-fee':'exitFeePct'};
 for(let i=0;i<args.length;i+=2){const k=keys[args[i]],v=args[i+1];if(!k||seen.has(k))throw Error('ARGUMENTS');seen.add(k);opts[k]=['ticks','seed','budget'].includes(k)&&/^[1-9][0-9]*$/.test(v)?Number(v):v;}
 console.log(JSON.stringify(await runNetSession(opts)));}catch{console.error('BLOCKED: PAPER input or integrity check');process.exitCode=2;}
}
