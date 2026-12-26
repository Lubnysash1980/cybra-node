# CYBRA V1 Trading Node / V94 (TEST only)
Exact downloadable package from the private QA cockpit. Node 22+; Node 24 recommended; no package install required.
- Verify SHA-256 displayed in the cockpit.
- `node cybra-trading-node.mjs` opens local menu.
- `node cybra-trading-node.mjs --self-test` runs the deterministic PAPER TEST/RETEST and AES-GCM fixture.
- `node cybra-trading-node.mjs --link challenge.json` checks script SHA and fresh one-time challenge; saves a local review receipt. This is not a signed device attestation or network session.
- `node cybra-trading-node.mjs --import-vault vault.json` locally decrypts the encrypted TEST profile via hidden terminal password, validates fields and saves only the encrypted envelope (private directory and exclusive file).
- `node cybra-trading-node.mjs --paper DOGEUSDT` runs a bounded synthetic selected-pair original-component test. Supported pairs also BTCUSDT, ETHUSDT, SOLUSDT. This is not the full legacy bot. No actual API call, orders, transfer, withdrawal, mainnet or PM2 changes.
- Run test: `node --test runtime.test.mjs`.
Never share API secret, seed, private key or vault password. Exchange account validation is a separate read-only TESTNET feature in the private cockpit. Cloud folder: encrypted file only; separate password.
