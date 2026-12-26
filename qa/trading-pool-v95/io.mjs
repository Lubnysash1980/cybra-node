import fs from 'node:fs';
import {verifyJournal,verifyPoolReceipt} from './pool-core.mjs';
import {currentEnvironment} from './environment.mjs';
export function readJson(path) {
  if(typeof path!=='string'||path.length>4096)throw Error('FILE_PATH');
  const before=fs.lstatSync(path);
  if(!before.isFile()||before.isSymbolicLink()||before.size>2_000_000) throw Error('FILE_SCOPE');
  const fd=fs.openSync(path,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW||0));
  try{
    const st=fs.fstatSync(fd);
    if(!st.isFile()||st.dev!==before.dev||st.ino!==before.ino||st.size>2_000_000)throw Error('FILE_CHANGED');
    const data=Buffer.alloc(st.size+1);
    const bytes=fs.readSync(fd,data,0,data.length,0);
    if(bytes!==st.size||fs.fstatSync(fd).size!==st.size)throw Error('FILE_CHANGED');
    return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(data.subarray(0,bytes)));
  }finally{fs.closeSync(fd);}
}
export const print=payload=>console.log(JSON.stringify(payload,null,2));
export function requireEnvironment(){
  if(currentEnvironment().status!=='LOCAL_ENV_PASS')throw Error('ENVIRONMENT_BLOCKED');
}
export function blocked(err){
  const msg=String(err?.message||'UNKNOWN');
  // Never leak path, secret or arbitrary input via error messages.
  const code=/^[A-Z][A-Z0-9_]{1,80}$/.test(msg)?msg:'INPUT_OR_IO_ERROR';
  print({status:'BLOCKED',code,financial_posting:false,live_order:false});
  process.exitCode=2;
}

export async function readJournal(path) {
  const value=readJson(path);
  if(value&&typeof value==='object'&&Object.hasOwn(value,'journal')){
    if(Object.keys(value).length!==2||!Object.hasOwn(value,'receipt')||
       !(await verifyPoolReceipt(value.journal,value.receipt)))throw Error('BUNDLE_RECEIPT_MISMATCH');
    return value.journal;
  }
  await verifyJournal(value);return value;
}

