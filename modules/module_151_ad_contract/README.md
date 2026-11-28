# Module 151 — Advertising Contract Draft

Creates a local JSON draft for an advertising agreement. It validates campaign dates and budget format and stores the draft atomically under `CYBRA_ROOT/contracts/ad_contracts/`.

It does not sign, send, publish, request payment, or perform blockchain actions. The output is a draft for human review, not legal advice.

Tests: `python3 -m unittest discover -s modules/module_151_ad_contract -p 'test_*.py' -v`.
