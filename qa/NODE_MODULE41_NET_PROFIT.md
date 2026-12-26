# CYBRA Node — V90 net-session PAPER (new, opt-in)

The new local PAPER mode uses the same Module41 DEMO V2 training behavior as the current CYBRA V90 board. The original V1 bridge, Module41 source pins, test receipts and live flags remain unchanged. No API secrets, exchange orders, transfers, PM2 restart, or production authorization. These are synthetic ticks, not market quotes or evidence of future profit.

From a checkout of the reviewed Node branch (Node 24, Python 3):

```sh
python qa/node_module41_runtime.py --node-checkout . --paper-only --net-session-v2 --ticks 213
python qa/node_module41_runtime.py --node-checkout . --paper-only --net-session-v2 --ticks 500 --scenario down
```

The new mode independently hashes both local JS files, verifies Node checkout ancestry, launches a bounded Node process with filesystem permission restricted to the QA directory, and checks the SHA and accounting of the returned receipt. It does not need a bot checkout. The former `--paper-only --bot-checkout` mode remains the exact V1 fixture bridge. The standalone new executable requires `--paper-only` as its first flag and rejects unknown flags.

The provisional reserve is recalculated from cumulative **closed** net P/L after both fees and all losing trades, across rounds. The rounded positive net QA cents are halved, the owner share rounded down, and the remainder belongs to the trader. Losses reduce the reserve, and if net P/L is zero or negative, the pool and distributable profit are zero. The actual loss remains visible. OPEN P/L is excluded. Safe Stop closes the synthetic position and freezes the receipt, not a payout. The older per-positive-close V1 is not retroactively rewritten.

Source: V90 Board build 9b0cda776ad268d9. The pure training projection and original PAPER open/close functions are carried over without any private workspace records or credentials. Exact tested scenarios: 213 mixed, 500 down, 71 mixed seed 1 (positive-to-negative reserve reversal), 500 up.

```sh
cd qa
python -m unittest -v test_node_module41_runtime test_node_module41_net_profit
```

Cloud exact-file tests are not an owner-device or full bot/MAIN verification.
