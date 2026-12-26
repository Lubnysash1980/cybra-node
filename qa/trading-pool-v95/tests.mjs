import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,rmSync,symlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {initial,closeSession,recoverHold,syncLedgerPool,controllerReceipt,verifyJournal,mergeJournals,poolReceipt,verifyPoolReceipt,sha256} from './pool-core.mjs';
import {inspectEnvironment} from './environment.mjs';
import {fixture} from './fixture.mjs';
import {mainGate} from './main.mjs';
const r=(op,session,decision='PASS')=>controllerReceipt({operationId:op,sessionId:session,decision});
const close=async(j,id,n,decision='PASS')=>closeSession(j,{id,netMinor:n,controller:decision==='MISSING'?null:await r(id,id,decision)});
const env={nodeVersion:'24.24.0',platform:'linux',arch:'x64',envKeys:[],execArgv:[],webcrypto:true};
test('empty canonical journal',async()=>{const s=await verifyJournal(await initial());assert.equal(s.eventCount,0);assert.equal(s.realizedNetMinor,0);assert.equal(s.financial_posting,false)});
test('profit net half with deterministic odd-cent remainder',async()=>{const s=await verifyJournal(await close(await initial(),'a',8283));assert.equal(s.botPoolMinor,4141);assert.equal(s.traderNetMinor,4142);assert.equal(s.realizedNetMinor,8283)});
test('negative session does not charge pool',async()=>{const s=await verifyJournal(await close(await initial(),'a',-25));assert.equal(s.traderNetMinor,-25);assert.equal(s.poolEntitlementMinor,0)});
test('zero session does not charge pool',async()=>{const s=await verifyJournal(await close(await initial(),'a',0));assert.equal(s.sessions[0].status,'NO_COMMISSION')});
for (const decision of ['FAIL','MISSING']) test('controller '+decision+' preserves owner entitlement in exchange HOLD',async()=>{const s=await verifyJournal(await close(await initial(),'a',200,decision));assert.equal(s.exchangeHoldMinor,100);assert.equal(s.botPoolMinor,0)});
test('forged, mismatched or wrong-scope controller cannot credit pool',async()=>{const good=await r('a','a');for(const c of [{...good,sha256:'0'.repeat(64)},await r('x','a'),{...good,scope:'MAIN'}]){
 const s=await verifyJournal(await closeSession(await initial(),{id:'a',netMinor:100,controller:c}));
 assert.equal(s.exchangeHoldMinor,50);assert.equal(s.botPoolMinor,0);
}});
test('controller object with surplus secret-shaped field is sanitized and HOLD',async()=>{const j=await closeSession(await initial(),{id:'a',netMinor:20,controller:{...await r('a','a'),secret:'never persist'}});
 assert.equal(j.events[0].controller,null);assert.equal(JSON.stringify(j).includes('never persist'),false);assert.equal((await verifyJournal(j)).exchangeHoldMinor,10)});
test('explicit successful recovery transfers only existing HOLD to Bot Pool',async()=>{const j=await close(await initial(),'a',201,'FAIL');const n=await recoverHold(j,{id:'b',sessionId:'a',controller:await r('b','a')});
 const s=await verifyJournal(n);assert.equal(s.exchangeHoldMinor,0);assert.equal(s.botPoolMinor,100);assert.equal((await verifyJournal(j)).exchangeHoldMinor,100)});
test('failed recovery leaves HOLD unchanged',async()=>{const j=await close(await initial(),'a',200,'FAIL');const n=await recoverHold(j,{id:'b',sessionId:'a',controller:await r('b','a','FAIL')});assert.equal((await verifyJournal(n)).exchangeHoldMinor,100)});
test('sync success credits Ledger Pool only once',async()=>{const j=await close(await initial(),'a',200);const inp={id:'b',sessionId:'a',controller:await r('b','a')};
 const n=await syncLedgerPool(j,inp);assert.equal((await verifyJournal(n)).ledgerPoolMinor,100);assert.deepEqual(await syncLedgerPool(n,inp),n);await assert.rejects(syncLedgerPool(n,{id:'c',sessionId:'a',controller:await r('c','a')}))});
test('sync failure keeps Bot Pool; never bypass HOLD',async()=>{const j=await close(await initial(),'a',200);const n=await syncLedgerPool(j,{id:'b',sessionId:'a',controller:null});assert.equal((await verifyJournal(n)).botPoolMinor,100);
 const held=await close(await initial(),'a',200,'FAIL');await assert.rejects(syncLedgerPool(held,{id:'b',sessionId:'a',controller:await r('b','a')}))});
test('same close exact replay idempotent, different close ID conflict',async()=>{const j=await close(await initial(),'a',200);assert.deepEqual(await close(j,'a',200),j);await assert.rejects(close(j,'a',201));assert.equal(j.events.length,1)});
test('integer bounds and overflow rejected without input mutation',async()=>{let j=await initial();for(const amount of [0.25,NaN,Infinity,Number.MAX_SAFE_INTEGER])await assert.rejects(close(j,'a',amount));j=await close(j,'a',1000000000000);await assert.rejects(close(j,'b',1));assert.equal((await verifyJournal(j)).realizedNetMinor,1000000000000)});
test('untrusted extra command/key fields rejected',async()=>{const j=await initial();await assert.rejects(closeSession(j,{id:'a',netMinor:10,controller:null,apiSecret:'do not accept'}));await assert.rejects(verifyJournal({...j,main:true}));});
test('MAIN mutation blocked and event integrity rejected',async()=>{const j=await close(await initial(),'a',100);await assert.rejects(verifyJournal({...j,financial_posting:true}));const n=structuredClone(j);n.events[0].netMinor=101;await assert.rejects(verifyJournal(n));await assert.rejects(verifyJournal({...j,head:'0'.repeat(64)}))});
test('untrusted controller receipt even with rehashed outer event fails',async()=>{const j=await close(await initial(),'a',60);const n=structuredClone(j);n.events[0].controller.sha256='0'.repeat(64);delete n.events[0].sha256;n.events[0].sha256=await sha256(n.events[0]);n.head=n.events[0].sha256;await assert.rejects(verifyJournal(n))});
test('sync accepts only exact-prefix append; divergent HOLD local unchanged',async()=>{const e=await initial();const a=await close(e,'a',10);const b=await close(a,'b',20);assert.equal((await mergeJournals(a,b)).status,'EXTENDED');assert.equal((await mergeJournals(b,a)).status,'LOCAL_AHEAD');const v=await mergeJournals(a,await close(e,'x',10));assert.equal(v.status,'HOLD_DIVERGENT_HISTORY');assert.deepEqual(v.journal,a)});
test('receipts exact and tampering rejected',async()=>{const j=await fixture();const receipt=await poolReceipt(j);assert.equal(await verifyPoolReceipt(j,receipt),true);assert.equal(await verifyPoolReceipt(j,{...receipt,sha256:'0'.repeat(64)}),false);assert.equal(await verifyPoolReceipt(await initial(),receipt),false)});
test('deterministic fixture aggregate and conservation',async()=>{const s=await verifyJournal(await fixture());assert.equal(s.realizedNetMinor,10161);assert.equal(s.traderNetMinor,5020);assert.equal(s.ledgerPoolMinor,4141);assert.equal(s.botPoolMinor,1000);assert.equal(s.exchangeHoldMinor,0);assert.deepEqual(await fixture(),await fixture())});
test('actual environment preflight validates minimum dependencies/failure',()=>{assert.equal(inspectEnvironment(env).status,'LOCAL_ENV_PASS');for(const patch of [{nodeVersion:'20.0.0'},{platform:'unknown'},{arch:'unknown'},{webcrypto:false},{envKeys:['NODE_OPTIONS']},{execArgv:['--loader=x']}])assert.equal(inspectEnvironment({...env,...patch}).status,'BLOCKED');assert.equal(inspectEnvironment({...env,envKeys:['EXCHANGE_API_SECRET']}).status,'LOCAL_ENV_PASS')});
test('MAIN hard block cannot be activated by environment',()=>{const gate=mainGate();assert.equal(gate.status,'BLOCKED');assert.equal(gate.financial_posting,false);assert.equal(gate.live_order,false);assert.equal(gate.runtime_dispatch,false)});
test('executable menu, read-only verifier, real preflight, sync, and MAIN gates',async()=>{
 const folder=mkdtempSync(join(tmpdir(),'cybra-pool-qa-'));try{
 const run=(script,...args)=>spawnSync(process.execPath,[new URL(script,import.meta.url).pathname,...args],{env:{PATH:process.env.PATH,HOME:folder},timeout:10000,encoding:'utf8'});
 const menu=run('menu.mjs','--demo');assert.equal(menu.status,0,menu.stderr);const j=JSON.parse(menu.stdout);assert.deepEqual(j,await fixture());const f=join(folder,'journal.json');writeFileSync(f,menu.stdout);
 const receipt=join(folder,'receipt.json');writeFileSync(receipt,JSON.stringify(await poolReceipt(j)));
 const exported=run('menu.mjs','--export',f);assert.equal(exported.status,0);const bundle=JSON.parse(exported.stdout);assert.deepEqual(bundle,{journal:j,receipt:await poolReceipt(j)});const bundleFile=join(folder,'bundle.json');writeFileSync(bundleFile,exported.stdout);assert.equal(run('verify.mjs',bundleFile).status,0);writeFileSync(bundleFile,JSON.stringify({...bundle,receipt:{...bundle.receipt,sha256:'0'.repeat(64)}}));assert.equal(run('verify.mjs',bundleFile).status,2);
 const checked=run('verify.mjs',f,receipt);assert.equal(checked.status,0,checked.stdout);assert.equal(JSON.parse(checked.stdout).verification,'LOCAL_READ_ONLY');
 const real=run('real-readonly.mjs',f);assert.equal(real.status,0);assert.equal(JSON.parse(real.stdout).exchange_balance,'UNVERIFIED');
 assert.equal(JSON.parse(run('sync.mjs',f,f).stdout).status,'IDENTICAL');
 assert.equal(run('main.mjs','--enable').status,3);assert.equal(run('menu.mjs','--main').status,3);assert.equal(run('verify-main.mjs').status,0);
 assert.equal(run('menu.mjs','--withdraw','500').status,2);
 const sym=join(folder,'link.json');symlinkSync(f,sym);assert.equal(run('verify.mjs',sym).status,2);
 writeFileSync(receipt,JSON.stringify({format:'bad'}));assert.equal(run('verify.mjs',f,receipt).status,2);
 }finally{rmSync(folder,{recursive:true,force:true})}
});

