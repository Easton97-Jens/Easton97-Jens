# Traefik: getrennte gepinnte CRS-Hostnachprüfung

**Stand:** 22. November 2026 UTC, alle eigenen Versuche terminal. **Ergebnis:** eine Native-ID mit drei tatsächlich ausgeführten H1-CRS-Fällen PASS; kanonischer Vertragsstatus `CONTRACT_VALIDATED`, Hostruntime-Attestierung `UNATTESTED`.

Die Framework-Native-ID `runtime.crs.traefik` wird im eigenen [Runroot](/var/tmp/codex/ModSecurity-conector/runs/a22tc) gegen Parent `d21e34eb42b7e12793f670e318954798293bb897`, Framework `b4d619127a3fbd2a4074998e874c592d693413b9` und MRTS `488e75388d917615feecab91650c3278b9c78b1e` ausgeführt. MRTS bleibt read-only. Dieser Zusatz gehört zum A-Z-Berichtauftrag; die Vorlage ist die Prüfflächenliste und erteilt keine zusätzliche Änderungs- oder Deliveryautorisierung.

Die frühere Ausführung übergab ein bereits gebautes Traefikbinary außerhalb ihres eigenen `TRAEFIK_BUILD_ROOT`; der aktuelle Provisionierer lehnt das korrekt ab. Der neue Tasktreiber übernimmt keine fremden Binary-, SDK- oder Loaderpfade. Er verwendet die erlaubten `ALLOW_RUNTIME_DOWNLOADS=1` und `ALLOW_RUNTIME_BUILDS=1`, damit der unveränderte Provisionierer gepinnte Komponenten mit aktiven SHA-/Lock-/Containmentprüfungen im eigenen Root bereitstellt. Traefik 3.7.17 bleibt die ausgewählte Hostversion.

Der tatsächliche Start ist `rtk bypass taskset -c 6,7 <Framework-Python> -B <Runroot>/run.py`. Der [Tasktreiber](/var/tmp/codex/ModSecurity-conector/runs/a22tc/run.py) ruft über RTK den unveränderten Framework-CLI auf:

```text
<Framework-Python> -P -m modsecurity_test_framework.connector
  --connector-root /root/git/ModSecurity-conector
  --connector-revision d21e34eb42b7e12793f670e318954798293bb897
  --test-root /root/git/ModSecurity-conector/modules/ModSecurity-test-Framework
  --profile h1 --output-root /var/tmp/codex/ModSecurity-conector/runs/a22tc
  --execution runtime.crs.traefik --strict-skips
```

`<Framework-Python>` ist `/var/tmp/codex/ModSecurity-conector/venvs/framework/bin/python`. Der Run-ID lautet `codex-traefik-crs-20261122`; die reservierten Ports sind 32320–32322. Build-/Go-/Python-Caches, Logs und Evidence liegen im eigenen Root. Zwei CPU-Kerne begrenzen diesen Build gegenüber den parallel laufenden anderen Prüfungen. Vor dem Start waren 179 GiB auf dem externen Dateisystem frei. Shellaufrufe laufen durch RTK; ausgewertete Dateien erhalten vorher einen erfolgreichen Sonar-Secrets-Check.

Der [Ausführungsbeleg](/var/tmp/codex/ModSecurity-conector/runs/a22tc/attempt.json) erfasst den Lauf vom **16:13:28 bis 16:45:53 UTC**, Exit **0** und die stabilen Parent-/Framework-/MRTS-Refs vor und nach dem Versuch. Es gab in dieser Zusatzlane einen einzigen Native-Ausführungsversuch. Die [Framework-Summary](/var/tmp/codex/ModSecurity-conector/runs/a22tc/active-tests-fxmcoc78/summary.json) führt genau `runtime.crs.traefik` mit den drei Case-IDs `.allow`, `.sqli` und `.bypass` als `passed`. [Natives vollständiges Protokoll](/var/tmp/codex/ModSecurity-conector/runs/a22tc/active-tests-fxmcoc78/runtime.crs.traefik.log).

Die unveränderte Vorbereitung holte OWASP CRS **v4.30.0**, Commit `e03a4f6dabc7a30ebd8c52c97d28a154f590a48f`, frisch und erzeugte seine Preamble. ModSecurity wurde im eigenen Cache erfolgreich gebaut; sein [Buildmanifest](/var/tmp/codex/ModSecurity-conector/runs/a22tc/cache-v2/shared/builds/modsecurity/ac0ea67ee24bd670cddacc6dc9d4d1348e71dfd191680a7d2d8c938749ea1360/manifest.json) meldet `build_status=built` und `status=complete`. Der [lokale Runtime-Snapshot](/var/tmp/codex/ModSecurity-conector/runs/a22tc/reports/runtime-env-snapshot.fSW9V5.sh) bindet Include-, Lib- und Prefixpfade ausschließlich an diesen eigenen SDK-Prefix. Der native Komponentenlock bestand; das gepinnte Traefikarchiv wurde im eigenen Buildroot verifiziert und als echte Datei nach `traefik-connector/bin/traefik` gestaged. Archiv-SHA256: `a564abd5fc8ee97d838270f188bb94cb3172cc113f4b51aa5e7dd6117eedb393`; Binary-SHA256: `5c37f0d8dc4a29648e2daf57ed21665dc238f352801323e7c5416aec66dfee71`. Der vorherige fremde Binarypfad wurde damit durch die reguläre native Vorbereitung im zulässigen Root ersetzt.

| H1-Fall am echten nativen Traefik-Host | Beobachteter Client | Regel-/Hostkorrelation |
| --- | --- | --- |
| Legitime Anfrage `/?id=42` | HTTP **200**, 24 Responsebytes | Nativer UDS-Enginepfad, lokales Plugin geladen, Hoststart und Erreichbarkeit PASS |
| SQLi-Fixture mit `UNION SELECT` | HTTP **403** | CRS-Trigger **942270**, disruptive Phase-2-Intervention **949110**, `action=deny` |
| Variante mit `union select` | HTTP **403**, 17 Responsebytes | Dieselben Trigger-/Interventionsregeln; explizite `sql-keyword-case-variation` |

Die [Hostresultate](/var/tmp/codex/ModSecurity-conector/runs/a22tc/runs/traefik/codex-traefik-crs-20261122/host/result.json) melden Traefik **3.7.17**, `integration_mode=native-traefik-middleware`, `engine_mode=uds`, `plugin_loaded=true`, Config-/Start-/Reachability-/Cleanupstatus PASS. Die Blockereignisse tragen die zur jeweiligen Anfrage passende Transaction-ID, `visible_http_status=403`, `response_committed=false`, `requested_action=deny` und `actual_action=deny`. Der Trigger 942270 und die spätere Anomalieschwellenentscheidung 949110 werden nicht miteinander verwechselt.

Die Ergebnisdatei enthält zugleich das veraltete Label `rules_profile=framework-crs-v4.29.0`. Der tatsächliche Fetch-/Preparebeleg und die verwendete frische Preamble weisen v4.30.0 aus. Dieses Label ist eine dokumentierte Metadatenabweichung und wird nicht zu einem zweiten CRS-Lauf oder einer anderen geprüften Version umgedeutet.

Der originale Normalizer und Validator liefen anschließend erfolgreich. Das [kanonische Resultat](/var/tmp/codex/ModSecurity-conector/runs/a22tc/evidence/results/traefik/codex-traefik-crs-20261122/result.json) meldet **`status=CONTRACT_VALIDATED`**, `validation_status=CONTRACT_VALIDATED`, null Fehler oder Mismatches, erwarteten und beobachteten Status403/Trigger942270, Cleanup und No-MRTS jeweils `passed`. Es führt **`host_runtime_status=UNATTESTED`**. Damit besteht die ausgewählte dreifache H1-CRS-Hostprüfung und ihr kanonischer Datenvertrag; eine vollständige Hostruntime-Attestierung, Produktionsfreigabe, P3/P4-, H2/H3-, Last- oder gesamte CRS-Matrixfreigabe wird daraus nicht behauptet. `production_ready=false` steht bereits im nativen Hostresultat.

Der [native Cleanupbeleg](/var/tmp/codex/ModSecurity-conector/runs/a22tc/runs/traefik/codex-traefik-crs-20261122/host/runtime-observation.json) erfasst **null** verbliebene Host-/Helperprozesse, Listener, Sockets, PID-Dateien, Runtimefixtures und temporäre Pfade; der externe private Socketparent wurde als `verified` entfernt. Ein [zusätzlicher Endcheck](/var/tmp/codex/ModSecurity-conector/runs/a22tc/cleanup-final.json) fand die ursprüngliche Launcher-PID nicht mehr und auf den drei eigenen Ports keinen Listener. Alle eigenen Toolsessions sind terminal. Parent, Framework und MRTS hatten abschließend leeren `git status --short --untracked-files=all`; es gab keine Produkt-/Framework-/MRTS-Quelländerung oder Gitlieferung. Die task-eigenen Logs, gepinnten Quellen, Buildartefakte und Evidenzen bleiben zur Nachprüfung im externen Root erhalten.
