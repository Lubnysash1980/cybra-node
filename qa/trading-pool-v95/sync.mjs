import {mergeJournals,poolReceipt} from './pool-core.mjs';
import {readJournal,print,blocked,requireEnvironment} from './io.mjs';
try{
  requireEnvironment();
  const args=process.argv.slice(2);
  if(args.length!==2)throw Error('USAGE_SYNC_LOCAL_INCOMING');
  const result=await mergeJournals(await readJournal(args[0]),await readJournal(args[1]));
  print({...result,receipt:await poolReceipt(result.journal)});
  if(result.status==='HOLD_DIVERGENT_HISTORY')process.exitCode=3;
}catch(e){blocked(e);}

