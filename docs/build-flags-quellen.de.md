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

# Umfangreiche Originaltests; diese Auswahl verwendet die eigene Toolchain-CI
bash scripts/build-go-official.sh --full-tests
bash scripts/build-python-official.sh --full-tests
```

Die **Go-Anleitung** verlangt einen vorhandenen Bootstrap-Go-Compiler. Das Skript verwendet `GO_BOOTSTRAP_ROOT` aus der Konfiguration oder einen dafür geeigneten vorhandenen Go-Compiler gemäß der Go-Anleitung. Es prüft die erforderliche Bootstrap-Version und verwendet ausschließlich das feste offizielle Git-Repository. Ohne `--full-tests` führt es `src/make.bash` und einen Smoke-Test aus. Mit `--full-tests` führt es die Build- und Testschritte des [gepinnten `all.bash`](https://github.com/golang/go/blob/7b2881024c95a11ddb86663a616340aa3a88b67f/src/all.bash) direkt aus: `make.bash --no-banner` wird eingelesen, die Umgebung des gebauten `go tool dist env` übernommen und anschließend `go tool dist test --no-rebuild` ausgeführt. Auch `all.bash` übergibt `--no-rebuild`, weil der Build schon erledigt ist. Der direkte Aufruf erhält einen beschreibbaren eigenen `GOPATH`; Upstreams [`run.bash`](https://github.com/golang/go/blob/7b2881024c95a11ddb86663a616340aa3a88b67f/src/run.bash) würde diesen auf `/nonexist-gopath` setzen und damit Moduldownloads sowie Checkpoints der Prüfsummendatenbank verhindern.

`GO_TEST_SHORT=false` aktiviert ausdrücklich die längeren Tests, die Upstream sonst abkürzt. Nur dieser Aufruf verwendet `GOMAXPROCS=1` für standardmäßig serielle Planung und `GOMEMLIMIT=10GiB` als weiches GC-Speicherlimit je Go-Prozess. Upstreams ausdrücklich konfigurierte parallele Runtime-Testvarianten bleiben erhalten. `GO_TEST_TIMEOUT_SCALE=3` skaliert die endlichen Upstream-Fristen um Faktor drei und gibt den vollständigen Tests bei serieller Planung mehr Reserve. Für `cmd/internal/fuzztest` ergibt das in diesem vollständigen Lauf ein gemeinsames effektives Skriptbudget von 27 statt 18 Minuten nach Abzug der Aufräumreserve des [gepinnten Skript-Testharness](https://github.com/golang/go/blob/7b2881024c95a11ddb86663a616340aa3a88b67f/src/cmd/internal/script/scripttest/run.go); dieses Budget gilt nicht pauschal für andere Tests. Vor der vollständigen Dist-Suite laufen zusätzlich der unveränderte Upstream-Test `encoding/gob.TestCountDecodeMallocs` mit `-short=false` und der lokale Regressionstest `tests/go/gob_byte_slice_regression_test.go`, jeweils ohne Testcache (`-count=1`). Fehler in Build, Umgebungsvorbereitung, Vorläufen oder Dist-Suite brechen den Lauf ab; ein Erfolgsnachweis wird erst danach geschrieben. Der Nachweis nennt die Build- und Vorlaufschritte, das Dist-Kommando, dessen Arbeitsverzeichnis, die Testumgebung und das Ressourcenprofil. Die Dist-Suite selbst bekommt keine Auswahl von Testnamen oder regulären Ausdrücken; Go wird im eigenen Checkout verwendet.

Für Go-Langtests liegen `GOPATH`, `GOMODCACHE` und `GOCACHE` unter dem jeweiligen Arbeitsverzeichnis (`test-gopath`, `test-gopath/pkg/mod`, `test-build-cache`). Der eigene `GOPATH` erlaubt auch die nötigen Dateien unter `pkg/sumdb`. Die von Upstream versioniert angeforderten öffentlichen Testmodule können mit `GOPROXY=https://proxy.golang.org,direct` und `GOSUMDB=sum.golang.org` heruntergeladen und geprüft werden. `GOENV=off`, `GOWORK=off`, leere `GOFLAGS` sowie leere `GOPRIVATE`-, `GONOPROXY`-, `GONOSUMDB`- und `GOINSECURE`-Werte verhindern, dass lokale Einstellungen diese Testvorgaben überschreiben. `GOTOOLCHAIN=local` unterbindet einen automatischen Toolchain-Wechsel. Build und abschließender Smoke-Test behalten `GOPROXY=off`/`GOSUMDB=off`; das Downloadprofil gilt für die Testphase. Upstream-Tests dürfen weiterhin ihre eigenen Umgebungen für ihre jeweiligen Prüffälle einrichten.

Die Go-CI zielt für die langen Zip64-Fälle auf **mindestens 10 GiB insgesamt verfügbaren Swap** vor dem Build. Sie rechnet vorhandenen freien Swap an und ergänzt nur das Defizit durch eine eigene Datei im temporären Runner-Verzeichnis. Die Dateigröße wird auf Systemseiten aufgerundet und berücksichtigt zusätzlich eine Headerseite; bei etwa 3 GiB vorhandenem freien Swap sind deshalb nur etwa 7 GiB zusätzlich nötig. Bestehende Swapdateien bleiben erhalten. Reicht der vorhandene freie Swap bereits aus, wird keine Datei angelegt oder zur Bereinigung übernommen. Eine zusätzlich angelegte Datei hat Modus `0600` und wird in einem `always()`-Schritt gezielt deaktiviert und entfernt. Ziel, gemessener freier Swap, Defizit und Belegung werden in Bytes protokolliert.

Nach der zusätzlichen Swapbelegung verlangt die Vorbereitung **20 GiB freien Plattenplatz** für Checkout, Compiler, Cache, Testdateien und Runner-Logs. Das ist ein gewähltes Kapazitätsbudget, kein gemessener Spitzenbedarf. Reicht der Platz zunächst nicht aus, darf ausschließlich ein Runner mit `RUNNER_ENVIRONMENT=github-hosted` unbenötigte SDK-Verzeichnisse freigeben: in dieser Reihenfolge `/opt/hostedtoolcache/CodeQL`, `/usr/share/dotnet`, `/usr/local/.ghcup`, `/usr/share/swift`. Die Bereinigung stoppt, sobald Swapdefizit und Plattenreserve passen. Sie protokolliert die Verzeichnisgröße mit `du` sowie den freien Platz mit `df` vor und nach jeder Entfernung. Symbolische Links, andere Dateitypen und abweichende kanonische Pfade werden abgewiesen. Der übrige Toolcache und andere SDKs bleiben erhalten. Auf anderen Runnern führt Platzmangel ohne SDK-Bereinigung zum Fehler; reicht die feste Liste nicht aus, stoppt die Vorbereitung ebenfalls vor einer Swapbelegung. Die Pfade stammen aus dem [gepinnten Ubuntu-Runner-Image](https://github.com/actions/runner-images/tree/5a6c8c9684029934a7260368a01f4787a4289bc3/images/ubuntu/scripts/build); die Bereinigung gilt nur für den separaten Go-Job. Dessen native GCC-/Clang-Installationen werden durch die Entfernung des getrennten Swift-Verzeichnisses nicht verändert.

Der Go-Quellstand besteht aus dem oben genannten offiziellen Basis-Commit und den zwei in [`.deps/go-source-patches.json`](../.deps/go-source-patches.json) ausgewiesenen Korrekturen. Der **offizielle Backport** [828fa05](https://github.com/golang/go/commit/828fa05bb1b5c3114db3966a78d65293dbed3fa9) setzt die eingebettete `decoratemappings`-Testeingabe auf `0`, passend zur unveränderten Prüfung auf fehlende Annotationen. Die **lokale Gob-Korrektur** ersetzt zwei temporäre reflektierte Byte-Slice-Header durch `SetBytes` und direktes Byte-Slicing. Diese Optimierung wird als lokale Änderung geführt; eine Übernahme durch Upstream wird nicht behauptet. Längenprüfungen, begrenztes Anfangsallokieren und schrittweises Wachstum bleiben bestehen; `TestCountDecodeMallocs` behält unverändert die Grenze von drei Allokationen und läuft mit `GOMAXPROCS=1`. Zusätzliche Regressionstests prüfen benannte Byte-Typen, Wiederverwendung vorhandener Kapazität, Wachstum über 10 MiB und ungültige bzw. abgeschnittene Eingaben. Der Patchhelper prüft Basis-Commit, Patchdatei sowie vollständige Vorher-/Nachherdateien per SHA-256 und lehnt weitere Änderungen an versionierten Dateien sowie zusätzliche nicht ignorierte Dateien unter `src` ab. Reguläre generierte bzw. ignorierte Builddateien bleiben außerhalb dieses Quellnachweises. Er verändert weder Git-Index noch den gepinnten Commit. `source-patches.json` und `build-evidence.json` enthalten dieselbe Provenienz; vor einem Erfolgsnachweis und bei Cache-/Auditprüfung wird der vorhandene Quellstand erneut geprüft. Für einen anderen ausdrücklich gewählten Commit wird kein Patch automatisch übertragen; dessen Checkout muss ohne solche Änderungen vorliegen.

Die [Zip64-Tests des gepinnten Upstreams](https://github.com/golang/go/blob/7b2881024c95a11ddb86663a616340aa3a88b67f/src/archive/zip/zip_test.go) verwenden große lebende Datenmengen, die ein weiches GC-Limit nicht beseitigen kann. Frühere Runner-Abbrüche beim Einstieg in diese Suite begründen die Prüfung auf Speicherdruck; ein bestätigter Kernel-OOM-Nachweis liegt dafür nicht vor. Ein späterer [CI-Abbruch](https://github.com/Easton97-Jens/Easton97-Jens/actions/runs/46756435416/job/143033136267) meldete ausdrücklich `No space left on device` beim Schreiben des Runner-Logs und begründet die größere Plattenreserve. `resources.log` hält anfangs und ungefähr alle 30 Sekunden Speicher-, Swap-, Platten- und cgroup-Werte sowie Prozessnamen mit RSS/VSZ fest, ohne Argumentlisten oder Umgebungsvariablen zu protokollieren. Der Monitor endet mit dem Buildschritt. Bei vollständigem Verlust des Runners können weder nachfolgende Aufräum- noch Upload-Schritte ausgeführt werden.

Die **Python-Anleitung** verwendet `configure`, `make` und ausdrücklich **`make altinstall`** im separaten Installationspräfix. Sowohl die gebaute als auch die installierte Binary müssen `ssl`, `sqlite3`, `zlib`, `bz2`, `lzma`, `hashlib`, **`_dbm` und `_decimal`** importieren. Die Prüfung kontrolliert die C-Implementierung von `decimal.Decimal`, Dezimalarithmetik sowie Schreiben, Schließen und erneutes Lesen einer ndbm-Datei. Ubuntu 26.04 benötigt dafür zusätzlich `libgdbm-compat-dev` und `libmpdec-dev`; der Configure-Aufruf verlangt ausdrücklich die System-libmpdec. Die vollständige Paketliste steht im Workflow. Ein fehlendes Modul oder ein stiller Pure-Python-Decimal-Fallback bricht den Build ab. Auch ein bereits vorhandener Python-Source-Cache muss diese Erweiterungen tatsächlich ausführen können; alte unvollständige Caches werden abgewiesen und benötigen einen frischen Build.

Alternativ aktiviert `GO_MODE=source` bzw. `PYTHON_MODE=source` in `.deps/build-flags.conf` diese Skripte automatisch vor dem NGINX- bzw. Unbound-Build. Die Standardwerte `system` verändern keine bestehenden Tools. `custom` referenziert eine bereits selbst gebaute Binary per absolutem Pfad.

Der Workflow [`official-toolchains.yml`](../.github/workflows/official-toolchains.yml) verwendet für **beide** Sprachen `--full-tests`. CPython entdeckt alle Regressionstestmodule und verwendet `-m test -jN -u all --timeout=1200 --fail-env-changed` mit JUnit-Bericht. Xvfb stellt einen virtuellen Bildschirm für Tk-/GUI-Tests bereit; `locales-all` ermöglicht zusätzliche Locale-Fälle. Es gibt keine eigene Testnamenauswahl und kein Wiederholen bis zum ersten Erfolg. Die Ressourcenauswahl entspricht Upstreams `-u all`: Die separat freizuschaltenden Kategorien `extralargefile`, `tzdata`, `xpickle` und `wantobjects` sind darin gemäß [CPythons gepinnter Ressourcendefinition](https://github.com/python/cpython/blob/5e58eaad7c58df58dfa8ea549c87996e01dd1077/Lib/test/libregrtest/utils.py) nicht enthalten.

Die Suites prüfen den Linux/x86-64-Host, nicht sämtliche Betriebssysteme, Architekturen oder Sanitizer-Profile. Upstream-bedingte Skips für andere Plattformen und Buildprofile, fehlende Geräte oder Werkzeuge, die nicht gewählten Ressourcen und die normalen Big-Memory-Grenzen bleiben im Ergebnis sichtbar. Dazu können etwa Free-Threading-Fälle bei aktiviertem GIL, GDB-Tests ohne installiertes GDB sowie `test_xpickle` und `test_zipfile64` gehören. CPythons aktivierte Ressourcen dürfen externe Testdaten und Netzwerkziele verwenden; die Go-Testphase erlaubt geprüfte öffentliche Moduldownloads sowie die von Upstream vorgesehenen Netzwerkprüfungen. Ein vollständiger Lauf kann deutlich länger dauern als ein Build mit Smoke-Test; der CI-Job hat eine Grenze von 240 Minuten.

Die eigenständigen Skripte erzeugen **erst nach erfolgreichem Build und allen angeforderten Prüfungen** ein `build-evidence.json` mit Quelle, Commit, Binär-/Konfigurationsprüfsummen, Testkommando, Umfang und Berichtspfaden. Frühere Erfolgsnachweise und Testberichte werden vor einem neuen Versuch entfernt. Ohne `--full-tests` bleibt `full_test=not_run`, ohne angebliches Testkommando oder alten Testlog. Die CI lädt Build-/Testlogs, Python-Modulberichte, JUnit und gegebenenfalls `config.log` auch bei einem Fehlschlag hoch; ein fehlgeschlagener Test bleibt ein fehlgeschlagener Job.

**Grenze:** Kein Status im Repository ersetzt einen echten Runner-Erfolg. Solange der jeweilige CI-Job keine erfolgreichen Schritte und keinen Buildnachweis geliefert hat, gilt die betreffende Option oder Toolchain als **nicht abschließend getestet**.
