from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from octo_control.config import AppConfig
from octo_control.labels import LabelOverrides
from octo_control.logging_de import LoggerDE
from octo_control.sensors import (
    build_sensors_plain_temp_map,
    normalize_chip_identity,
    pick_chip_for_hwmon,
)
from octo_control.sysfs import (
    HwmonDiscoveryEntry,
    SysfsTempEntry,
    compare_sysfs_vs_sensors_alltemps,
    compute_sysfs_vs_sensors_delta,
    hot_path_read,
)


def _logger() -> LoggerDE:
    return LoggerDE(
        debug=1,
        log_level="DEBUG",
        log_file="",
        log_color_mode="never",
        log_color_file=0,
        icons_enabled=0,
        log_max_width=140,
        force_color=0,
    )


def _write_hwmon(
    root: Path, name: str, temps: dict[str, int], *, chip_name: str = "w83795adg"
) -> Path:
    hw = root / name
    hw.mkdir(parents=True)
    (hw / "name").write_text(chip_name, encoding="utf-8")
    (hw / "device").mkdir()
    (hw / "device" / "name").write_text(chip_name, encoding="utf-8")
    for field, milli in temps.items():
        (hw / field).write_text(str(milli), encoding="utf-8")
    return hw


def _discovery_for(hw: Path) -> HwmonDiscoveryEntry:
    temp_count = len(list(hw.glob("temp*_input")))
    chip_name = (hw / "name").read_text(encoding="utf-8").strip()
    device_name = (hw / "device" / "name").read_text(encoding="utf-8").strip()
    return HwmonDiscoveryEntry(
        hwmon=hw.name,
        path=str(hw),
        hwmon_name=chip_name,
        device_name=device_name,
        root_has_temps=temp_count,
        device_has_temps=0,
    )


def _read_hot_path(hw: Path, cfg: AppConfig | None = None) -> tuple[object, str]:
    out = io.StringIO()
    with (
        patch("octo_control.sysfs._discover_hwmons", return_value=[(hw, _discovery_for(hw))]),
        redirect_stdout(out),
    ):
        result = hot_path_read(cfg or AppConfig(), _logger())
    return result, out.getvalue()


class W83795SysfsFaultTest(unittest.TestCase):
    @staticmethod
    def _main_mod():
        os.environ.setdefault("OCTO_CONTROL_VENV_MODE", "off")
        import octo_control.__main__ as main_mod  # noqa: PLC0415

        return main_mod

    def _emit_ambiguous_temp1_label_table(
        self, user_config: str
    ) -> tuple[dict[str, tuple[str, str, str, str]], list[tuple[str, str, str, str]], str]:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            hw13 = _write_hwmon(root, "hwmon13", {"temp1_input": 40000})
            _write_hwmon(root, "hwmon14", {"temp1_input": 41000})
            labels_path = root / "labels.tsv"
            labels_path.write_text(user_config, encoding="utf-8")

            overrides = LabelOverrides(labels_path, _logger())
            overrides.load()
            sysfs_res = SimpleNamespace(
                w83795_hwmon=hw13,
                base_kind="root",
                sensors=[
                    SysfsTempEntry(
                        name="temp1_input",
                        value_c="40.0",
                        role="CHIPSET",
                        label="",
                        path=str(hw13 / "temp1_input"),
                    )
                ],
            )
            real_path = Path

            def fake_path(value: str) -> Path:
                if str(value) == "/sys/class/hwmon":
                    return root
                return real_path(value)

            out = io.StringIO()
            with patch.object(main_mod, "Path", side_effect=fake_path), redirect_stdout(out):
                rows, alias_rows = main_mod._emit_sysfs_label_table(_logger(), overrides, sysfs_res)

            return rows, alias_rows, out.getvalue()

    def test_multiple_w83795_zero_values_invalidate_sysfs_and_fallbacks_choose_non_sysfs(
        self,
    ) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            hw = _write_hwmon(
                root,
                "hwmon13",
                {
                    "temp1_input": 0,
                    "temp5_input": 0,
                    "temp7_input": 0,
                    "temp8_input": 0,
                },
            )

            result, logs = _read_hot_path(hw)

            self.assertEqual(result.sysfs_invalid, 1)
            self.assertEqual(result.sysfs_invalid_reason, "zero_values_w83795adg")
            self.assertEqual(result.chip_ci, -1)
            self.assertEqual(result.sys_ci, -1)
            self.assertIn("SYSFS_ZERO_SUSPICIOUS key=SYSFS:hwmon13:temp1_input", logs)
            self.assertIn("SYSFS_INVALID reason=zero_values_w83795adg", logs)

            delta = compute_sysfs_vs_sensors_delta(
                1,
                [("w83795adg-i2c-0-2f", "1", "40.0"), ("w83795adg-i2c-0-2f", "5", "42.0")],
                "w83795",
                AppConfig(),
                hwmon_root=root,
            )
            self.assertEqual(delta.sysfs_invalid, 1)

            sys_value, sys_source, sys_reason = main_mod._choose_sys_priority(
                result.sys_ci,
                43,
                42,
                sysfs_invalid_reason=result.sysfs_invalid_reason,
            )
            self.assertEqual((sys_value, sys_source), (43, "ipmi"))
            self.assertIn("sysfs ungueltig", sys_reason)

            chip_value, chip_source, chip_reason = main_mod._choose_chip_source(
                result.chip_ci,
                40,
                sysfs_invalid_reason=result.sysfs_invalid_reason,
            )
            self.assertEqual((chip_value, chip_source), (40, "sensors"))
            self.assertIn("sysfs ungueltig", chip_reason)

            health_out = io.StringIO()
            with redirect_stdout(health_out):
                main_mod._emit_sysfs_health(_logger(), AppConfig(), result)
            self.assertIn(
                "HEALTH sysfs=INVALID reason=zero_values_w83795adg", health_out.getvalue()
            )
            self.assertNotIn("HEALTH sysfs=OK temp1=0 temp5=0", health_out.getvalue())

    def test_single_non_allowlisted_zero_is_suspicious_but_not_source_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hw = _write_hwmon(
                Path(tmpdir),
                "hwmon13",
                {
                    "temp1_input": 0,
                    "temp5_input": 42000,
                    "temp7_input": 50000,
                    "temp8_input": 51000,
                },
            )

            result, logs = _read_hot_path(hw)

            self.assertEqual(result.sysfs_invalid, 0)
            self.assertEqual(result.chip_ci, -1)
            self.assertEqual(result.sys_ci, 42)
            self.assertEqual(result.sysfs_zero_suspicious_fields, ["temp1_input"])
            self.assertIn("SYSFS_ZERO_SUSPICIOUS key=SYSFS:hwmon13:temp1_input", logs)
            self.assertNotIn("SYSFS_INVALID", logs)

    def test_canonical_and_field_zero_allowlist_permit_matching_zero_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            hw = _write_hwmon(root, "hwmon13", {"temp1_input": 0, "temp5_input": 42000})
            cfg = AppConfig(sysfs_w83795_zero_allowlist="SYSFS:hwmon13:temp1_input")

            result, _logs = _read_hot_path(hw, cfg)

            self.assertEqual(result.sysfs_invalid, 0)
            self.assertEqual(result.chip_ci, 0)
            self.assertEqual(result.sysfs_zero_suspicious_fields, [])
            self.assertEqual(result.sysfs_zero_allowlisted_keys, ["SYSFS:hwmon13:temp1_input"])

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            hw = _write_hwmon(root, "hwmon9", {"temp1_input": 41000, "temp5_input": 0})
            cfg = AppConfig(sysfs_w83795_zero_allowlist="temp5_input")

            result, _logs = _read_hot_path(hw, cfg)

            self.assertEqual(result.sysfs_invalid, 0)
            self.assertEqual(result.sys_ci, 0)
            self.assertEqual(result.sysfs_zero_suspicious_fields, [])
            self.assertEqual(result.sysfs_zero_allowlisted_fields, ["temp5_input"])

    def test_plausible_sysfs_remains_preferred(self) -> None:
        main_mod = self._main_mod()
        with tempfile.TemporaryDirectory() as tmpdir:
            hw = _write_hwmon(Path(tmpdir), "hwmon13", {"temp1_input": 40000, "temp5_input": 42000})

            result, logs = _read_hot_path(hw)

            self.assertEqual(result.sysfs_invalid, 0)
            self.assertEqual(result.chip_ci, 40)
            self.assertEqual(result.sys_ci, 42)
            self.assertNotIn("SYSFS_ZERO_SUSPICIOUS", logs)
            self.assertEqual(
                main_mod._choose_sys_priority(result.sys_ci, 41, 42)[:2], (42, "sysfs")
            )
            self.assertEqual(main_mod._choose_chip_source(result.chip_ci, 39)[:2], (40, "sysfs"))

    def test_delta_context_pairs_do_not_emit_errors_for_cross_role_differences(self) -> None:
        main_mod = self._main_mod()
        out = io.StringIO()
        with redirect_stdout(out):
            main_mod._emit_delta_table(
                _logger(),
                [
                    ("CHIP vs SYSFS_SYS", 80, 20, "context"),
                    ("RAM_MAX vs SYSFS_SYS", 75, 20, "context"),
                    ("OCTO1 vs SYSFS_SYS", 45, 20, "context"),
                ],
            )

        text = out.getvalue()
        self.assertIn("CONTEXT", text)
        self.assertNotIn("[ERR]", text)

    def test_r8169_sysfs_matches_r8169_sensors_not_w83795(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_hwmon(root, "hwmon0", {"temp1_input": 47000}, chip_name="r8169_0_500:00")
            sensors_map = build_sensors_plain_temp_map(
                """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter at 0000:00:1f.3
temp1:        +51.0 C

r8169_0_500:00-mdio-0
Adapter: MDIO adapter
temp1:        +46.0 C
"""
            )

            delta = compute_sysfs_vs_sensors_delta(
                1,
                sensors_map,
                "w83795",
                AppConfig(),
                hwmon_root=root,
            )

            self.assertEqual(delta.comparable_pairs, 1)
            self.assertEqual(delta.max_delta_c, 1)

            real_path = Path

            def fake_path(value: str) -> Path:
                if str(value) == "/sys/class/hwmon":
                    return root
                return real_path(value)

            out = io.StringIO()
            with patch("octo_control.sysfs.Path", side_effect=fake_path), redirect_stdout(out):
                compare_sysfs_vs_sensors_alltemps(
                    _logger(),
                    1,
                    sensors_map,
                    "w83795",
                    warn_diff=3,
                    cfg=AppConfig(),
                )

            logs = out.getvalue()
            self.assertNotIn("sysfs vs sensors match candidates", logs)
            self.assertIn("r8169_0_500:00-mdio-0(temp1)=46C", logs)
            self.assertNotIn("w83795adg-i2c-0-2f(temp1)=51C", logs)

    def test_sysfs_sensors_match_candidates_log_requires_debug_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_hwmon(root, "hwmon0", {"temp1_input": 47000}, chip_name="r8169_0_500:00")
            sensors_map = build_sensors_plain_temp_map(
                """r8169_0_500:00-mdio-0
Adapter: MDIO adapter
temp1:        +46.0 C
"""
            )

            real_path = Path

            def fake_path(value: str) -> Path:
                if str(value) == "/sys/class/hwmon":
                    return root
                return real_path(value)

            out = io.StringIO()
            with patch("octo_control.sysfs.Path", side_effect=fake_path), redirect_stdout(out):
                compare_sysfs_vs_sensors_alltemps(
                    _logger(),
                    1,
                    sensors_map,
                    "w83795",
                    warn_diff=3,
                    cfg=AppConfig(debug_matching=1),
                )

            logs = out.getvalue()
            self.assertIn(
                "sysfs vs sensors match candidates hwmon=hwmon0 raw=r8169_0_500:00 "
                "normalized=r8169_0_500:00",
                logs,
            )
            self.assertIn("r8169_0_500:00-mdio-0(temp1)=46C", logs)

    def test_r8169_800_sysfs_matches_r8169_800_sensors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_hwmon(root, "hwmon3", {"temp1_input": 48000}, chip_name="r8169_0_800:00")
            sensors_map = build_sensors_plain_temp_map(
                """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter at 0000:00:1f.3
temp1:        +51.0 C

r8169_0_800:00-mdio-0
Adapter: MDIO adapter
temp1:        +47.0 C
"""
            )

            delta = compute_sysfs_vs_sensors_delta(
                1,
                sensors_map,
                "w83795",
                AppConfig(),
                hwmon_root=root,
            )

            self.assertEqual(delta.comparable_pairs, 1)
            self.assertEqual(delta.max_delta_c, 1)

    def test_r8169_chip_identity_normalization(self) -> None:
        for slot in ("500", "600", "700", "800"):
            base = f"r8169_0_{slot}:00"
            sensors_chip = f"r8169_0_{slot}:00-mdio-0"
            sysfs_path_part = f"r8169-0-{slot}:00"

            self.assertEqual(normalize_chip_identity(base), base)
            self.assertEqual(normalize_chip_identity(sensors_chip), base)
            self.assertEqual(normalize_chip_identity(sysfs_path_part), base)

    def test_r8169_match_can_use_sysfs_path_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            hw = root / "r8169-0-700:00" / "hwmon0"
            hw.mkdir(parents=True)
            (hw / "name").write_text("r8169", encoding="utf-8")
            sensors_map = build_sensors_plain_temp_map(
                """w83795adg-i2c-0-2f
Adapter: SMBus I801 adapter at 0000:00:1f.3
temp1:        +51.0 C

r8169_0_700:00-mdio-0
Adapter: MDIO adapter
temp1:        +46.0 C
"""
            )

            chip = pick_chip_for_hwmon(sensors_map, hw, "r8169", "w83795")

            self.assertEqual(chip, "r8169_0_700:00-mdio-0")

    def test_unrelated_sysfs_temp1_is_not_compared_to_w83795_temp1(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_hwmon(root, "hwmon0", {"temp1_input": 47000}, chip_name="unrelated_chip")
            sensors_map = [("w83795adg-i2c-0-2f", "1", "51.0")]

            delta = compute_sysfs_vs_sensors_delta(
                1,
                sensors_map,
                "w83795",
                AppConfig(),
                hwmon_root=root,
            )

            self.assertEqual(delta.comparable_pairs, 0)
            self.assertEqual(delta.max_delta_c, -1)
            self.assertEqual(delta.sysfs_missing, 1)

            real_path = Path

            def fake_path(value: str) -> Path:
                if str(value) == "/sys/class/hwmon":
                    return root
                return real_path(value)

            out = io.StringIO()
            with patch("octo_control.sysfs.Path", side_effect=fake_path), redirect_stdout(out):
                compare_sysfs_vs_sensors_alltemps(
                    _logger(),
                    1,
                    sensors_map,
                    "w83795",
                    warn_diff=3,
                    cfg=AppConfig(),
                )

            logs = out.getvalue()
            self.assertIn("sysfs vs sensors: no matching sensors section", logs)
            self.assertNotIn("w83795adg-i2c-0-2f(temp1)=51C", logs)

    def test_w83795_sysfs_still_matches_only_w83795_sensors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_hwmon(
                root,
                "hwmon13",
                {
                    "temp1_input": 40000,
                    "temp5_input": 42000,
                    "temp7_input": 50000,
                    "temp8_input": 51000,
                },
            )
            sensors_map = [
                ("r8169_0_500:00-mdio-0", "1", "99.0"),
                ("w83795adg-i2c-0-2f", "1", "41.0"),
                ("w83795adg-i2c-0-2f", "5", "43.0"),
                ("w83795adg-i2c-0-2f", "7", "49.0"),
                ("w83795adg-i2c-0-2f", "8", "52.0"),
            ]

            delta = compute_sysfs_vs_sensors_delta(
                1,
                sensors_map,
                "w83795",
                AppConfig(),
                hwmon_root=root,
            )

            self.assertEqual(delta.comparable_pairs, 4)
            self.assertEqual(delta.max_delta_c, 1)

    def test_ambiguous_temp_alias_is_not_logged_when_not_used_by_user(self) -> None:
        rows, alias_rows, logs = self._emit_ambiguous_temp1_label_table("[USER]\n")

        self.assertEqual(alias_rows, [])
        self.assertEqual(rows["temp1_input"][0], "PCH")
        self.assertNotIn("SYSFS Alias nicht eindeutig alias=temp1_input", logs)

    def test_ambiguous_temp_alias_is_logged_but_not_used_for_sysfs_resolution(self) -> None:
        rows, alias_rows, logs = self._emit_ambiguous_temp1_label_table(
            "[USER]\ntemp1_input=Wrong Alias Name\n"
        )

        self.assertEqual(alias_rows, [])
        self.assertEqual(rows["temp1_input"][0], "PCH")
        self.assertIn("SYSFS Alias nicht eindeutig alias=temp1_input", logs)
        self.assertIn('hint="use canonical key SYSFS:hwmon13:temp1_input"', logs)

    def test_ambiguous_sysfs_prefixed_alias_is_logged_but_not_used(self) -> None:
        rows, alias_rows, logs = self._emit_ambiguous_temp1_label_table(
            "[USER]\nSYSFS:temp1_input=Wrong Alias Name\n"
        )

        self.assertEqual(alias_rows, [])
        self.assertEqual(rows["temp1_input"][0], "PCH")
        self.assertIn("SYSFS Alias nicht eindeutig alias=SYSFS:temp1_input", logs)
        self.assertIn('hint="use canonical key SYSFS:hwmon13:temp1_input"', logs)

    def test_canonical_sysfs_key_applies_without_ambiguous_alias_warning(self) -> None:
        rows, alias_rows, logs = self._emit_ambiguous_temp1_label_table(
            "[USER]\nSYSFS:hwmon13:temp1_input=Canonical PCH\n"
        )

        self.assertEqual(alias_rows, [])
        self.assertEqual(rows["temp1_input"][0], "Canonical PCH")
        self.assertNotIn("SYSFS Alias nicht eindeutig", logs)


if __name__ == "__main__":
    unittest.main()
