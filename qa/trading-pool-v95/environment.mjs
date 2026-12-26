// Read-only checks of local runtime; never inspect secret values or start services.
export function inspectEnvironment({nodeVersion,platform,arch,envKeys,execArgv,webcrypto}) {
  const errors=[];
  if(typeof nodeVersion!=='string'||!/^\d+\.\d+\.\d+$/.test(nodeVersion)||Number(nodeVersion.split('.')[0])<22) errors.push('NODE_22_REQUIRED');
  if(!['linux','android','darwin','win32'].includes(platform)) errors.push('PLATFORM_UNVERIFIED');
  if(!['x64','arm64','arm','ia32'].includes(arch)) errors.push('ARCH_UNVERIFIED');
  if(webcrypto!==true) errors.push('WEBCRYPTO_UNAVAILABLE');
  if(!Array.isArray(envKeys)||envKeys.some(k=>['NODE_OPTIONS','NODE_PATH','LD_PRELOAD','DYLD_INSERT_LIBRARIES'].includes(k))) errors.push('ENVIRONMENT_OVERRIDE_PRESENT');
  if(!Array.isArray(execArgv)||execArgv.some(k=>/^(-r|--require|--import|--loader|--experimental-loader|--inspect|--eval|--input-type)/.test(k))) errors.push('RUNTIME_OVERRIDE_PRESENT');
  return {format:'CYBRA_POOL_ENV_V95',scope:'LOCAL_READ_ONLY',status:errors.length?'BLOCKED':'LOCAL_ENV_PASS',errors,
    dependencies:'NODE_BUILTINS_ONLY',platform,arch,nodeVersion,physical_device_verified:false,exchange_account_verified:false,
    live_financial_state:'UNVERIFIED',production_ready:false,financial_posting:false,live_order:false};
}
export function currentEnvironment() {
  return inspectEnvironment({nodeVersion:process.versions.node,platform:process.platform,arch:process.arch,
    envKeys:Object.keys(process.env),execArgv:process.execArgv,webcrypto:!!globalThis.crypto?.subtle});
}

