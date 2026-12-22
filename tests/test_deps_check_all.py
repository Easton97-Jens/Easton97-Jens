import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/deps-check-all.sh"

FAKE_CURL = """#!/usr/bin/env bash
out=""
while (($#)); do [[ "$1" == -o ]] && out="$2"; shift; done
[[ "$FAKE_STATUS" != offline ]] || exit 7
cat "$FAKE_BODY" > "$out"
printf '%s' "$FAKE_STATUS"
"""


def vector_response(*entries):
    return {"vulns": [dict({"id": name}, **fields) for name, fields in entries]}


class DepsCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.upstream = self.root / "upstream"
        self.git("init", "-q", "-b", "main", str(self.upstream), cwd=self.root)
        self.commit("first")
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        (fake_bin / "curl").write_text(FAKE_CURL)
        (fake_bin / "curl").chmod(0o755)

    def git(self, *args, cwd=None):
        environment = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
            cwd=cwd or self.upstream, env=environment, check=True, capture_output=True,
        )

    def commit(self, message, *tags):
        self.git("commit", "-q", "--allow-empty", "-m", message)
        for tag in tags:
            self.git("tag", tag)

    def run_check(self, body=None, status="200", ref="", conf=None):
        (self.root / "body").write_text(body if isinstance(body, str) else json.dumps(body or {}))
        (self.root / "deps.conf").write_text(conf or f"demo {self.upstream} {ref}\n")
        environment = dict(
            os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}",
            CONF=str(self.root / "deps.conf"), DEPS_DIR=str(self.root / "repos"),
            REPORT=str(self.root / "report.md"), URLS=str(self.root / "urls"),
            SEC_URLS=str(self.root / "sec"), SKIP_RELEASE="1",
            FAKE_BODY=str(self.root / "body"), FAKE_STATUS=status,
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
        )
        result = subprocess.run(["bash", str(SCRIPT)], cwd=self.root, env=environment,
                                capture_output=True, text=True, timeout=60)
        report = self.root / "report.md"
        return result, report.read_text() if report.exists() else ""

    def test_empty_osv_object_means_no_known_vulnerabilities(self):
        result, report = self.run_check({})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("keine bekannten Vulnerabilities", report)

    def test_failed_osv_queries_never_give_an_all_clear(self):
        for body, status in (
            ({"code": 8, "message": "rate limited"}, "429"),
            ({"code": 8, "message": "rate limited"}, "200"),
            ("<html>proxy</html>", "200"), ("", "200"), ("[]", "200"),
            ({"vulns": "broken"}, "200"), ({}, "offline"),
        ):
            with self.subTest(body=body, status=status):
                result, report = self.run_check(body, status)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Sicherheitsstatus unbekannt", report)
                self.assertNotIn("keine bekannten Vulnerabilities", report)

    def test_severity_is_derived_from_cvss_vectors(self):
        # Reference scores: FIRST CVSS 3.1 examples and NVD entries.
        cases = {
            "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H": ("CRITICAL", "9.8"),
            "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H": ("CRITICAL", "10"),
            "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H": ("HIGH", "7.5"),
            "CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N": ("MEDIUM", "6.1"),
            "CVSS:3.0/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N": ("LOW", "3.7"),
            "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N": ("NONE", "0"),
        }
        for vector, (label, score) in cases.items():
            with self.subTest(vector=vector):
                result, report = self.run_check(vector_response(
                    ("X-1", {"summary": "a|b\nc", "severity": [{"type": "CVSS_V3", "score": vector}]})))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"1×{label}", report)
                self.assertIn(f"{label} (Score {score}) – `X-1`: a|b c", report)

    def test_severity_without_usable_vector_uses_database_label_or_unknown(self):
        v4 = [{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N"}]
        result, report = self.run_check(vector_response(
            ("X-1", {"severity": v4, "database_specific": {"severity": "MODERATE"}}),
            ("X-2", {"severity": v4}), ("X-3", {})))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MEDIUM (Score unbekannt) – `X-1`", report)
        self.assertIn("2×UNKNOWN", report)
        self.assertNotIn("CRITICAL", report)

    def test_unreachable_repository_is_reported_and_others_continue(self):
        result, report = self.run_check(
            conf=f"broken {self.root / 'missing'}\ndemo {self.upstream}\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR [clone] repo=broken", result.stderr)
        self.assertIn("`broken`: ⚠️ Prüfung fehlgeschlagen", report)
        self.assertIn("`demo`: keine bekannten Vulnerabilities", report)

    def test_cached_repository_with_lost_upstream_is_reported(self):
        for ref in ("", "tag:v1.0"):
            with self.subTest(ref=ref):
                if ref:
                    self.git("tag", "v1.0")
                self.assertEqual(self.run_check(ref=ref)[0].returncode, 0)
                hidden = self.upstream.rename(self.root / "hidden")
                result, report = self.run_check(ref=ref)
                hidden.rename(self.upstream)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("`demo`: ⚠️ Prüfung fehlgeschlagen", report)
                self.assertNotIn("keine bekannten Vulnerabilities", report)

    def test_missing_commit_pin_does_not_fall_back_to_another_commit(self):
        result, report = self.run_check(ref="commit:" + "1" * 40)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("keine bekannten Vulnerabilities", report)

    def test_latest_tag_keeps_the_scheme_of_the_pin(self):
        self.commit("pinned", "curl-8_9_0")
        self.commit("other", "tiny-curl-8_4_0", "rsaref", "curl-8_25_0-rc1")
        for expected, status in (("curl-8_9_0", "Up to date"), ("curl-8_24_0", "UPDATE verfügbar")):
            with self.subTest(expected=expected):
                if expected == "curl-8_24_0":
                    self.commit("newer", expected)
                result, report = self.run_check(ref="tag:curl-8_9_0")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"Neuester Tag (Git): `{expected}`", report)
                self.assertIn(f"Tag-Status: **{status}**", report)

    def test_prerelease_pin_accepts_newer_prereleases_and_the_final_release(self):
        self.commit("rc3", "v0.10.32rc3")
        self.commit("rc12", "v0.10.32rc12")
        _, report = self.run_check(ref="tag:v0.10.32rc3")
        self.assertIn("Neuester Tag (Git): `v0.10.32rc12`", report)
        self.commit("final", "v0.10.32")
        _, report = self.run_check(ref="tag:v0.10.32rc3")
        self.assertIn("Neuester Tag (Git): `v0.10.32`", report)

    def test_default_branch_ahead_of_latest_tag_is_up_to_date(self):
        self.commit("release", "v1.4")
        self.commit("later")
        _, report = self.run_check()
        self.assertIn("Neuester Tag (Git): `v1.4`", report)
        self.assertIn("Tag-Status: **Up to date**", report)


if __name__ == "__main__":
    unittest.main()
