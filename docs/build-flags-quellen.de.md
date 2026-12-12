# Build-Flags: offizielle Quellen und echte Nachweise

Die **einzige vom Builder zu pflegende Auswahl** steht in [`.deps/build-flags.conf`](../.deps/build-flags.conf): je Flag `1` oder `0` plus kurze Erklärung. Quellen- und Nachweisdateien werden daraus abgeleitet.

## Offizielle Quellen

| Bereich | Autoritative Quelle | Bezugsstand |
|---|---|---|
| NGINX-Core / Pfade | [NGINX Build-Optionen](https://nginx.org/en/docs/configure.html), [`auto/options`](https://github.com/nginx/nginx/blob/140aa942711868a8daeb95810bc9a81f272ada72/auto/options) | NGINX 1.31.8, Commit `140aa942...` |
| OpenSSL-Funktionen | [OpenSSL INSTALL.md](https://github.com/openssl/openssl/blob/e6d19b7ea82019f3b12f1dc6c291e4d7bda36e39/INSTALL.md), [Configure](https://github.com/openssl/openssl/blob/e6d19b7ea82019f3b12f1dc6c291e4d7bda36e39/Configure) | OpenSSL 4.1.1, Commit `e6d19b7...` |
| Clang | [Clang Command Line Reference](https://clang.llvm.org/docs/ClangCommandLineReference.html) | Compiler auf dem Build-Host |
| GCC | [GCC Option Summary](https://gcc.gnu.org/onlinedocs/gcc/Option-Summary.html) | Compiler auf dem Build-Host |
| Linker | [GNU ld Options](https://sourceware.org/binutils/docs/ld/Options.html), [LLVM LLD](https://lld.llvm.org/) | Linker auf dem Build-Host |
| `_FORTIFY_SOURCE=3` | [GNU libc Source Fortification](https://sourceware.org/glibc/manual/latest/html_node/Source-Fortification.html) | libc des Build-Hosts |
| Fremdmodule | [`.deps/deps.lock`](../.deps/deps.lock) – pro Modul vollständige Repo-URL und Commit | **Drittanbieter**, nicht generell „offiziell NGINX“ |
| Go-Quellbuild | [Go source installation](https://go.dev/doc/install/source), [offizielles Go-Repository](https://go.googlesource.com/go) | Release **go1.27.5**, Commit `f5502b774a978526436e7e00b1ddcdd37467d183` |
| Python-Quellbuild | [Python auf Unix](https://docs.python.org/3/using/unix.html), [CPython Build Guide](https://devguide.python.org/getting-started/setup-building/), [offizielles Repository](https://github.com/python/cpython) | Release **v3.15.3**, Commit `3c3c05ec04b647b404a16fc93ec6ab8bd2e1e2d3` |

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

# Optionale Originaltests; die Toolchain-CI aktiviert diese nur fuer Python
bash scripts/build-go-official.sh --full-tests
bash scripts/build-python-official.sh --full-tests
```

Die **Go-Anleitung** verlangt einen vorhandenen Bootstrap-Go-Compiler. Das Skript verwendet `GO_BOOTSTRAP_ROOT` aus der Konfiguration oder einen dafür geeigneten vorhandenen Go-Compiler gemäß der Go-Anleitung. Es prüft die erforderliche Bootstrap-Version und verwendet ausschließlich das feste offizielle Git-Repository. Der Standardaufruf baut den gepinnten Quellstand mit `src/make.bash`, prüft die erzeugte Go-Version und kompiliert und startet ein kleines „Hello World“-Programm. Die Binary bleibt unter `.build/toolchains/go/source/bin/go` beziehungsweise unter `WORKDIR/source/bin/go` bei einem ausdrücklich gesetzten Arbeitsverzeichnis.

**Die Go-CI verwendet diesen Build mit Versionsprüfung und Smoke-Test.** Der normale Go-Build kann die verfügbaren CPUs nutzen. Die CI prüft außerdem die Buildskripte, Pins und schnellen Repository-Regressionen. Der Buildnachweis enthält den Quellstand, die Patch-Provenienz sowie Binär- und Konfigurationsprüfsummen; die nicht angeforderte Upstream-Suite wird korrekt mit `full_test=not_run` ausgewiesen.

`--full-tests` bleibt ein ausdrücklich angeforderter Zusatz für manuelle Go-Upstream-Prüfungen. Dieser Modus führt die Schritte des [gepinnten `all.bash`](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/all.bash) direkt aus: `make.bash --no-banner`, die Umgebung von `go tool dist env`, Gob- und Runtime-Vorläufe und die vollständige Dist-Suite mit `--no-rebuild` und `GO_TEST_SHORT=false`. Compilerbau und Gob-Vorläufe verwenden dann `GOMAXPROCS=1` und das weiche Speicherlimit `GOMEMLIMIT=10GiB` je Prozess. Vor den Runtime-Prüfungen werden beide Variablen entfernt, damit die [gepinnten Memory-Limit-Tests](https://github.com/golang/go/blob/f5502b774a978526436e7e00b1ddcdd37467d183/src/runtime/testdata/testprog/gc.go) ihre unveränderten Voraussetzungen erhalten. Alle Vorläufe verwenden `-count=1`; die vollständige Suite erhält keine Testnamenauswahl. `GO_TEST_TIMEOUT_SCALE=3` gibt den endlichen Upstream-Fristen zusätzliche Reserve. Dieser Zusatz benötigt deutlich mehr Zeit, Speicher und Plattenplatz als der normale Build.

Die optionalen Go-Langtests verwenden beschreibbare, getrennte Verzeichnisse für `GOPATH`, `GOMODCACHE` und `GOCACHE` unter dem Arbeitsverzeichnis. Öffentliche Testmodule werden über `GOPROXY=https://proxy.golang.org,direct` und `GOSUMDB=sum.golang.org` heruntergeladen und geprüft. `GOENV=off`, `GOWORK=off`, `GOTOOLCHAIN=local` und die bereinigten Testvariablen verhindern einen unbemerkten Wechsel der Toolchain oder Testvorgaben. Der normale Build und der abschließende Smoke-Test verwenden weiterhin `GOPROXY=off` und `GOSUMDB=off`.

Der Go-Quellstand besteht aus dem oben genannten offiziellen Basis-Commit und den zwei in [`.deps/go-source-patches.json`](../.deps/go-source-patches.json) ausgewiesenen Korrekturen. Der **offizielle Backport** [828fa05](https://github.com/golang/go/commit/828fa05bb1b5c3114db3966a78d65293dbed3fa9) setzt die eingebettete `decoratemappings`-Testeingabe auf `0`, passend zur unveränderten Prüfung auf fehlende Annotationen. Die **lokale Gob-Korrektur** ersetzt zwei temporäre reflektierte Byte-Slice-Header durch `SetBytes` und direktes Byte-Slicing. Diese Optimierung wird als lokale Änderung geführt; eine Übernahme durch Upstream wird nicht behauptet. Längenprüfungen, begrenztes Anfangsallokieren und schrittweises Wachstum bleiben bestehen; `TestCountDecodeMallocs` behält unverändert die Grenze von drei Allokationen und läuft im Gob-Vorlauf mit `GOMAXPROCS=1`. Zusätzliche Regressionstests prüfen benannte Byte-Typen, Wiederverwendung vorhandener Kapazität, Wachstum über 10 MiB und ungültige bzw. abgeschnittene Eingaben. Der Patchhelper prüft Basis-Commit, Patchdatei sowie vollständige Vorher-/Nachherdateien per SHA-256 und lehnt weitere Änderungen an versionierten Dateien sowie zusätzliche nicht ignorierte Dateien unter `src` ab. Reguläre generierte bzw. ignorierte Builddateien bleiben außerhalb dieses Quellnachweises. Er verändert weder Git-Index noch den gepinnten Commit. `source-patches.json` und `build-evidence.json` enthalten dieselbe Provenienz; vor einem Erfolgsnachweis und bei Cache-/Auditprüfung wird der vorhandene Quellstand erneut geprüft. Für einen anderen ausdrücklich gewählten Commit wird kein Patch automatisch übertragen; dessen Checkout muss ohne solche Änderungen vorliegen.

Die **Python-Anleitung** verwendet `configure`, `make` und ausdrücklich **`make altinstall`** im separaten Installationspräfix. Sowohl die gebaute als auch die installierte Binary müssen `ssl`, `sqlite3`, `zlib`, `bz2`, `lzma`, `hashlib`, **`_dbm` und `_decimal`** importieren. Die Prüfung kontrolliert die C-Implementierung von `decimal.Decimal`, Dezimalarithmetik sowie Schreiben, Schließen und erneutes Lesen einer ndbm-Datei. Ubuntu 26.04 benötigt dafür zusätzlich `libgdbm-compat-dev` und `libmpdec-dev`; der Configure-Aufruf verlangt ausdrücklich die System-libmpdec. Die vollständige Paketliste steht im Workflow. Ein fehlendes Modul oder ein stiller Pure-Python-Decimal-Fallback bricht den Build ab. Auch ein bereits vorhandener Python-Source-Cache muss diese Erweiterungen tatsächlich ausführen können; alte unvollständige Caches werden abgewiesen und benötigen einen frischen Build.

Alternativ aktiviert `GO_MODE=source` bzw. `PYTHON_MODE=source` in `.deps/build-flags.conf` diese Skripte automatisch vor dem NGINX- bzw. Unbound-Build. Die Standardwerte `system` verändern keine bestehenden Tools. `custom` referenziert eine bereits selbst gebaute Binary per absolutem Pfad.

Der Workflow [`official-toolchains.yml`](../.github/workflows/official-toolchains.yml) baut Go mit Versionsprüfung und Smoke-Test. Für Python verwendet er weiterhin `--full-tests`. CPython entdeckt alle Regressionstestmodule und verwendet `-m test -jN -u all --timeout=1200 --fail-env-changed` mit JUnit-Bericht. Xvfb stellt einen virtuellen Bildschirm für Tk-/GUI-Tests bereit; `locales-all` ermöglicht zusätzliche Locale-Fälle. Es gibt keine eigene Testnamenauswahl und kein Wiederholen bis zum ersten Erfolg. Die Ressourcenauswahl entspricht Upstreams `-u all`: Die separat freizuschaltenden Kategorien `extralargefile`, `tzdata`, `xpickle` und `wantobjects` sind darin gemäß [CPythons gepinnter Ressourcendefinition](https://github.com/python/cpython/blob/3c3c05ec04b647b404a16fc93ec6ab8bd2e1e2d3/Lib/test/libregrtest/utils.py) nicht enthalten.

Die optionale Go-Suite und die Python-CI-Suite prüfen den Linux/x86-64-Host, nicht sämtliche Betriebssysteme, Architekturen oder Sanitizer-Profile. Upstream-bedingte Skips für andere Plattformen und Buildprofile, fehlende Geräte oder Werkzeuge, die nicht gewählten Ressourcen und die normalen Big-Memory-Grenzen bleiben im Ergebnis sichtbar. Dazu können etwa Free-Threading-Fälle bei aktiviertem GIL, GDB-Tests ohne installiertes GDB sowie `test_xpickle` und `test_zipfile64` gehören. CPythons aktivierte Ressourcen dürfen externe Testdaten und Netzwerkziele verwenden; die optionale Go-Testphase erlaubt geprüfte öffentliche Moduldownloads sowie die von Upstream vorgesehenen Netzwerkprüfungen. Ein vollständiger Lauf kann deutlich länger dauern als ein Build mit Smoke-Test; der CI-Job hat eine Grenze von 240 Minuten.

Die eigenständigen Skripte erzeugen **erst nach erfolgreichem Build und allen angeforderten Prüfungen** ein `build-evidence.json` mit Quelle, Commit, Binär-/Konfigurationsprüfsummen, Testkommando, Umfang und Berichtspfaden. Frühere Erfolgsnachweise und Testberichte werden vor einem neuen Versuch entfernt. Ohne `--full-tests` bleibt `full_test=not_run`, ohne angebliches Testkommando oder alten Testlog. Die CI lädt Build-/Testlogs, Python-Modulberichte, JUnit und gegebenenfalls `config.log` auch bei einem Fehlschlag hoch; ein fehlgeschlagener Test bleibt ein fehlgeschlagener Job.

**Grenze:** Kein Status im Repository ersetzt einen echten Runner-Erfolg. Solange der jeweilige CI-Job keine erfolgreichen Schritte und keinen Buildnachweis geliefert hat, gilt die betreffende Option oder Toolchain als **nicht abschließend getestet**.
