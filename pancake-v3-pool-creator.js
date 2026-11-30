require('dotenv').config();
const { ethers } = require('ethers');
const { SignClient } = require('@walletconnect/sign-client');
const qrcode = require('qrcode-terminal');
const { input, select, confirm } = require('@inquirer/prompts');
const { Token } = require('@pancakeswap/swap-sdk-core');
const { ChainId } = require('@pancakeswap/chains');
const { Pool, Position, NonfungiblePositionManager, FeeAmount, nearestUsableTick, Percent } = require('@pancakeswap/v3-sdk');

// ========== КОНСТАНТИ ==========
const CHAIN_ID = 'eip155:56';
const NFPM_V3 = '0x46A15B0b27311cedF172AB29E4f4766fbE7F4364';
const FACTORY_V3 = '0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865';
const MAX_TICK = 887272;

// Shared BSC RPC manager: validates chain ID and falls back across endpoints.
const rpcManager = require('./modules/rpc');

let provider, rpcUrl, signClient, session, account;

// ========== ABI ІНТЕРФЕЙСИ ==========
const factoryInterface = new ethers.Interface(['function getPool(address,address,uint24) view returns (address)']);
const nfpmInterface = new ethers.Interface(['function createAndInitializePoolIfNecessary(address,address,uint24,uint160) payable returns (address)']);
const poolInterface = new ethers.Interface([
  'function slot0() view returns (uint160 sqrtPriceX96, int24 tick, uint16, uint16, uint16, uint32, bool)',
  'function liquidity() view returns (uint128)'
]);

// ========== 1. RPC ==========
async function initProvider() {
  try {
    provider = await rpcManager.getProvider();
    rpcUrl = rpcManager.getCurrentUrl();
    const network = await provider.getNetwork();
    const block = await provider.getBlockNumber();
    if (network.chainId !== 56n) throw new Error(`wrong chain id: ${network.chainId}`);
    console.log(`✅ BSC RPC підключено: ${rpcUrl}; block ${block}`);
  } catch (e) {
    throw new Error(`BSC RPC unavailable: ${e.message}`);
  }
}

// ========== 2. ГАМАНЕЦЬ (ОНОВЛЕНО: ОКРЕМІ ЛІНКИ) ==========
async function connectWallet() {
  signClient = await SignClient.init({
    projectId: process.env.WC_PROJECT_ID,
    metadata: { name: 'Pancake V3 Ultimate AutoFix', description: 'Termux', url: 'https://localhost', icons: [] },
  });
  
  const { uri, approval } = await signClient.connect({
    optionalNamespaces: { eip155: { methods: ['eth_sendTransaction'], chains: [CHAIN_ID], events: [] } },
  });

  console.log('\n📱 Відскануйте QR-код у гаманці:');
  qrcode.generate(uri, { small: true });

  // Кодуємо URI для передачі в посилання
  const encodedUri = encodeURIComponent(uri);

  console.log('\n🔗 АБО НАТИСНІТЬ НА ПОСИЛАННЯ НИЖЧЕ (в Termux вони клікабельні):');
  
  // --- ОКРЕМИЙ ЛІНК ДЛЯ METAMASK ---
  console.log('\n🦊 MetaMask:');
  console.log(`   https://metamask.app.link/wc?uri=${encodedUri}`);
  console.log(`   (Альтернатива, якщо вище не працює):`);
  console.log(`   metamask://wc?uri=${encodedUri}`);

  // --- ОКРЕМИЙ ЛІНК ДЛЯ TRUST WALLET ---
  console.log('\n🛡️ Trust Wallet:');
  console.log(`   https://link.trustwallet.com/wc?uri=${encodedUri}`);
  
  console.log('\n⏳ Очікуємо підтвердження підключення в гаманці...');
  
  session = await approval();
  account = session.namespaces.eip155.accounts[0].split(':')[2];
  console.log('\n✅ Гаманець успішно підключено:', account);
}

// ========== 3. ВІДПРАВКА ТА СИРІ ВИКЛИКИ ==========
async function sendTx(tx, actionName = 'Транзакція') {
  console.log(`\n👉 Підтвердіть у гаманці: ${actionName}`);
  const hash = await signClient.request({
    topic: session.topic, chainId: CHAIN_ID,
    request: { method: 'eth_sendTransaction', params: [tx] },
  });
  if (typeof hash !== 'string' || !/^0x[0-9a-fA-F]{64}$/.test(hash)) {
    throw new Error('Wallet returned an invalid transaction hash');
  }
  console.log(`📤 Відправлено: ${hash}; очікуємо підтвердження...`);
  const receipt = await provider.waitForTransaction(hash, 1, 120000);
  if (!receipt) throw new Error('Transaction confirmation timed out; check the wallet/explorer before retrying');
  if (receipt.status !== 1) throw new Error('Transaction reverted on-chain');
  console.log(`✅ Підтверджено в блоці ${receipt.blockNumber}`);
  return hash;
}

async function safeGetPool(token0, token1, fee) {
  const data = factoryInterface.encodeFunctionData('getPool', [token0, token1, fee]);
  let lastError;
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const res = await provider.call({ to: FACTORY_V3, data });
      if (!res || res === '0x' || res === '0x0') throw new Error('EMPTY_RESPONSE');
      return factoryInterface.decodeFunctionResult('getPool', res)[0];
    } catch (e) {
      lastError = e;
      const retryable = e.code === 'BUFFER_OVERRUN' ||
        String(e.message).includes('cannot slice') || e.message === 'EMPTY_RESPONSE';
      if (!retryable || attempt === 3) break;
      console.log(`⚠️ RPC response invalid; retry ${attempt}/3...`);
      await new Promise(r => setTimeout(r, 1500 * attempt));
    }
  }
  throw new Error(`Unable to read PancakeSwap V3 pool after 3 attempts: ${lastError?.message || 'unknown error'}`);
}

async function safeCheckCreatePool(token0, token1, fee, sqrtPriceX96) {
  const data = nfpmInterface.encodeFunctionData('createAndInitializePoolIfNecessary', [token0, token1, fee, sqrtPriceX96]);
  try {
    await provider.call({ from: account, to: NFPM_V3, data });
    return true;
  } catch (e) {
    if (e.code === 'BUFFER_OVERRUN' || e.message.includes('cannot slice') || e.data === '0x' || e.message.includes('reverted')) {
      return false;
    }
    throw e;
  }
}

// No automatic token-owner/admin mutations are attempted by this script.
// Token restrictions must be diagnosed from the verified contract source and
// handled by the contract owner through a separately reviewed process.

function sqrtBigInt(value) {
  if (value < 0n) throw new Error('Cannot take square root of a negative value');
  if (value < 2n) return value;
  let x0 = value >> 1n;
  let x1 = (x0 + value / x0) >> 1n;
  while (x1 < x0) {
    x0 = x1;
    x1 = (x0 + value / x0) >> 1n;
  }
  return x0;
}

function sqrtPriceX96FromQuotePrice(priceHuman, decimals0, decimals1, token0IsCybra) {
  const price18 = ethers.parseUnits(String(priceHuman), 18);
  if (price18 <= 0n) throw new Error('Initial price must be greater than zero');
  const unit18 = 10n ** 18n;
  const unit0 = 10n ** BigInt(decimals0);
  const unit1 = 10n ** BigInt(decimals1);
  // User enters quote-token units per one CYBRA token.
  const numerator = token0IsCybra ? price18 * unit1 : unit18 * unit1;
  const denominator = token0IsCybra ? unit18 * unit0 : price18 * unit0;
  const q96 = 1n << 96n;
  const ratioX192 = (numerator * q96 * q96) / denominator;
  if (ratioX192 <= 0n) throw new Error('Initial price is outside supported precision');
  return sqrtBigInt(ratioX192);
}

// ========== 5. ОСНОВНА ЛОГІКА СТВОРЕННЯ ПУЛУ ==========
async function createV3PoolAndPosition(tokenAddr, quoteAddr, feeTier, amountHuman, priceIncreasePercent, initialPriceHuman) {
  if (!ethers.isAddress(tokenAddr) || !ethers.isAddress(quoteAddr)) throw new Error('Invalid token address');
  if (tokenAddr.toLowerCase() === quoteAddr.toLowerCase()) throw new Error('Token and quote addresses must differ');
  if (!Number.isFinite(Number(amountHuman)) || Number(amountHuman) <= 0) throw new Error('Token amount must be greater than zero');
  if (!Number.isFinite(priceIncreasePercent) || priceIncreasePercent <= 0 || priceIncreasePercent > 1000) {
    throw new Error('Position price range must be between 0 and 1000 percent');
  }
  if (!Number.isFinite(Number(initialPriceHuman)) || Number(initialPriceHuman) <= 0) {
    throw new Error('Enter a valid initial quote-token price for one CYBRA token');
  }
  const erc20Abi = ['function decimals() view returns (uint8)'];
  const decToken = await new ethers.Contract(tokenAddr, erc20Abi, provider).decimals();
  const decQuote = await new ethers.Contract(quoteAddr, erc20Abi, provider).decimals();

  let token0Addr, token1Addr, dec0, dec1;
  if (tokenAddr.toLowerCase() < quoteAddr.toLowerCase()) {
    token0Addr = tokenAddr; token1Addr = quoteAddr; dec0 = decToken; dec1 = decQuote;
  } else {
    token0Addr = quoteAddr; token1Addr = tokenAddr; dec0 = decQuote; dec1 = decToken;
  }

  const token0 = new Token(ChainId.BSC, token0Addr, Number(dec0));
  const token1 = new Token(ChainId.BSC, token1Addr, Number(dec1));

  console.log('\n⏳ Перевіряємо наявність пулу...');
  let poolAddress = await safeGetPool(token0Addr, token1Addr, feeTier);

  if (poolAddress === ethers.ZeroAddress) {
    console.log('🆕 Пул не існує. Перевіряємо можливість створення...');
    const token0IsCybra = tokenAddr.toLowerCase() === token0Addr.toLowerCase();
    const sqrtPriceX96 = sqrtPriceX96FromQuotePrice(initialPriceHuman, dec0, dec1, token0IsCybra);
    const canCreate = await safeCheckCreatePool(token0Addr, token1Addr, feeTier, sqrtPriceX96);

    if (!canCreate) {
      throw new Error('Read-only simulation rejected pool initialization. No token settings were changed and no transaction was sent. Verify token restrictions, token ordering, fee tier, and initial price.');
    }

    console.log('✅ Read-only simulation passed. Review the wallet prompt carefully before approving pool initialization.');
    const data = nfpmInterface.encodeFunctionData('createAndInitializePoolIfNecessary', [token0Addr, token1Addr, feeTier, sqrtPriceX96.toString()]);
    await sendTx({ from: account, to: NFPM_V3, data, value: '0x0' }, 'Створення пулу V3');

    console.log('⏳ Чекаємо 5 секунд...');
    await new Promise(r => setTimeout(r, 5000));
    poolAddress = await safeGetPool(token0Addr, token1Addr, feeTier);
  }

  if (poolAddress === ethers.ZeroAddress) throw new Error('Пул досі не створено.');

  console.log('✅ Пул існує:', poolAddress);

  const slot0Data = poolInterface.encodeFunctionData('slot0');
  const liqData = poolInterface.encodeFunctionData('liquidity');
  const [slot0Res, liqRes] = await Promise.all([
    provider.call({ to: poolAddress, data: slot0Data }),
    provider.call({ to: poolAddress, data: liqData })
  ]);
  const slot0 = poolInterface.decodeFunctionResult('slot0', slot0Res);
  const liquidity = poolInterface.decodeFunctionResult('liquidity', liqRes)[0];

  const pool = new Pool(token0, token1, feeTier, slot0.sqrtPriceX96.toString(), liquidity.toString(), slot0.tick);
  const tickSpacing = pool.tickSpacing;
  const delta = Math.round(Math.log(1 + priceIncreasePercent / 100) / Math.log(1.0001));

  let tickLower = nearestUsableTick(slot0.tick + delta, tickSpacing);
  let tickUpper = nearestUsableTick(slot0.tick + delta * 2, tickSpacing);
  if (tickLower <= slot0.tick) {
    tickLower = nearestUsableTick(slot0.tick + tickSpacing, tickSpacing);
    tickUpper = nearestUsableTick(slot0.tick + tickSpacing * 2, tickSpacing);
  }

  const isToken0 = tokenAddr.toLowerCase() === token0Addr.toLowerCase();
  const amountDesired = ethers.parseUnits(amountHuman, isToken0 ? dec0 : dec1);

  const position = Position.fromAmounts({
    pool, tickLower, tickUpper, amount0: isToken0 ? amountDesired.toString() : '0', amount1: !isToken0 ? amountDesired.toString() : '0', useFullPrecision: false,
  });

  const mintAmounts = position.mintAmounts;
  
  for (const [addr, amt] of [[token0Addr, mintAmounts.amount0], [token1Addr, mintAmounts.amount1]]) {
    if (BigInt(amt.toString()) > 0n) {
      const erc20 = new ethers.Contract(addr, ['function allowance(address,address) view returns (uint)', 'function approve(address,uint) returns (bool)'], provider);
      const allow = await erc20.allowance(account, NFPM_V3);
      if (allow < BigInt(amt.toString())) {
        await sendTx({ from: account, to: addr, data: erc20.interface.encodeFunctionData('approve', [NFPM_V3, amt.toString()]), value: '0x0' }, `Approve для ${addr}`);
      }
    }
  }

  const { calldata, value } = NonfungiblePositionManager.addCallParameters(position, {
    slippageTolerance: new Percent(5, 1000), recipient: account, deadline: Math.floor(Date.now() / 1000) + 600,
  });

  await sendTx({ from: account, to: NFPM_V3, data: calldata, value, gas: '0x2dc6c0' }, 'Створення позиції (Mint)');
  console.log('🎉 Позицію успішно створено!');
}

// ========== ЗАПУСК ==========
(async () => {
  if (!process.env.WC_PROJECT_ID) { console.error('❌ Додайте WC_PROJECT_ID у .env'); process.exit(1); }
  await initProvider();
  await connectWallet();

  const token = await input({ message: 'Адреса вашого токена (CYBRA):' });
  const quote = await input({ message: 'Адреса токена пари (USDT):', default: '0x55d398326f99059fF775485246999027B3197955' });
  const feeTier = await select({
    message: 'Рівень комісії:',
    choices: [{ name: '0.05%', value: FeeAmount.LOWEST }, { name: '0.25%', value: FeeAmount.MEDIUM }, { name: '1%', value: FeeAmount.HIGH }],
  });
  const amount = await input({ message: 'Кількість вашого токена (напр. 100):' });
  const initialPrice = await input({ message: 'Початкова ціна: скільки USDT за 1 CYBRA? (перевірте ціну перед продовженням):' });
  const increase = await input({ message: 'На скільки % вище початкової ціни розмістити діапазон позиції? (1–1000):', default: '10' });

  try {
    await createV3PoolAndPosition(token, quote, feeTier, amount, Number(increase), initialPrice);
  } catch (e) {
    console.error('\n❌ Зупинка скрипта. Причина:', e.message);
  }
})();
