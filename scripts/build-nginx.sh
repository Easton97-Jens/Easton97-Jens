#!/usr/bin/env bash
# -E: ERR-Trap gilt auch in Funktionen/Subshells
set -Eeuo pipefail

# === Basis-Konfiguration, kann per ENV überschrieben werden ===
WORKDIR="${WORKDIR:-/src}"                 # Build-Verzeichnis im Runner
PREFIX="${PREFIX:-/nginx_custom/nginx}"    # Installationspfad von nginx
EXTRA_ADD_MODULES="${EXTRA_ADD_MODULES:-}" # Zusätzliche --add-module=. Flags

# Zentrales Patch-Verzeichnis (per ENV überschreibbar)
PATCH_DIR="${PATCH_DIR:-$WORKDIR/nginx-patches}"
export PATCH_DIR

echo "==> WORKDIR: $WORKDIR"
echo "==> PREFIX : $PREFIX"

sudo mkdir -p "$WORKDIR"
sudo chown "$(id -u)":"$(id -g)" "$WORKDIR"
cd "$WORKDIR"

# Installationsverzeichnis für Nginx vorbereiten
sudo mkdir -p "$(dirname "$PREFIX")"
sudo chown "$(id -u)":"$(id -g)" "$(dirname "$PREFIX")"

# === CI-Ordner für alle Logs / Infos ===
CI_DIR="${CI_DIR:-$WORKDIR/ci}"
mkdir -p "$CI_DIR"
RUST_READY_FILE="$CI_DIR/.rust_ready"

# Wir benutzen den CI-Ordner auch als Build-Info-Verzeichnis
BUILD_INFO_DIR="$CI_DIR"
REPO_LOG="$BUILD_INFO_DIR/repos-versions.txt"

# === Fehler-Logging pro Step ===
CURRENT_STEP="startup"

log_error() {
  local exit_code=$?
  {
    echo "========================================"
    echo "FEHLER IM STEP: $CURRENT_STEP"
    echo "Exit Code: $exit_code"
    echo "Zeit (UTC): $(date -u)"
    echo "Arbeitsverzeichnis: $(pwd)"
    echo "Letzter Befehl: $BASH_COMMAND"
    echo "========================================"
  } >> "$CI_DIR/error-$CURRENT_STEP.log"
}

# Bei jedem Fehler log_error ausführen
trap log_error ERR

# === Tarball-Logger (z.B. pcre2/zlib Versionen) ===
# log_tarball NAME SOURCE VERSION
log_tarball() {
  local name="$1" src="$2" version="$3"
  echo -e "TARBALL\t${name}\t${src}\t${version}" >> "$REPO_LOG.tmp"
}

# === Repos + Tarballs in repos-versions.txt schreiben ===
write_repo_versions() {
  echo "==> Sammle Repo-Informationen"
  # Header
  echo -e "type\tname\turl_or_source\tref_or_version" > "$REPO_LOG"

  # Alle Git-Repos im WORKDIR einsammeln
  find "$WORKDIR" -type d -name ".git" | while read -r gitdir; do
    repo_dir="$(dirname "$gitdir")"
    name="$(basename "$repo_dir")"
    url="$(git -C "$repo_dir" remote get-url origin 2>/dev/null || echo unknown)"
    ref="$(git -C "$repo_dir" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo -e "GIT\t${name}\t${url}\t${ref}" >> "$REPO_LOG"
  done

  # Tarball-Infos anhängen
  if [ -f "$REPO_LOG.tmp" ]; then
    cat "$REPO_LOG.tmp" >> "$REPO_LOG"
    rm -f "$REPO_LOG.tmp"
  fi

  echo "Build-Info-Datei: $REPO_LOG"
}
# ----------------------------------------------------------
# deps.lock feste Quelle (kann per ENV überschrieben werden)
# ----------------------------------------------------------
DEPS_LOCK_URL="${DEPS_LOCK_URL:-https://raw.githubusercontent.com/Easton97-Jens/Easton97-Jens/main/.deps/deps.lock}"

DEPS_LOCK="${DEPS_LOCK:-$WORKDIR/.deps/deps.lock}"
DEPS_LOCK_SHA256_FILE="${DEPS_LOCK_SHA256_FILE:-$WORKDIR/.deps/deps.lock.sha256}"

echo "==> DEPS_LOCK: $DEPS_LOCK"
echo "==> DEPS_LOCK_SHA256_FILE: $DEPS_LOCK_SHA256_FILE"

verify_deps_lock_sha() {
  local file="$1"

  if [[ ! -f "$DEPS_LOCK_SHA256_FILE" ]]; then
    echo "❌ SHA256-Datei fehlt: $DEPS_LOCK_SHA256_FILE" >&2
    exit 1
  fi

  local expected got
  expected="$(tr -d ' \t\r\n' < "$DEPS_LOCK_SHA256_FILE")"
  got="$(sha256sum "$file" | awk '{print $1}')"

  echo "==> Prüfe SHA256 von deps.lock"
  if [[ "$got" != "$expected" ]]; then
    echo "❌ deps.lock SHA256 mismatch!"
    echo "   erwartet: $expected"
    echo "   bekommen: $got"
    exit 1
  fi

  echo "==> SHA256 OK"
}

ensure_deps_lock() {
  local target_dir="$WORKDIR/.deps"
  local target_file="$DEPS_LOCK"

  mkdir -p "$target_dir"

  fetch_sha_if_missing() {
    if [[ ! -f "$DEPS_LOCK_SHA256_FILE" ]]; then
      echo "⚠️  deps.lock vorhanden, aber SHA fehlt – lade .sha256 nach"

      if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 5 --retry-delay 2 \
          "${DEPS_LOCK_URL}.sha256" -o "$DEPS_LOCK_SHA256_FILE"
      elif command -v wget >/dev/null 2>&1; then
        wget -q "${DEPS_LOCK_URL}.sha256" -O "$DEPS_LOCK_SHA256_FILE"
      else
        echo "❌ Weder curl noch wget verfügbar (SHA Download unmöglich)" >&2
        exit 1
      fi
    fi
  }

  # --------------------------------------------------
  # 1) deps.lock existiert bereits
  # --------------------------------------------------
  if [[ -f "$target_file" ]]; then
    echo "==> deps.lock bereits vorhanden: $target_file"
    fetch_sha_if_missing
    verify_deps_lock_sha "$target_file"
    return 0
  fi

  # --------------------------------------------------
  # 2) GitHub Workspace
  # --------------------------------------------------
  if [[ -n "${GITHUB_WORKSPACE:-}" && -f "$GITHUB_WORKSPACE/.deps/deps.lock" ]]; then
    cp "$GITHUB_WORKSPACE/.deps/deps.lock" "$target_file"
    [[ -f "$GITHUB_WORKSPACE/.deps/deps.lock.sha256" ]] && \
      cp "$GITHUB_WORKSPACE/.deps/deps.lock.sha256" "$DEPS_LOCK_SHA256_FILE"

    echo "==> deps.lock aus GITHUB_WORKSPACE kopiert"
    fetch_sha_if_missing
    verify_deps_lock_sha "$target_file"
    return 0
  fi

  # --------------------------------------------------
  # 3) Lokales Repo
  # --------------------------------------------------
  if [[ -f ".deps/deps.lock" ]]; then
    cp ".deps/deps.lock" "$target_file"
    [[ -f ".deps/deps.lock.sha256" ]] && \
      cp ".deps/deps.lock.sha256" "$DEPS_LOCK_SHA256_FILE"

    echo "==> deps.lock aus lokalem Repo kopiert"
    fetch_sha_if_missing
    verify_deps_lock_sha "$target_file"
    return 0
  fi

  # --------------------------------------------------
  # 4) Download von URL
  # --------------------------------------------------
  echo "==> Lade deps.lock von URL: $DEPS_LOCK_URL"

  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 5 --retry-delay 2 \
      "$DEPS_LOCK_URL" -o "$target_file"
    curl -fsSL --retry 5 --retry-delay 2 \
      "${DEPS_LOCK_URL}.sha256" -o "$DEPS_LOCK_SHA256_FILE"
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$DEPS_LOCK_URL" -O "$target_file"
    wget -q "${DEPS_LOCK_URL}.sha256" -O "$DEPS_LOCK_SHA256_FILE"
  else
    echo "❌ Weder curl noch wget verfügbar" >&2
    exit 1
  fi

  echo "==> deps.lock heruntergeladen"
  verify_deps_lock_sha "$target_file"
}

# --- helper: url+sha aus deps.lock lesen (global) ---
deps_get() {
  # usage: deps_get <name> <field>
  # field: url|sha
  local name="$1" field="$2"

  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo ""
    return 0
  fi

  if [[ "$field" == "url" ]]; then
    awk -F'\t' -v n="$name" '$1=="git" && $2==n {print $3; exit}' "$DEPS_LOCK"
  else
    awk -F'\t' -v n="$name" '$1=="git" && $2==n {print $5; exit}' "$DEPS_LOCK"
  fi
}

# ----------------------------------------------------------
# nginx-patches.conf feste Quelle (kann per ENV überschrieben werden)
#   - Liste von Patch-Keys (Suffix ohne nginx-Version)
#   - Format:
#       # Kommentar
#       always_enable_cc_feature_tests
#       balancer_pool_max_retry
# ----------------------------------------------------------
PATCH_CONFIG_URL="${PATCH_CONFIG_URL:-https://raw.githubusercontent.com/Easton97-Jens/Easton97-Jens/main/.deps/nginx-patches.conf}"

PATCH_CONFIG="${PATCH_CONFIG:-$WORKDIR/.deps/nginx-patches.conf}"
PATCH_CONFIG_SHA256_FILE="${PATCH_CONFIG_SHA256_FILE:-$WORKDIR/.deps/nginx-patches.conf.sha256}"

echo "==> PATCH_CONFIG: $PATCH_CONFIG"
echo "==> PATCH_CONFIG_SHA256_FILE: $PATCH_CONFIG_SHA256_FILE"

verify_patch_config_sha() {
  local file="$1"

  if [[ ! -f "$PATCH_CONFIG_SHA256_FILE" ]]; then
    echo "⚠️ Keine SHA256-Datei für nginx-patches.conf gefunden: $PATCH_CONFIG_SHA256_FILE"
    echo "   -> SHA-Check wird übersprungen"
    return 0
  fi

  local expected got
  expected="$(tr -d ' \t\r\n' < "$PATCH_CONFIG_SHA256_FILE")"
  got="$(sha256sum "$file" | awk '{print $1}')"

  echo "==> Prüfe SHA256 von nginx-patches.conf"
  if [[ "$got" != "$expected" ]]; then
    echo "❌ nginx-patches.conf SHA256 mismatch!"
    echo "   erwartet: $expected"
    echo "   bekommen: $got"
    exit 1
  fi

  echo "==> SHA256 OK (nginx-patches.conf)"
}

ensure_patch_config() {
  local target_dir="$WORKDIR/.deps"
  local target_file="$PATCH_CONFIG"

  mkdir -p "$target_dir"

  fetch_patch_sha_if_missing() {
    if [[ ! -f "$PATCH_CONFIG_SHA256_FILE" ]]; then
      echo "⚠️ nginx-patches.conf vorhanden, aber SHA fehlt – versuche .sha256 nachzuladen"

      if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 5 --retry-delay 2 \
          "${PATCH_CONFIG_URL}.sha256" -o "$PATCH_CONFIG_SHA256_FILE" || {
            echo "⚠️ Konnte SHA256 für nginx-patches.conf nicht laden – SHA-Check wird übersprungen"
            return 0
          }
      elif command -v wget >/dev/null 2>&1; then
        wget -q "${PATCH_CONFIG_URL}.sha256" -O "$PATCH_CONFIG_SHA256_FILE" || {
          echo "⚠️ Konnte SHA256 für nginx-patches.conf nicht laden – SHA-Check wird übersprungen"
          return 0
        }
      else
        echo "⚠️ Weder curl noch wget verfügbar – SHA-Download für nginx-patches.conf nicht möglich"
        return 0
      fi
    fi
  }

  # 1) Config existiert bereits -> SHA prüfen (falls vorhanden)
  if [[ -f "$target_file" ]]; then
    echo "==> nginx-patches.conf bereits vorhanden: $target_file"
    fetch_patch_sha_if_missing
    verify_patch_config_sha "$target_file"
    return 0
  fi

  # 2) GitHub Workspace
  if [[ -n "${GITHUB_WORKSPACE:-}" && -f "$GITHUB_WORKSPACE/.deps/nginx-patches.conf" ]]; then
    cp "$GITHUB_WORKSPACE/.deps/nginx-patches.conf" "$target_file"
    [[ -f "$GITHUB_WORKSPACE/.deps/nginx-patches.conf.sha256" ]] && \
      cp "$GITHUB_WORKSPACE/.deps/nginx-patches.conf.sha256" "$PATCH_CONFIG_SHA256_FILE"

    echo "==> nginx-patches.conf aus GITHUB_WORKSPACE kopiert"
    fetch_patch_sha_if_missing
    verify_patch_config_sha "$target_file"
    return 0
  fi

  # 3) Lokales Repo
  if [[ -f ".deps/nginx-patches.conf" ]]; then
    cp ".deps/nginx-patches.conf" "$target_file"
    [[ -f ".deps/nginx-patches.conf.sha256" ]] && \
      cp ".deps/nginx-patches.conf.sha256" "$PATCH_CONFIG_SHA256_FILE"

    echo "==> nginx-patches.conf aus lokalem Repo kopiert"
    fetch_patch_sha_if_missing
    verify_patch_config_sha "$target_file"
    return 0
  fi

  # 4) Download von URL (feste Quelle)
  echo "==> Lade nginx-patches.conf von URL: $PATCH_CONFIG_URL"

  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 5 --retry-delay 2 \
      "$PATCH_CONFIG_URL" -o "$target_file"
    curl -fsSL --retry 5 --retry-delay 2 \
      "${PATCH_CONFIG_URL}.sha256" -o "$PATCH_CONFIG_SHA256_FILE" || true
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$PATCH_CONFIG_URL" -O "$target_file"
    wget -q "${PATCH_CONFIG_URL}.sha256" -O "$PATCH_CONFIG_SHA256_FILE" || true
  else
    echo "❌ Weder curl noch wget verfügbar (nginx-patches.conf Download unmöglich)" >&2
    exit 1
  fi

  echo "==> nginx-patches.conf heruntergeladen"
  # SHA nur prüfen, wenn wir sie haben
  if [[ -f "$PATCH_CONFIG_SHA256_FILE" ]]; then
    verify_patch_config_sha "$target_file"
  else
    echo "⚠️ Keine SHA-Datei für nginx-patches.conf – kein Integritätscheck möglich"
  fi
}

load_patch_keys_from_config() {
  ensure_patch_config

  local cfg="$PATCH_CONFIG"
  PATCH_KEYS=""

  echo "==> Lade Patch-Keys aus Config: $cfg"

  if [[ ! -f "$cfg" ]]; then
    echo "⚠️ Patch-Config nicht gefunden: $cfg – es werden keine Nginx-Patches aus Config angewendet"
    return 0
  fi

  while IFS= read -r line || [[ -n "$line" ]]; do
    # Whitespace trimmen
    line="${line#"${line%%[![:space:]]*}"}"   # leading spaces
    line="${line%"${line##*[![:space:]]}"}"   # trailing spaces

    # Leere Zeilen überspringen
    [[ -z "$line" ]] && continue
    # Kommentare (# am Zeilenanfang) überspringen
    [[ "${line:0:1}" == "#" ]] && continue

    # Rest ist ein Patch-Key
    if [[ -z "$PATCH_KEYS" ]]; then
      PATCH_KEYS="$line"
    else
      PATCH_KEYS+=" $line"
    fi
  done < "$cfg"

  echo "==> Patch-Keys aus Config: ${PATCH_KEYS:-<keine>}"
}

# ----------------------------------------------------------
# attachment.patch feste Quelle (kann per ENV überschrieben werden)
# ----------------------------------------------------------
ATTACHMENT_PATCH_URL="${ATTACHMENT_PATCH_URL:-https://raw.githubusercontent.com/Easton97-Jens/Easton97-Jens/main/.deps/attachment.patch}"

ATTACHMENT_PATCH="${ATTACHMENT_PATCH:-$WORKDIR/.deps/attachment.patch}"
ATTACHMENT_PATCH_SHA256_FILE="${ATTACHMENT_PATCH_SHA256_FILE:-$WORKDIR/.deps/attachment.patch.sha256}"

echo "==> ATTACHMENT_PATCH: $ATTACHMENT_PATCH"
echo "==> ATTACHMENT_PATCH_SHA256_FILE: $ATTACHMENT_PATCH_SHA256_FILE"

verify_attachment_patch_sha() {
  local file="$1"

  if [[ ! -f "$ATTACHMENT_PATCH_SHA256_FILE" ]]; then
    echo "⚠️ Keine SHA256-Datei für attachment.patch gefunden: $ATTACHMENT_PATCH_SHA256_FILE"
    echo "   -> SHA-Check wird übersprungen"
    return 0
  fi

  local expected got
  expected="$(tr -d ' \t\r\n' < "$ATTACHMENT_PATCH_SHA256_FILE")"
  got="$(
    sha256sum "$file" | awk '{print $1}'
  )"

  if [[ "$expected" != "$got" ]]; then
    echo "❌ SHA256-Mismatch für attachment.patch:" >&2
    echo "   Erwartet: $expected" >&2
    echo "   Tatsächlich: $got" >&2
    return 1
  fi

  echo "✅ SHA256 für attachment.patch OK"
}

ensure_attachment_patch() {
  local target_dir="$WORKDIR/.deps"
  local target_file="$ATTACHMENT_PATCH"

  mkdir -p "$target_dir"

  fetch_attachment_sha_if_missing() {
    if [[ ! -f "$ATTACHMENT_PATCH_SHA256_FILE" ]]; then
      echo "⚠️ attachment.patch vorhanden, aber SHA fehlt – versuche .sha256 nachzuladen"

      if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 5 --retry-delay 2 \
          "${ATTACHMENT_PATCH_URL}.sha256" -o "$ATTACHMENT_PATCH_SHA256_FILE" || {
            echo "⚠️ Konnte SHA256 für attachment.patch nicht laden – SHA-Check wird übersprungen"
            return 0
          }
      elif command -v wget >/dev/null 2>&1; then
        wget -q "${ATTACHMENT_PATCH_URL}.sha256" -O "$ATTACHMENT_PATCH_SHA256_FILE" || {
          echo "⚠️ Konnte SHA256 für attachment.patch nicht laden – SHA-Check wird übersprungen"
          return 0
        }
      else
        echo "⚠️ Weder curl noch wget verfügbar – SHA-Check wird übersprungen"
        return 0
      fi
    fi
  }

  # 1) attachment.patch existiert lokal -> SHA prüfen (falls vorhanden)
  if [[ -f "$target_file" ]]; then
    echo "==> attachment.patch bereits vorhanden: $target_file"
    fetch_attachment_sha_if_missing
    verify_attachment_patch_sha "$target_file" || {
      echo "⚠️ SHA-Fehler bei attachment.patch – benutze vorhandene Datei trotzdem" >&2
    }
    return 0
  fi

  # 2) GitHub Workspace: $GITHUB_WORKSPACE/.deps/attachment.patch
  if [[ -n "${GITHUB_WORKSPACE:-}" && -f "$GITHUB_WORKSPACE/.deps/attachment.patch" ]]; then
    cp "$GITHUB_WORKSPACE/.deps/attachment.patch" "$target_file"
    [[ -f "$GITHUB_WORKSPACE/.deps/attachment.patch.sha256" ]] && \
      cp "$GITHUB_WORKSPACE/.deps/attachment.patch.sha256" "$ATTACHMENT_PATCH_SHA256_FILE"

    echo "==> attachment.patch aus GitHub-Workspace kopiert"
    fetch_attachment_sha_if_missing
    verify_attachment_patch_sha "$target_file" || {
      echo "⚠️ SHA-Fehler bei attachment.patch – benutze kopierte Datei trotzdem" >&2
    }
    return 0
  fi

  # 3) Repo-Checkout: .deps/attachment.patch relativ zum CWD
  if [[ -f ".deps/attachment.patch" ]]; then
    cp ".deps/attachment.patch" "$target_file"
    [[ -f ".deps/attachment.patch.sha256" ]] && \
      cp ".deps/attachment.patch.sha256" "$ATTACHMENT_PATCH_SHA256_FILE"

    echo "==> attachment.patch aus lokalem Repo kopiert"
    fetch_attachment_sha_if_missing
    verify_attachment_patch_sha "$target_file" || {
      echo "⚠️ SHA-Fehler bei attachment.patch – benutze kopierte Datei trotzdem" >&2
    }
    return 0
  fi

  # 4) Download von URL (feste Quelle)
  echo "==> Lade attachment.patch von URL: $ATTACHMENT_PATCH_URL"

  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 5 --retry-delay 2 \
      "$ATTACHMENT_PATCH_URL" -o "$target_file"
    curl -fsSL --retry 5 --retry-delay 2 \
      "${ATTACHMENT_PATCH_URL}.sha256" -o "$ATTACHMENT_PATCH_SHA256_FILE" || true
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$ATTACHMENT_PATCH_URL" -O "$target_file"
    wget -q "${ATTACHMENT_PATCH_URL}.sha256" -O "$ATTACHMENT_PATCH_SHA256_FILE" || true
  else
    echo "❌ Weder curl noch wget verfügbar – kann attachment.patch nicht laden" >&2
    return 1
  fi

  fetch_attachment_sha_if_missing
  verify_attachment_patch_sha "$target_file" || {
    echo "⚠️ SHA-Fehler bei attachment.patch – benutze heruntergeladene Datei trotzdem" >&2
  }
}

# ==========================================================
# Step: Rust (prüfen -> apt -> fallback rustup)
# ==========================================================
step_rust() {
  CURRENT_STEP="Rust"
  echo "==> [Rust] Starte Rust-Initialisierung (User: $(whoami))"

  # rustup/cargo liegen oft hier (vor allem wenn rustup via Script installiert wurde)
  export PATH="$HOME/.cargo/bin:$PATH"

  # 1) Schon vorhanden?
  if command -v rustup >/dev/null 2>&1 && command -v cargo >/dev/null 2>&1; then
    echo "==> [Rust] rustup & cargo bereits vorhanden"
  else
    echo "==> [Rust] rustup/cargo fehlen – versuche Installation per apt"

    # 2) apt installieren (nur wenn verfügbar)
    if command -v apt-get >/dev/null 2>&1; then
      sudo apt-get update -y

      # rustc + cargo gibt es praktisch immer
      sudo apt-get install -y rustc cargo || true

      # rustup ist je nach Ubuntu-Version/Repo nicht immer vorhanden
      sudo apt-get install -y rustup || true
    fi

    # PATH nochmal (falls apt nichts gebracht hat, aber rustup-script später)
    export PATH="$HOME/.cargo/bin:$PATH"

    # 3) Wenn rustup immer noch fehlt: fallback rustup-script
    if ! command -v rustup >/dev/null 2>&1; then
      echo "==> [Rust] rustup nicht via apt verfügbar – nutze rustup installer script"
      if ! command -v curl >/dev/null 2>&1; then
        echo "==> [Rust] curl fehlt – installiere curl via apt"
        sudo apt-get update -y
        sudo apt-get install -y curl
      fi
      curl -fsSL https://sh.rustup.rs | sh -s -- -y
      export PATH="$HOME/.cargo/bin:$PATH"
    fi

    # 4) Wenn cargo fehlt, aber rustup da ist: per rustup nachziehen
    if command -v rustup >/dev/null 2>&1 && ! command -v cargo >/dev/null 2>&1; then
      echo "==> [Rust] cargo fehlt trotz rustup – installiere Toolchain"
      rustup toolchain install stable
      rustup default stable
      export PATH="$HOME/.cargo/bin:$PATH"
    fi
  fi

  # Toolchain sicherstellen (auch wenn cargo/rustc via apt kamen ist das ok)
  if command -v rustup >/dev/null 2>&1; then
    echo "==> [Rust] Stelle Toolchain 'stable' sicher"
    rustup toolchain install stable || true
    rustup default stable || true
  fi

  echo "==> [Rust] Versionen:"
  rustc --version || true
  cargo --version || true
  rustup --version || true

  echo "✅ [Rust] Rust Setup abgeschlossen"
}


# ==========================================================
# Funktion: Rust-Umgebung prüfen
# ==========================================================
require_rust() {
  echo "=================================================="
  echo "==> [Rust-Check][DEBUG] Prüfe Rust-Umgebung (User)"
  echo "=================================================="

  # rustup/cargo liegen meist hier
  export PATH="$HOME/.cargo/bin:$PATH"

  echo "==> [Rust-Check][DEBUG] Benutzer:"
  whoami

  echo
  echo "==> [Rust-Check][DEBUG] PATH (User):"
  echo "$PATH"

  echo
  echo "==> [Rust-Check][DEBUG] which cargo (User):"
  which cargo || echo "!! cargo NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] which rustup (User):"
  which rustup || echo "!! rustup NICHT im PATH (User)"

  echo
  echo "==> [Rust-Check][DEBUG] Aktive Toolchain (User):"
  rustup show active-toolchain || echo "!! Kein aktiver Toolchain (User)"

  echo
  echo "==> [Rust-Check][DEBUG] cargo --version (User):"
  cargo --version || echo "!! cargo nicht lauffähig (User)"

  if ! command -v cargo >/dev/null 2>&1 || ! rustup show active-toolchain >/dev/null 2>&1; then
    echo
    echo "⚠️ [Rust-Check] Rust unvollständig – starte step_rust"
    step_rust
    export PATH="$HOME/.cargo/bin:$PATH"
  fi

  echo
  echo "✅ [Rust-Check] Rust OK für User"
  echo "=================================================="
}

# ==========================================================
# Step: LuaJIT2 bauen (außerhalb von nginx, commit-pinned aus deps.lock)
# Erwartet deps.lock Eintrag: name = "luajit2"
# ==========================================================
step_luajit() {
  CURRENT_STEP="LuaJIT2"
  echo "==> LuaJIT2 bauen (deps.lock, außerhalb nginx)"

  local NAME="luajit2"
  local SRC_BASE="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  local SRC_DIR="$SRC_BASE/$NAME"

  # deps.lock sollte durch ensure_deps_lock bereits da sein, aber wir prüfen trotzdem
  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo "❌ deps.lock nicht gefunden: ${DEPS_LOCK:-<leer>}" >&2
    exit 1
  fi

  local url sha
  url="$(deps_get "$NAME" url)"
  sha="$(deps_get "$NAME" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock Eintrag für '$NAME' gefunden." >&2
    echo "   Bitte in .deps/deps.lock hinzufügen (name muss genau '$NAME' sein)." >&2
    exit 1
  fi

  mkdir -p "$SRC_BASE"
  rm -rf "$SRC_DIR"

  echo "==> Clone $NAME ($url) nach $SRC_DIR"
  git clone --recurse-submodules "$url" "$SRC_DIR"

  echo "==> Pin $NAME auf Commit $sha"
  git -C "$SRC_DIR" fetch --quiet origin "$sha" || true
  git -C "$SRC_DIR" checkout -q "$sha"
  git -C "$SRC_DIR" submodule update --init --recursive

  cd "$SRC_DIR"
  make PREFIX=/nginx_custom/luajit
  make install PREFIX=/nginx_custom/luajit

  export LUAJIT_LIB=/nginx_custom/luajit/lib
  export LUAJIT_INC=/nginx_custom/luajit/include/luajit-2.1

  echo "==> LuaJIT2 installiert: LUAJIT_LIB=$LUAJIT_LIB, LUAJIT_INC=$LUAJIT_INC"
}

# ==========================================================
# Step: ModSecurity (libmodsecurity) bauen (außerhalb von nginx, commit-pinned aus deps.lock)
# Erwartet deps.lock Eintrag: name = "ModSecurity"
# ==========================================================
step_modsecurity() {
  CURRENT_STEP="ModSecurity"
  echo "==> ModSecurity (libmodsecurity) bauen (deps.lock, außerhalb nginx)"

  local NAME="ModSecurity"
  local SRC_BASE="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  local SRC_DIR="$SRC_BASE/$NAME"
  local PREFIX_MODSEC="/usr/local/modsecurity"

  if [[ ! -f "${DEPS_LOCK:-}" ]]; then
    echo "❌ deps.lock nicht gefunden: ${DEPS_LOCK:-<leer>}" >&2
    exit 1
  fi

  local url sha
  url="$(deps_get "$NAME" url)"
  sha="$(deps_get "$NAME" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock Eintrag für '$NAME' gefunden." >&2
    echo "   Bitte in .deps/deps.lock hinzufügen (name muss genau '$NAME' sein)." >&2
    exit 1
  fi

  mkdir -p "$SRC_BASE"
  rm -rf "$SRC_DIR"

  echo "==> Clone $NAME ($url) nach $SRC_DIR"
  git clone --recurse-submodules "$url" "$SRC_DIR"

  echo "==> Pin $NAME auf Commit $sha"
  git -C "$SRC_DIR" fetch --quiet origin "$sha" || true
  git -C "$SRC_DIR" checkout -q "$sha"
  git -C "$SRC_DIR" submodule update --init --recursive

  cd "$SRC_DIR"

  echo "==> Build vorbereiten (build.sh)"
  sh build.sh

  echo "==> Konfigurieren (Prefix: $PREFIX_MODSEC)"
  ./configure \
    --enable-debug-logs \
    --with-pcre2 \
    --with-lmdb \
    --with-libxml \
    --with-lua \
    --with-curl=/usr/bin/curl-config \
    --with-yajl \
    --enable-doxygen-html \
    --enable-doxygen-pdf \
    --prefix="$PREFIX_MODSEC"

  make -j"$(nproc)"
  sudo make install

  export LIB_MODSECURITY="$PREFIX_MODSEC"
  export LD_LIBRARY_PATH="$LIB_MODSECURITY/lib:${LD_LIBRARY_PATH:-}"

  echo "==> ModSecurity installiert: LIB_MODSECURITY=$LIB_MODSECURITY"
}

# ==========================================================
# 1) OpenResty + Patches (nutzt zentrales PATCH_DIR)
# ==========================================================
step_openresty_patches() {
  CURRENT_STEP="Patches"
  cd "$WORKDIR"

  local SRC_BASE="${DEPS_SRC_DIR:-$WORKDIR/deps-src}"
  mkdir -p "$SRC_BASE"

  # 🆕 Zentrales Patch-Verzeichnis benutzen, nicht lokal überschreiben
  echo "==> Verwende PATCH_DIR: $PATCH_DIR"
  mkdir -p "$PATCH_DIR"

  clone_pinned_or_fallback() {
    # usage: clone_pinned_or_fallback <name> <url_fallback> <destdir>
    local name="$1" url_fallback="$2" dest="$3"
    local url sha
    url="$(deps_get "$name" url)"
    sha="$(deps_get "$name" sha)"

    rm -rf "$dest"

    if [[ -n "$url" && -n "$sha" ]]; then
      echo "==> Clone $name (pinned aus deps.lock) -> $dest"
      git clone --recurse-submodules "$url" "$dest"
      git -C "$dest" fetch --quiet origin "$sha" || true
      git -C "$dest" checkout -q "$sha"
      git -C "$dest" submodule update --init --recursive
    else
      echo "==> Clone $name (fallback URL) -> $dest"
      git clone --recurse-submodules "$url_fallback" "$dest"
    fi
  }

  echo "==> Clone OpenResty und kopiere Patches"
  clone_pinned_or_fallback "openresty" "https://github.com/openresty/openresty.git" "$SRC_BASE/openresty"

  # OpenResty Patch-Quelle
  local OR_PATCH_BASE="$SRC_BASE/openresty/patches/nginx"
  local OR_PATCH_DIR=""

  # bevorzugt 1.29.4, sonst höchster vorhandener Ordner
  if [[ -d "$OR_PATCH_BASE/1.29.4" ]]; then
    OR_PATCH_DIR="$OR_PATCH_BASE/1.29.4"
  else
    OR_PATCH_DIR="$(ls -1d "$OR_PATCH_BASE"/* 2>/dev/null | sort -V | tail -n 1 || true)"
  fi

  if [[ -z "$OR_PATCH_DIR" || ! -d "$OR_PATCH_DIR" ]]; then
    echo "❌ Konnte keinen OpenResty Patch-Ordner finden unter: $OR_PATCH_BASE" >&2
    exit 1
  fi

  echo "==> Kopiere OpenResty nginx patches: $OR_PATCH_DIR -> $PATCH_DIR"
  cp -a "$OR_PATCH_DIR"/. "$PATCH_DIR/"

  # OpenSSL-Patch (zusätzlich ins PATCH_DIR)
  if [[ -f "$SRC_BASE/openresty/patches/openssl-3.5.4-sess_set_get_cb_yield.patch" ]]; then
    cp "$SRC_BASE/openresty/patches/openssl-3.5.4-sess_set_get_cb_yield.patch" "$PATCH_DIR/"
  fi

  echo "==> Clone ngx_http_tls_dyn_size (Ziel bleibt $WORKDIR/ngx_http_tls_dyn_size)"
  clone_pinned_or_fallback "ngx_http_tls_dyn_size" "https://github.com/nginx-modules/ngx_http_tls_dyn_size.git" "$WORKDIR/ngx_http_tls_dyn_size"

  echo "==> Clone nginx (Ziel bleibt $WORKDIR/nginx)"
  clone_pinned_or_fallback "nginx" "https://github.com/nginx/nginx.git" "$WORKDIR/nginx"
}


# ==========================================================
# 2) Module & Dependencies clonen (alles aus deps.lock, PCRE2 aus git)
# Erwartet deps.lock Format (TSV):
#   git <TAB> <name> <TAB> <url> <TAB> commit <TAB> <sha> <TAB> ...
#
# WICHTIG:
# - Diese Funktion klont alles nach: $WORKDIR/nginx/objs/lib/<name>
# - PCRE2 wird aus git geholt (name: "pcre2") und in ./pcre "install-like" gespiegelt
# - Zlib bleibt als Tarball (wie bisher), kann aber auch in deps.lock wenn du willst
# ==========================================================
step_modules_deps() {
  CURRENT_STEP="Module"
  echo "==> Module & Dependencies clonen (deps.lock)"
  cd "$WORKDIR/nginx"

  mkdir -p objs/lib
  cd objs/lib

  # ---- Helper: clone pinned from deps.lock ----
  clone_pinned() {
    local name="$1"
    local dest="${2:-$name}"

    local url sha
    url="$(deps_get "$name" url)"
    sha="$(deps_get "$name" sha)"

    if [[ -z "$url" || -z "$sha" ]]; then
      echo "❌ Kein deps.lock Eintrag für '$name' gefunden." >&2
      exit 1
    fi

    rm -rf "$dest"
    echo "==> Clone $name ($url) -> $dest"
    git clone --recurse-submodules "$url" "$dest"
    echo "==> Pin $name auf Commit $sha"
    git -C "$dest" fetch --quiet origin "$sha" || true
    git -C "$dest" checkout -q "$sha"
    git -C "$dest" submodule update --init --recursive
  }


  # ---- Git-basierte Dependencies/Module (alles aus deps.lock) ----
  clone_pinned "nginx-otel"                      "nginx-otel"
  clone_pinned "openssl"                         "openssl"
  clone_pinned "njs"                             "njs"
  clone_pinned "ngx_brotli"                      "ngx_brotli"
  clone_pinned "ngx-fancyindex"                  "ngx-fancyindex"
  clone_pinned "headers-more-nginx-module"       "headers-more-nginx-module"
  clone_pinned "ngx_devel_kit"                   "ngx_devel_kit"
  clone_pinned "lua-nginx-module"                "lua-nginx-module"
  clone_pinned "ModSecurity-nginx"               "ModSecurity-nginx"
  clone_pinned "lua-resty-core"                  "lua-resty-core"
  clone_pinned "xss-nginx-module"                "xss-nginx-module"
  clone_pinned "lua-resty-lrucache"              "lua-resty-lrucache"
  clone_pinned "ngx_http_geoip2_module"          "ngx_http_geoip2_module"
  clone_pinned "nginx-rtmp-module"               "nginx-rtmp-module"
  clone_pinned "nginx-ntlm-module"               "nginx-ntlm-module"
  clone_pinned "nginx-module-vts"                "nginx-module-vts"
  clone_pinned "nginx-fips-check-module"         "nginx-fips-check-module"
  clone_pinned "stream-lua-nginx-module"         "stream-lua-nginx-module"
  clone_pinned "nginx-module-sts"                "nginx-module-sts"
  clone_pinned "nginx-module-stream-sts"         "nginx-module-stream-sts"
  clone_pinned "ngx_waf"                         "ngx_waf"
  clone_pinned "zstd-nginx-module"               "zstd-nginx-module"
  clone_pinned "ngx_unbrotli"                    "ngx_unbrotli"
  clone_pinned "nginx-auth-ldap"                 "nginx-auth-ldap"
  clone_pinned "nginx-acme"                      "nginx-acme"
  clone_pinned "lua-resty-websocket"             "lua-resty-websocket"
  clone_pinned "lua-cjson"                       "lua-cjson"
  clone_pinned "lua-resty-string"                "lua-resty-string"
  clone_pinned "lua-resty-openidc"               "lua-resty-openidc"

  # ---- PCRE2 aus git (deps.lock) -> in ./pcre bereitstellen ----
  clone_pinned "pcre2" "pcre2-src"
  echo "==> Stelle PCRE2 unter ./pcre bereit (Source-Layout wie bisher)"
  rm -rf pcre
  mkdir -p pcre
  # PCRE2 Repo enthält den Quellbaum bereits "rooted", wir spiegeln ihn 1:1
  cp -a pcre2-src/. pcre/

  # ---- Zlib als Tarball (mit curl->wget Fallback) ----
  echo "==> Hole zlib Tarball"
  rm -f zlib-1.3.1.tar.gz

  ZLIB_URL="https://zlib.net/zlib-1.3.1.tar.gz"

  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 5 --retry-delay 2 "$ZLIB_URL" -o zlib-1.3.1.tar.gz
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$ZLIB_URL" -O zlib-1.3.1.tar.gz
  else
    echo "❌ Weder curl noch wget verfügbar (kann zlib nicht laden)" >&2
    exit 1
  fi

  log_tarball "zlib" "https://zlib.net" "1.3.1"
  echo "==> Entpacke zlib"

  # Sicherheitschecks
  if [[ ! -f zlib-1.3.1.tar.gz ]]; then
    echo "❌ zlib-1.3.1.tar.gz nicht gefunden – Abbruch" >&2
    exit 1
  fi

  # Archiv testen (bricht bei defektem Tarball ab)
  if ! tar -tzf zlib-1.3.1.tar.gz >/dev/null 2>&1; then
    echo "❌ zlib-1.3.1.tar.gz ist beschädigt oder kein gültiges gzip-Archiv" >&2
    exit 1
  fi

  # Zielverzeichnis sauber vorbereiten
  rm -rf zlib
  mkdir -p zlib

  # Entpacken (strip root directory)
  tar --strip-components=1 -xzf zlib-1.3.1.tar.gz -C zlib

  # Finaler Check
  if [[ ! -f zlib/configure ]]; then
    echo "❌ zlib Entpacken fehlgeschlagen (configure nicht gefunden)" >&2
    exit 1
  fi

  echo "✅ zlib erfolgreich entpackt nach: $(pwd)/zlib"


  # ---- OpenSSL Patch anwenden ----
  echo "==> Wende OpenSSL-Patch an (im OpenSSL-Verzeichnis)"
  cd openssl
  patch -p1 <"$PATCH_DIR/openssl-3.5.4-sess_set_get_cb_yield.patch"

  cd "$WORKDIR/nginx"
}


# ==========================================================
# 4) Patches anwenden
# ==========================================================
step_apply_patches() {
  CURRENT_STEP="Patches_nginx"
  cd "$WORKDIR/nginx"

  echo "==> Wende Nginx-Patches an (Config-gesteuert, best effort)"
  echo "   PATCH_DIR    : $PATCH_DIR"
  echo "   PATCH_CONFIG : $PATCH_CONFIG"

  # 1) TLS Dynamic Records Patch (optional, darf fehlschlagen)
  if [[ -f "$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+.patch" ]]; then
    echo "==> Wende TLS Dynamic Records Patch an"
    if ! patch -p1 <"$WORKDIR/ngx_http_tls_dyn_size/nginx__dynamic_tls_records_1.29.2+.patch"; then
      echo "⚠️ TLS Dynamic Records Patch ist fehlgeschlagen, mache trotzdem weiter"
    fi
  else
    echo "⚠️ TLS Dynamic Records Patch nicht gefunden, überspringe"
  fi

  if [[ ! -d "$PATCH_DIR" ]]; then
    echo "⚠️ Patch-Verzeichnis existiert nicht: $PATCH_DIR – keine weiteren Patches"
    return 0
  fi

  # 🔁 Patch-Keys aus Config (mit ensure_patch_config)
  if [[ -z "${PATCH_KEYS:-}" ]]; then
    load_patch_keys_from_config
  else
    echo "==> PATCH_KEYS ist bereits per ENV gesetzt: $PATCH_KEYS"
  fi

  if [[ -z "${PATCH_KEYS:-}" ]]; then
    echo "⚠️ Keine Patch-Keys definiert – es werden keine Nginx-Patches aus Config angewendet"
    return 0
  fi

  local failed=()

  for key in $PATCH_KEYS; do
    echo "==> Suche Patch für Key: $key"

    mapfile -t candidates < <(
      find "$PATCH_DIR" -maxdepth 1 -type f -name "nginx-*-${key}.patch" 2>/dev/null | sort -V
    )

    if ((${#candidates[@]} == 0)); then
      echo "⚠️ Kein Patch für Key '$key' gefunden (Pattern: nginx-*-${key}.patch)"
      failed+=("$key (not found)")
      continue
    fi

    local chosen="${candidates[-1]}"
    echo "==> Wähle Patch: $(basename "$chosen")"

    if ! patch -p1 <"$chosen"; then
      echo "❌ Patch fehlgeschlagen: $(basename "$chosen") – fahre mit den anderen fort"
      failed+=("$key (apply failed)")
      continue
    fi
  done

  if ((${#failed[@]} > 0)); then
    echo "⚠️ Einige Patches konnten nicht angewendet werden:"
    printf '   - %s\n' "${failed[@]}"
  else
    echo "✅ Alle aus Config gewünschten Patches wurden erfolgreich angewendet"
  fi
}


# ==========================================================
# 5) Environment & ./auto/configure
# ==========================================================
step_configure_nginx() {
  CURRENT_STEP="configure_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"

  echo "==> Konfiguriere Nginx"

  ./auto/configure \
    --with-cc=clang \
    --with-debug \
    --sbin-path=/nginx_custom/nginx \
    --prefix=/nginx_custom/nginx \
    --modules-path=modules \
    --conf-path=conf/nginx.conf \
    --pid-path=logs/nginx.pid \
    --http-log-path=logs/access.log \
    --error-log-path=logs/error.log \
    --http-client-body-temp-path=temp/client_body_temp \
    --http-proxy-temp-path=temp/proxy_temp \
    --http-fastcgi-temp-path=temp/fastcgi_temp \
    --http-scgi-temp-path=temp/scgi_temp \
    --http-uwsgi-temp-path=temp/uwsgi_temp \
    --with-pcre=objs/lib/pcre \
    --with-cc-opt=" -O2 -fstack-protector-strong -fstack-clash-protection -fPIE -D_FORTIFY_SOURCE=3 -Wformat -Wformat-security -Werror=format-security -Wno-sign-compare -fno-plt" \
    --with-ld-opt=" -fuse-ld=lld -pie -m64 -Wl,-O1 -Wl,--gc-sections -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,--as-needed -Wl,--no-copy-dt-needed-entries  -Wl,-z,nodlopen -Wl,-z,pack-relative-relocs -Wl,--sort-common -Wl,-z,defs -Wl,-s -Wl,-rpath,/nginx_custom/luajit/lib " \
    --with-compat \
    --with-file-aio \
    --with-zlib=objs/lib/zlib \
    --with-openssl=objs/lib/openssl \
    --with-openssl-opt="no-shared enable-tls1_2 enable-tls1_3 enable-cmp enable-cms enable-ts enable-rfc3779 enable-sm2 enable-sm3 enable-sm4 enable-srtp enable-srp enable-psk enable-fips enable-ktls enable-ec_nistp_64_gcc_128 enable-quic enable-fips-securitychecks enable-fips-post enable-tfo enable-zlib" \
    --with-pcre-jit \
    --with-stream \
    --with-stream_ssl_module \
    --with-stream_ssl_preread_module \
    --with-http_v2_module \
    --with-http_v3_module \
    --with-stream_realip_module \
    --with-http_ssl_module \
    --with-http_realip_module \
    --with-http_gunzip_module \
    --with-http_addition_module \
    --with-http_gzip_static_module \
    --with-http_auth_request_module \
    --with-http_sub_module \
    --with-http_stub_status_module \
    --with-libatomic \
    --with-http_degradation_module \
    --with-stream_geoip_module \
    --with-http_geoip_module  \
    --with-http_dav_module \
    --with-http_flv_module \
    --with-http_mp4_module \
    --with-http_random_index_module \
    --with-http_slice_module \
    --with-select_module \
    --with-poll_module \
    --with-http_xslt_module \
    --with-http_image_filter_module \
    --with-cpp_test_module  \
    --with-mail \
    --with-mail_ssl_module \
    --with-pcre-conf-opt=" --enable-pcre2-16 --enable-pcre2-32 --enable-valgrind --enable-jit-sealloc" \
    --add-module=objs/lib/ModSecurity-nginx \
    --add-module=objs/lib/ngx_http_geoip2_module \
    --add-module=objs/lib/ngx_brotli \
    --add-module=objs/lib/ngx-fancyindex \
    --add-module=objs/lib/nginx-rtmp-module  \
    --add-module=objs/lib/njs/nginx  \
    --add-module=objs/lib/headers-more-nginx-module \
    --add-module=objs/lib/ngx_devel_kit \
    --add-module=objs/lib/nginx-module-vts \
    --add-module=objs/lib/nginx-module-sts \
    --add-module=objs/lib/nginx-module-stream-sts \
    --add-module=objs/lib/nginx-fips-check-module \
    --add-module=objs/lib/lua-nginx-module \
    --add-module=objs/lib/zstd-nginx-module \
    --add-module=objs/lib/ngx_unbrotli \
    --add-module=objs/lib/nginx-auth-ldap \
    --add-module=objs/lib/xss-nginx-module \
    --add-module=objs/lib/nginx-ntlm-module \
    --add-module=objs/lib/nginx-acme \
    --add-module=objs/lib/stream-lua-nginx-module

  # Hier könnte EXTRA_ADD_MODULES ergänzt werden, wenn gewünscht.
    #  --add-module=objs/lib/ngx_waf \
    # --add-dynamic-module=objs/lib/nginx-otel \
    # --with-http_perl_module \

  # ==========================================================
  # 🔍 LINKER-DIAGNOSE (nur Logging, kein Abbruch)
  # ==========================================================
  echo "=================================================="
  echo "==> LINKER-DIAGNOSE NACH ./auto/configure"
  echo "==> (Aus objs/Makefile extrahiert)"
  echo "--------------------------------------------------"

  if [ -f objs/Makefile ]; then
    echo "==> CC:"
    grep -E '^CC\s*=' objs/Makefile || echo "CC nicht gefunden"

    echo
    echo "==> LD:"
    grep -E '^LD\s*=' objs/Makefile || echo "LD nicht gefunden"

    echo
    echo "==> CORE LIBS:"
    grep -E '^CORE_LIBS\s*=' objs/Makefile || echo "CORE_LIBS nicht gefunden"

    echo
    echo "==> ALL LIBS:"
    grep -E '^-l| -l' objs/Makefile | head -n 20
  else
    echo "!! objs/Makefile NICHT gefunden – keine Linker-Diagnose möglich"
  fi

  echo "=================================================="
}

# ==========================================================
# Step: Nginx bauen
# ==========================================================
step_build_nginx() {
  CURRENT_STEP="bauen_nginx"
  cd "$WORKDIR/nginx"

  require_rust

  echo "==> Setze LuaJIT-Umgebung für ./auto/configure"

  LUAJIT_PREFIX="${LUAJIT_PREFIX:-/nginx_custom/luajit}"
  export LUAJIT_LIB="$LUAJIT_PREFIX/lib"
  export LUAJIT_INC="$LUAJIT_PREFIX/include/luajit-2.1"
  export LIB_MODSECURITY=/usr/local/modsecurity

  echo "  LUAJIT_LIB = $LUAJIT_LIB"
  echo "  LUAJIT_INC = $LUAJIT_INC"
  echo "  LIB_MODSECURITY = $LIB_MODSECURITY"
  ls -R "$LUAJIT_PREFIX" || echo "WARNUNG: LuaJIT-Prefix-Verzeichnis nicht gefunden"
  
  echo "==> Baue Nginx (verbose, damit Linker-Zeile sichtbar ist)"
  echo "==> Befehl: make -j$(nproc) V=1"

  # V=1 -> alle Compile- und Link-Kommandos werden ausgegeben
  # Wir loggen zusätzlich in eine Datei für spätere Analyse
  make  V=1 2>&1 | tee "$BUILD_INFO_DIR/nginx-make-V1.log"

  echo "==> Build-Log (mit Linker-Zeile) gespeichert in: $BUILD_INFO_DIR/nginx-make-V1.log"
}


# ==========================================================
# Step: Nginx installieren
# ==========================================================
step_install_nginx() {
  CURRENT_STEP="installieren_nginx"

  require_rust

  cd "$WORKDIR/nginx"
  echo "==> Installiere Nginx"
  make install
}

# ==========================================================
# Step: lua-resty-* installieren
# ==========================================================
step_install_lua_resty() {
  CURRENT_STEP="installieren_lua-resty"
  echo "==> Installiere lua-resty-*"
  cd "$WORKDIR/nginx/objs/lib/lua-resty-core"
  make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
  cd ../lua-resty-lrucache
  make install LUA_LIB_DIR=/nginx_custom/nginx/lualib
}

# ==========================================================
# open-appsec Attachment – aus deps.lock klonen, patchen, bauen, installieren
# ==========================================================
step_openappsec_attachment_all() {
  CURRENT_STEP="openappsec-attachment"
  echo "==> Installiere openappsec Attachment (clone + patch + build + install)"

  local name="openappsec-attachment"
  local url sha

  # --- deps.lock auslesen ---
  url="$(deps_get "$name" url)"
  sha="$(deps_get "$name" sha)"

  if [[ -z "$url" || -z "$sha" ]]; then
    echo "❌ Kein deps.lock-Eintrag für '$name' gefunden!" >&2
    echo "   (Beispiel – TABs, keine Spaces):" >&2
    echo "   git	openappsec-attachment	https://github.com/openappsec/attachment.git	commit	<commit-sha>" >&2
    exit 1
  fi

  # --- Repo klonen ins WORKDIR ---
  cd "$WORKDIR"
  rm -rf openappsec-attachment
  echo "==> Klone $name ($url)"
  git clone --recurse-submodules "$url" openappsec-attachment
  git -C openappsec-attachment fetch --quiet origin "$sha" || true
  git -C openappsec-attachment checkout -q "$sha"
  git -C openappsec-attachment submodule update --init --recursive

  local ATTACH_DIR="$WORKDIR/openappsec-attachment"
  echo "📂 Repo bereit: $ATTACH_DIR"

  # --- eigenen nginx-Source andocken ---
  if [[ ! -d "$WORKDIR/nginx" ]]; then
    echo "❌ Fehler – NGINX-Source wurde nicht gefunden: $WORKDIR/nginx" >&2
    exit 1
  fi

  echo "==> Linke eigenen NGINX-Source → /src/nginx"
  sudo mkdir -p /src
  sudo rm -rf /src/nginx
  sudo ln -s "$WORKDIR/nginx" /src/nginx

  # --- attachment.patch aus fester Quelle sicherstellen ---
  # (ATTACHMENT_PATCH und ATTACHMENT_PATCH_SHA256_FILE werden
  #  im ensure_attachment_patch-Block gesetzt)
  if command -v ensure_attachment_patch >/dev/null 2>&1; then
    # falls du ensure_attachment_patch als Funktion definierst, ist dieser check optional
    :
  fi
  ensure_attachment_patch

  if [[ -n "${ATTACHMENT_PATCH:-}" && -f "$ATTACHMENT_PATCH" ]]; then
    echo "==> Wende Patch an: $ATTACHMENT_PATCH"
    ( cd "$ATTACH_DIR" && patch -p1 < "$ATTACHMENT_PATCH" )
  else
    echo "⚠️ attachment.patch nicht vorhanden – baue openappsec ohne Patch"
  fi

  # --- Installationspfade ---
  local NGINX_BIN="$PREFIX/nginx"
  local NGINX_MODULES_DIR="$PREFIX/modules"

  echo "==> Verwende NGINX_BIN: $NGINX_BIN"

  if [[ ! -x "$NGINX_BIN" ]]; then
    echo "❌ NGINX Binary nicht gefunden/ausführbar: $NGINX_BIN" >&2
    exit 1
  fi

  # --- Build starten (mit unserem gepatchten CMake, ohne nginx_version_configuration.sh) ---
  cd "$ATTACH_DIR"

  echo "==> CMake konfigurieren"
  cmake -DCMAKE_INSTALL_PREFIX=build_out .

  echo "==> make install"
  local jobs
  jobs="$(nproc 2>/dev/null || echo 2)"
  make install -j"$jobs"

  # --- Dateien installieren ---
  echo "==> Kopiere runtime-Libraries nach /usr/lib"
  sudo cp build_out/lib/libshmem_ipc*.so /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libcompression_utils*.so /usr/lib/ 2>/dev/null || true
  sudo cp build_out/lib/libnginx_attachment_util*.so /usr/lib/ 2>/dev/null || true

  echo "==> Kopiere Modul nach $NGINX_MODULES_DIR"
  sudo mkdir -p "$NGINX_MODULES_DIR"
  sudo cp build_out/lib/libngx_module.so "$NGINX_MODULES_DIR/"

  echo ""
  echo "🎉 openappsec Attachment erfolgreich gebaut & installiert!"
  echo "📌 nginx.conf Hinweis:"
  echo "    load_module $NGINX_MODULES_DIR/libngx_module.so;"
  echo ""
}

# ==========================================================
# Command-Dispatcher
# ==========================================================
cmd="${1:-all}"

# deps.lock sicherstellen (für alles außer reines rust-setup)
case "$cmd" in
  rust) ;;  # darf ohne deps.lock laufen
  *) ensure_deps_lock ;;
esac

case "$cmd" in
  rust)
    step_rust
    ;;
  luajit)
    step_luajit
    ;;
  modsecurity)
    step_modsecurity
    ;;
  openresty-patches)
    step_openresty_patches
    ;;
  modules-deps)
    step_modules_deps
    ;;
  brotli-otel)
    step_brotli_otel
    ;;
  patches)
    step_apply_patches
    ;;
  configure)
    step_configure_nginx
    ;;
  build-nginx)
    step_build_nginx
    ;;
  install-nginx)
    step_install_nginx
    ;;
  install-lua-resty)
    step_install_lua_resty
    ;;
  write-repo-versions)
    write_repo_versions
    ;;
  openappsec)
    step_openappsec_attachment_all
    ;;
  all)
    step_rust
    step_luajit
    step_modsecurity
    step_openresty_patches
    step_modules_deps
    step_brotli_otel
    step_apply_patches
    step_configure_nginx
    step_build_nginx
    step_install_nginx
    step_install_lua_resty
    write_repo_versions
    step_openappsec_attachment_all
    ;;
  *)
    echo "Unbekannter Befehl: $cmd"
    echo "Benutzung: $0 [all|rust|luajit|modsecurity|openresty-patches|modules-deps|brotli-otel|patches|configure|build-nginx|install-nginx|install-lua-resty|write-repo-versions]"
    exit 1
    ;;
esac

echo "==> Build fertig (Command: $cmd)"
