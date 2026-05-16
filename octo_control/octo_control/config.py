from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None or val == "":
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _env_str(name: str, default: str) -> str:
    val = os.environ.get(name)
    if val is None:
        return default
    return val


@dataclass(slots=True)
class AppConfig:
    # ============================================================
    # Pfade / Persistente Laufzeitdaten
    # ============================================================
    state_file: Path = Path("/run/octo-control.state")
    cache_dir: Path = Path("/run/octo-control.cache")
    lock_file: Path = Path("/run/octo-control.lock")
    sensor_hw_lock_file: Path = Path("/run/octo-control.sensor-hw.lock")
    hotpath_state_dir: Path = Path("/run/octo-control.hotpath")
    sysfs_state_file: Path = Path("/run/octo-control.hotpath/sysfs.state")
    octo_state_file: Path = Path("/run/octo-control.hotpath/octo.state")
    dimm_state_file: Path = Path("/run/octo-control.dimm_state")
    label_overrides_file: Path = Path("/usr/local/bin/octo_control/label_overrides.tsv")

    # ============================================================
    # Allgemeine Laufzeit / Hauptloop
    # ============================================================
    loop_secs: int = 10
    max_cycle_time_warn: int = 10
    max_cycle_time_critical: int = 20

    # ============================================================
    # Sicherheits- und Shutdown-Logik
    # ============================================================
    enable_shutdown: int = 1
    shutdown_after_extra: int = 2
    over_limit_count: int = 3
    sensorfault_shutdown_runs: int = 3
    sensorfault_decay_step: int = 1
    sensorfault_reset_after_secs: int = 0
    blindflight_missing_sources_threshold: int = 3

    cpu_over_c: int = 85
    chip_over_c: int = 85
    front_over_c: int = 70
    ram_over_c: int = 85

    safe_front: int = 70
    safe_sock: int = 60
    safe_chip: int = 80
    safe_rear: int = 80

    enable_beep: int = 1
    beep_mode: str = "beep"

    # ============================================================
    # sensors (sicherheitskritisch)
    # ============================================================
    sensors_timeout_secs: int = 2
    sensors_stderr_is_critical: int = 1
    sensors_stderr_triggers_shutdown: int = 1
    sensors_refresh_min_interval_secs: int = 600
    sensors_plain_ttl: int = 300
    sensors_plain_hard_stale_secs: int = 3600
    sensors_sysfs_compare_enabled: int = 1
    sensors_sysfs_max_delta_c: int = 8
    sensors_w83795_block_hint: str = ""

    # ============================================================
    # IPMI / DIMM-Temperaturen (nicht sicherheitskritisch)
    # ============================================================
    ipmi_timeout_secs: int = 2
    ipmi_dimm_ttl: int = 600
    ipmi_min_refresh_interval_secs: int = 600
    ipmi_failure_backoff_secs: int = 600
    ipmi_soft_stale_secs: int = 600
    ipmi_hard_stale_secs: int = 600
    expected_dimm_sensor_count: int = 12
    ipmi_force_refresh: int = 0

    debug_dimm_always: int = 0
    dimm_alert_high: int = 85
    dimm_alert_crit: int = 95
    dimm_alert_jump: int = 15
    dimm_alert_min_ok: int = 1

    # ============================================================
    # Cache / Stale / Recovery
    # ============================================================
    stale_secs: int = 60

    # ============================================================
    # Lüfterkurven / Thermische Regelwerte
    # ============================================================
    front_min: int = 45
    sock_min: int = 15
    chip_min: int = 35
    rear_min: int = 40

    rear_on_th: int = 60
    rear_off_th: int = 58
    chip_hyst: int = 3
    chip_down_hold: int = 30

    boost1: int = 75
    boost2: int = 78
    boost3: int = 80

    # ============================================================
    # Logging / Debugging
    # ============================================================
    icons_enabled: int = 1
    log_file: str = ""
    log_level: str = "INFO"
    log_color_mode: str = "auto"
    log_color_file: int = 1
    log_max_width: int = 120
    force_color: int = 0
    raw_max_lines: int = 120
    raw_max_chars: int = 32768
    delta_ok_c: int = 3
    delta_warn_c: int = 10
    debug: int = 0
    debug_matching: int = 0

    # ============================================================
    # Hardware / Sensorvergleich
    # ============================================================
    hwmon_driver_pattern: str = "w83795"
    hwmon_device_name_pattern: str = "w83795"
    sysfs_w83795_hwmon_override: str = ""
    sysfs_w83795_zero_allowlist: str = ""
    octo_sensor1_label: str = "Sensor 1"
    octo_sensor2_label: str = "Sensor 2"
    sys_diff_warn: int = 3
    sysfs_sensors_diff_warn: int = 3

    # ============================================================
    # Audit / Wartungschecks
    # ============================================================
    audit_auto_install: int = 1
    audit_pip_upgrade: int = 1
    audit_tool_timeout_secs: int = 120
    audit_venv_python: str = ""
    enable_postrun_audit: int = 0
    audit_only: int = 0

    # ============================================================
    # CLI / Test- und Runtime-Flags
    # ============================================================
    test: int = 0
    dryrun: int = 0
    seed_auto: int = 0
    hardware_check: int = 0
    fakes: list[str] = field(default_factory=list)


def load_config(argv: list[str]) -> AppConfig:
    """Lädt ENV-Defaults und CLI-Argumente in der gruppierten Referenzstruktur."""
    cfg = AppConfig(
        # ============================================================
        # Allgemeine Laufzeit / Hauptloop
        # ============================================================
        loop_secs=_env_int("LOOP_SECS", 10),
        max_cycle_time_warn=_env_int("MAX_CYCLE_TIME_WARN", 10),
        max_cycle_time_critical=_env_int("MAX_CYCLE_TIME_CRITICAL", 20),
        # ============================================================
        # Sicherheits- und Shutdown-Logik
        # ============================================================
        enable_shutdown=_env_int("ENABLE_SHUTDOWN", 1),
        shutdown_after_extra=_env_int("SHUTDOWN_AFTER_EXTRA", 2),
        over_limit_count=_env_int("OVER_LIMIT_COUNT", 3),
        sensorfault_shutdown_runs=_env_int("SENSORFAULT_SHUTDOWN_RUNS", 3),
        sensorfault_decay_step=_env_int("SENSORFAULT_DECAY_STEP", 1),
        sensorfault_reset_after_secs=_env_int("SENSORFAULT_RESET_AFTER_SECS", 0),
        blindflight_missing_sources_threshold=_env_int("BLINDFLIGHT_MISSING_SOURCES_THRESHOLD", 3),
        cpu_over_c=_env_int("CPU_OVER_C", 85),
        chip_over_c=_env_int("CHIP_OVER_C", 85),
        front_over_c=_env_int("FRONT_OVER_C", 70),
        ram_over_c=_env_int("RAM_OVER_C", 85),
        safe_front=_env_int("SAFE_FRONT", 70),
        safe_sock=_env_int("SAFE_SOCK", 60),
        safe_chip=_env_int("SAFE_CHIP", 80),
        safe_rear=_env_int("SAFE_REAR", 80),
        enable_beep=_env_int("ENABLE_BEEP", 1),
        beep_mode=_env_str("BEEP_MODE", "beep"),
        # ============================================================
        # sensors (sicherheitskritisch)
        # ============================================================
        sensors_timeout_secs=_env_int("SENSORS_TIMEOUT_SECS", 2),
        sensors_stderr_is_critical=_env_int("SENSORS_STDERR_IS_CRITICAL", 1),
        sensors_stderr_triggers_shutdown=_env_int("SENSORS_STDERR_TRIGGERS_SHUTDOWN", 1),
        sensors_refresh_min_interval_secs=_env_int("SENSORS_REFRESH_MIN_INTERVAL_SECS", 600),
        sensors_plain_ttl=_env_int("SENSORS_PLAIN_TTL", 300),
        sensors_plain_hard_stale_secs=_env_int("SENSORS_PLAIN_HARD_STALE_SECS", 3600),
        sensors_sysfs_compare_enabled=_env_int("SENSORS_SYSFS_COMPARE_ENABLED", 1),
        sensors_sysfs_max_delta_c=_env_int("SENSORS_SYSFS_MAX_DELTA_C", 8),
        sensors_w83795_block_hint=_env_str("SENSORS_W83795_BLOCK_HINT", ""),
        # ============================================================
        # IPMI / DIMM-Temperaturen (nicht sicherheitskritisch)
        # ============================================================
        ipmi_timeout_secs=_env_int("IPMI_TIMEOUT_SECS", 2),
        ipmi_dimm_ttl=_env_int("IPMI_DIMM_TTL", 600),
        ipmi_min_refresh_interval_secs=_env_int("IPMI_MIN_REFRESH_INTERVAL_SECS", 600),
        ipmi_failure_backoff_secs=_env_int("IPMI_FAILURE_BACKOFF_SECS", 600),
        ipmi_soft_stale_secs=_env_int("IPMI_SOFT_STALE_SECS", 600),
        ipmi_hard_stale_secs=_env_int("IPMI_HARD_STALE_SECS", 600),
        expected_dimm_sensor_count=_env_int(
            "IPMI_EXPECTED_DIMM_SENSOR_COUNT",
            _env_int("EXPECTED_DIMM_SENSOR_COUNT", 12),
        ),
        ipmi_force_refresh=_env_int("IPMI_FORCE_REFRESH", 0),
        debug_dimm_always=_env_int("DEBUG_DIMM_ALWAYS", 0),
        dimm_alert_high=_env_int("DIMM_ALERT_HIGH", 85),
        dimm_alert_crit=_env_int("DIMM_ALERT_CRIT", 95),
        dimm_alert_jump=_env_int("DIMM_ALERT_JUMP", 15),
        dimm_alert_min_ok=_env_int("DIMM_ALERT_MIN_OK", 1),
        # ============================================================
        # Cache / Stale / Recovery
        # ============================================================
        stale_secs=_env_int("STALE_SECS", 60),
        # ============================================================
        # Lüfterkurven / Thermische Regelwerte
        # ============================================================
        front_min=_env_int("FRONT_MIN", 45),
        sock_min=_env_int("SOCK_MIN", 15),
        chip_min=_env_int("CHIP_MIN", 35),
        rear_min=_env_int("REAR_MIN", 40),
        rear_on_th=_env_int("REAR_ON_TH", 60),
        rear_off_th=_env_int("REAR_OFF_TH", 58),
        chip_hyst=_env_int("CHIP_HYST", 3),
        chip_down_hold=_env_int("CHIP_DOWN_HOLD", 30),
        boost1=_env_int("BOOST1", 75),
        boost2=_env_int("BOOST2", 78),
        boost3=_env_int("BOOST3", 80),
        # ============================================================
        # Logging / Debugging
        # ============================================================
        icons_enabled=_env_int("ICONS_ENABLED", 1),
        log_file=_env_str("LOG_FILE", ""),
        log_level=_env_str("LOG_LEVEL", "INFO").upper(),
        log_color_mode=_env_str("LOG_COLOR_MODE", "auto").strip().lower(),
        log_color_file=_env_int("LOG_COLOR_FILE", 1),
        log_max_width=_env_int("LOG_MAX_WIDTH", 120),
        force_color=_env_int("FORCE_COLOR", 0),
        raw_max_lines=_env_int("RAW_MAX_LINES", 120),
        raw_max_chars=_env_int("RAW_MAX_CHARS", 32768),
        delta_ok_c=_env_int("DELTA_OK_C", 3),
        delta_warn_c=_env_int("DELTA_WARN_C", 10),
        debug=_env_int("OCTO_DEBUG", _env_int("DEBUG", 0)),
        debug_matching=_env_int("DEBUG_MATCHING", 0),
        # ============================================================
        # Hardware / Sensorvergleich
        # ============================================================
        hwmon_driver_pattern=_env_str("HWMON_DRIVER_PATTERN", "w83795"),
        hwmon_device_name_pattern=_env_str("HWMON_DEVICE_NAME_PATTERN", "w83795"),
        sysfs_w83795_hwmon_override=_env_str("SYSFS_W83795_HWMON_OVERRIDE", ""),
        sysfs_w83795_zero_allowlist=_env_str("SYSFS_W83795_ZERO_ALLOWLIST", ""),
        octo_sensor1_label=_env_str("OCTO_SENSOR1_LABEL", "Sensor 1"),
        octo_sensor2_label=_env_str("OCTO_SENSOR2_LABEL", "Sensor 2"),
        sys_diff_warn=_env_int("SYS_DIFF_WARN", 3),
        sysfs_sensors_diff_warn=_env_int("SYSFS_SENSORS_DIFF_WARN", 3),
        # ============================================================
        # Audit / Wartungschecks
        # ============================================================
        audit_auto_install=_env_int("AUDIT_AUTO_INSTALL", 1),
        audit_pip_upgrade=_env_int("AUDIT_PIP_UPGRADE", 1),
        audit_tool_timeout_secs=_env_int("AUDIT_TOOL_TIMEOUT_SECS", 120),
        audit_venv_python=_env_str("AUDIT_VENV_PYTHON", ""),
        enable_postrun_audit=_env_int("ENABLE_POSTRUN_AUDIT", 0),
        audit_only=_env_int("AUDIT_ONLY", 0),
        # ============================================================
        # CLI / Test- und Runtime-Flags
        # ============================================================
        test=_env_int("TEST", 0),
        dryrun=_env_int("DRYRUN", 0),
        hardware_check=_env_int("HARDWARE_CHECK", 0),
    )

    # ============================================================
    # CLI-Overrides
    # ============================================================
    args = list(argv)
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--debug":
            cfg.debug = 1
        elif arg == "--test":
            cfg.test = 1
            cfg.debug = 1
        elif arg == "--dry-run":
            cfg.dryrun = 1
            cfg.debug = 1
        elif arg == "--seed-auto":
            cfg.seed_auto = 1
        elif arg == "--hardware-check":
            cfg.hardware_check = 1
        elif arg == "--audit-only":
            cfg.audit_only = 1
        elif arg == "--with-audit":
            cfg.enable_postrun_audit = 1
        elif arg == "--no-audit":
            cfg.enable_postrun_audit = 0
        elif arg.startswith("--log="):
            cfg.log_file = arg.split("=", 1)[1]
        elif arg.startswith("--log-level="):
            cfg.log_level = arg.split("=", 1)[1].upper()
        elif arg.startswith("--color="):
            mode = arg.split("=", 1)[1].strip().lower()
            if mode == "always":
                cfg.log_color_mode = "always"
                cfg.force_color = 0
            elif mode == "never":
                cfg.log_color_mode = "never"
                cfg.force_color = 0
            else:
                cfg.log_color_mode = "auto"
                cfg.force_color = 0
        elif arg.startswith("--fake="):
            val = arg.split("=", 1)[1]
            if val:
                cfg.fakes.append(val)
        elif arg == "--fake":
            if idx + 1 < len(args):
                idx += 1
                cfg.fakes.append(args[idx])
        idx += 1

    # ============================================================
    # Pfade / Persistente Laufzeitdaten
    # ============================================================
    cfg.state_file = Path(_env_str("STATE", str(cfg.state_file)))
    cfg.cache_dir = Path(_env_str("CACHE_DIR", str(cfg.cache_dir)))
    cfg.lock_file = Path(_env_str("LOCKFILE", str(cfg.lock_file)))
    cfg.sensor_hw_lock_file = Path(_env_str("SENSOR_HW_LOCKFILE", str(cfg.sensor_hw_lock_file)))
    cfg.hotpath_state_dir = Path(_env_str("HOTPATH_STATE_DIR", str(cfg.hotpath_state_dir)))
    cfg.sysfs_state_file = Path(_env_str("SYSFS_STATE_FILE", str(cfg.sysfs_state_file)))
    cfg.octo_state_file = Path(_env_str("OCTO_STATE_FILE", str(cfg.octo_state_file)))
    cfg.dimm_state_file = Path(_env_str("DIMM_STATE_FILE", str(cfg.dimm_state_file)))
    cfg.label_overrides_file = Path(_env_str("LABEL_OVERRIDES_FILE", str(cfg.label_overrides_file)))

    # ============================================================
    # Normalisierung: Logging / Debugging
    # ============================================================
    if cfg.log_color_mode not in ("auto", "always", "never"):
        if cfg.log_color_mode in ("on", "true", "1"):
            cfg.log_color_mode = "always"
        elif cfg.log_color_mode in ("off", "false", "0"):
            cfg.log_color_mode = "never"
        else:
            cfg.log_color_mode = "auto"

    if cfg.log_max_width < 80:
        cfg.log_max_width = 80
    if cfg.raw_max_lines < 1:
        cfg.raw_max_lines = 120
    if cfg.raw_max_chars < 1024:
        cfg.raw_max_chars = 32768
    if cfg.delta_ok_c < 0:
        cfg.delta_ok_c = 3
    if cfg.delta_warn_c < cfg.delta_ok_c:
        cfg.delta_warn_c = 10 if cfg.delta_ok_c <= 10 else cfg.delta_ok_c

    # ============================================================
    # Normalisierung: Allgemeine Laufzeit / Hauptloop
    # ============================================================
    if cfg.max_cycle_time_warn < 1:
        cfg.max_cycle_time_warn = 10
    if cfg.max_cycle_time_critical <= cfg.max_cycle_time_warn:
        cfg.max_cycle_time_critical = cfg.max_cycle_time_warn + 10

    # ============================================================
    # Normalisierung: Audit / Wartungschecks
    # ============================================================
    if cfg.audit_tool_timeout_secs < 1:
        cfg.audit_tool_timeout_secs = 120

    # ============================================================
    # Normalisierung: sensors (sicherheitskritisch)
    # ============================================================
    if cfg.sensors_refresh_min_interval_secs < 1:
        cfg.sensors_refresh_min_interval_secs = 600
    if cfg.sensors_sysfs_compare_enabled not in (0, 1):
        cfg.sensors_sysfs_compare_enabled = 1
    if cfg.sensors_sysfs_max_delta_c < 0:
        cfg.sensors_sysfs_max_delta_c = 8
    if cfg.sensors_plain_hard_stale_secs < cfg.sensors_refresh_min_interval_secs:
        cfg.sensors_plain_hard_stale_secs = cfg.sensors_refresh_min_interval_secs

    # ============================================================
    # Normalisierung: IPMI / DIMM-Temperaturen (nicht sicherheitskritisch)
    # ============================================================
    if cfg.ipmi_dimm_ttl < 600:
        cfg.ipmi_dimm_ttl = 600
    if cfg.ipmi_soft_stale_secs < 600:
        cfg.ipmi_soft_stale_secs = 600
    if cfg.ipmi_hard_stale_secs < cfg.ipmi_soft_stale_secs:
        cfg.ipmi_hard_stale_secs = cfg.ipmi_soft_stale_secs
    if cfg.ipmi_min_refresh_interval_secs < 600:
        cfg.ipmi_min_refresh_interval_secs = 600
    if cfg.ipmi_failure_backoff_secs < cfg.ipmi_min_refresh_interval_secs:
        cfg.ipmi_failure_backoff_secs = cfg.ipmi_min_refresh_interval_secs
    if cfg.expected_dimm_sensor_count < 1:
        cfg.expected_dimm_sensor_count = 12
    if cfg.ipmi_force_refresh not in (0, 1):
        cfg.ipmi_force_refresh = 0

    # ============================================================
    # Normalisierung: Sicherheits- und Shutdown-Logik
    # ============================================================
    if cfg.sensorfault_shutdown_runs < 1:
        cfg.sensorfault_shutdown_runs = 3
    if cfg.sensorfault_decay_step < 1:
        cfg.sensorfault_decay_step = 1
    if cfg.sensorfault_reset_after_secs < 0:
        cfg.sensorfault_reset_after_secs = 0
    if cfg.blindflight_missing_sources_threshold < 1:
        cfg.blindflight_missing_sources_threshold = 1
    if cfg.blindflight_missing_sources_threshold > 3:
        cfg.blindflight_missing_sources_threshold = 3

    return cfg
