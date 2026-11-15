# Deep-Security-Untersuchung — Abschlussbericht (DE)

**Datum:** 2026-11-15 · **Scope:** Parent `master` @ `fc45442e` · **Methode:** 6 eigene + 3 delegierte Discovery-Pässe, statisch; keine Runtime (Limitationen unten).
**Status:** teilweise abgeschlossen, keine Vollständigkeitsbehauptung.

## Ergebnis

1. **Kein reproduzierter, validierter Exploit und kein hochschweres Finding** im Parent-Connector-Scope.
2. **Fünf niedrigschwere reportable Kandidaten:** CAND-001 (`%u`/`int rule_id`, HAProxy SPOP Event-JSON, Evidence-Integrität), CAND-024 (MSC2-Composite-UDS ohne SO_PEERCRED — Geschwister-Inkonsistenz zum Response-Observer-UDS; begrenzte Selbst-DoS durch gleiche UID), CAND-025 (Composite-UDS-Cleanup ohne Deadline hält Admission-Slot; Envoy-Pfad hat fatal channel, Traefik nicht), CAND-026 (ForwardAuth `Location`-Sink ohne CRLF-Validierung; Go rewritet CR/LF, daher kein eigenständiger Exploit), CAND-012/013/014 (upstream PR #377 B1–B3). Alle statisch bestätigt, Runtime-Repro deferred; Fix-Vorschläge in [08-fixes.md](08-fixes.md), unapplied (Repo-Politik gegen spekulative Patches; kein `$codex-security:fix-finding` hier).
3. **Alle weiteren Kandidaten geschlossen:** 11 suppressed mit Gegenbelegen, 1 not_applicable (apt-Pin-Beobachtung), 6 deferred mit Proof Gap (Runtime/Sanitizer/Fuzz/H2/CRS/Smuggling).
4. **Stärken bestätigt:** MRC1-Framing mit Längen/Maxima/Trailing-Data-Checks; UDS-Sicherheit (SO_PEERCRED, 0700-Parent, realpath, device/inode, kein unlink); Event-Sink (O_NOFOLLOW, 0600, Ownership); JSON-Escape/Sanitize/Redaction; Dos-Guard; Fail-Closed-Brücken (Apache/NGINX/HAProxy/Traefik); EOS/Subrequest/Replace-Guards; CI-Supply-Chain SHA-gepinscht, https-only, keine attacker-controlled Caches; Python-CI ohne Injection/Traversal/Deserialisierung/Fail-open.
5. **Upstream PR #377 (Phase 4)** korrekt umgesetzt; sechs Verbesserungspunkte B1–B6 in [pr377-phase4-review.md](pr377-phase4-review.md) (prä-commits Log-Fehler → 500 statt 403 + Audit-Loss; `phase4_body_limit`-Divergenz zur Parent-Politik; ein spätes Event pro Request; redundante `intervention`-Felder; H2-Prompt-Reset nur mit Host-Rebuild; fehlende Common-Runtime-Schicht).

## Deckungsgrenzen (materiell)

Kein Build/Runtime, keine Sanitizer/Fuzzer, kein Differential-Parser-Test, kein Smuggling-Test, kein H2/H3/CRS/Soak/Race-Beweis; Framework/MRTS/Hosts ausgenommen; Go-Pass ausstehend. Siehe [11-limitations.md](11-limitations.md).

## Delivery

Keine Repo-Änderung außerhalb `.codex/Analyse/claude/`; Arbeitsartefakte in `/var/tmp/codex/ModSecurity-conector/claude-security-review-20261115/`; keine Secrets in Ausgaben; keine Policy/Gate abgeschwächt.
