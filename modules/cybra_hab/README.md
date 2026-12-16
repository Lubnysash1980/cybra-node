# CYBRA HAB — local MVP

A local, single-user Git store: create bare repositories, enumerate repositories, and inspect branches/tags. Uses native Git; clones and pushes can use ordinary local Git paths.

Run from the repository root with Python 3.9+ and Git 2.28+:

    python modules/cybra_hab/store.py --root "$HOME/cybra-hab-data" create demo
    python modules/cybra_hab/store.py --root "$HOME/cybra-hab-data" list
    python modules/cybra_hab/store.py --root "$HOME/cybra-hab-data" refs demo
    python -m unittest discover -s modules/cybra_hab -p 'test_*.py' -v

Only use an operator-owned, trusted storage directory and trusted local Git repositories. This is not a multi-user security boundary. No server, remote credentials, auto-merge, or workflow execution are enabled.

Roadmap: authenticated repository API and mobile UI; issues and pull requests; protected branches and independent review; isolated CI; permission-checked CYBRAFIX/NEURO staging proposals; opt-in GitHub import; restore tests and unified dependency map. Track the work in #17.
