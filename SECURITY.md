# Security Policy

## Supported Versions

Only the latest commit on the default branch is actively supported with security updates.

| Version | Supported |
| ------- | --------- |
| Latest (`main`) | Yes |

## Reporting a Vulnerability

If you discover a security vulnerability in **GPU Control Center**, please report it responsibly:

1. **Do not** open a public GitHub issue with exploit details.
2. Contact the maintainer directly:
   - **GitHub**: [@Dharaneesh20](https://github.com/Dharaneesh20)
   - **Email**: [dharaneeshrs777@gmail.com](mailto:dharaneeshrs777@gmail.com)
3. Include:
   - A clear description of the issue and potential impact.
   - Steps to reproduce or a minimal proof of concept.
   - Your environment details (distro, Python version, Hyprland/UWSM version).

You can expect an acknowledgment within a few days and a coordinated fix before any public disclosure.

## Security Design & Threat Model

GPU Control Center is designed to run entirely with standard user privileges:

- **No `sudo` or Root Privileges**: Installation (`install.sh`) and runtime only touch user-owned directories (`~/.local/bin`, `~/.local/share`, `~/.config/uwsm/`) and read-only sysfs/DRM paths.
- **Safe File Updates**: Modifications to `~/.config/uwsm/env-hyprland` validate target DRM symlinks (`/dev/dri/intel-primary`, `/dev/dri/nvidia-primary`), create a timestamped backup in `~/.config/uwsm/backups/`, and use atomic file replacement.
- **No Shell Execution in Telemetry or Session Control**: Subprocess calls (`nvidia-smi`, `uwsm stop`) use explicit argument lists without `shell=True`.
- **Safe Session Logout**: Session termination is confirmation-gated and uses `uwsm stop` rather than force-killing compositor processes.
