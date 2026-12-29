"""UWSM Hyprland configuration management for GPU mode switching."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


class GPUMode(str, Enum):
    """Supported Hyprland AQ_DRM_DEVICES modes."""

    INTEL = "intel"
    NVIDIA = "nvidia"
    CUSTOM = "custom"
    UNSET = "unset"

    @property
    def label(self) -> str:
        return {
            GPUMode.INTEL: "Intel Mode",
            GPUMode.NVIDIA: "NVIDIA Mode",
            GPUMode.CUSTOM: "Custom Configuration",
            GPUMode.UNSET: "Not Configured",
        }[self]


INTEL_DRM_DEVICE = "/dev/dri/intel-primary"
NVIDIA_DRM_DEVICE = "/dev/dri/nvidia-primary"

MODE_DRM_VALUES: dict[GPUMode, str] = {
    GPUMode.INTEL: INTEL_DRM_DEVICE,
    GPUMode.NVIDIA: f"{NVIDIA_DRM_DEVICE}:{INTEL_DRM_DEVICE}",
}

DEFAULT_ENV_PATH = Path.home() / ".config" / "uwsm" / "env-hyprland"
DEFAULT_BACKUP_DIR = Path.home() / ".config" / "uwsm" / "backups"

_AQ_DRM_LINE_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<export>export[ \t]+)?AQ_DRM_DEVICES=(?P<value>.*)$"
)


@dataclass(frozen=True)
class ApplyResult:
    """Result of applying a GPU mode to the UWSM environment file."""

    mode: GPUMode
    config_path: Path
    backup_path: Optional[Path]
    drm_value: str


class ConfigError(RuntimeError):
    """Raised when reading, validating, or updating UWSM config fails."""


def _strip_quotes(raw_value: str) -> str:
    """Strip matching surrounding quotes and trailing inline comments."""
    val = raw_value.strip()
    if not val:
        return ""
    if val[0] in ('"', "'"):
        quote = val[0]
        end_idx = val.find(quote, 1)
        if end_idx != -1:
            return val[1:end_idx]
        return val[1:]
    # Unquoted value: strip trailing inline comment if preceded by whitespace
    comment_split = re.split(r"[ \t]+#", val, maxsplit=1)
    return comment_split[0].strip()


def classify_drm_value(value: Optional[str]) -> GPUMode:
    """Classify an AQ_DRM_DEVICES string into a GPUMode."""
    if value is None or not value.strip():
        return GPUMode.UNSET
    normalized = value.strip()
    if normalized == MODE_DRM_VALUES[GPUMode.INTEL]:
        return GPUMode.INTEL
    if normalized == MODE_DRM_VALUES[GPUMode.NVIDIA]:
        return GPUMode.NVIDIA
    return GPUMode.CUSTOM


def parse_aq_drm_devices(content: str) -> Optional[str]:
    """Extract the active AQ_DRM_DEVICES value from env-hyprland content.

    If multiple active assignments exist, the last one wins (matching shell
    sourcing semantics).
    """
    found: Optional[str] = None
    for line in content.splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _AQ_DRM_LINE_RE.match(line)
        if match:
            found = _strip_quotes(match.group("value"))
    return found


def read_configured_mode(
    config_path: Path = DEFAULT_ENV_PATH,
) -> tuple[GPUMode, Optional[str]]:
    """Read the configured GPU mode and raw AQ_DRM_DEVICES value from disk."""
    if not config_path.exists():
        return GPUMode.UNSET, None
    try:
        content = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Failed to read {config_path}: {exc}") from exc

    raw_value = parse_aq_drm_devices(content)
    return classify_drm_value(raw_value), raw_value


def detect_active_session_mode(
    env: Optional[dict[str, str]] = None,
) -> tuple[GPUMode, Optional[str]]:
    """Detect the GPU mode active in the current Hyprland/UWSM session."""
    source = env if env is not None else os.environ
    raw_value = source.get("AQ_DRM_DEVICES")
    return classify_drm_value(raw_value), raw_value


def validate_devices_for_mode(mode: GPUMode) -> None:
    """Ensure required DRM device symlinks exist before applying a mode."""
    if mode not in MODE_DRM_VALUES:
        raise ConfigError(f"Unsupported target mode: {mode.value}")

    if not Path(INTEL_DRM_DEVICE).exists():
        raise ConfigError(
            f"Intel DRM device not found: {INTEL_DRM_DEVICE}"
        )
    if mode == GPUMode.NVIDIA and not Path(NVIDIA_DRM_DEVICE).exists():
        raise ConfigError(
            f"NVIDIA DRM device not found: {NVIDIA_DRM_DEVICE}"
        )


def create_timestamped_backup(
    config_path: Path,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
) -> Optional[Path]:
    """Create a timestamped backup of config_path if it exists."""
    if not config_path.exists():
        return None

    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = backup_dir / f"{config_path.name}.{timestamp}.bak"
    counter = 1
    while backup_path.exists():
        backup_path = backup_dir / f"{config_path.name}.{timestamp}-{counter}.bak"
        counter += 1

    try:
        shutil.copy2(config_path, backup_path)
    except OSError as exc:
        raise ConfigError(f"Failed to create backup at {backup_path}: {exc}") from exc
    return backup_path


def update_env_content(existing_content: str, target_drm_value: str) -> str:
    """Update or append AQ_DRM_DEVICES while preserving all other lines."""
    new_line = f'export AQ_DRM_DEVICES="{target_drm_value}"'
    if not existing_content:
        return new_line + "\n"

    lines = existing_content.splitlines(keepends=True)
    last_match_idx: Optional[int] = None

    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if _AQ_DRM_LINE_RE.match(line.rstrip("\r\n")):
            last_match_idx = idx

    if last_match_idx is not None:
        original = lines[last_match_idx]
        line_ending = "\n"
        if original.endswith("\r\n"):
            line_ending = "\r\n"
        elif not original.endswith("\n"):
            line_ending = "\n"
        match = _AQ_DRM_LINE_RE.match(original.rstrip("\r\n"))
        indent = match.group("indent") if match else ""
        lines[last_match_idx] = f'{indent}{new_line}{line_ending}'
        return "".join(lines)

    # Append cleanly if AQ_DRM_DEVICES was not present.
    result = existing_content
    if not result.endswith("\n"):
        result += "\n"
    return result + new_line + "\n"


def _atomic_write_text(target_path: Path, content: str) -> None:
    """Write text atomically using a temporary file in the same directory."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if target_path.exists():
            shutil.copymode(target_path, tmp_path)
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def apply_gpu_mode(
    mode: GPUMode,
    config_path: Path = DEFAULT_ENV_PATH,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    validate_devices: bool = True,
) -> ApplyResult:
    """Validate devices, back up config, and safely update AQ_DRM_DEVICES."""
    if mode not in MODE_DRM_VALUES:
        raise ConfigError(f"Cannot apply mode: {mode.value}")

    if validate_devices:
        validate_devices_for_mode(mode)

    existing_content = ""
    if config_path.exists():
        try:
            existing_content = config_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(f"Failed to read {config_path}: {exc}") from exc

    backup_path = create_timestamped_backup(config_path, backup_dir=backup_dir)
    target_drm_value = MODE_DRM_VALUES[mode]
    updated_content = update_env_content(existing_content, target_drm_value)

    try:
        _atomic_write_text(config_path, updated_content)
    except OSError as exc:
        raise ConfigError(f"Failed to write {config_path}: {exc}") from exc

    return ApplyResult(
        mode=mode,
        config_path=config_path,
        backup_path=backup_path,
        drm_value=target_drm_value,
    )
