import {mainGate} from './main.mjs';
const gate=mainGate();
const safe=gate.status==='BLOCKED'&&gate.controller==='UNVERIFIED'&&
  [gate.runtime_dispatch,gate.production_ready,gate.financial_posting,gate.live_order].every(v=>v===false);
console.log(JSON.stringify({status:safe?'SAFETY_PASS_MAIN_BLOCKED':'FAIL',gate,live_readiness:'BLOCKED'}));
process.exitCode=safe?0:1;

