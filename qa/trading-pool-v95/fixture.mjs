import {initial,controllerReceipt,closeSession,recoverHold,syncLedgerPool,poolReceipt} from './pool-core.mjs';
import {pathToFileURL} from 'node:url';
export async function fixture(){
  let j=await initial();
  j=await closeSession(j,{id:'session-a',netMinor:8283,controller:await controllerReceipt({operationId:'session-a',sessionId:'session-a',decision:'PASS'})});
  j=await closeSession(j,{id:'session-b',netMinor:2001,controller:null});
  j=await recoverHold(j,{id:'recover-b',sessionId:'session-b',controller:await controllerReceipt({operationId:'recover-b',sessionId:'session-b',decision:'PASS'})});
  j=await syncLedgerPool(j,{id:'sync-a',sessionId:'session-a',controller:await controllerReceipt({operationId:'sync-a',sessionId:'session-a',decision:'PASS'})});
  j=await closeSession(j,{id:'session-c',netMinor:-123,controller:null});
  return j;
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
  console.log(JSON.stringify(await fixture()));
}

