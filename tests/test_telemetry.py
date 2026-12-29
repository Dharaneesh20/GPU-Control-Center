"""Unit tests for hardware, power, and nvidia-smi telemetry parsing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gpu_control_center.telemetry import (
    parse_nvidia_smi_csv,
    read_ac_online,
    read_nvidia_runtime_status,
)


class TestTelemetry(unittest.TestCase):
    def test_parse_nvidia_smi_csv_valid(self) -> None:
        sample = "NVIDIA GeForce GTX 1650, 50.47, 12, 245, 4096, 8.15\n"
        telem = parse_nvidia_smi_csv(sample)
        self.assertTrue(telem.available)
        self.assertEqual(telem.name, "NVIDIA GeForce GTX 1650")
        self.assertAlmostEqual(telem.temperature_c or 0.0, 50.47)
        self.assertAlmostEqual(telem.utilization_pct or 0.0, 12.0)
        self.assertEqual(telem.memory_used_mib, 245)
        self.assertEqual(telem.memory_total_mib, 4096)
        self.assertAlmostEqual(telem.power_draw_w or 0.0, 8.15)

    def test_parse_nvidia_smi_csv_na_fields(self) -> None:
        sample = "NVIDIA GeForce GTX 1650, 42, [N/A], 1, 4096, N/A\n"
        telem = parse_nvidia_smi_csv(sample)
        self.assertTrue(telem.available)
        self.assertIsNone(telem.utilization_pct)
        self.assertIsNone(telem.power_draw_w)

    def test_read_ac_online(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "online"
            p.write_text("1\n", encoding="utf-8")
            self.assertTrue(read_ac_online(p))
            p.write_text("0\n", encoding="utf-8")
            self.assertFalse(read_ac_online(p))
            self.assertIsNone(read_ac_online(Path(tmp) / "missing"))

    def test_read_nvidia_runtime_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "runtime_status"
            p.write_text("suspended\n", encoding="utf-8")
            self.assertEqual(read_nvidia_runtime_status(p), "suspended")
            p.write_text("active\n", encoding="utf-8")
            self.assertEqual(read_nvidia_runtime_status(p), "active")


if __name__ == "__main__":
    unittest.main()
