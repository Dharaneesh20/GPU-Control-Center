# GPU Control Center

A lightweight native **GTK4 / libadwaita** desktop application for **Omarchy Linux** (Arch Linux + Hyprland + UWSM) to manually switch Hyprland's primary DRM renderer between **Intel Mode** and **NVIDIA Mode**.

![GPU Control Center](png/GPU-Control-Center.png)

## Features

- **Manual Mode Selection**: Choose between:
  - **Intel Mode** (`export AQ_DRM_DEVICES="/dev/dri/intel-primary"`): Battery-friendly desktop allowing the NVIDIA GPU to enter runtime suspend when idle.
  - **NVIDIA Mode** (`export AQ_DRM_DEVICES="/dev/dri/nvidia-primary:/dev/dri/intel-primary"`): NVIDIA-first desktop for gaming, animations, and GPU-intensive workloads, with Intel available for the internal display.
- **Configured vs. Active Session Clarity**: Separately displays the configured mode in `~/.config/uwsm/env-hyprland` and the active renderer in the current Hyprland session (`AQ_DRM_DEVICES`).
- **Live Hardware & Power Status**:
  - DRM device availability (`/dev/dri/intel-primary` and `/dev/dri/nvidia-primary`) and resolved card targets.
  - AC adapter status from `/sys/class/power_supply/ACAD/online`.
  - NVIDIA PCI runtime power state from `/sys/bus/pci/devices/0000:01:00.0/power/runtime_status`.
  - NVIDIA temperature, GPU utilization, VRAM usage, and power draw via `nvidia-smi` when active (automatically paused when `runtime_status` is `suspended` so polling does not wake the GPU).
- **Safe Configuration Updates**:
  - Preserves all unrelated variables, comments, and formatting in `~/.config/uwsm/env-hyprland`.
  - Creates a timestamped backup in `~/.config/uwsm/backups/` before writing.
  - Validates required DRM device symlinks before applying.
  - Uses atomic file replacement and never requires `sudo`.
- **Safe Session Logout**: Offers a confirmation-gated **Log Out Now** action (`uwsm stop`) when an active UWSM session is detected. Never force-kills Hyprland.

## Requirements

- **OS / Compositor**: Arch Linux / Omarchy Linux with Hyprland and `uwsm`
- **Python**: Python 3
- **GUI Bindings**: `python-gobject` (`gi`), `gtk4`, `libadwaita`
- **DRM Symlinks**: Persistent udev symlinks at `/dev/dri/intel-primary` and `/dev/dri/nvidia-primary`
- **Optional**: `nvidia-smi` (for live NVIDIA telemetry)

## Installation

No `sudo` is required. Clone the repository and run `install.sh` from the repository root:

```bash
git clone https://github.com/Dharaneesh20/GPU-Control-Center.git
cd GPU-Control-Center
chmod +x install.sh uninstall.sh bin/gpu-control-center
./install.sh
```

This installs:
- Executable launcher: `~/.local/bin/gpu-control-center`
- Application package: `~/.local/share/gpu-control-center/`
- Desktop entry: `~/.local/share/applications/gpu-control-center.desktop`
- Icon: `~/.local/share/icons/hicolor/scalable/apps/gpu-control-center.svg`

## Usage

Launch **GPU Control Center** from your application launcher or run from a terminal:

```bash
gpu-control-center
```

1. Review the **Configured Mode** (from `~/.config/uwsm/env-hyprland`), **Active Session** (`AQ_DRM_DEVICES`), and live hardware/power telemetry.
2. Select either **Intel Mode** (`Intel UHD Graphics 630`) or **NVIDIA Mode** (`NVIDIA GeForce GTX 1650`).
3. Click **Apply GPU Mode** to validate the DRM device symlinks, back up `~/.config/uwsm/env-hyprland`, and update `AQ_DRM_DEVICES` atomically.
4. Log out (using **Log Out Now** or your normal UWSM logout) and start a new Hyprland session for the new renderer to take effect.

## Rollback

Before every modification, a timestamped backup is saved to:

```text
~/.config/uwsm/backups/env-hyprland.YYYYMMDD-HHMMSS.bak
```

To roll back to a previous configuration:

```bash
cp ~/.config/uwsm/backups/env-hyprland.YYYYMMDD-HHMMSS.bak ~/.config/uwsm/env-hyprland
```

Then log out and start a new Hyprland session.

## Project Structure

```text
.
├── assets/                 # Desktop entry and SVG application icon
├── bin/                    # Launcher script (gpu-control-center)
├── gpu_control_center/     # Core Python package (config, telemetry, GTK4/Adw UI)
├── png/                    # Application screenshots
├── tests/                  # Unit tests for config and telemetry modules
├── install.sh              # User-local installer
├── uninstall.sh            # User-local uninstaller
├── LICENSE                 # MIT License
└── SECURITY.md             # Security policy and reporting guidelines
```

### Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Uninstallation

```bash
./uninstall.sh
```

Uninstalling removes the application files and desktop launcher while preserving `~/.config/uwsm/env-hyprland` and its backups.

## Security

Please see [SECURITY.md](SECURITY.md) for our security design and how to report vulnerabilities.

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
