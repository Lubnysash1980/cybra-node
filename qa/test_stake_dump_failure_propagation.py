"""Execute the real Stake Dump dispatcher against isolated stub stages."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "modules/stakeawtodump/bin/dump.sh"

class StakeDumpFailureTests(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["bash", "-n", str(SCRIPT)], check=True)

    def test_dispatcher_success_and_failures(self):
        bash = shutil.which("bash")
        self.assertIsNotNone(bash, "bash is required")
        stages = ("bin/cybra_dump_components.sh", "bin/cybra_dump.sh", "modules/stakeawtodump/bin/status.sh")
        for failure in (None, 0, 1, 2):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                entry = root / "modules/stakeawtodump/bin/dump.sh"
                entry.parent.mkdir(parents=True)
                shutil.copyfile(SCRIPT, entry)
                for index, relative in enumerate(stages):
                    path = root / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    code = 42 if failure == index else 0
                    path.write_text(f'#!{bash}\nprintf "%s\\n" {index} >> "$TRACE"\nexit {code}\n', encoding="utf-8")
                    path.chmod(0o700)
                # Retain the actual executable search path and Android runtime, not secrets.
                keys = {"PATH", "PREFIX", "LD_PRELOAD", "LD_LIBRARY_PATH", "TMPDIR",
                        "ANDROID_ROOT", "ANDROID_DATA", "ANDROID_RUNTIME_ROOT",
                        "ANDROID_ART_ROOT", "ANDROID_I18N_ROOT", "ANDROID_TZDATA_ROOT"}
                env = {k: v for k, v in os.environ.items()
                       if k in keys or k.startswith(("TERMUX__", "TERMUX_EXEC__"))}
                env.update(HOME=tmp, TRACE=str(root / "trace"))
                result = subprocess.run([bash, str(entry)], env=env, capture_output=True, text=True, timeout=10)
                expected = list(range(3 if failure is None else failure + 1))
                self.assertEqual(result.returncode, 0 if failure is None else 42, result.stderr)
                self.assertEqual((root / "trace").read_text().splitlines(), list(map(str, expected)))
                self.assertEqual("dump done" in result.stdout, failure is None)

if __name__ == "__main__":
    unittest.main()
