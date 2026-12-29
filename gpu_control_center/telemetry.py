"""System hardware, power, and GPU telemetry readers."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import INTEL_DRM_DEVICE, NVIDIA_DRM_DEVICE

AC_ONLINE_PATH = Path("/sys/class/power_supply/ACAD/online")
NVIDIA_RUNTIME_STATUS_PATH = Path(
    "/sys/bus/pci/devices/0000:01:00.0/power/runtime_status"
)


@dataclass(frozen=True)
class DRMDeviceStatus:
    """Availability and resolved card target for a DRM symlink."""

    symlink_path: str
    available: bool
    resolved_target: Optional[str]


@dataclass(frozen=True)
class NvidiaTelemetry:
    """Telemetry reported by nvidia-smi when the GPU is active."""

    available: bool
    name: Optional[str] = None
    temperature_c: Optional[float] = None
    utilization_pct: Optional[float] = None
    memory_used_mib: Optional[int] = None
    memory_total_mib: Optional[int] = None
    power_draw_w: Optional[float] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class SystemSnapshot:
    """Complete point-in-time hardware and power snapshot."""

    intel_device: DRMDeviceStatus
    nvidia_device: DRMDeviceStatus
    ac_online: Optional[bool]
    nvidia_runtime_status: Optional[str]
    nvidia_telemetry: NvidiaTelemetry
    uwsm_logout_available: bool


def inspect_drm_device(symlink_path: str) -> DRMDeviceStatus:
    """Check whether a DRM device path exists and resolve its target name."""
    path = Path(symlink_path)
    if not path.exists():
        return DRMDeviceStatus(
            symlink_path=symlink_path,
            available=False,
            resolved_target=None,
        )
    try:
        resolved = os.path.realpath(path)
        target_name = Path(resolved).name
    except OSError:
        target_name = None
    return DRMDeviceStatus(
        symlink_path=symlink_path,
        available=True,
        resolved_target=target_name,
    )


def read_ac_online(path: Path = AC_ONLINE_PATH) -> Optional[bool]:
    """Read AC adapter status from sysfs (True=AC, False=Battery, None=Unknown)."""
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if raw == "1":
        return True
    if raw == "0":
        return False
    return None


def read_nvidia_runtime_status(
    path: Path = NVIDIA_RUNTIME_STATUS_PATH,
) -> Optional[str]:
    """Read NVIDIA PCI runtime power status without waking the device."""
    try:
        raw = path.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    return raw or None


def _parse_float(value: str) -> Optional[float]:
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in {"[n/a]", "n/a", "[not supported]"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_int(value: str) -> Optional[int]:
    parsed = _parse_float(value)
    return int(round(parsed)) if parsed is not None else None


def parse_nvidia_smi_csv(output: str) -> NvidiaTelemetry:
    """Parse CSV output from nvidia-smi."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return NvidiaTelemetry(available=False, error="Empty nvidia-smi output")

    parts = [part.strip() for part in lines[0].split(",")]
    if len(parts) < 5:
        return NvidiaTelemetry(
            available=False,
            error="Unexpected nvidia-smi output format",
        )

    return NvidiaTelemetry(
        available=True,
        name=parts[0] or None,
        temperature_c=_parse_float(parts[1]),
        utilization_pct=_parse_float(parts[2]),
        memory_used_mib=_parse_int(parts[3]),
        memory_total_mib=_parse_int(parts[4]),
        power_draw_w=_parse_float(parts[5]) if len(parts) > 5 else None,
    )


def query_nvidia_smi(timeout_sec: float = 3.0) -> NvidiaTelemetry:
    """Query NVIDIA GPU telemetry using nvidia-smi."""
    if not shutil.which("nvidia-smi"):
        return NvidiaTelemetry(available=False, error="nvidia-smi not found")

    cmd = [
        "nvidia-smi",
        "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
        "--format=csv,noheader,nounits",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return NvidiaTelemetry(available=False, error=str(exc))

    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        return NvidiaTelemetry(available=False, error=err)

    return parse_nvidia_smi_csv(proc.stdout)


def check_uwsm_logout_available(timeout_sec: float = 2.0) -> bool:
    """Return True if uwsm is installed and managing an active compositor."""
    if not shutil.which("uwsm"):
        return False
    try:
        proc = subprocess.run(
            ["uwsm", "check", "is-active"],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def invoke_uwsm_logout() -> tuple[bool, str]:
    """Safely request UWSM to stop the active compositor session."""
    if not check_uwsm_logout_available():
        return (
            False,
            "Active UWSM session not detected. Please log out manually.",
        )
    try:
        subprocess.Popen(
            ["uwsm", "stop"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, "UWSM logout initiated."
    except OSError as exc:
        return False, f"Failed to invoke uwsm stop: {exc}"


def collect_snapshot(force_nvidia_smi: bool = False) -> SystemSnapshot:
    """Collect a full hardware and power snapshot.

    When NVIDIA runtime_status is 'suspended', nvidia-smi is skipped unless
    force_nvidia_smi=True so the GPU is not woken from runtime suspend.
    """
    intel_dev = inspect_drm_device(INTEL_DRM_DEVICE)
    nvidia_dev = inspect_drm_device(NVIDIA_DRM_DEVICE)
    ac_online = read_ac_online()
    runtime_status = read_nvidia_runtime_status()

    if runtime_status == "suspended" and not force_nvidia_smi:
        telemetry = NvidiaTelemetry(
            available=False,
            error="GPU is suspended",
        )
    else:
        telemetry = query_nvidia_smi()

    return SystemSnapshot(
        intel_device=intel_dev,
        nvidia_device=nvidia_dev,
        ac_online=ac_online,
        nvidia_runtime_status=runtime_status,
        nvidia_telemetry=telemetry,
        uwsm_logout_available=check_uwsm_logout_available(),
    )
