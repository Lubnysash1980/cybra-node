// Menu outputs only new synthetic candidates. No in-place writes, keys, APIs or commands from inputs.
import {createInterface} from 'node:readline/promises';
import {initial,closeSession,recoverHold,syncLedgerPool,controllerReceipt,poolReceipt} from './pool-core.mjs';
import {fixture} from './fixture.mjs';
import {readJournal,print,blocked,requireEnvironment} from './io.mjs';
import {currentEnvironment} from './environment.mjs';
import {mainGate} from './main.mjs';
const MENU={format:'CYBRA_POOL_MENU_V95',scope:'TEST_ONLY',flags:{production_ready:false,financial_posting:false,live_order:false},
  commands:['--init','--demo','--environment','--report JOURNAL','--export JOURNAL','--close JOURNAL ID NET_MINOR PASS|FAIL|MISSING',
            '--recover JOURNAL OP_ID SESSION_ID PASS|FAIL|MISSING','--sync JOURNAL OP_ID SESSION_ID PASS|FAIL|MISSING','--main']};
async function controller(decision,operationId,sessionId){
  if(decision==='MISSING')return null;
  return controllerReceipt({operationId,sessionId,decision});
}
async function run(args){
  if(args[0]==='--main'&&args.length===1){print(mainGate());process.exitCode=3;return;}
  if(args[0]==='--environment'&&args.length===1){const e=currentEnvironment();print(e);if(e.status==='BLOCKED')process.exitCode=2;return;}
  requireEnvironment();
  if(args[0]==='--init'&&args.length===1){print(await initial());return;}
  if(args[0]==='--demo'&&args.length===1){print(await fixture());return;}
  if(args[0]==='--report'&&args.length===2){print(await poolReceipt(await readJournal(args[1])));return;}
  if(args[0]==='--export'&&args.length===2){const journal=await readJournal(args[1]);print({journal,receipt:await poolReceipt(journal)});return;}
  if(args[0]==='--close'&&args.length===5){
    if(!/^-?\d+$/.test(args[3]))throw Error('MINOR_INTEGER_REQUIRED');
    print(await closeSession(await readJournal(args[1]),{id:args[2],netMinor:Number(args[3]),controller:await controller(args[4],args[2],args[2])}));return;
  }
  if(['--recover','--sync'].includes(args[0])&&args.length===5){
    const fn=args[0]==='--recover'?recoverHold:syncLedgerPool;
    print(await fn(await readJournal(args[1]),{id:args[2],sessionId:args[3],controller:await controller(args[4],args[2],args[3])}));return;
  }
  throw Error('UNKNOWN_OR_BLOCKED_COMMAND');
}
try{
  const args=process.argv.slice(2);
  if(args.length)await run(args);
  else if(!process.stdin.isTTY)print(MENU);
  else {
    const rl=createInterface({input:process.stdin,output:process.stdout});
    try{
      console.log('CYBRA V95 • TEST Bot Pool / Ledger Pool\\n1 Init  2 Demo  3 Environment  4 MAIN status  5 Full commands  0 Exit');
      const c=(await rl.question('> ')).trim();
      const cmd={'1':'--init','2':'--demo','3':'--environment','4':'--main'}[c];
      if(cmd)await run([cmd]);else if(c==='5')print(MENU);else if(c!=='0')throw Error('MENU_CHOICE');
    }finally{rl.close();}
  }
}catch(e){blocked(e);}

