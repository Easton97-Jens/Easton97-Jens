# Git- und Submodule-Zustand

## Stichtag und Methode

- Erhebung: `2026-09-13`, rein lokal und read-only.
- Zulässige Belege: Git-Plumbing/-Metadaten, `.gitmodules` und aktuelle Arbeitsbaumzustände.
- Kein `fetch`, kein Checkout, kein Stash, kein Git-Write und keine Nutzung von Commit-Nachrichten, PR-/Issue-Texten oder Repository-Dokumentation.
- Alle Shell-Aufrufe liefen über RTK. Der unabhängige Git-Worker verwendete unter anderem `git rev-parse`, `git status --porcelain=v2`, `git for-each-ref`, `git worktree list --porcelain`, `git remote -v`, `git ls-tree`, `git ls-files --stage` und `git submodule status --recursive`.

## Revisions- und Boundary-Matrix

| Boundary | Arbeitsbaum | Branch / Upstream | HEAD | Zustand | Remote-Konfiguration |
| --- | --- | --- | --- | --- | --- |
| Parent | `/root/git/ModSecurity-conector` | `master` / `origin/master` | `e475baabf0787cbc804f176ae998b62156892825` | keine getrackten oder ungetrackten Änderungen; `+0/-0` | `origin`: `git@github.com:Easton97-Jens/ModSecurity-conector.git` (fetch/push) |
| Framework | `modules/ModSecurity-test-Framework` | `master` / `origin/master` | `d4f7b69dc264852eac74e1439c0887fcb9fbe372` | keine getrackten oder ungetrackten Änderungen; `+0/-0` | `origin`: `https://github.com/Easton97-Jens/ModSecurity-test-Framework.git` (fetch/push) |
| MRTS | `modules/ModSecurity-test-Framework/tools/MRTS` | `main` / `origin/main` | `615b13bacbd008562c17408246c41ab27dca3104` | keine getrackten oder ungetrackten Änderungen; `+0/-0` | `origin`: Easton97-Jens-Fork; `upstream`: `owasp-modsecurity/MRTS` (jeweils fetch/push konfiguriert) |

Die Ahead/Behind-Werte sind ausschließlich die lokale Ref-Beziehung; ohne `fetch` beweisen sie keine Remote-Frische.

## Gitlink-Integrität

| Eigentümer | Deklarierter Pfad | Gitlink im Eigentümer-HEAD | Tatsächlicher Child-HEAD | Ergebnis |
| --- | --- | --- | --- | --- |
| Parent | `modules/ModSecurity-test-Framework` | Modus `160000`, `d4f7b69dc264852eac74e1439c0887fcb9fbe372` | `d4f7b69dc264852eac74e1439c0887fcb9fbe372` | identisch |
| Framework | `tools/MRTS` | Modus `160000`, `615b13bacbd008562c17408246c41ab27dca3104` | `615b13bacbd008562c17408246c41ab27dca3104` | identisch |

`git submodule status --recursive` zeigte weder `+` noch `-` noch Konfliktmarker. Damit ist die lokale Gitlink/Checkout-Konsistenz belegt; Remote-Aktualität ist eine andere, noch separat zu prüfende Aussage.

## Worktrees

Der Parent registriert neben dem maßgeblichen Checkout sieben weitere Worktrees:

1. `refresh-pr360-master-20260912` (`c9917683…`)
2. `restore-pr360-master-workflows-20260912` (`3c4faecc…`)
3. `sonar-connector-followup-20260913` (`4c7f7f5c…`)
4. `sonar-pr361-refresh-20260913` (`51bda2c3…`)
5. `verify-pr367-master-20260913` (`9c467ca1…`, detached)
6. `http2-http3-protocol-parity-20260826` (`81ccd883…`)
7. `pr-363-go-latest-release-contract` (`4390a7ce…`)

Alle sieben Pfade existierten bei der read-only Prüfung. Sie liegen außerhalb des autorisierten Analyse-Arbeitsbaums und werden weder verändert noch als Beleg für den Parent-HEAD verwendet.

Das Framework-Worktree-Metadatum nennt seinen Hauptpfad intern als `.git/modules/...`, obwohl `rev-parse --show-toplevel` korrekt den Submodule-Checkout auflöst. Zusätzlich sind vier registrierte externe Framework-Worktrees als `prunable` markiert; ihre Arbeitsverzeichnisse existieren nicht mehr. Das ist ein reproduzierbares Hygiene-/Bedienrisiko, aber ohne Funktionsauswirkung noch kein validierter Produktdefekt. MRTS zeigt dieselbe interne Hauptpfad-Darstellung, jedoch keine zusätzlichen Worktrees.

## Abgrenzung und offene Evidenz

- 68 Parent-, 21 Framework- und 2 MRTS-Ignored-Einträge wurden gezählt, aber nicht pauschal als technische Projektbelege verwendet.
- Der Analyseordner ist ignoriert; deshalb bleibt der normale Parent-Status sauber, obwohl dort autorisierte Run-Artefakte entstehen.
- Remote-Erreichbarkeit, aktuelle Default-Branch-SHAs und CI-Läufe werden separat read-only geprüft.
- Kein Ergebnis in diesem Abschnitt autorisiert das Bereinigen der vier verwaisten Framework-Worktree-Einträge.

## Task-Endzustand

Nach den externen Runtime-Builds wurden vier task-eigene, ungetrackte Parent-Artefakte exakt gehasht und in die registrierte Tempquarantäne verschoben; das dadurch leere `connectors/.libs`-Verzeichnis wurde entfernt. Der anschließend gelesene Parent-Status war `## master...origin/master`. Framework und MRTS wurden während des Tasks als unveränderte, read-only Checkouts behandelt; der Hauptagent übernimmt die erneute Abschlussprüfung beider Child-Boundaries sowie Prozess- und Tempbereinigung.
