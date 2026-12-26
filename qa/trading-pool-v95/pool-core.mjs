/* CYBRA V95: append-only synthetic minor-unit pool, no I/O or real money. */
export const FORMAT = 'CYBRA_POOL_JOURNAL_V95';
const CONTROLLER_FORMAT = 'CYBRA_POOL_CONTROLLER_FIXTURE_V95';
const SCOPE = 'TEST_ONLY';
const LIMIT = 1_000_000_000_000;
const MAX_EVENTS = 1000;
const ID = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/;
const HEX = /^[0-9a-f]{64}$/;
const canonical = value => {
  if (Array.isArray(value)) return '['+value.map(canonical).join(',')+']';
  if (value && typeof value === 'object')
    return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
  return JSON.stringify(value);
};
export async function sha256(value) {
  const b = typeof value === 'string' ? new TextEncoder().encode(value) : new TextEncoder().encode(canonical(value));
  return Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', b)),x=>x.toString(16).padStart(2,'0')).join('');
}
function exact(obj,keys) {
  return obj && typeof obj==='object' && !Array.isArray(obj) &&
    Object.keys(obj).length===keys.length && keys.every(k=>Object.hasOwn(obj,k));
}
function assert(test,code) { if(!test) throw Error(code); }
const id = x=>typeof x==='string'&&ID.test(x);
const minor = x=>Number.isSafeInteger(x)&&Math.abs(x)<=LIMIT;
const hex = x=>typeof x==='string'&&HEX.test(x);
const clone = x=>JSON.parse(JSON.stringify(x));
const genesis = ()=>sha256({format:FORMAT,scope:SCOPE,financial_posting:false,live_order:false});
export async function initial() {
  return {format:FORMAT,scope:SCOPE,events:[],head:await genesis(),financial_posting:false,live_order:false};
}
export async function controllerReceipt({operationId,sessionId,decision}) {
  assert(id(operationId)&&id(sessionId)&&['PASS','FAIL'].includes(decision),'CONTROLLER_SCHEMA');
  const b={format:CONTROLLER_FORMAT,scope:SCOPE,operationId,sessionId,decision,controller:'SYNTHETIC_FIXTURE',financial_posting:false,live_order:false};
  return {...b,sha256:await sha256(b)};
}
async function controllerValid(c,operationId,sessionId) {
  if(!exact(c,['format','scope','operationId','sessionId','decision','controller','financial_posting','live_order','sha256'])||
     c.format!==CONTROLLER_FORMAT||c.scope!==SCOPE||c.operationId!==operationId||c.sessionId!==sessionId||
     c.controller!=='SYNTHETIC_FIXTURE'||!['PASS','FAIL'].includes(c.decision)||c.financial_posting!==false||
     c.live_order!==false||!hex(c.sha256)) return false;
  const {sha256:hash,...body}=c;
  return await sha256(body)===hash;
}
async function apply(state,event) {
  const {kind,id:op,sessionId,controller}=event;
  const good=controller!==null && await controllerValid(controller,op,sessionId);
  assert(controller===null||good,'CONTROLLER_INTEGRITY');
  const pass=good&&controller.decision==='PASS';
  const a=state.sessions.get(sessionId);
  switch(kind){
    case 'CLOSE': {
      assert(!a && minor(event.netMinor),'SESSION_DUPLICATE_OR_AMOUNT');
      const pool=Math.floor(Math.max(0,event.netMinor)/2);
      const trader=event.netMinor-pool;
      state.sessions.set(sessionId,{sessionId,netMinor:event.netMinor,traderNetMinor:trader,poolEntitlementMinor:pool,
        exchangeHoldMinor:pass?0:pool,botPoolMinor:pass?pool:0,ledgerPoolMinor:0,
        status:pool===0?'NO_COMMISSION':pass?'BOT_POOL_QA':'EXCHANGE_HOLD_QA'});
      break;
    }
    case 'RECOVER_HOLD': {
      assert(a&&a.exchangeHoldMinor>0,'NO_HOLD');
      if(pass){a.botPoolMinor+=a.exchangeHoldMinor;a.exchangeHoldMinor=0;a.status='BOT_POOL_QA';}
      break;
    }
    case 'SYNC_LEDGER': {
      assert(a&&a.botPoolMinor>0,'NO_BOT_POOL');
      if(pass){a.ledgerPoolMinor+=a.botPoolMinor;a.botPoolMinor=0;a.status='LEDGER_POOL_QA';}
      break;
    }
    default: throw Error('EVENT_KIND');
  }
}
function summary(sessions) {
  const rows=Array.from(sessions.values());
  const totals={realizedNetMinor:0,traderNetMinor:0,exchangeHoldMinor:0,botPoolMinor:0,ledgerPoolMinor:0,poolEntitlementMinor:0};
  for(const r of rows) for(const k of Object.keys(totals)) totals[k]+=r[k==='realizedNetMinor'?'netMinor':k];
  for(const v of Object.values(totals)) assert(minor(v),'TOTAL_LIMIT');
  assert(totals.realizedNetMinor===totals.traderNetMinor+totals.exchangeHoldMinor+totals.botPoolMinor+totals.ledgerPoolMinor,'CONSERVATION');
  assert(totals.poolEntitlementMinor===totals.exchangeHoldMinor+totals.botPoolMinor+totals.ledgerPoolMinor,'POOL_CONSERVATION');
  return {...totals,sessions:rows,scope:SCOPE,financial_posting:false,live_order:false};
}
const eventKeys=['seq','prev','kind','id','sessionId','controller','sha256'];
export async function verifyJournal(journal) {
  assert(exact(journal,['format','scope','events','head','financial_posting','live_order']) &&
    journal.format===FORMAT&&journal.scope===SCOPE&&Array.isArray(journal.events)&&journal.events.length<=MAX_EVENTS&&
    journal.financial_posting===false&&journal.live_order===false&&hex(journal.head),'JOURNAL_SCHEMA');
  let prev=await genesis();
  const state={ids:new Set(),sessions:new Map()};
  for (let i=0;i<journal.events.length;i++) {
    const event=journal.events[i];const keys=event?.kind==='CLOSE'?[...eventKeys,'netMinor']:eventKeys;
    assert(exact(event,keys)&&event.seq===i+1&&event.prev===prev&&hex(event.sha256)&&
      id(event.id)&&id(event.sessionId)&&!state.ids.has(event.id),'EVENT_SCHEMA_OR_DUPLICATE');
    const {sha256:hash,...body}=event;
    assert(await sha256(body)===hash,'EVENT_SHA');
    await apply(state,event);
    state.ids.add(event.id);prev=hash;
  }
  assert(journal.head===prev,'HEAD_SHA');
  return {status:'PASS',head:journal.head,eventCount:journal.events.length,...summary(state.sessions)};
}
async function append(journal,kind,input) {
  await verifyJournal(journal);
  const close=kind==='CLOSE';
  assert(exact(input,close?['id','netMinor','controller']:['id','sessionId','controller'])&&id(input.id),'INPUT_SCHEMA');
  const sessionId=close?input.id:input.sessionId;
  assert(id(sessionId)&&(!close||minor(input.netMinor)),'INPUT_VALUE');
  const controller=await controllerValid(input.controller,input.id,sessionId)?clone(input.controller):null;
  const payload={kind,id:input.id,sessionId,controller,...(close?{netMinor:input.netMinor}:{})};
  const existing=journal.events.find(e=>e.id===input.id);
  if(existing){
    const {seq,prev,sha256:hash,...old}=existing;
    assert(canonical(old)===canonical(payload),'DUPLICATE_CONFLICT');
    return clone(journal);
  }
  assert(journal.events.length<MAX_EVENTS,'EVENT_LIMIT');
  const body={seq:journal.events.length+1,prev:journal.head,...payload};
  const event={...body,sha256:await sha256(body)};
  const next={...clone(journal),events:[...clone(journal.events),event],head:event.sha256};
  await verifyJournal(next);
  return next;
}
export const closeSession=(journal,input)=>append(journal,'CLOSE',input);
export const recoverHold=(journal,input)=>append(journal,'RECOVER_HOLD',input);
export const syncLedgerPool=(journal,input)=>append(journal,'SYNC_LEDGER',input);
export async function mergeJournals(local,incoming) {
  await verifyJournal(local);await verifyJournal(incoming);
  const common=Math.min(local.events.length,incoming.events.length);
  for(let i=0;i<common;i++) if(local.events[i].sha256!==incoming.events[i].sha256)
    return {status:'HOLD_DIVERGENT_HISTORY',journal:clone(local),financial_posting:false,live_order:false};
  return {status:local.events.length===incoming.events.length?'IDENTICAL':incoming.events.length>local.events.length?'EXTENDED':'LOCAL_AHEAD',
    journal:clone(incoming.events.length>local.events.length?incoming:local),financial_posting:false,live_order:false};
}
export async function poolReceipt(journal) {
  const state=await verifyJournal(journal);
  const body={format:'CYBRA_POOL_RECEIPT_V95',scope:SCOPE,journalHead:journal.head,state,financial_posting:false,live_order:false};
  return {...body,sha256:await sha256(body)};
}
export async function verifyPoolReceipt(journal,receipt) {
  return exact(receipt,['format','scope','journalHead','state','financial_posting','live_order','sha256'])&&
    canonical(await poolReceipt(journal))===canonical(receipt);
}

