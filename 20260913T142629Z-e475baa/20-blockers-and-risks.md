# Blocker und Risiken

## Konkrete Blocker

| ID | Betroffener Schritt | Beobachteter Zustand | Klassifikation | Folge und nächster sicherer Schritt |
|---|---|---|---|---|
| B-01 | NGINX Config/Start | NGINX 1.31.5 und Modul bauten. Retry mit kurzem direkten Pfad scheiterte beim Eigentumswechsel zu `www-data`, `daemon` und `nobody` jeweils mit `EINVAL`, noch vor Config-Test/Start. Ein früherer Validator-Selbstkonflikt bleibt als historische Beobachtung dokumentiert. | `blocked_environment`; unterstützter Nicht-root-Ownership-Übergang fehlt. Kein root-Worker, Prozess, Listener oder Request. | Dateisystem-/Ownership-Modell für Nicht-root-Worker verfügbar machen, dann vollständige Config- und Trafficprüfung wiederholen. FND-PARENT-1099.
| B-02 | Sonar Dependency/SCA | API-/CLI-SCA-Auswertung in Parent und Framework wegen Plan/Funktionsberechtigung nicht verfügbar. | `blocked_external_dependency` | Nicht als saubere Dependencylage interpretieren. Scannerzugang bzw. eigenständigen zulässigen SBOM-/Advisory-Scan dokumentieren.
| B-03 | Adapter-/Hostpfade | Envoy ext_authz Authz-Verkehr gelang nach Verkürzung direkter UDS-Pfade; das optionale Stock-P3-Profil scheiterte am fehlenden erwarteten Fixture-Responseheader. URI-Gleichwertigkeit und Response-Body-Enforcement bleiben offen. Weitere reproduzierte Probleme: Traefik forwardAuth empty-GET-P2-Sequenz, lighttpd stock fehlende Adressmetadaten, Apache Filter-/Proxy-Prefetchabweichung. | Pfadbezogene Restfehler/Evidenzlücken in Findings 1091, 1092, 1096 und 1098; der frühere Envoy-Socketlängenblocker ist aufgelöst. | Envoy-Stock-P3-Fixture/Regelvertrag und URI-Semantik prüfen; übrige Adapterphasen-/Metadatenursachen beheben und reale Hostpfade wiederholen.
| B-04 | Saubere Artefaktisolation | Ein Provisionierungslauf hinterließ vier task-erzeugte Registry-Artefakte im Parent-Checkout. | `failed` für die strikte Checkout-Ausgabeisolation; Cleanup-Nachweis noch erforderlich. | Genau diese Pfade inventarisieren und gesichert außerhalb des Checkouts quarantänisieren; keine pauschale Löschung. Abschlussstatus nachher erneut lesen.
| B-05 | Framework Merge-Governance | Remote-Branch-Regeln verlangen Threadauflösung, aber keine Statuschecks/Reviews. | Governance-Risiko, kein lokaler Testblocker. | Soll-Policy gegen aktuelle Konfiguration vergleichen und separat autorisierte Governanceänderung planen.
| B-06 | Testabdeckungsauswertung | Sonar Overall-Coverage-Maße fehlen. | `blocked_missing_evidence` für Coverageaussage | Coverage nicht als 0 oder vollständig behandeln; Scannerinput und Reports verknüpfen.

## Ausführungs- und Betriebsrisiken

- Envoy ext_proc, Traefik native, lighttpd patched und HAProxy HTX demonstrierten lokale Hosttransaktionen im dokumentierten Umfang; daraus folgen keine Aussagen zu Produktionslast oder Isolation.
- Common SDK vertraut mehrere Hostdaten als geliehene Puffer; Header-/Body-/Streamgrenzen und klare Längenregeln sind zentral. Contract- und Memory-Tests liefen für die genannten Common-Suiten erfolgreich.
- `ext_authz`, forwardAuth, Envoy `ext_proc` und Traefik native teilen nicht denselben Prozess-/Timeout-/Recoverypfad. Responseobserver müssen unabhängig getestet werden.
- HAProxy HTX, HAProxy SPOE/SPOP, lighttpd stock sidecar und lighttpd patched host sind getrennte Deployments. Ein Ergebnis einer Variante trägt nicht auf die andere über.
- Eine lokale Loopback-/UDS-Prüfung kann reale Netzisolation, Betriebssystemhärtung, Orchestratorrechte, Secretsverteilung, Hochverfügbarkeit oder Produktionslast nicht belegen.
- Sonar-Gate `OK` und fehlende Coveragewerte beweisen keine Testvollständigkeit. Das Parent-Projekt aggregiert Framework-Code und ist daher kein Parent-only Größen-/Duplikationsmaß.
- Framework-Linearitätstest überschritt initial unter Parallelbelastung die 1-s-Grenze (1.236 s); drei isolierte Wiederholungen und der vollständige Retry mit 292/292 bestanden. Timing-CI-Schwellen bleiben lastempfindlich.
- Ein eigener Versuch auf gefiltertem Framework-Kopierspiegel scheiterte bei zwei Git-abhängigen Assertions, weil `.git` fehlte; dies ist Setup-Limit des ersten Mirrors. Ein echter temp Git-Klon bestand denselben Vertragssatz mit 20/20.
- HAProxy HTX bestand drei Runs, aber P4 blieb log-only; Payload, Live-Responsekorrelation und Follow-up nach Fehler wurden nicht erfasst. SPOE/SPOP lehnte drei Response/P3-Fälle mangels Companion-Bridge beim Start ab.
- Die initiale Runtime-Provisionierung wurde einmal agentenseitig unterbrochen (Exit 130), bevor der Lauf belastbare Fehlerdaten liefern konnte. Ein erneuter vollständiger Versuch lieferte danach konkrete Quellen-/Komponentenfehler. Nur der zweite Lauf eignet sich zur technischen Ursachenanalyse.

## Evidenzgrenzen

Keine lokale Projektmaßnahme oder deklarative Konfiguration allein beweist aktive externe Enforcement-/Deploymentcontrols. Lokale Hosttests und konkrete Fehler sind in `runs/<pfad>/` dokumentiert; Zielbetriebsisolation, Tail-Latency und Rollback bleiben separate Freigabepunkte.
