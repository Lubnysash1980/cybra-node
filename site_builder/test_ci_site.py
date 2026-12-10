import tempfile
import unittest
from pathlib import Path
from site_builder.ci_site import build_ci_site
from site_builder.release import verify

SHA="a"*40
REPO="Lubnysash1980/cybra-node"

class ActualCIEvidenceSiteTests(unittest.TestCase):
    def test_real_run_evidence_rendered_and_integrity_verified(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"site"
            def fetcher(repo,sha,token):
                self.assertEqual((repo,sha,token),(REPO,SHA,"token"))
                return [{"name":"CYBRA Ledger Fiat Validation","head_sha":SHA,
                         "status":"completed","conclusion":"success"}]
            manifest=build_ci_site(output,revision=SHA,repo=REPO,token="token",fetcher=fetcher)
            self.assertEqual(verify(output),manifest)
            page=(output/"index.html").read_text()
            self.assertIn("CYBRA Ledger Fiat Validation: completed / success",page)
            self.assertIn("не підтверджують реальні банківські перекази",page)
    def test_pending_is_not_marked_green(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"site"
            build_ci_site(output,revision=SHA,repo=REPO,token="token",
                          fetcher=lambda *args:[{"name":"Node.js CI","head_sha":SHA,
                                                 "status":"in_progress","conclusion":None}])
            self.assertIn("Node.js CI: in_progress / pending",(output/"index.html").read_text())
    def test_stale_sha_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                build_ci_site(Path(temp)/"site",revision=SHA,repo=REPO,token="token",
                              fetcher=lambda *args:[{"name":"test","head_sha":"b"*40,
                                                      "status":"completed","conclusion":"success"}])
    def test_html_in_workflow_name_escaped(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"site"
            build_ci_site(output,revision=SHA,repo=REPO,token="token",
                          fetcher=lambda *args:[{"name":"<script>alert(1)</script>","head_sha":SHA,
                                                  "status":"completed","conclusion":"failure"}])
            page=(output/"index.html").read_text()
            self.assertNotIn("<script>",page)
            self.assertIn("&lt;script&gt;",page)
    def test_missing_token_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                build_ci_site(Path(temp)/"site",revision=SHA,repo=REPO,token="")
if __name__=="__main__":
    unittest.main()
