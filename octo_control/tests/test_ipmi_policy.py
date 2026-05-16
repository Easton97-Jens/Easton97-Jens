from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from octo_control.config import AppConfig
from octo_control.logging_de import LoggerDE


class _DummyCache:
    def __init__(
        self,
        *,
        has_cache: bool,
        age: int,
        ok: int,
        meta: dict[str, str] | None = None,
        data: str = "cached",
        sidecars: dict[tuple[str, str], int] | None = None,
    ) -> None:
        self._has_cache = has_cache
        self._age = age
        self._ok = ok
        self._meta = dict(meta or {})
        self._data = data
        self.sidecars = dict(sidecars or {})
        self.finalized: list[dict[str, int | str]] = []

    def has_cache(self, name: str) -> bool:
        del name
        return self._has_cache

    def age(self, name: str) -> int:
        del name
        return self._age

    def read_ok(self, name: str) -> int:
        del name
        return self._ok

    def read_data(self, name: str) -> str:
        del name
        return self._data

    def read_meta(self, name: str) -> dict[str, str]:
        del name
        return dict(self._meta)

    def next_in(self, name: str, ttl: int) -> int:
        del name
        left = ttl - self._age
        return left if left > 0 else 0

    def finalize_meta(self, **kwargs) -> None:  # noqa: ANN003
        self.finalized.append(dict(kwargs))

    def read_sidecar_int(self, name: str, suffix: str) -> int:
        return self.sidecars.get((name, suffix), 0)

    def write_sidecar_int(self, name: str, suffix: str, value: int) -> None:
        self.sidecars[(name, suffix)] = value


def _logger() -> LoggerDE:
    return LoggerDE(
        debug=1,
        log_level="DEBUG",
        log_file="",
        log_color_mode="never",
        log_color_file=0,
        icons_enabled=0,
        log_max_width=120,
        force_color=0,
    )


class IpmiPolicyTest(unittest.TestCase):
    @staticmethod
    def _main_mod():
        os.environ.setdefault("OCTO_CONTROL_VENV_MODE", "off")
        import octo_control.__main__ as main_mod  # noqa: PLC0415

        return main_mod

    def test_soft_stale_prefers_cache_without_refresh(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            ipmi_soft_stale_secs=300,
            ipmi_hard_stale_secs=900,
            ipmi_failure_backoff_secs=600,
            ipmi_min_refresh_interval_secs=120,
        )
        cache = _DummyCache(
            has_cache=True,
            age=400,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        with patch.object(
            main_mod, "refresh_ipmi_dimms_cache", side_effect=AssertionError("refresh must not run")
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")
        self.assertEqual(cache.finalized[-1]["refreshed"], 0)

    def test_hard_stale_triggers_refresh(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            ipmi_soft_stale_secs=300,
            ipmi_hard_stale_secs=900,
            ipmi_failure_backoff_secs=600,
            ipmi_min_refresh_interval_secs=120,
        )
        cache = _DummyCache(
            has_cache=True,
            age=950,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        def _refresh_ok(cache_obj, runner, cfg_obj, logger=None, **kwargs):  # noqa: ANN001, ANN202
            del runner, cfg_obj, logger, kwargs
            cache_obj._age = 0
            cache_obj._ok = 1
            cache_obj._meta = {"parsed_rows": "4", "success": "1"}
            return True

        with patch.object(
            main_mod, "refresh_ipmi_dimms_cache", side_effect=_refresh_ok
        ) as refresh_mock:
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        refresh_mock.assert_called_once()
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH")
        self.assertEqual(cache.finalized[-1]["source"], "REFRESH")
        self.assertEqual(cache.finalized[-1]["refreshed"], 1)

    def test_refresh_failure_reuses_previous_valid_cache(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            ipmi_soft_stale_secs=300,
            ipmi_hard_stale_secs=900,
            ipmi_failure_backoff_secs=600,
            ipmi_min_refresh_interval_secs=120,
        )
        cache = _DummyCache(
            has_cache=True,
            age=950,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        with patch.object(main_mod, "refresh_ipmi_dimms_cache", return_value=False) as refresh_mock:
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        refresh_mock.assert_called_once()
        self.assertEqual(cache.finalized[-1]["action"], "REFRESH_FAIL_REUSE")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")
        self.assertEqual(cache.finalized[-1]["refreshed"], 0)

    def test_invalid_cache_is_not_refreshed_during_backoff_window(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            ipmi_soft_stale_secs=300,
            ipmi_hard_stale_secs=900,
            ipmi_failure_backoff_secs=600,
            ipmi_min_refresh_interval_secs=120,
        )
        cache = _DummyCache(
            has_cache=True,
            age=100,
            ok=0,
            meta={"parsed_rows": "0", "success": "0"},
            data="invalid",
        )

        with patch.object(
            main_mod,
            "refresh_ipmi_dimms_cache",
            side_effect=AssertionError("refresh must stay in backoff"),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertFalse(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")
        self.assertEqual(cache.finalized[-1]["refreshed"], 0)

    def test_ipmi_refresh_is_never_more_frequent_than_600_seconds(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(ipmi_min_refresh_interval_secs=120)
        cache = _DummyCache(
            has_cache=True,
            age=599,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        with patch.object(
            main_mod,
            "refresh_ipmi_dimms_cache",
            side_effect=AssertionError("ipmi must not refresh before 600s"),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["next_refresh_in"], 1)

    def test_dryrun_does_not_bypass_ipmi_600_second_guard(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(dryrun=1, ipmi_min_refresh_interval_secs=120)
        cache = _DummyCache(
            has_cache=True,
            age=599,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        with patch.object(
            main_mod,
            "refresh_ipmi_dimms_cache",
            side_effect=AssertionError("dryrun must not bypass the ipmi guard"),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["refreshed"], 0)

    def test_recent_real_refresh_blocks_invalid_cache_retry(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(
            ipmi_min_refresh_interval_secs=600,
            ipmi_failure_backoff_secs=600,
        )
        now = 1_000_000
        cache = _DummyCache(
            has_cache=True,
            age=1200,
            ok=0,
            meta={"parsed_rows": "0", "success": "0"},
            data="invalid",
            sidecars={("ipmi_dimms", "last_real_refresh"): now - 100},
        )

        with (
            patch.object(main_mod, "now_epoch", return_value=now),
            patch.object(
                main_mod,
                "refresh_ipmi_dimms_cache",
                side_effect=AssertionError("recent real refresh must block retry"),
            ),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertFalse(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["next_refresh_in"], 500)

    def test_recent_real_refresh_uses_valid_cache_even_when_cache_age_is_high(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(ipmi_min_refresh_interval_secs=600)
        now = 1_000_000
        cache = _DummyCache(
            has_cache=True,
            age=2400,
            ok=1,
            meta={"parsed_rows": "12", "success": "1"},
            data="cached",
            sidecars={("ipmi_dimms", "last_real_refresh"): now - 250},
        )

        with (
            patch.object(main_mod, "now_epoch", return_value=now),
            patch.object(
                main_mod,
                "refresh_ipmi_dimms_cache",
                side_effect=AssertionError("cache must be reused during hard minimum"),
            ),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(), cache, runner=object(), cfg=cfg
            )

        self.assertTrue(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_NOT_DUE")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")
        self.assertEqual(cache.finalized[-1]["next_refresh_in"], 350)

    def test_sensors_priority_defers_ipmi_refresh(self) -> None:
        main_mod = self._main_mod()
        cfg = AppConfig(ipmi_min_refresh_interval_secs=600)
        cache = _DummyCache(
            has_cache=True,
            age=1200,
            ok=1,
            meta={"parsed_rows": "4", "success": "1"},
            data="cached",
        )

        with patch.object(
            main_mod,
            "refresh_ipmi_dimms_cache",
            side_effect=AssertionError("sensors priority must defer ipmi"),
        ):
            ok = main_mod._refresh_ipmi_dimms_with_policy(
                _logger(),
                cache,
                runner=object(),
                cfg=cfg,
                sensors_hardware_busy=True,
            )

        self.assertTrue(ok)
        self.assertEqual(cache.finalized[-1]["action"], "SKIP_SENSORS_PRIORITY")
        self.assertEqual(cache.finalized[-1]["source"], "CACHE")


if __name__ == "__main__":
    unittest.main()
