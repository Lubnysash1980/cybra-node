import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const sha=v=>createHash('sha256').update(v).digest('hex');
const PINNED={
  "sections.json": "2aeaf49e4825da17b0de8dc3a45eea57adb5ec8f198cb5474602ad3491d85a67",
  "qa-blockchain-binary-mixer.mjs": "195b5ccb4bb4a72b62c7ce5a466a6ca476b286dc27f7fc320e5b732e873370e2",
  "qa-bot-unified.mjs": "3beb9b20d2c28012d485c8ce64dad3baf561f757db4fc5606c8930a6741e5366",
  "qa-bot-multisymbol.mjs": "eb67040a656a9d284b6b23de1ae5ec7dab8c137320538c11220986f85ea38329",
  "qa-bot-original.mjs": "ef5bc003c1ad71098a5038d4dc391f9ec318032ab2f78fcca10b1ccef6483100"
};
const args=process.argv.slice(2);if(args[0]!=='--paper-only'||args.length!==1&&args.length!==3||args.length===3&&args[1]!=='--ticks')throw Error('PAPER_ONLY');
const ticks=args.length===3?Number(args[2]):180;if(!Number.isSafeInteger(ticks)||ticks<1||ticks>600)throw Error('TICK_LIMIT');
for(const [name,pin] of Object.entries(PINNED)){if(sha(readFileSync(new URL(name,import.meta.url)))!==pin)throw Error('SOURCE_PIN '+name);}
const [{qaOriginalBotFactory:o},{qaBotMultiFactory:m},{qaUnifiedBotFactory:u},{qaBinaryMixerFactory:x}]=await Promise.all([import('./qa-bot-original.mjs'),import('./qa-bot-multisymbol.mjs'),import('./qa-bot-unified.mjs'),import('./qa-blockchain-binary-mixer.mjs')]);
const audit=JSON.parse(readFileSync(new URL('sections.json',import.meta.url),'utf8'));
if(audit.rows.length!==54||audit.section_sha256_verified!==54)throw Error('SECTION_INVENTORY');
const base=1798240000000,prices={DOGEUSDT:.15,BTCUSDT:100000,ETHUSDT:3500,SOLUSDT:140},bot=u(o,m,x,{mode:'core'});let stopped=false;
process.once('SIGTERM',()=>{stopped=true;});process.once('SIGINT',()=>{stopped=true;});
let processed=0;for(let i=1;i<=ticks&&!stopped;i++){const t=base+i*1000;if(i%20===1)await bot.checkpointFixture(1000+i,t,{mismatch:i%100===81});for(const symbol of bot.symbols){const p=prices[symbol]*(1+.014*Math.sin(i/8)+.004*Math.sin(i*17)),v=i%8<4?90000:310000;await bot.submit({symbol,id:i,ts:t,a:p,b:i%23===0?p*1.1:p*(1+.0001*Math.sin(i)),volume:v});}processed++;await new Promise(resolve=>setImmediate(resolve));}
const z=bot.stop(),rows=z.rows.map(r=>({symbol:r.symbol,accepted:r.accepted,rejected:r.rejected,opened:r.paper.opened,closed:r.paper.closed,open:r.paper.open,clean_pnl:r.paper.clean_pnl,fees:r.paper.fees,wins:r.stats.wins,losses:r.stats.losses,exposure:r.exposure,candles:r.completedCandles}));
if(!rows.every(r=>r.open===null&&r.opened===r.closed&&r.exposure.long+r.exposure.short===0)||Math.abs(z.combined_cash-(40000+z.trader_net))>1e-6||z.combined_pool!==Math.floor(Math.max(0,Math.round(z.combined_clean_pnl*100))/2)/100)throw Error('RECONCILIATION');
const out={format:'CYBRA_NODE_UNIFIED_PAPER_V91',scope:'SYNTHETIC_FIXTURE',status:'ISOLATED_ORIGINAL_COMPONENTS_PASS',source_pins:PINNED,sections_total:54,sections_executed_or_adapted:17,sections_review_or_quarantine:37,ticks_requested:ticks,rounds:processed,accepted:z.seen,noise_rejected:z.noise_rejected,entry_gate_held:z.entry_gate_held,checkpoint_tests:z.checkpoint_tests,safe_stop:z.stopped,clean_pnl:z.combined_clean_pnl,owner_pool:z.combined_pool,trader_net:z.trader_net,cash:z.combined_cash,rows,full_legacy_bot_executed:false,financial_posting:false,live_order:false,production_ready:false,pm2_verified:false};console.log(JSON.stringify({...out,sha256:sha(JSON.stringify(out))}));
