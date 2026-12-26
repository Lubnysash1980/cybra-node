// Separate, read-only verifier. Recompute journal plus canonical receipt.
import {verifyJournal,verifyPoolReceipt,poolReceipt} from './pool-core.mjs';
import {readJson,readJournal,print,blocked,requireEnvironment} from './io.mjs';
try{
  requireEnvironment();
  const [path,receiptPath,...rest]=process.argv.slice(2);
  if(!path||rest.length)throw Error('USAGE_VERIFY_JOURNAL_OPTIONAL_RECEIPT');
  const journal=await readJournal(path);const state=await verifyJournal(journal);
  if(receiptPath&&!(await verifyPoolReceipt(journal,readJson(receiptPath))))throw Error('RECEIPT_MISMATCH');
  // Independent arithmetic verifies the per-session accounting invariants.
  let net=0,split=0;
  for(const row of state.sessions){
    net+=row.netMinor;
    split+=Math.floor(Math.max(0,row.netMinor)/2);
    if(row.traderNetMinor!==row.netMinor-row.poolEntitlementMinor||
       row.exchangeHoldMinor+row.botPoolMinor+row.ledgerPoolMinor!==row.poolEntitlementMinor||
       row.poolEntitlementMinor!==Math.floor(Math.max(0,row.netMinor)/2)||
       [row.exchangeHoldMinor,row.botPoolMinor,row.ledgerPoolMinor].filter(n=>n>0).length>1)
       throw Error('INDEPENDENT_ARITHMETIC');
  }
  if(net!==state.realizedNetMinor||split!==state.poolEntitlementMinor)throw Error('INDEPENDENT_TOTALS');
  print({...await poolReceipt(journal),verification:'LOCAL_READ_ONLY'});
}catch(e){blocked(e);}

