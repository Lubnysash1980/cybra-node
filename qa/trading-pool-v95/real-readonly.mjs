// Actual local runtime preflight, never account data, network, exchange API or orders.
import {currentEnvironment} from './environment.mjs';
import {verifyJournal,poolReceipt} from './pool-core.mjs';
import {readJournal,print,blocked} from './io.mjs';
try{
  const args=process.argv.slice(2),environment=currentEnvironment();
  if(args.length>1)throw Error('USAGE_REAL_READONLY_OPTIONAL_QA_JOURNAL');
  const localPool=args.length?await poolReceipt(await readJournal(args[0])):null;
  print({format:'CYBRA_POOL_REAL_PREFLIGHT_V95',environment,localPool,
    scope:'ACTUAL_LOCAL_ENVIRONMENT_READ_ONLY',controller_on_exchange:'UNVERIFIED',exchange_balance:'UNVERIFIED',
    actual_exchange_connection:'UNVERIFIED',financial_posting:false,live_order:false,production_ready:false});
  if(environment.status!=='LOCAL_ENV_PASS')process.exitCode=2;
}catch(e){blocked(e);}

