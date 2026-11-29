# module_408_menu_tester — Read-only Menu Audit

`tester.py test` statically classifies every main menu dispatch as OK, STUB, FAIL, MISS, INTER or WARN. `tester.py 8stage` runs a read-only audit; it does not repair source files.

Safety rules:
- subprocess checks accept argv lists and always use `shell=False`.
- Source rewrite stages require `CYBRA_ALLOW_MENU_TESTER_MUTATIONS=1`.
- Placeholder-generation and placeholder-replacement stages are permanently blocked; missing handlers must be implemented, not disguised.
- The tester never creates Git commits. Git commits require a separate reviewed operation.
- Reports are persisted atomically under the module data directory.

Tests: `python3 -m unittest discover -s modules/module_408_menu_tester -p 'test_*.py' -v`.
