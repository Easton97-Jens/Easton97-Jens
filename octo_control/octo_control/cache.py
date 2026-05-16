from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .logging_de import LoggerDE
from .utils import fmt_secs, now_epoch


@dataclass(slots=True)
class CacheEntry:
    ts: int
    ok: int
    ttl: int
    data: str


@dataclass(slots=True)
class CacheRefreshMeta:
    action: str
    source: str
    ok: int
    age: int
    ttl: int
    refreshed: int
    next_refresh_in: int


class CacheManager:
    def __init__(self, cache_dir: Path, stale_secs: int, logger: LoggerDE) -> None:
        self.cache_dir = cache_dir
        self.stale_secs = stale_secs
        self.logger = logger
        self.last_meta: dict[str, CacheRefreshMeta] = {}
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def cache_path(self, name: str) -> Path:
        return self.cache_dir / f"{name}.cache"

    def _defer_path(self, name: str) -> Path:
        return self.cache_dir / f"{name}.defer"

    def _sidecar_path(self, name: str, suffix: str) -> Path:
        safe_suffix = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in suffix)
        return self.cache_dir / f"{name}.{safe_suffix}"

    def read_sidecar_int(self, name: str, suffix: str) -> int:
        path = self._sidecar_path(name, suffix)
        if not path.exists():
            return 0
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore").strip()
            return int(raw)
        except (OSError, ValueError):
            return 0

    def write_sidecar_int(self, name: str, suffix: str, value: int) -> None:
        path = self._sidecar_path(name, suffix)
        tmp = path.with_suffix(f"{path.suffix}.tmp")
        try:
            tmp.write_text(str(int(value)), encoding="utf-8")
            tmp.replace(path)
        except (OSError, ValueError):
            pass

    def _set_defer_ts(self, name: str, ts: int) -> None:
        path = self._defer_path(name)
        tmp = path.with_suffix(".defer.tmp")
        try:
            tmp.write_text(str(ts), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    def _get_defer_ts(self, name: str) -> int:
        path = self._defer_path(name)
        if not path.exists():
            return 0
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return 0
        if raw.isdigit():
            return int(raw)
        return 0

    def _clear_defer_ts(self, name: str) -> None:
        path = self._defer_path(name)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def has_cache(self, name: str) -> bool:
        return self.cache_path(name).exists()

    def write(
        self,
        name: str,
        ttl: int,
        ok: int,
        data: str,
        *,
        meta: Mapping[str, str | int] | None = None,
    ) -> None:
        tmp = self.cache_path(name).with_suffix(".cache.tmp")
        body: list[str] = [
            f"ts={now_epoch()}",
            f"ok={ok}",
            f"ttl={ttl}",
        ]
        for key in sorted((meta or {}).keys()):
            val = (meta or {}).get(key, "")
            safe_key = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in str(key))
            body.append(f"meta_{safe_key}={val}")
        body.extend(
            [
                "data<<'__CACHE_EOF__'",
                data,
                "__CACHE_EOF__",
                "",
            ]
        )
        tmp.write_text("\n".join(body), encoding="utf-8")
        tmp.replace(self.cache_path(name))
        self._clear_defer_ts(name)

    def _read_lines(self, name: str) -> list[str]:
        path = self.cache_path(name)
        if not path.exists():
            return []
        try:
            return path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return []

    def read_ts(self, name: str) -> int:
        for line in self._read_lines(name):
            if line.startswith("ts="):
                try:
                    return int(line.split("=", 1)[1])
                except ValueError:
                    return 0
        return 0

    def read_ok(self, name: str) -> int:
        for line in self._read_lines(name):
            if line.startswith("ok="):
                try:
                    return int(line.split("=", 1)[1])
                except ValueError:
                    return 0
        return 0

    def read_data(self, name: str) -> str:
        lines = self._read_lines(name)
        if not lines:
            return ""
        out: list[str] = []
        in_data = False
        for line in lines:
            if line == "data<<'__CACHE_EOF__'":
                in_data = True
                continue
            if line == "__CACHE_EOF__":
                in_data = False
                continue
            if in_data:
                out.append(line)
        return "\n".join(out)

    def read_meta(self, name: str) -> dict[str, str]:
        lines = self._read_lines(name)
        meta: dict[str, str] = {}
        if not lines:
            return meta
        for line in lines:
            if line == "data<<'__CACHE_EOF__'":
                break
            if not line.startswith("meta_") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            meta_key = key[len("meta_") :].strip()
            if not meta_key:
                continue
            meta[meta_key] = value.strip()
        return meta

    def age(self, name: str) -> int:
        ts = self.read_ts(name)
        if ts <= 0:
            return 999999
        return now_epoch() - ts

    def is_fresh(self, name: str, ttl: int) -> bool:
        return self.age(name) < ttl

    def next_in(self, name: str, ttl: int) -> int:
        left = ttl - self.age(name)
        return left if left > 0 else 0

    def dbg_next_big_run(self, sensors_plain_ttl: int, ipmi_dimm_ttl: int) -> None:
        n1 = self.next_in("sensors_plain", sensors_plain_ttl)
        n2 = self.next_in("ipmi_dimms", ipmi_dimm_ttl)

        nmin = n1
        label = "sensors (plain)"
        if n2 < nmin:
            nmin = n2
            label = "IPMI DIMMs"

        if self.logger.log_level_is_debug():
            if nmin == 0:
                self.logger.log_dbg(f"Naechster grosser Lauf: jetzt faellig (Quelle: {label}).")
            else:
                self.logger.log_dbg(
                    f"Naechster grosser Lauf: in {fmt_secs(nmin)} (Quelle: {label})."
                )

    def get_last_meta(self, name: str) -> CacheRefreshMeta | None:
        return self.last_meta.get(name)

    def finalize_meta(
        self,
        *,
        name: str,
        action: str,
        source: str,
        ok: int,
        age: int,
        ttl: int,
        refreshed: int,
        next_refresh_in: int,
    ) -> None:
        self._finalize_meta(
            name=name,
            action=action,
            source=source,
            ok=ok,
            age=age,
            ttl=ttl,
            refreshed=refreshed,
            next_refresh_in=next_refresh_in,
        )

    def _finalize_meta(
        self,
        name: str,
        action: str,
        source: str,
        ok: int,
        age: int,
        ttl: int,
        refreshed: int,
        next_refresh_in: int,
    ) -> None:
        self.logger.log_info_struct(
            f"CACHEFINAL key={name} source={source} refreshed={refreshed} "
            f"next_refresh_in={next_refresh_in} "
            f"ok={ok} age={age} ttl={ttl} action={action}"
        )
        self.last_meta[name] = CacheRefreshMeta(
            action=action,
            source=source,
            ok=ok,
            age=age,
            ttl=ttl,
            refreshed=refreshed,
            next_refresh_in=next_refresh_in,
        )

    def maybe_refresh(
        self,
        name: str,
        ttl: int,
        label: str,
        refresh_fn,
        *,
        first_run_defer_secs: int = 0,
    ) -> bool:
        now = now_epoch()
        has_cache = self.has_cache(name)
        age_before = self.age(name) if has_cache else 999999
        ok_before = self.read_ok(name) if has_cache else 0

        if has_cache and age_before < self.stale_secs:
            next_refresh_in = self.next_in(name, ttl)
            self.logger.log_info_struct(
                f"CACHEDECISION key={name} ttl={ttl} age={age_before} ok={ok_before} "
                "action=CACHE_HIT"
            )
            self.logger.log_info(
                f"{label}: Cache verwendet; next_refresh_in={fmt_secs(next_refresh_in)}."
            )
            self._finalize_meta(
                name=name,
                action="CACHE_HIT",
                source="CACHE",
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                refreshed=0,
                next_refresh_in=next_refresh_in,
            )
            return ok_before == 1

        if has_cache and age_before < ttl:
            next_refresh_in = self.next_in(name, ttl)
            self.logger.log_info_struct(
                f"CACHEDECISION key={name} ttl={ttl} age={age_before} ok={ok_before} "
                "action=SKIP_NOT_DUE"
            )
            self.logger.log_info(
                f"{label}: Cache stale, aber Refresh erst in {fmt_secs(next_refresh_in)} "
                "fällig; Cache wird verwendet."
            )
            self._finalize_meta(
                name=name,
                action="SKIP_NOT_DUE",
                source="CACHE",
                ok=ok_before,
                age=age_before,
                ttl=ttl,
                refreshed=0,
                next_refresh_in=next_refresh_in,
            )
            return ok_before == 1

        if not has_cache and first_run_defer_secs > 0:
            defer_anchor = self._get_defer_ts(name)
            if defer_anchor <= 0:
                defer_anchor = now
                self._set_defer_ts(name, defer_anchor)
                next_refresh_in = first_run_defer_secs
                self.logger.log_info_struct(
                    f"CACHEDECISION key={name} ttl={ttl} age={age_before} "
                    f"ok={ok_before} action=SKIP_NOT_DUE"
                )
                self.logger.log_info(
                    f"{label}: kein Cache vorhanden; erster Lauf wird absichtlich verschoben "
                    f"(reason=first_run_defer, next_refresh_in={fmt_secs(next_refresh_in)})."
                )
                self._finalize_meta(
                    name=name,
                    action="SKIP_NOT_DUE",
                    source="CACHE",
                    ok=0,
                    age=999999,
                    ttl=ttl,
                    refreshed=0,
                    next_refresh_in=next_refresh_in,
                )
                return False

            due_at = defer_anchor + first_run_defer_secs
            if now < due_at:
                next_refresh_in = due_at - now
                self.logger.log_info_struct(
                    f"CACHEDECISION key={name} ttl={ttl} age={age_before} "
                    f"ok={ok_before} action=SKIP_NOT_DUE"
                )
                self.logger.log_info(
                    f"{label}: kein Cache vorhanden, Refresh noch nicht fällig; "
                    f"next_refresh_in={fmt_secs(next_refresh_in)}."
                )
                self._finalize_meta(
                    name=name,
                    action="SKIP_NOT_DUE",
                    source="CACHE",
                    ok=0,
                    age=999999,
                    ttl=ttl,
                    refreshed=0,
                    next_refresh_in=next_refresh_in,
                )
                return False

        self.logger.log_info_struct(
            f"CACHEDECISION key={name} ttl={ttl} age={age_before} ok={ok_before} action=REFRESH"
        )
        self.logger.log_info(f"{label}: Refresh wird jetzt ausgeführt.")
        refresh_ok = bool(refresh_fn())

        if refresh_ok:
            age_after = self.age(name)
            ok_after = self.read_ok(name)
            next_refresh_in = self.next_in(name, ttl)
            self.logger.log_info(
                f"{label}: Refresh erfolgreich; next_refresh_in={fmt_secs(next_refresh_in)}."
            )
            self._finalize_meta(
                name=name,
                action="REFRESH",
                source="REFRESH",
                ok=ok_after,
                age=age_after,
                ttl=ttl,
                refreshed=1,
                next_refresh_in=next_refresh_in,
            )
            return ok_after == 1

        if has_cache:
            age_after = self.age(name)
            ok_after = self.read_ok(name)
            next_refresh_in = self.next_in(name, ttl)
            self.logger.log_warn(
                f"{label}: Refresh fehlgeschlagen; vorhandener Cache wird weiter genutzt "
                f"(next_refresh_in={fmt_secs(next_refresh_in)})."
            )
            self._finalize_meta(
                name=name,
                action="REFRESH",
                source="CACHE",
                ok=ok_after,
                age=age_after,
                ttl=ttl,
                refreshed=1,
                next_refresh_in=next_refresh_in,
            )
            return ok_after == 1

        self.logger.log_warn(f"{label}: Refresh fehlgeschlagen und kein Cache vorhanden.")
        self._finalize_meta(
            name=name,
            action="REFRESH",
            source="REFRESH",
            ok=0,
            age=999999,
            ttl=ttl,
            refreshed=1,
            next_refresh_in=0,
        )
        return False
