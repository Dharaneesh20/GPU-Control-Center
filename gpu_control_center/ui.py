"""GTK4 + libadwaita user interface for GPU Control Center."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from .config import (  # noqa: E402
    DEFAULT_ENV_PATH,
    MODE_DRM_VALUES,
    ConfigError,
    GPUMode,
    apply_gpu_mode,
    detect_active_session_mode,
    read_configured_mode,
)
from .telemetry import (  # noqa: E402
    SystemSnapshot,
    collect_snapshot,
    invoke_uwsm_logout,
)

STYLE_PATH = Path(__file__).with_name("style.css")
POLL_INTERVAL_SECONDS = 5


class GPUCard(Gtk.Box):
    """Selectable GPU mode card."""

    def __init__(
        self,
        mode: GPUMode,
        title: str,
        subtitle: str,
        description: str,
        drm_target: str,
        on_select,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.mode = mode
        self._on_select = on_select

        self.add_css_class("gpu-card")
        self.set_hexpand(True)
        self.set_cursor_from_name("pointer")

        click = Gtk.GestureClick.new()
        click.connect("released", lambda *_args: self._on_select(self.mode))
        self.add_controller(click)

        # Header row: Title + Status Badge
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)

        self.title_label = Gtk.Label(label=title, xalign=0)
        self.title_label.add_css_class("gpu-title")
        self.subtitle_label = Gtk.Label(label=subtitle, xalign=0)
        self.subtitle_label.add_css_class("gpu-subtitle")

        title_box.append(self.title_label)
        title_box.append(self.subtitle_label)

        self.state_badge = Gtk.Label(label="Available")
        self.state_badge.add_css_class("badge")
        self.state_badge.add_css_class("badge-muted")
        self.state_badge.set_valign(Gtk.Align.START)

        header.append(title_box)
        header.append(self.state_badge)
        self.append(header)

        # Description
        desc_label = Gtk.Label(label=description, xalign=0)
        desc_label.set_wrap(True)
        desc_label.add_css_class("gpu-desc")
        self.append(desc_label)

        # Availability + device info
        self.device_label = Gtk.Label(label="Checking device...", xalign=0)
        self.device_label.set_wrap(True)
        self.device_label.add_css_class("status-note")
        self.append(self.device_label)

        # Target AQ_DRM_DEVICES chip
        target_label = Gtk.Label(label=f'AQ_DRM_DEVICES="{drm_target}"', xalign=0)
        target_label.set_wrap(True)
        target_label.set_selectable(True)
        target_label.add_css_class("mono-chip")
        self.append(target_label)

    def set_selected(self, selected: bool) -> None:
        if selected:
            self.add_css_class("selected")
        else:
            self.remove_css_class("selected")

    def update_badges(
        self,
        *,
        is_configured: bool,
        is_active_session: bool,
        is_selected: bool,
        device_text: str,
        device_available: bool,
    ) -> None:
        self.device_label.set_text(device_text)

        for cls in ("badge-accent", "badge-ok", "badge-warn", "badge-muted", "badge-error"):
            self.state_badge.remove_css_class(cls)

        if not device_available:
            self.state_badge.set_text("Device Missing")
            self.state_badge.add_css_class("badge-error")
        elif is_configured and is_active_session:
            self.state_badge.set_text("Active & Configured")
            self.state_badge.add_css_class("badge-ok")
        elif is_configured:
            self.state_badge.set_text("Configured (Next Session)")
            self.state_badge.add_css_class("badge-warn")
        elif is_active_session:
            self.state_badge.set_text("Active in Session")
            self.state_badge.add_css_class("badge-accent")
        elif is_selected:
            self.state_badge.set_text("Selected")
            self.state_badge.add_css_class("badge-accent")
        else:
            self.state_badge.set_text("Available")
            self.state_badge.add_css_class("badge-muted")


class GPUControlWindow(Adw.ApplicationWindow):
    """Main window for GPU Control Center."""

    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="GPU Control Center")
        self.set_default_size(800, 650)
        self.set_size_request(680, 560)
        self.add_css_class("gpu-window")

        self._configured_mode: GPUMode = GPUMode.UNSET
        self._active_session_mode: GPUMode = GPUMode.UNSET
        self._selected_mode: GPUMode = GPUMode.INTEL
        self._snapshot: Optional[SystemSnapshot] = None
        self._apply_succeeded_since_launch = False
        self._refresh_in_flight = False

        self._build_ui()
        self._load_initial_state()

        GLib.timeout_add_seconds(POLL_INTERVAL_SECONDS, self._on_poll_timer)

    def _build_ui(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar_view)

        header = Adw.HeaderBar()
        header.add_css_class("gpu-header")
        header.set_title_widget(Adw.WindowTitle(
            title="GPU Control Center",
            subtitle="Hyprland & UWSM Graphics Mode",
        ))

        self.refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        self.refresh_btn.set_tooltip_text("Refresh hardware and telemetry")
        self.refresh_btn.connect("clicked", lambda *_: self._trigger_refresh(force_nvidia=True))
        header.pack_end(self.refresh_btn)

        toolbar_view.add_top_bar(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        toolbar_view.set_content(scroll)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(820)
        clamp.set_margin_top(18)
        clamp.set_margin_bottom(22)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(root)

        # 1. Status Summary Panel
        summary_panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        summary_panel.add_css_class("glass-panel")
        summary_panel.set_homogeneous(True)

        self.configured_metric = self._make_metric_col("CONFIGURED MODE")
        self.active_metric = self._make_metric_col("ACTIVE SESSION RENDERER")
        self.power_metric = self._make_metric_col("POWER SOURCE")
        self.nvidia_power_metric = self._make_metric_col("NVIDIA RUNTIME POWER")

        summary_panel.append(self.configured_metric[0])
        summary_panel.append(self.active_metric[0])
        summary_panel.append(self.power_metric[0])
        summary_panel.append(self.nvidia_power_metric[0])
        root.append(summary_panel)

        # 2. Restart-required banner (hidden unless needed)
        self.restart_banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.restart_banner.add_css_class("restart-banner")
        self.restart_banner.set_visible(False)

        banner_text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        banner_text_box.set_hexpand(True)
        banner_title = Gtk.Label(label="Session restart required", xalign=0)
        banner_title.add_css_class("restart-title")
        self.banner_body = Gtk.Label(
            label="The selected GPU renderer takes effect only after logging out and starting a new Hyprland session.",
            xalign=0,
        )
        self.banner_body.set_wrap(True)
        self.banner_body.add_css_class("restart-body")
        banner_text_box.append(banner_title)
        banner_text_box.append(self.banner_body)

        self.logout_btn = Gtk.Button(label="Log Out Now")
        self.logout_btn.add_css_class("logout-button")
        self.logout_btn.set_valign(Gtk.Align.CENTER)
        self.logout_btn.connect("clicked", self._on_logout_clicked)

        self.restart_banner.append(banner_text_box)
        self.restart_banner.append(self.logout_btn)
        root.append(self.restart_banner)

        # 3. GPU Selection Section
        mode_heading = Gtk.Label(label="GRAPHICS MODE", xalign=0)
        mode_heading.add_css_class("section-heading")
        root.append(mode_heading)

        cards_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        cards_row.set_homogeneous(True)

        self.intel_card = GPUCard(
            mode=GPUMode.INTEL,
            title="Intel UHD Graphics 630",
            subtitle="Intel Mode — Battery-friendly desktop",
            description=(
                "Runs Hyprland on integrated Intel graphics and allows the "
                "discrete NVIDIA GPU to enter runtime suspend when idle."
            ),
            drm_target=MODE_DRM_VALUES[GPUMode.INTEL],
            on_select=self._on_card_selected,
        )
        self.nvidia_card = GPUCard(
            mode=GPUMode.NVIDIA,
            title="NVIDIA GeForce GTX 1650",
            subtitle="NVIDIA Mode — High-performance desktop",
            description=(
                "Runs Hyprland and Quickshell on the NVIDIA GPU for gaming, "
                "animations, and GPU-intensive workloads, with Intel driving the internal panel."
            ),
            drm_target=MODE_DRM_VALUES[GPUMode.NVIDIA],
            on_select=self._on_card_selected,
        )

        cards_row.append(self.intel_card)
        cards_row.append(self.nvidia_card)
        root.append(cards_row)

        # 4. NVIDIA Telemetry Panel
        telem_heading = Gtk.Label(label="NVIDIA TELEMETRY", xalign=0)
        telem_heading.add_css_class("section-heading")
        root.append(telem_heading)

        telem_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        telem_box.add_css_class("glass-panel")

        telem_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        telem_grid.set_homogeneous(True)

        self.telem_status = self._make_metric_col("RUNTIME STATE")
        self.telem_temp = self._make_metric_col("TEMPERATURE")
        self.telem_util = self._make_metric_col("GPU UTILISATION")
        self.telem_vram = self._make_metric_col("VRAM USAGE")

        telem_grid.append(self.telem_status[0])
        telem_grid.append(self.telem_temp[0])
        telem_grid.append(self.telem_util[0])
        telem_grid.append(self.telem_vram[0])
        telem_box.append(telem_grid)

        self.telem_note = Gtk.Label(label="", xalign=0)
        self.telem_note.set_wrap(True)
        self.telem_note.add_css_class("status-note")
        self.telem_note.set_visible(False)
        telem_box.append(self.telem_note)

        root.append(telem_box)

        # 5. Footer: Config path / feedback + Apply button
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        footer.add_css_class("glass-panel")

        footer_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        footer_info.set_hexpand(True)

        config_path_label = Gtk.Label(
            label=f"Configuration file: {DEFAULT_ENV_PATH}",
            xalign=0,
        )
        config_path_label.add_css_class("status-note")
        config_path_label.set_selectable(True)

        self.feedback_label = Gtk.Label(
            label="Select a GPU mode and click Apply GPU Mode to update your next session.",
            xalign=0,
        )
        self.feedback_label.set_wrap(True)
        self.feedback_label.add_css_class("status-note")

        footer_info.append(config_path_label)
        footer_info.append(self.feedback_label)

        self.apply_btn = Gtk.Button(label="Apply GPU Mode")
        self.apply_btn.add_css_class("apply-button")
        self.apply_btn.set_valign(Gtk.Align.CENTER)
        self.apply_btn.connect("clicked", self._on_apply_clicked)

        footer.append(footer_info)
        footer.append(self.apply_btn)
        root.append(footer)

    @staticmethod
    def _make_metric_col(title: str) -> tuple[Gtk.Box, Gtk.Label]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        lbl_title = Gtk.Label(label=title, xalign=0)
        lbl_title.add_css_class("metric-label")
        lbl_val = Gtk.Label(label="--", xalign=0)
        lbl_val.add_css_class("metric-value")
        lbl_val.set_wrap(True)
        box.append(lbl_title)
        box.append(lbl_val)
        return box, lbl_val

    def _load_initial_state(self) -> None:
        self._reload_modes()
        if self._configured_mode in (GPUMode.INTEL, GPUMode.NVIDIA):
            self._selected_mode = self._configured_mode
        elif self._active_session_mode in (GPUMode.INTEL, GPUMode.NVIDIA):
            self._selected_mode = self._active_session_mode
        else:
            self._selected_mode = GPUMode.INTEL

        self._render_state()
        self._trigger_refresh(force_nvidia=False)

    def _reload_modes(self) -> None:
        try:
            self._configured_mode, _ = read_configured_mode()
        except ConfigError as exc:
            self._configured_mode = GPUMode.UNSET
            self._set_feedback(str(exc), is_error=True)

        self._active_session_mode, _ = detect_active_session_mode()

    def _on_poll_timer(self) -> bool:
        self._trigger_refresh(force_nvidia=False)
        return True

    def _trigger_refresh(self, force_nvidia: bool) -> None:
        if self._refresh_in_flight:
            return
        self._refresh_in_flight = True

        def worker() -> None:
            snap = collect_snapshot(force_nvidia_smi=force_nvidia)
            GLib.idle_add(self._on_snapshot_ready, snap)

        threading.Thread(target=worker, daemon=True).start()

    def _on_snapshot_ready(self, snap: SystemSnapshot) -> bool:
        self._refresh_in_flight = False
        self._snapshot = snap
        self._reload_modes()
        self._render_state()
        return False

    def _on_card_selected(self, mode: GPUMode) -> None:
        self._selected_mode = mode
        self._render_state()

    def _set_feedback(self, message: str, *, is_error: bool = False, is_success: bool = False) -> None:
        for cls in ("status-note", "status-error", "status-success"):
            self.feedback_label.remove_css_class(cls)
        if is_error:
            self.feedback_label.add_css_class("status-error")
        elif is_success:
            self.feedback_label.add_css_class("status-success")
        else:
            self.feedback_label.add_css_class("status-note")
        self.feedback_label.set_text(message)

    def _render_state(self) -> None:
        self.configured_metric[1].set_text(self._configured_mode.label)
        self.active_metric[1].set_text(
            self._active_session_mode.label
            if self._active_session_mode != GPUMode.UNSET
            else "Unknown (unset)"
        )

        self.intel_card.set_selected(self._selected_mode == GPUMode.INTEL)
        self.nvidia_card.set_selected(self._selected_mode == GPUMode.NVIDIA)

        snap = self._snapshot
        intel_avail = snap.intel_device.available if snap else False
        nvidia_avail = snap.nvidia_device.available if snap else False

        if snap:
            if snap.ac_online is True:
                self.power_metric[1].set_text("AC Connected")
            elif snap.ac_online is False:
                self.power_metric[1].set_text("On Battery")
            else:
                self.power_metric[1].set_text("Unknown")

            rt = (snap.nvidia_runtime_status or "unknown").capitalize()
            self.nvidia_power_metric[1].set_text(rt)
            self.telem_status[1].set_text(rt)

            # Card device details
            intel_target = (
                f"{snap.intel_device.symlink_path} -> {snap.intel_device.resolved_target}"
                if intel_avail
                else f"{snap.intel_device.symlink_path} (not found)"
            )
            nvidia_target = (
                f"{snap.nvidia_device.symlink_path} -> {snap.nvidia_device.resolved_target}"
                if nvidia_avail
                else f"{snap.nvidia_device.symlink_path} (not found)"
            )

            # Telemetry fields
            telem = snap.nvidia_telemetry
            if snap.nvidia_runtime_status == "suspended" and not telem.available:
                self.telem_temp[1].set_text("--")
                self.telem_util[1].set_text("--")
                self.telem_vram[1].set_text("--")
                self.telem_note.set_text(
                    "NVIDIA GPU is in runtime suspend. Automatic telemetry polling is paused to preserve power."
                )
                self.telem_note.set_visible(True)
            elif telem.available:
                self.telem_temp[1].set_text(
                    f"{telem.temperature_c:.0f} °C" if telem.temperature_c is not None else "--"
                )
                self.telem_util[1].set_text(
                    f"{telem.utilization_pct:.0f} %" if telem.utilization_pct is not None else "--"
                )
                if telem.memory_used_mib is not None and telem.memory_total_mib is not None:
                    self.telem_vram[1].set_text(
                        f"{telem.memory_used_mib} / {telem.memory_total_mib} MiB"
                    )
                else:
                    self.telem_vram[1].set_text("--")
                self.telem_note.set_visible(False)
            else:
                self.telem_temp[1].set_text("--")
                self.telem_util[1].set_text("--")
                self.telem_vram[1].set_text("--")
                self.telem_note.set_text(telem.error or "NVIDIA telemetry unavailable.")
                self.telem_note.set_visible(True)
        else:
            intel_target = "Checking /dev/dri/intel-primary..."
            nvidia_target = "Checking /dev/dri/nvidia-primary..."

        self.intel_card.update_badges(
            is_configured=(self._configured_mode == GPUMode.INTEL),
            is_active_session=(self._active_session_mode == GPUMode.INTEL),
            is_selected=(self._selected_mode == GPUMode.INTEL),
            device_text=intel_target,
            device_available=intel_avail or snap is None,
        )
        self.nvidia_card.update_badges(
            is_configured=(self._configured_mode == GPUMode.NVIDIA),
            is_active_session=(self._active_session_mode == GPUMode.NVIDIA),
            is_selected=(self._selected_mode == GPUMode.NVIDIA),
            device_text=nvidia_target,
            device_available=(nvidia_avail and intel_avail) or snap is None,
        )

        # Restart-required banner
        needs_restart = self._apply_succeeded_since_launch or (
            self._configured_mode in (GPUMode.INTEL, GPUMode.NVIDIA)
            and self._active_session_mode in (GPUMode.INTEL, GPUMode.NVIDIA)
            and self._configured_mode != self._active_session_mode
        )
        self.restart_banner.set_visible(needs_restart)
        if snap and snap.uwsm_logout_available:
            self.logout_btn.set_visible(True)
            self.banner_body.set_text(
                "Applying a GPU mode does not switch the running compositor. "
                "Log out and start a new Hyprland session to use the selected renderer."
            )
        else:
            self.logout_btn.set_visible(False)
            self.banner_body.set_text(
                "Applying a GPU mode does not switch the running compositor. "
                "Log out of your current session and start a new Hyprland session via UWSM."
            )

        # Apply button sensitivity
        target_devices_ok = (
            intel_avail
            if self._selected_mode == GPUMode.INTEL
            else (intel_avail and nvidia_avail)
        )
        can_apply = (
            snap is not None
            and target_devices_ok
            and self._selected_mode != self._configured_mode
        )
        self.apply_btn.set_sensitive(can_apply)

    def _on_apply_clicked(self, _button: Gtk.Button) -> None:
        try:
            result = apply_gpu_mode(self._selected_mode)
        except ConfigError as exc:
            self._set_feedback(f"Error: {exc}", is_error=True)
            self.toast_overlay.add_toast(Adw.Toast.new(f"Failed: {exc}"))
            return

        self._configured_mode = result.mode
        self._apply_succeeded_since_launch = (
            self._configured_mode != self._active_session_mode
        )
        backup_note = (
            f" Backup saved to {result.backup_path.name}."
            if result.backup_path
            else ""
        )
        msg = f"Applied {result.mode.label}.{backup_note} Log out to activate."
        self._set_feedback(msg, is_success=True)
        self.toast_overlay.add_toast(Adw.Toast.new(f"Saved {result.mode.label}"))
        self._render_state()

    def _on_logout_clicked(self, _button: Gtk.Button) -> None:
        dialog = Adw.AlertDialog.new(
            "Log out of Hyprland session?",
            "This will run 'uwsm stop' to cleanly end your graphical session so you can log back in with the newly configured GPU mode.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("logout", "Log Out")
        dialog.set_response_appearance("logout", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_logout_confirmed)
        dialog.present(self)

    def _on_logout_confirmed(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response != "logout":
            return
        ok, message = invoke_uwsm_logout()
        if not ok:
            self._set_feedback(message, is_error=True)
            self.toast_overlay.add_toast(Adw.Toast.new(message))


class GPUControlApplication(Adw.Application):
    """GTK4/libadwaita application entry."""

    def __init__(self) -> None:
        super().__init__(application_id="dev.omarchy.GpuControlCenter")

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        provider = Gtk.CssProvider()
        provider.load_from_path(str(STYLE_PATH))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

    def do_activate(self) -> None:
        win = self.props.active_window
        if win is None:
            win = GPUControlWindow(self)
        win.present()
