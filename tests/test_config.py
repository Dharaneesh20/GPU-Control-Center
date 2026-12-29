"""Unit tests for UWSM config parsing, backup, and safe updates."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gpu_control_center.config import (
    MODE_DRM_VALUES,
    ConfigError,
    GPUMode,
    apply_gpu_mode,
    classify_drm_value,
    detect_active_session_mode,
    parse_aq_drm_devices,
    read_configured_mode,
    update_env_content,
)


class TestConfig(unittest.TestCase):
    def test_parse_and_classify_modes(self) -> None:
        intel_cfg = 'export AQ_DRM_DEVICES="/dev/dri/intel-primary"\n'
        nvidia_cfg = (
            'export AQ_DRM_DEVICES="/dev/dri/nvidia-primary:/dev/dri/intel-primary"\n'
        )
        self.assertEqual(
            classify_drm_value(parse_aq_drm_devices(intel_cfg)),
            GPUMode.INTEL,
        )
        self.assertEqual(
            classify_drm_value(parse_aq_drm_devices(nvidia_cfg)),
            GPUMode.NVIDIA,
        )

    def test_ignores_comments_and_uses_last_assignment(self) -> None:
        content = (
            '# export AQ_DRM_DEVICES="/dev/dri/nvidia-primary:/dev/dri/intel-primary"\n'
            'export ELECTRON_OZONE_PLATFORM_HINT=auto\n'
            'AQ_DRM_DEVICES=/dev/dri/intel-primary\n'
            'export AQ_DRM_DEVICES="/dev/dri/nvidia-primary:/dev/dri/intel-primary"\n'
        )
        self.assertEqual(
            parse_aq_drm_devices(content),
            MODE_DRM_VALUES[GPUMode.NVIDIA],
        )

    def test_preserves_unrelated_config_and_comments(self) -> None:
        original = (
            "# Hyprland UWSM environment\n"
            "export XDG_CURRENT_DESKTOP=Hyprland\n"
            'export AQ_DRM_DEVICES="/dev/dri/intel-primary"\n'
            "export QT_QPA_PLATFORM=wayland\n"
        )
        updated = update_env_content(original, MODE_DRM_VALUES[GPUMode.NVIDIA])
        expected = (
            "# Hyprland UWSM environment\n"
            "export XDG_CURRENT_DESKTOP=Hyprland\n"
            'export AQ_DRM_DEVICES="/dev/dri/nvidia-primary:/dev/dri/intel-primary"\n'
            "export QT_QPA_PLATFORM=wayland\n"
        )
        self.assertEqual(updated, expected)

    def test_appends_when_missing(self) -> None:
        original = "export FOO=bar\n"
        updated = update_env_content(original, MODE_DRM_VALUES[GPUMode.INTEL])
        self.assertEqual(
            updated,
            'export FOO=bar\nexport AQ_DRM_DEVICES="/dev/dri/intel-primary"\n',
        )

    def test_apply_creates_backup_and_updates_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "env-hyprland"
            backups = root / "backups"
            cfg.write_text(
                '# Keep me\nexport MY_VAR="1"\nexport AQ_DRM_DEVICES="/dev/dri/intel-primary"\n',
                encoding="utf-8",
            )

            result = apply_gpu_mode(
                GPUMode.NVIDIA,
                config_path=cfg,
                backup_dir=backups,
                validate_devices=False,
            )

            self.assertIsNotNone(result.backup_path)
            assert result.backup_path is not None
            self.assertTrue(result.backup_path.exists())
            self.assertIn("intel-primary", result.backup_path.read_text(encoding="utf-8"))

            mode, raw = read_configured_mode(cfg)
            self.assertEqual(mode, GPUMode.NVIDIA)
            self.assertEqual(raw, MODE_DRM_VALUES[GPUMode.NVIDIA])
            new_text = cfg.read_text(encoding="utf-8")
            self.assertIn("# Keep me", new_text)
            self.assertIn('export MY_VAR="1"', new_text)

    def test_detect_active_session_mode(self) -> None:
        mode, _ = detect_active_session_mode(
            {"AQ_DRM_DEVICES": "/dev/dri/intel-primary"}
        )
        self.assertEqual(mode, GPUMode.INTEL)
        unset_mode, _ = detect_active_session_mode({})
        self.assertEqual(unset_mode, GPUMode.UNSET)

    def test_rejects_unsupported_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ConfigError):
                apply_gpu_mode(
                    GPUMode.CUSTOM,
                    config_path=Path(tmp) / "env-hyprland",
                    validate_devices=False,
                )


if __name__ == "__main__":
    unittest.main()
