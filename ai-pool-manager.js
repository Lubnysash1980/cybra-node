// Встановлення:
// pkg install nodejs-lts
// npm init -y
// npm install ethers @walletconnect/sign-client qrcode-terminal dotenv @inquirer/prompts @pancakeswap/v3-sdk @pancakeswap/swap-sdk-core @pancakeswap/chains @pancakeswap/tokens

require('dotenv').config();
const { ethers } = require('ethers');
const { SignClient } = require('@walletconnect/sign-client');
const qrcode = require('qrcode-terminal');
const { select, input, confirm } = require('@inquirer/prompts');
const { Pool, Position, NonfungiblePositionManager, FeeAmount } = require('@pancakeswap/v3-sdk');
const rpcManager = require('./modules/rpc');
const { calculatePositionTicks } = require('./modules/pool_v3/math');
const { Token } = require('@pancakeswap/swap-sdk-core');
const { ChainId } = require('@pancakeswap/chains');
const { bscTokens } = require('@pancakeswap/tokens');

// ========== 1. RPC ТА КОНСТАНТИ ==========
const CHAIN_ID = 'eip155:56';
const ROUTER_V2 = '0x10ED43C718714eb63d5aA57B78B54704E256024E';
const NFPM_V3 = '0x46A15B0b27311cedF172AB29E4f4766fbE7F4364';
const FACTORY_V3 = '0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865';

let provider, rpcUrl;

async function getWorkingProvider() {
  provider = await rpcManager.getProvider();
  rpcUrl = rpcManager.getCurrentUrl();
  const network = await provider.getNetwork();
  if (network.chainId !== 56n) throw new Error('Connected RPC is not BNB Chain (56)');
  console.log(`✅ BSC RPC: ${rpcUrl}; block ${await provider.getBlockNumber()}`);
  return { provider, rpcUrl };
}

async function loadTokenInfo(address) {
  if (!ethers.isAddress(address)) throw new Error('Invalid ERC-20 address');
  const contract = new ethers.Contract(address, [
    'function decimals() view returns (uint8)',
    'function symbol() view returns (string)'
  ], provider);
  const [decimals, symbol] = await Promise.all([contract.decimals(), contract.symbol()]);
  const d = Number(decimals);
  if (!Number.isInteger(d) || d < 0 || d > 36) throw new Error('Unsupported token decimals');
  return { address: ethers.getAddress(address), decimals: d, symbol: String(symbol).slice(0, 32) };
}

// ========== 2. WALLETCONNECT ==========
async function connectWallet(projectId) {
  const signClient = await SignClient.init({
    projectId,
    metadata: { name: 'AI Pool Manager', description: 'Termux AI DeFi', url: 'https://localhost', icons: [] },
  });
  const { uri, approval } = await signClient.connect({
    optionalNamespaces: {
      eip155: {
        methods: ['eth_sendTransaction', 'personal_sign'],
        chains: [CHAIN_ID],
        events: ['chainChanged', 'accountsChanged'],
      },
    },
  });
  console.log('\n📱 Відскануйте QR або перейдіть за посиланням:');
  console.log('Trust Wallet:', `https://link.trustwallet.com/wc?uri=${encodeURIComponent(uri)}`);
  console.log('MetaMask:', `https://metamask.app.link/wc?uri=${encodeURIComponent(uri)}`);
  qrcode.generate(uri, { small: true });
  const session = await approval();
  const accounts = session.namespaces?.eip155?.accounts || [];
  const bscAccount = accounts.find(value => value.startsWith('eip155:56:'));
  if (!bscAccount) throw new Error('Wallet session is not connected to BNB Chain (56)');
  const account = ethers.getAddress(bscAccount.split(':')[2]);
  console.log('✅ Гаманець BSC:', account);
  return { signClient, session, account };
}

// ========== 3. ОТРИМАННЯ СПИСКУ ТОКЕНІВ ==========
// Варіант А: відомі токени PancakeSwap (USDT, CAKE, WBNB тощо)
const KNOWN_TOKENS = {
  'USDT (BSC)': bscTokens.usdt,
  'CAKE': bscTokens.cake,
  'WBNB': bscTokens.wbnb,
  'BUSD': bscTokens.busd,
};

async function chooseToken(account, signClient, session, label) {
  const mode = await select({
    message: `Оберіть спосіб вибору ${label}:`,
    choices: [
      { name: 'З відомого списку (USDT, CAKE, WBNB...)', value: 'known' },
      { name: 'Ввести адресу вручну', value: 'manual' },
      { name: 'Отримати баланси з гаманця (потрібен індексер)', value: 'wallet' },
    ],
  });

  if (mode === 'known') {
    const choice = await select({
      message: `Оберіть ${label}:`,
      choices: Object.keys(KNOWN_TOKENS).map((k) => ({ name: k, value: KNOWN_TOKENS[k] })),
    });
    return { address: choice.address, decimals: choice.decimals, symbol: choice.symbol };
  }

  if (mode === 'manual') {
    const addr = await input({ message: `Введіть адресу ${label}:` });
    const erc20 = new ethers.Contract(addr, ['function decimals() view returns (uint8)', 'function symbol() view returns (string)'], provider);
    const [dec, sym] = await Promise.all([erc20.decimals(), erc20.symbol()]);
    return { address: addr, decimals: dec, symbol: sym };
  }

  // Варіант з гаманця: отримуємо баланси для відомих токенів (спрощено)
  console.log('⏳ Отримання балансів (лише для відомих токенів)...');
  const balances = [];
  for (const [name, token] of Object.entries(KNOWN_TOKENS)) {
    const erc20 = new ethers.Contract(token.address, ['function balanceOf(address) view returns (uint)'], provider);
    const bal = await erc20.balanceOf(account);
    if (bal > 0n) balances.push({ name, token, balance: bal });
  }
  if (balances.length === 0) {
    console.log('ℹ️ На гаманці немає відомих токенів. Введіть адресу вручну.');
    return chooseToken(account, signClient, session, label); // рекурсія до ручного вводу
  }
  const chosen = await select({
    message: `Оберіть ${label} з балансом:`,
    choices: balances.map((b) => ({ name: `${b.name} (${ethers.formatUnits(b.balance, b.token.decimals)})`, value: b })),
  });
  return { address: chosen.token.address, decimals: chosen.token.decimals, symbol: chosen.token.symbol };
}

// ========== 4. ФУНКЦІЇ ДЛЯ V2 ТА V3 (СПРОЩЕНО) ==========
async function sendTxWithFix(signClient, session, tx) {
  const hash = await signClient.request({
    topic: session.topic,
    chainId: CHAIN_ID,
    request: { method: 'eth_sendTransaction', params: [tx] },
  });
  if (typeof hash !== 'string' || !/^0x[0-9a-fA-F]{64}$/.test(hash)) {
    throw new Error('Wallet returned an invalid transaction hash');
  }
  console.log('📤 Tx:', hash, '— очікуємо підтвердження в BSC...');
  const receipt = await provider.waitForTransaction(hash, 1, 120000);
  if (!receipt) throw new Error('Transaction confirmation timed out; check the explorer before retrying');
  if (receipt.status !== 1) throw new Error('Transaction reverted on-chain');
  console.log('✅ Транзакцію підтверджено, block:', receipt.blockNumber);
  return hash;
}

async function ensureApproval(tokenAddr, spender, amount, account, signClient, session) {
  const erc20 = new ethers.Contract(tokenAddr, ['function allowance(address,address) view returns (uint)', 'function approve(address,uint) returns (bool)'], provider);
  const allowance = await erc20.allowance(account, spender);
  if (allowance >= amount) return;
  console.log(`⏳ Approve ${tokenAddr}...`);
  const data = erc20.interface.encodeFunctionData('approve', [spender, amount]);
  await sendTxWithFix(signClient, session, { from: account, to: tokenAddr, data, value: '0x0' });
}

async function createV2Pool(params) {
  const { tokenA, tokenB, amountA, amountB, account, signClient, session } = params;
  const slippageBps = params.slippageBps ?? 100;
  if (!ethers.isAddress(tokenA.address) || !ethers.isAddress(tokenB.address) ||
      tokenA.address.toLowerCase() === tokenB.address.toLowerCase()) {
    throw new Error('V2 requires two different valid token addresses');
  }
  if (amountA <= 0n || amountB <= 0n) throw new Error('Both liquidity amounts must be greater than zero');
  if (!Number.isInteger(slippageBps) || slippageBps < 1 || slippageBps > 1000) {
    throw new Error('Slippage tolerance must be between 1 and 1000 bps (0.01–10%)');
  }

  await ensureApproval(tokenA.address, ROUTER_V2, amountA, account, signClient, session);
  await ensureApproval(tokenB.address, ROUTER_V2, amountB, account, signClient, session);

  const amountAMin = amountA * BigInt(10000 - slippageBps) / 10000n;
  const amountBMin = amountB * BigInt(10000 - slippageBps) / 10000n;
  const router = new ethers.Contract(ROUTER_V2, [
    'function addLiquidity(address,address,uint,uint,uint,uint,address,uint) returns (uint,uint,uint)'
  ], provider);
  const deadline = Math.floor(Date.now() / 1000) + 600;
  const data = router.interface.encodeFunctionData('addLiquidity', [
    tokenA.address, tokenB.address, amountA, amountB, amountAMin, amountBMin, account, deadline,
  ]);
  return sendTxWithFix(signClient, session, { from: account, to: ROUTER_V2, data, value: '0x0' });
}

async function createV3Position(params) {
  const { token, quoteToken, feeTier, amountHuman, priceIncreasePercent, account, signClient, session } = params;
  if (!Number.isInteger(Number(feeTier)) || ![100, 500, 2500, 10000].includes(Number(feeTier))) {
    throw new Error('Unsupported PancakeSwap V3 fee tier');
  }
  if (!Number.isFinite(priceIncreasePercent) || priceIncreasePercent <= 0 || priceIncreasePercent > 1000) {
    throw new Error('Position range must be between 0 and 1000 percent');
  }
  if (!Number.isFinite(Number(amountHuman)) || Number(amountHuman) <= 0) {
    throw new Error('Token amount must be greater than zero');
  }

  const tokenA = new Token(ChainId.BSC, token.address, Number(token.decimals), token.symbol);
  const tokenB = new Token(ChainId.BSC, quoteToken.address, Number(quoteToken.decimals), quoteToken.symbol);
  if (tokenA.address.toLowerCase() === tokenB.address.toLowerCase()) throw new Error('Token addresses must differ');
  const token0 = tokenA.sortsBefore(tokenB) ? tokenA : tokenB;
  const token1 = tokenA.sortsBefore(tokenB) ? tokenB : tokenA;

  const factory = new ethers.Contract(FACTORY_V3, [
    'function getPool(address,address,uint24) view returns (address)'
  ], provider);
  const poolAddress = await factory.getPool(token0.address, token1.address, feeTier);
  if (poolAddress === ethers.ZeroAddress) throw new Error('V3 pool does not exist for this token pair and fee tier.');

  const poolContract = new ethers.Contract(poolAddress, [
    'function slot0() view returns (uint160 sqrtPriceX96, int24 tick, uint16, uint16, uint16, uint32, bool)',
    'function liquidity() view returns (uint128)',
  ], provider);
  const [slot0, liquidity] = await Promise.all([poolContract.slot0(), poolContract.liquidity()]);
  const pool = new Pool(token0, token1, feeTier, slot0.sqrtPriceX96.toString(), liquidity.toString(), slot0.tick);

  const isToken0 = token.address.toLowerCase() === token0.address.toLowerCase();
  const delta = Math.max(1, Math.round(Math.log(1 + priceIncreasePercent / 100) / Math.log(1.0001)));
  const { tickLower, tickUpper } = calculatePositionTicks(slot0.tick, pool.tickSpacing, delta, isToken0);
  const amountDesired = ethers.parseUnits(String(amountHuman), token.decimals);
  if (amountDesired <= 0n) throw new Error('Token amount rounds to zero at the token decimal precision');

  const position = Position.fromAmounts({
    pool,
    tickLower,
    tickUpper,
    amount0: isToken0 ? amountDesired.toString() : '0',
    amount1: isToken0 ? '0' : amountDesired.toString(),
    useFullPrecision: false,
  });

  const mintAmounts = position.mintAmounts;
  if (BigInt(mintAmounts.amount0.toString()) > 0n) {
    await ensureApproval(token0.address, NFPM_V3, BigInt(mintAmounts.amount0.toString()), account, signClient, session);
  }
  if (BigInt(mintAmounts.amount1.toString()) > 0n) {
    await ensureApproval(token1.address, NFPM_V3, BigInt(mintAmounts.amount1.toString()), account, signClient, session);
  }

  const { calldata, value } = NonfungiblePositionManager.addCallParameters(position, {
    slippageTolerance: new Percent(5, 1000),
    recipient: account,
    deadline: Math.floor(Date.now() / 1000) + 600,
  });
  return sendTxWithFix(signClient, session, {
    from: account, to: NFPM_V3, data: calldata, value, gas: '0x2dc6c0'
  });
}

// ========== 5. AI-АГЕНТ (ЦИКЛ WHILE TRUE) ==========
async function aiLoop(account, signClient, session) {
  console.log('\n🧠 AI-режим. Введіть запит (або "exit" для виходу).');
  console.log('Приклад: "створи пул V3 для мого токена 0x... з USDT, 1000 токенів, ціна x2"\n');

  while (true) {
    const userInput = await input({ message: 'Ви:' });
    if (userInput.toLowerCase() === 'exit') break;

    // Системний промпт: описуємо AI, які дії доступні
    const systemPrompt = `Ти — помічник для підготовки планів PancakeSwap BNB Chain.
Можеш запропонувати JSON-чернетку дії, але ніколи не стверджуй, що транзакція виконана.
createV3Position: token, quoteToken, feeTier (100, 500, 2500, 10000), amountHuman, priceIncreasePercent.
createV2Pool: tokenA, tokenB, amountA, amountB (цілі числа в wei).
Поверни JSON лише для цих дій; інакше дай текстове пояснення.
Усі параметри будуть перевірені, а виконання вимагатиме окремого підтвердження користувача.`;

    try {
      const response = await fetch('https://api.openai.com/v1/chat/completions', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${process.env.OPENAI_API_KEY}`,
        },
        body: JSON.stringify({
          model: 'gpt-4o-mini',
          messages: [
            { role: 'system', content: systemPrompt },
            { role: 'user', content: userInput },
          ],
          temperature: 0.2,
        }),
      });
      if (!response.ok) throw new Error(`OpenAI request failed: HTTP ${response.status}`);
      const data = await response.json();
      const reply = data.choices?.[0]?.message?.content?.trim();
      if (typeof reply !== 'string' || !reply) throw new Error('OpenAI returned an empty or invalid response');
      console.log('\n🤖 AI:', reply, '\n');

      // Model output is untrusted: validate every field and require a separate
      // explicit confirmation before any wallet request is sent.
      if (reply.startsWith('{')) {
        const cmd = JSON.parse(reply);
        if (!cmd || typeof cmd !== 'object' || !cmd.params || typeof cmd.params !== 'object') {
          throw new Error('AI action payload is invalid');
        }
        if (cmd.action === 'createV3Position') {
          const p = cmd.params;
          const token = await loadTokenInfo(p.token);
          const quote = await loadTokenInfo(p.quoteToken);
          const feeTier = Number(p.feeTier);
          const increase = Number(p.priceIncreasePercent);
          if (![100, 500, 2500, 10000].includes(feeTier)) throw new Error('AI selected an unsupported V3 fee tier');
          if (!Number.isFinite(increase) || increase <= 0 || increase > 1000) throw new Error('AI selected an invalid position range');
          if (typeof p.amountHuman !== 'string' || !/^(?:0|[1-9]\\d*)(?:\\.\\d+)?$/.test(p.amountHuman)) {
            throw new Error('AI selected an invalid token amount');
          }
          const approved = await confirm({ message: `Підтвердити підготовку V3 позиції: ${p.amountHuman} ${token.symbol} / ${quote.symbol}, fee ${feeTier}, range ${increase}%?` });
          if (approved) await createV3Position({
            token, quoteToken: quote, feeTier, amountHuman: p.amountHuman,
            priceIncreasePercent: increase, account, signClient, session,
          });
        } else if (cmd.action === 'createV2Pool') {
          const p = cmd.params;
          const tokenA = await loadTokenInfo(p.tokenA);
          const tokenB = await loadTokenInfo(p.tokenB);
          if (typeof p.amountA !== 'string' || !/^\\d+$/.test(p.amountA) ||
              typeof p.amountB !== 'string' || !/^\\d+$/.test(p.amountB)) {
            throw new Error('AI selected invalid V2 token amounts (wei strings required)');
          }
          const amountA = BigInt(p.amountA);
          const amountB = BigInt(p.amountB);
          const approved = await confirm({ message: `Підтвердити V2 add-liquidity для ${tokenA.symbol} + ${tokenB.symbol} із захистом slippage 1%?` });
          if (approved) await createV2Pool({
            tokenA, tokenB, amountA, amountB, slippageBps: 100,
            account, signClient, session,
          });
        } else {
          console.log('⚠️ Невідома AI дія:', cmd.action);
        }
      }
    } catch (e) {
      console.error('❌ Помилка AI:', e.message);
    }
  }
}

// ========== 6. ГОЛОВНЕ МЕНЮ ==========
(async () => {
  const projectId = process.env.WC_PROJECT_ID;
  if (!projectId) { console.error('❌ Додайте WC_PROJECT_ID у .env'); process.exit(1); }

  const { provider: p, rpcUrl: url } = await getWorkingProvider();
  provider = p; rpcUrl = url;

  const { signClient, session, account } = await connectWallet(projectId);

  while (true) {
    const action = await select({
      message: 'Оберіть дію:',
      choices: [
        { name: '🤖 AI-асистент (написати код / створити пул)', value: 'ai' },
        { name: '💧 Створити пул V2 (вручну)', value: 'v2' },
        { name: '🎯 Створити односторонню V3-позицію (вручну)', value: 'v3' },
        { name: '🚪 Вийти', value: 'exit' },
      ],
    });

    if (action === 'exit') break;

    if (action === 'ai') {
      await aiLoop(account, signClient, session);
    } else if (action === 'v2') {
      const tokenA = await chooseToken(account, signClient, session, 'Token A');
      const tokenB = await chooseToken(account, signClient, session, 'Token B');
      const amountA = await input({ message: `Скільки ${tokenA.symbol} внести?` });
      const amountB = await input({ message: `Скільки ${tokenB.symbol} внести?` });
      await createV2Pool({
        tokenA, tokenB,
        amountA: ethers.parseUnits(amountA, tokenA.decimals),
        amountB: ethers.parseUnits(amountB, tokenB.decimals),
        slippageBps: 100,
        account, signClient, session,
      });
    } else if (action === 'v3') {
      const token = await chooseToken(account, signClient, session, 'ваш токен');
      const quote = await chooseToken(account, signClient, session, 'токен пари (USDT/WBNB)');
      const feeTier = await select({
        message: 'Рівень комісії:',
        choices: [
          { name: '0.05%', value: FeeAmount.LOWEST },
          { name: '0.25% (рекомендовано)', value: FeeAmount.MEDIUM },
          { name: '1%', value: FeeAmount.HIGH },
        ],
      });
      const amount = await input({ message: `Кількість ${token.symbol} для позиції:` });
      const increase = await input({ message: 'На скільки % вище ринку починати продаж? (наприклад, 100 = x2):', default: '100' });
      await createV3Position({
        token, quoteToken: quote, feeTier,
        amountHuman: amount, priceIncreasePercent: Number(increase),
        account, signClient, session,
      });
    }
  }
})().catch((e) => console.error('❌ Критична помилка:', e.shortMessage || e.message));
