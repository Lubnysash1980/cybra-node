"""Local-only CYBRA HAB Git repository store. Not a network or auth service."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", re.ASCII)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _path(self, name):
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise ValueError("invalid repository name")
        path = self.root / (name + ".git")
        if path.is_symlink():
            raise ValueError("symbolic links are not repositories")
        return path

    @staticmethod
    def _git(*args):
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        return subprocess.run(["git", *map(str, args)], env=env, check=True,
                              capture_output=True, text=True, timeout=30).stdout.strip()

    def create(self, name):
        path = self._path(name)
        # Exclusive mkdir prevents overwriting an existing repository.
        path.mkdir(mode=0o700)
        try:
            with tempfile.TemporaryDirectory() as template:
                self._git("init", "--bare", "--initial-branch=main",
                          "--template=" + template, path)
        except (OSError, subprocess.SubprocessError):
            # Keep failed directory for explicit operator inspection.
            raise
        return name

    def _is_repo(self, path):
        if path.is_symlink() or not path.is_dir():
            return False
        try:
            return self._git("--git-dir=" + str(path), "rev-parse",
                             "--is-bare-repository") == "true"
        except subprocess.SubprocessError:
            return False

    def list(self):
        return sorted(p.stem for p in self.root.glob("*.git")
                      if NAME.fullmatch(p.stem) and self._is_repo(p))

    def refs(self, name):
        path = self._path(name)
        if not self._is_repo(path):
            raise FileNotFoundError("repository not found")
        output = self._git("--git-dir=" + str(path), "for-each-ref",
                           "--format=%(refname)%09%(objectname)", "refs/heads", "refs/tags")
        return [dict(zip(("ref", "sha"), line.split("\t", 1)))
                for line in output.splitlines() if line]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    for command in ("create", "refs"):
        sub.add_parser(command).add_argument("name")
    args = parser.parse_args()
    try:
        store = Store(args.root)
        result = store.list() if args.command == "list" else getattr(store, args.command)(args.name)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"CYBRA HAB: {error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
