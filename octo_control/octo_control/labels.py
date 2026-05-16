from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .logging_de import LoggerDE

TSV_HEADER = "KEY\tSOURCE\tUNIQUE_ID\tDEFAULT_NAME_DE\tROLE\tNOTE"
SOURCE_ORDER = ("SYSFS", "SYSFS_ALIAS", "SENSORS", "IPMI", "OCTO", "UNKNOWN")
HEADER_LINES = [
    "# octo_control label_overrides.tsv",
    "# ------------------------------------------------------------------------------",
    "# Zweck:",
    "# - [AUTO] enthält automatisch erkannte Sensoren (nur Referenz, nicht manuell editieren).",
    "# - [USER] ist für eigene Benennungen/Anpassungen.",
    "#",
    "# Kurzschreibweisen im [USER]-Bereich:",
    "# - temp1_input=Mein PCH",
    "# - temp1_input ROLE=CHIPSET",
    "# - temp1_input DEFAULT_NAME_DE=Mein PCH ROLE=CHIPSET",
    "#",
    "# Spalten:",
    "# KEY\tSOURCE\tUNIQUE_ID\tDEFAULT_NAME_DE\tROLE\tNOTE",
    "# ------------------------------------------------------------------------------",
]

_ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=")


@dataclass(slots=True)
class AutoEntry:
    key: str
    source: str
    unique_id: str
    default_name_de: str
    role: str
    note: str

    def as_tsv(self) -> str:
        return "\t".join(
            [
                self.key,
                self.source,
                self.unique_id,
                self.default_name_de,
                self.role,
                self.note,
            ]
        )


@dataclass(slots=True)
class UserEntry:
    key: str
    source: str
    unique_id: str
    default_name_de: str
    role: str
    note: str


@dataclass(slots=True)
class LabelResolution:
    key: str
    name: str
    role: str
    source: str


def _normalize_source(source: str) -> str:
    clean = (source or "").strip().upper()
    if clean in SOURCE_ORDER:
        return clean
    return "UNKNOWN"


def _infer_source_from_key(key: str) -> str:
    if key.startswith("SENSORS:"):
        return "SENSORS"
    if key.startswith("IPMI:"):
        return "IPMI"
    if key.startswith("OCTO"):
        return "OCTO"
    if key.startswith("SYSFS:hwmon"):
        return "SYSFS"
    if key.startswith("SYSFS:temp") or key.startswith("temp"):
        return "SYSFS_ALIAS"
    if key.startswith("SYSFS:"):
        return "SYSFS"
    return "UNKNOWN"


def _sort_source_key(source: str, key: str) -> tuple[int, str]:
    try:
        idx = SOURCE_ORDER.index(source)
    except ValueError:
        idx = len(SOURCE_ORDER)
    return idx, key


def _canonical_from_alias_unique(unique_id: str, fallback: str) -> str:
    text = (unique_id or "").strip()
    if text.startswith("alias_of="):
        return text.split("=", 1)[1].strip() or fallback
    return fallback


class LabelOverrides:
    def __init__(self, path: Path, logger: LoggerDE) -> None:
        self.path = path
        self.logger = logger

        self.file_exists_at_load = False
        self.auto_section_present = False
        self.user_section_present = False
        self.seed_auto_requested = False

        self.loaded_auto: dict[str, AutoEntry] = {}
        self.loaded_auto_order: list[str] = []
        self.user_entries: dict[str, UserEntry] = {}
        self.user_order: list[str] = []

        self.auto_candidates: dict[str, AutoEntry] = {}
        self.alias_map: dict[str, set[str]] = defaultdict(set)
        self._warned_ambiguous_alias: set[str] = set()

        self.applied_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"AUTO": 0, "USER": 0})

    def load(self, *, seed_auto: bool = False) -> None:
        self.seed_auto_requested = bool(seed_auto)
        self.file_exists_at_load = self.path.exists()
        self.auto_section_present = False
        self.user_section_present = False
        self.loaded_auto = {}
        self.loaded_auto_order = []
        self.user_entries = {}
        self.user_order = []
        self.auto_candidates = {}
        self.alias_map = defaultdict(set)
        self._warned_ambiguous_alias = set()
        self.applied_stats = defaultdict(lambda: {"AUTO": 0, "USER": 0})

        if not self.file_exists_at_load:
            self.logger.log_warn(f"LABEL_OVERRIDE datei_nicht_gefunden datei={self.path}")
            self.logger.log_info(
                f"LABEL_OVERRIDE geladen datei={self.path} user_entries=0 auto_entries=0"
            )
            return

        try:
            lines = self.path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError as exc:
            self.logger.log_warn(f"LABEL_OVERRIDE warn=read_failed datei={self.path} reason={exc}")
            return

        section = ""
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            if line == "[AUTO]":
                section = "AUTO"
                self.auto_section_present = True
                continue
            if line == "[USER]":
                section = "USER"
                self.user_section_present = True
                continue
            if line.startswith("#"):
                continue

            if section == "AUTO":
                self._parse_auto_line(line)
                continue
            if section == "USER":
                self._parse_user_line(line)
                continue

        self._rebuild_alias_map_from_loaded()
        self.logger.log_info(
            f"LABEL_OVERRIDE geladen datei={self.path} user_entries={len(self.user_entries)} "
            f"auto_entries={len(self.loaded_auto)}"
        )

    def _parse_auto_line(self, line: str) -> None:
        parts = line.split("\t")
        if len(parts) < 6:
            return
        key, source, unique_id, default_name_de, role, note = [part.strip() for part in parts[:6]]
        if key.upper() == "KEY":
            return
        if not key:
            return
        source = _normalize_source(source)
        entry = AutoEntry(
            key=key,
            source=source,
            unique_id=unique_id,
            default_name_de=default_name_de or key,
            role=role or "UNKNOWN",
            note=note,
        )
        self.loaded_auto[key] = entry
        if key not in self.loaded_auto_order:
            self.loaded_auto_order.append(key)

    def _parse_user_line(self, line: str) -> None:
        if "\t" in line:
            parts = [part.strip() for part in line.split("\t")]
            if len(parts) >= 6:
                key, source, unique_id, default_name_de, role, note = parts[:6]
                if key.upper() == "KEY":
                    return
                if not key:
                    return
                self._merge_user_entry(
                    UserEntry(
                        key=key,
                        source=_normalize_source(source) if source else _infer_source_from_key(key),
                        unique_id=unique_id,
                        default_name_de=default_name_de,
                        role=role,
                        note=note,
                    )
                )
            return

        short = self._parse_user_shortcut(line)
        if short is not None:
            self._merge_user_entry(short)

    def _merge_user_entry(self, entry: UserEntry) -> None:
        key = entry.key
        prev = self.user_entries.get(key)
        if prev is None:
            self.user_entries[key] = entry
            self.user_order.append(key)
            return

        merged = UserEntry(
            key=key,
            source=entry.source or prev.source,
            unique_id=entry.unique_id or prev.unique_id,
            default_name_de=entry.default_name_de or prev.default_name_de,
            role=entry.role or prev.role,
            note=entry.note or prev.note,
        )
        self.user_entries[key] = merged

    def _parse_user_shortcut(self, line: str) -> UserEntry | None:
        text = line.strip()
        if not text:
            return None

        simple = re.match(r"^([^\s=]+)=(.+)$", text)
        if simple and " " not in simple.group(1):
            key = simple.group(1).strip()
            value = simple.group(2).strip()
            if not key:
                return None
            return UserEntry(
                key=key,
                source=_infer_source_from_key(key),
                unique_id="",
                default_name_de=value,
                role="",
                note="kurzform_key_name",
            )

        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            return None
        key = parts[0].strip()
        rest = parts[1].strip()
        if not key or "=" not in rest:
            return None

        assignments = self._parse_assignments(rest)
        default_name = assignments.get("DEFAULT_NAME_DE", "") or assignments.get("NAME", "")
        role = assignments.get("ROLE", "")
        note = assignments.get("NOTE", "kurzform_felder")
        if not default_name and not role and not note:
            return None

        return UserEntry(
            key=key,
            source=_infer_source_from_key(key),
            unique_id="",
            default_name_de=default_name,
            role=role,
            note=note,
        )

    def _parse_assignments(self, text: str) -> dict[str, str]:
        out: dict[str, str] = {}
        matches = list(_ASSIGN_RE.finditer(text))
        if not matches:
            return out

        for idx, match in enumerate(matches):
            field = match.group(1).upper()
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            value = text[start:end].strip()
            if field in ("DEFAULT_NAME_DE", "ROLE", "NAME", "NOTE"):
                out[field] = value
        return out

    def _rebuild_alias_map_from_loaded(self) -> None:
        self.alias_map = defaultdict(set)
        for entry in self.loaded_auto.values():
            if entry.source == "SYSFS_ALIAS":
                canonical = _canonical_from_alias_unique(entry.unique_id, entry.key)
                self.alias_map[entry.key].add(canonical)
                continue
            self.alias_map[entry.key].add(entry.key)

    def _register_auto_entry(self, entry: AutoEntry) -> None:
        if entry.key not in self.auto_candidates:
            self.auto_candidates[entry.key] = entry
        if entry.source == "SYSFS_ALIAS":
            canonical = _canonical_from_alias_unique(entry.unique_id, entry.key)
            self.alias_map[entry.key].add(canonical)
        else:
            self.alias_map[entry.key].add(entry.key)

    def add_auto(
        self,
        source: str,
        key: str,
        default_name_de: str,
        role: str,
        *,
        unique_id: str = "",
        note: str = "",
        aliases: list[str] | None = None,
    ) -> None:
        canonical = (key or "").strip()
        if not canonical:
            return
        src = _normalize_source(source)
        entry = AutoEntry(
            key=canonical,
            source=src,
            unique_id=unique_id or canonical,
            default_name_de=default_name_de or canonical,
            role=role or "UNKNOWN",
            note=note,
        )
        self._register_auto_entry(entry)

        for alias in aliases or []:
            alias_key = (alias or "").strip()
            if not alias_key or alias_key == canonical:
                continue
            alias_entry = AutoEntry(
                key=alias_key,
                source="SYSFS_ALIAS",
                unique_id=f"alias_of={canonical}",
                default_name_de=default_name_de or canonical,
                role=role or "UNKNOWN",
                note="Alias für USER-Kurzform",
            )
            self._register_auto_entry(alias_entry)

    def _resolve_user_entry(self, alias_or_key: str, canonical_key: str) -> UserEntry | None:
        entry = self.user_entries.get(alias_or_key)
        if entry is None:
            return None

        if alias_or_key != canonical_key:
            targets = self.alias_map.get(alias_or_key, set())
            if len(targets) > 1:
                if alias_or_key not in self._warned_ambiguous_alias:
                    self._warned_ambiguous_alias.add(alias_or_key)
                    candidates = ",".join(sorted(targets))
                    self.logger.log_warn(
                        f"LABEL_OVERRIDE Alias nicht eindeutig alias={alias_or_key} "
                        f"kandidaten={candidates}"
                    )
                return None
            if targets and canonical_key not in targets:
                return None
        return entry

    def _apply_user_overrides(
        self,
        *,
        canonical_key: str,
        default_name_de: str,
        default_role: str,
        aliases: list[str] | None,
        source: str,
        log_apply: bool,
    ) -> LabelResolution:
        name = default_name_de or canonical_key
        role = default_role or "UNKNOWN"
        used_user = False

        candidates = list(aliases or [])
        if canonical_key not in candidates:
            candidates.append(canonical_key)

        for candidate in candidates:
            user = self._resolve_user_entry(candidate, canonical_key)
            if user is None:
                continue
            if user.default_name_de:
                name = user.default_name_de
                used_user = True
            if user.role:
                role = user.role
                used_user = True
            if log_apply and self.logger.log_level_is_debug():
                self.logger.log_dbg(
                    f"LABEL_OVERRIDE angewendet key={canonical_key} via={candidate} "
                    f"default_name_de={user.default_name_de or '-'} "
                    f"role={user.role or '-'} origin=USER"
                )

        source_key = _normalize_source(source)
        stats = self.applied_stats[source_key]
        if used_user:
            stats["USER"] += 1
        else:
            stats["AUTO"] += 1

        return LabelResolution(
            key=canonical_key,
            name=name,
            role=role,
            source="USER" if used_user else "AUTO",
        )

    def resolve(
        self,
        *,
        source: str,
        key: str,
        default_name_de: str,
        default_role: str,
        unique_id: str = "",
        note: str = "",
        aliases: list[str] | None = None,
        log_apply: bool = True,
    ) -> LabelResolution:
        self.add_auto(
            source=source,
            key=key,
            default_name_de=default_name_de,
            role=default_role,
            unique_id=unique_id,
            note=note,
            aliases=aliases,
        )
        return self._apply_user_overrides(
            canonical_key=key,
            default_name_de=default_name_de,
            default_role=default_role,
            aliases=aliases,
            source=source,
            log_apply=log_apply,
        )

    def resolve_sysfs(
        self,
        canonical_key: str,
        default_name_de: str,
        default_role: str,
        *,
        path: str,
        aliases: list[str] | None = None,
        note: str = "",
        log_apply: bool = True,
    ) -> LabelResolution:
        return self.resolve(
            source="SYSFS",
            key=canonical_key,
            default_name_de=default_name_de,
            default_role=default_role,
            unique_id=path,
            note=note,
            aliases=aliases,
            log_apply=log_apply,
        )

    def resolve_sensors(
        self,
        canonical_key: str,
        default_name_de: str,
        default_role: str,
        *,
        section: str = "",
        aliases: list[str] | None = None,
        note: str = "",
        log_apply: bool = True,
    ) -> LabelResolution:
        return self.resolve(
            source="SENSORS",
            key=canonical_key,
            default_name_de=default_name_de,
            default_role=default_role,
            unique_id=section or canonical_key,
            note=note,
            aliases=aliases,
            log_apply=log_apply,
        )

    def resolve_ipmi(
        self,
        key: str,
        default_name_de: str,
        default_role: str,
        *,
        note: str = "",
        unique_id: str = "",
        log_apply: bool = True,
    ) -> LabelResolution:
        return self.resolve(
            source="IPMI",
            key=key,
            default_name_de=default_name_de,
            default_role=default_role,
            unique_id=unique_id or key.replace("IPMI:", "", 1),
            note=note,
            log_apply=log_apply,
        )

    def resolve_octo(
        self,
        key: str,
        default_name_de: str,
        default_role: str,
        *,
        note: str = "",
        log_apply: bool = True,
    ) -> LabelResolution:
        return self.resolve(
            source="OCTO",
            key=key,
            default_name_de=default_name_de,
            default_role=default_role,
            unique_id=key,
            note=note,
            log_apply=log_apply,
        )

    def get_loaded_summary_rows(self) -> list[tuple[str, int, int, int]]:
        auto_counts: dict[str, int] = defaultdict(int)
        user_counts: dict[str, int] = defaultdict(int)
        for auto_entry in self.loaded_auto.values():
            auto_counts[_normalize_source(auto_entry.source)] += 1
        for user_entry in self.user_entries.values():
            src = _normalize_source(user_entry.source or _infer_source_from_key(user_entry.key))
            user_counts[src] += 1

        sources = set(auto_counts.keys()) | set(user_counts.keys())
        rows: list[tuple[str, int, int, int]] = []
        for source in sorted(sources, key=lambda src: _sort_source_key(src, src)):
            auto = auto_counts.get(source, 0)
            user = user_counts.get(source, 0)
            rows.append((source, auto, user, auto + user))
        return rows

    def get_applied_summary_rows(self) -> list[tuple[str, int, int, int]]:
        rows: list[tuple[str, int, int, int]] = []
        for source in sorted(self.applied_stats.keys(), key=lambda src: _sort_source_key(src, src)):
            stats = self.applied_stats[source]
            auto = stats.get("AUTO", 0)
            user = stats.get("USER", 0)
            rows.append((source, auto, user, auto + user))
        return rows

    def get_key_index_rows(self) -> list[tuple[str, str]]:
        merged: dict[str, str] = {}
        for key, entry in self.loaded_auto.items():
            merged[key] = _normalize_source(entry.source)
        for key, entry in self.auto_candidates.items():
            merged[key] = _normalize_source(entry.source)

        rows = [(key, source) for key, source in merged.items()]
        rows.sort(key=lambda kv: _sort_source_key(kv[1], kv[0]))
        return rows

    def _lookup_unique_id(self, key: str, source: str) -> str:
        if key in self.auto_candidates:
            return self.auto_candidates[key].unique_id
        if key in self.loaded_auto:
            return self.loaded_auto[key].unique_id
        if source == "SYSFS_ALIAS":
            targets = sorted(self.alias_map.get(key, set()))
            if len(targets) == 1:
                return f"alias_of={targets[0]}"
        return key

    def rebuild_auto_file(self, *, seed_auto: bool = False) -> None:
        seed_now = bool(seed_auto or self.seed_auto_requested)
        auto_from_runtime = set(self.auto_candidates.keys())

        if (not self.file_exists_at_load) or seed_now or (not self.auto_section_present):
            auto_rows = [
                self.auto_candidates[key]
                for key in sorted(
                    self.auto_candidates.keys(),
                    key=lambda x: _sort_source_key(self.auto_candidates[x].source, x),
                )
            ]
        else:
            auto_rows = [
                self.loaded_auto[key] for key in self.loaded_auto_order if key in self.loaded_auto
            ]
            missing = sorted(auto_from_runtime - set(self.loaded_auto.keys()))
            if missing:
                self.logger.log_warn(
                    "LABEL_OVERRIDE: AUTO-Seed ist One-time; fehlende Keys werden nicht ergänzt. "
                    "Hinweis: --seed-auto ausführen."
                )

        user_rows: list[UserEntry] = []
        for key in self.user_order:
            user = self.user_entries.get(key)
            if user is None:
                continue
            source = _normalize_source(user.source or _infer_source_from_key(key))
            unique_id = user.unique_id or self._lookup_unique_id(key, source)
            row = UserEntry(
                key=key,
                source=source,
                unique_id=unique_id,
                default_name_de=user.default_name_de,
                role=user.role,
                note=user.note,
            )
            if not row.default_name_de and not row.role and not row.note:
                continue
            user_rows.append(row)

        lines: list[str] = []
        lines.extend(HEADER_LINES)
        lines.append("[AUTO]")
        lines.append(TSV_HEADER)
        for entry in auto_rows:
            lines.append(entry.as_tsv())
        lines.append("")
        lines.append("[USER]")
        lines.append(TSV_HEADER)
        for row in user_rows:
            lines.append(
                "\t".join(
                    [
                        row.key,
                        row.source,
                        row.unique_id,
                        row.default_name_de,
                        row.role,
                        row.note,
                    ]
                )
            )
        lines.append("")

        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text("\n".join(lines), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            self.logger.log_warn(f"LABEL_OVERRIDE warn=write_failed datei={self.path} reason={exc}")


def sysfs_default_name_role(field: str, sysfs_label: str = "") -> tuple[str, str]:
    label = (sysfs_label or "").strip()
    if field == "temp1_input":
        return "PCH", "CHIPSET"
    if field == "temp5_input":
        return "SYS", "SYS"
    if field in ("temp7_input", "temp8_input"):
        return "PECI", "PECI_HINT"
    if label:
        return label, "UNKNOWN"
    return field, "UNKNOWN"
