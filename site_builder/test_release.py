import json
from pathlib import Path
import tempfile
import unittest
from site_builder.builder import build
from site_builder.release import ReleaseError, activate, stage, verify

class ReleaseTests(unittest.TestCase):
    def test_stage_activate_rollback(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            releases = base / "releases"
            names = []
            for revision in ("abcdef012345", "abcdef012346"):
                artifact = base / revision
                build(artifact, revision=revision)
                names.append(stage(artifact, releases))
                activate(releases, names[-1])
            self.assertEqual(json.loads((releases/"current-private.json").read_text())["release"], names[-1])
            activate(releases, names[0])
            self.assertEqual(json.loads((releases/"current-private.json").read_text())["release"], names[0])

    def test_corrupt_artifact_rejected_without_activation(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            artifact = base/"artifact"
            build(artifact, revision="abcdef012345")
            (artifact/"index.html").write_text("tampered")
            with self.assertRaises(ReleaseError):
                stage(artifact, base/"releases")
            self.assertFalse((base/"releases"/"current-private.json").exists())

    def test_unknown_release_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ReleaseError):
                activate(Path(root), "../unsafe")

    def test_symlink_artifact_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            artifact = base/"artifact"
            build(artifact, revision="abcdef012345")
            (base/"alias").symlink_to(artifact, target_is_directory=True)
            with self.assertRaises(ReleaseError):
                verify(base/"alias")

    def test_reject_extra_file(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            artifact = base/"artifact"
            build(artifact, revision="abcdef012345")
            (artifact/"secret.txt").write_text("not permitted")
            with self.assertRaises(ReleaseError):
                verify(artifact)

if __name__ == "__main__":
    unittest.main()
