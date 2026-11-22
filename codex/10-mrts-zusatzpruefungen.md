# MRTS-Zusatzprüfungen an der verschachtelten Git-Grenze

**Lauf:** 22. November 2026 UTC · **MRTS-HEAD:** `488e75388d917615feecab91650c3278b9c78b1e` · **Status:** drei Testmodule ausgeführt, keine Änderung am MRTS-Checkout.

MRTS liegt unter `modules/ModSecurity-test-Framework/tools/MRTS`, ist aber ein eigenes Git-Projekt. Deshalb sind seine drei `tools/test_*.py`-Dateien nicht Teil der 640 Framework-eigenen Python-Testdateien in [Kapitel 08](08-framework-eigene-tests.md). Für den Auftrag „alle Tests im Framework“ wurden sie als getrennte, lesende Zusatzprüfung ausgeführt. Die MRTS-Regeln verlangen einen eigenen externen Laufbereich; dafür wurde `/var/tmp/codex/MRTS/runs/angriffserkennung-parent-audit-20261122` angelegt. Testquellen, lokale Anweisungen und Protokolle erhielten vor Inhaltsauswertung einen erfolgreichen Sonar-Secrets-Check.

| Prüfung | Ausführung und Ergebnis | Evidenz und Grenze |
| --- | --- | --- |
| MRTS-Unittests | `rtk bypass env TMPDIR=<MRTS-Runroot>/tmp PYTHONPYCACHEPREFIX=<MRTS-Runroot>/pycache PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.14 -B -m unittest -v tools.test_validate_governance tools.test_mrts_path_utils tools.test_generate_rules_paths`: Exit 0, **41/41 Tests PASS**, Laufzeit 2,773 s. | [Vollständiges Testprotokoll](/var/tmp/codex/MRTS/runs/angriffserkennung-parent-audit-20261122/unittest.log). Es prüft MRTS-Governance, Pfadschutz und Rule-Generator, keine Connector-Hostwirkung. |
| Syntax/Bytecode | Derselbe Interpreter mit `-m compileall -q tools mrts`, Bytecode im externen Pycache: Exit 0. | [Compile-Protokoll](/var/tmp/codex/MRTS/runs/angriffserkennung-parent-audit-20261122/compileall.log) (leer bei Erfolg). |
| Governance-Struktur | `tools/validate-governance.py --policy-root .`: Exit 0, Abschlussmeldung `PASS: MRTS governance structure and policy markers are valid`. | [Validator-Protokoll](/var/tmp/codex/MRTS/runs/angriffserkennung-parent-audit-20261122/governance.log). |

Der vorhandene `/usr/bin/python3.14` ist **3.14.4**. Eine MRTS-eigene virtuelle Umgebung mit dem für Governance-CI verlangten exakten CPython **3.14.6** war nicht vorhanden; es wurde nichts installiert. Die drei Exits belegen daher lokale Funktion unter 3.14.4, keine exakte CI-Interpreterparität. Nach den Prüfungen war `git status --short --untracked-files=all` im MRTS-Checkout leer. Parent-/Framework-Läufe und ihre Revisionen bleiben gesondert zu bewerten; insbesondere entsteht aus diesen MRTS-Unittests kein P4- oder E2E-Connector-PASS.
