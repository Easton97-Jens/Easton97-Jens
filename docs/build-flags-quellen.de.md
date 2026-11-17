# Build-Flags: offizielle Quellen und echte Nachweise

Die **einzige vom Builder zu pflegende Auswahl** steht in [`.deps/build-flags.conf`](../.deps/build-flags.conf): je Flag `1` oder `0` plus kurze Erklärung. Quellen- und Nachweisdateien werden daraus abgeleitet.

## Offizielle Quellen

| Bereich | Autoritative Quelle | Bezugsstand |
|---|---|---|
| NGINX-Core / Pfade | [NGINX Build-Optionen](https://nginx.org/en/docs/configure.html), [`auto/options`](https://github.com/nginx/nginx/blob/140aa942711868a8daeb95810bc9a81f272ada72/auto/options) | NGINX 1.31.8, Commit `140aa942...` |
| OpenSSL-Funktionen | [OpenSSL INSTALL.md](https://github.com/openssl/openssl/blob/2f4e3a5fec05394068cfa7379890ab552483a8a6/INSTALL.md), [Configure](https://github.com/openssl/openssl/blob/2f4e3a5fec05394068cfa7379890ab552483a8a6/Configure) | OpenSSL 4.1.0, Commit `2f4e3a5...` |
| Clang | [Clang Command Line Reference](https://clang.llvm.org/docs/ClangCommandLineReference.html) | Compiler auf dem Build-Host |
| GCC | [GCC Option Summary](https://gcc.gnu.org/onlinedocs/gcc/Option-Summary.html) | Compiler auf dem Build-Host |
| Linker | [GNU ld Options](https://sourceware.org/binutils/docs/ld/Options.html), [LLVM LLD](https://lld.llvm.org/) | Linker auf dem Build-Host |
| `_FORTIFY_SOURCE=3` | [GNU libc Source Fortification](https://sourceware.org/glibc/manual/latest/html_node/Source-Fortification.html) | libc des Build-Hosts |
| Fremdmodule | [`.deps/deps.lock`](../.deps/deps.lock) – pro Modul vollständige Repo-URL und Commit | **Drittanbieter**, nicht generell „offiziell NGINX“ |
| Go-Quellbuild | [Go source installation](https://go.dev/doc/install/source), [offizielles Go-Repository](https://go.googlesource.com/go) | Release **go1.27.4**, Commit `7b2881024c95a11ddb86663a616340aa3a88b67f` |
| Python-Quellbuild | [Python auf Unix](https://docs.python.org/3/using/unix.html), [CPython Build Guide](https://devguide.python.org/getting-started/setup-building/), [offizielles Repository](https://github.com/python/cpython) | Release **v3.15.2**, Commit `5e58eaad7c58df58dfa8ea549c87996e01dd1077` |

Nicht jedes in `auto/options` vorhandene Core-Flag ist in **jeder** Kombination sinnvoll. Der Checker blockiert bekannte Konflikte; weitere eingeschaltete Optionen benötigen ihren eigenen erfolgreichen Build und gegebenenfalls einen Laufzeittest.

## Kompatibilitäts- und Buildstatus je Flag

Ein maschinenlesbares JSON sowie eine übersichtliche TSV-Datei werden ohne zusätzlichen Download erzeugt:

```bash
python3 scripts/audit-build-flags.py \
  --config .deps/build-flags.conf \
  --lock .deps/deps.lock \
  --output .build/flag-audit.json
```

Jede Zeile hat `source_url`, `official_documentation`, `source_type`, `source_validation`, `policy_status`, `requirements`, `compatibility` und `successful_build_evidence`.

- `source_referenced`: Quellenlink vorhanden, lokaler Originalquellstand noch nicht nachgeprüft.
- `syntax_verified`: im **gepinnten** `auto/options` tatsächlich vorhanden.
- `revision_pinned_not_compatibility_proof`: fremde Quelle ist festgelegt, ihre Build-Kompatibilität damit **nicht** bewiesen.
- `not_verified_by_build`: angefordert, aber noch kein entsprechendes erfolgreiches Ergebnis.
- `not_requested`: ausgeschaltet; kein Buildnachweis erforderlich.
- `compiler_probe_passed`: konkretes C- und C++-Probeprogramm akzeptiert den Compiler- oder Linkerflag.
- `selected_present_in_built_nginx`: nach bestandenem Build in `nginx -V` nachgewiesen.
- `openssl_compiled_and_make_test_passed`: genau dieses OpenSSL-Configure-Profil wurde gebaut und `make test` hat bestanden; **keine CMVP-Zertifizierung**.

Beim vollständigen NGINX-Build landet der aktuelle Bericht unter `$CI_DIR/build-flags-audit.json` und `.tsv`. Ein erfolgreich geprüfter Eintrag verweist auf den tatsächlichen lokalen Prüfbericht (bei GitHub Actions zusätzlich auf den Run). Ein fehlender Nachweis bleibt **sichtbar fehlend**, nicht automatisch grün.

## Go und Python aus offiziellen Quellen kompilieren

```bash
# Ohne Systemverzeichnisse zu überschreiben
bash scripts/build-go-official.sh
bash scripts/build-python-official.sh

# Optional die umfangreichen Originaltests der Hersteller
bash scripts/build-go-official.sh --full-tests
bash scripts/build-python-official.sh --full-tests
```

Die **Go-Anleitung** verlangt einen vorhandenen Bootstrap-Go-Compiler. Das Skript verwendet `GO_BOOTSTRAP_ROOT` aus der Konfiguration oder einen dafür geeigneten vorhandenen Go-Compiler gemäß der Go-Anleitung. Es prüft die erforderliche Bootstrap-Version, verwendet ausschließlich das feste offizielle Git-Repository und führt `src/make.bash` und einen Smoke-Test aus. Go wird im eigenen Checkout verwendet.

Die **Python-Anleitung** verwendet `configure`, `make` und ausdrücklich **`make altinstall`** im separaten Installationspräfix, damit die globale `python3`-Installation nicht überschrieben wird. Danach werden u. a. `ssl`, `sqlite3`, `bz2` und `lzma` importiert. Fehlende System-Buildabhängigkeiten führen zu einem Fehler, nicht zu stillschweigender Funktionseinschränkung.

Alternativ aktiviert `GO_MODE=source` bzw. `PYTHON_MODE=source` in `.deps/build-flags.conf` diese Skripte automatisch vor dem NGINX- bzw. Unbound-Build. Die Standardwerte `system` verändern keine bestehenden Tools. `custom` referenziert eine bereits selbst gebaute Binary per absolutem Pfad.

Die eigenständigen Skripte erzeugen **erst nach erfolgreichem Build und Smoke-Test** ein `build-evidence.json` mit offizieller Quelle und Commit. Der Workflow [`official-toolchains.yml`](../.github/workflows/official-toolchains.yml) versucht diese beiden Builds in GitHub Actions und lädt die tatsächlichen Nachweise als Artefakte hoch.

**Grenze:** Kein Status im Repository ersetzt einen echten Runner-Erfolg. Solange der jeweilige CI-Job keine erfolgreichen Schritte und keinen Buildnachweis geliefert hat, gilt die betreffende Option oder Toolchain als **nicht abschließend getestet**.
