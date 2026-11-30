const { ethers } = require('ethers');
const BSC_CHAIN_ID = 56;

function rpcLabel(rawUrl) {
  try { return new URL(rawUrl).host; }
  catch { return 'custom RPC'; }
}

async function withTimeout(promise, ms) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(`timeout after ${ms}ms`)), ms);
      })
    ]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

module.exports = {
  _provider: null, _currentUrl: null,
  async getProvider() {
    if (this._provider) {
      try {
        const network = await this._provider.getNetwork();
        if (network.chainId !== BigInt(BSC_CHAIN_ID)) {
          throw new Error(`wrong chain id: ${network.chainId}`);
        }
        await this._provider.getBlockNumber();
        return this._provider;
      } catch (e) {
        try { await this._provider.destroy(); } catch {}
        this._provider = null;
        this._currentUrl = null;
      }
    }

    const urls = [
      process.env.BSC_RPC_URL,
      'https://bsc-rpc.publicnode.com',
      'https://binance.llamarpc.com',
      'https://rpc.ankr.com/bsc'
    ].filter(Boolean);

    for (const url of [...new Set(urls)]) {
      const label = rpcLabel(url);
      let provider;
      try {
        console.log(`[rpc] checking ${label}`);
        provider = new ethers.JsonRpcProvider(url, undefined, { batchMaxCount: 1 });
        const network = await withTimeout(provider.getNetwork(), 8000);
        if (network.chainId !== BigInt(BSC_CHAIN_ID)) {
          throw new Error(`wrong chain id: ${network.chainId}`);
        }
        await withTimeout(provider.getBlockNumber(), 8000);
        console.log(`[rpc] connected to ${label} (BSC ${BSC_CHAIN_ID})`);
        this._provider = provider;
        this._currentUrl = url;
        return provider;
      } catch (err) {
        if (provider) {
          try { await provider.destroy(); } catch {}
        }
        console.log(`[rpc] unavailable: ${label} (${err.message})`);
      }
    }
    throw new Error('[rpc] Жоден BSC RPC не відповідає.');
  },
  reset() {
    if (this._provider) {
      try { this._provider.destroy(); } catch {}
    }
    this._provider = null;
    this._currentUrl = null;
  },
  getCurrentUrl() { return this._currentUrl ? rpcLabel(this._currentUrl) : null; }
};
