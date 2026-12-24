# Node / AutoNode legacy bot review bridge
Additive offline module; existing AutoNode/SmartDump/ledger services are unchanged.
Target Node baseline f6ddf42f52b4324819d7b0a78c5d94e35b3ad1b2, bot review head 46fe7e099e274b3ba158aee82a3d6301c95e080c ([bot draft PR #1](https://github.com/Lubnysash1980/c/pull/1)). This independently verifies exact receipt, both original blobs, one-character repair candidate hashes, syntax-only parse, and review runner blobs. It does not execute the bot, the external review runner, AutoNode, or any wallet/exchange action.
Run explicitly from an independently obtained exact bot checkout:
```
python3 qa/node_bot_fix_bridge.py --node-checkout . --bot-checkout /path/to/exact/bot-review --receipt qa/node-bot-fix-review-receipt.json
```
Requires Git, Python 3 and Node.js (syntax-only). TEST is static review only. MAIN remains blocked, no network, no API keys or financial posting.
Evidence: local exact source tree and pinned receipt: both syntax parses PASS; tampered receipt rejected; wrong commit rejected; Node mapping file pins matched. Full external exact-head run is not asserted. Independent QA/Safety/OPS/IT approval and resolution of semantic duplicate/timer/filter warnings required before deployment.

## Combined Ledger PR87 + Node PR88
Both reviewed branches are preserved as ancestors; the combined profile accepts only pinned Ledger mapping/inventory Git blobs from PR87, exactly committed and read back from the worktree. The original PR88 profile remains supported with its original pins. A changed blob or missing PR88 ancestry blocks, with no fallback. The bot remains static parser/recovery only; runtime and finance stay blocked.

The existing full QA gate now includes both portable Ledger suites and the bot bridge suite. The 50 canonical mapping IDs and their bindings are unchanged. Run `python3 -B qa/ledger_coverage.py /path/to/new-test-receipt` and `python3 -B qa/verify_ledger_inventory.py` separately on the candidate and its clean post-merge checkout.
