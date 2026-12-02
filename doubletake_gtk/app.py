#!/usr/bin/env python3
"""GTK4/libadwaita controller for the Doubletake AirPlay daemon."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from model import (  # noqa: E402
    credential_prompts,
    load_cache,
    merged_devices,
    paired_device_ids,
    save_cache,
    update_device_cache,
)
from i18n import I18n, LANGUAGE_CODES, LANGUAGE_NAMES  # noqa: E402


APP_ID = "io.github.minpeter.DoubletakeGtk"
APP_VERSION = "0.1.0"
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
CREDENTIALS_PATH = CONFIG_HOME / "doubletake" / "credentials.json"
CACHE_PATH = CONFIG_HOME / "doubletake-gtk" / "devices.json"
SETTINGS_PATH = CONFIG_HOME / "doubletake-gtk" / "settings.json"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
SOCKET_PATH = RUNTIME_DIR / "doubletake.sock"


class DaemonClient:
    def __init__(
        self,
        socket_path: Path = SOCKET_PATH,
        translate: Callable[..., str] | None = None,
    ):
        self.socket_path = socket_path
        self.translate = translate or (lambda message, **_values: message)

    def request(self, cmd: str, target: str = "", credential: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {"cmd": cmd}
        if target:
            payload["target"] = target
        if credential:
            payload["pin"] = credential

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(35)
            connection.connect(str(self.socket_path))
            connection.sendall(json.dumps(payload).encode("utf-8") + b"\n")
            chunks = bytearray()
            while True:
                chunk = connection.recv(65536)
                if not chunk:
                    break
                chunks.extend(chunk)
                if b"\n" in chunk:
                    break
        response = json.loads(chunks.decode("utf-8"))
        if not isinstance(response, dict):
            raise RuntimeError(self.translate("Daemon response has an invalid format"))
        return response


class AirPlayWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application):
        super().__init__(application=application)
        self.app = application
        self.tr = application.i18n.gettext
        self.set_title(self.tr("AirPlay Mirroring"))
        self.set_default_size(600, 620)
        self.set_size_request(360, 420)

        self.client = DaemonClient(translate=self.tr)
        self.discovered: list[dict[str, Any]] = []
        self.streams: list[dict[str, Any]] = []
        self.cache = load_cache(CACHE_PATH)
        self.pending: set[str] = set()
        self.prompted_targets: set[str] = set()
        self.last_connect_target = ""
        self.daemon_start_attempted = False
        self.has_loaded_devices = False
        self.is_refreshing = False
        self.service_failed = False
        self.last_status_error = ""

        self.toast_overlay = Adw.ToastOverlay()
        toolbar = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar)
        self.set_content(self.toast_overlay)

        header = Adw.HeaderBar()
        self.window_title = Adw.WindowTitle(title=self.tr("AirPlay Mirroring"))
        header.set_title_widget(self.window_title)
        toolbar.add_top_bar(header)

        self.refresh_button = Gtk.Button()
        self.refresh_button.set_tooltip_text(self.tr("Refresh AirPlay Devices"))
        self.refresh_button.connect("clicked", lambda *_: self.discover())
        self.set_refreshing(False)

        self.menu_button = Gtk.MenuButton(icon_name="open-menu-symbolic", primary=True)
        self.menu_button.set_tooltip_text(self.tr("Main Menu"))
        header.pack_end(self.menu_button)
        header.pack_end(self.refresh_button)
        self.rebuild_menu()

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        toolbar.set_content(page)

        self.banner_message = "Connecting to the doubletake service…"
        self.banner_action = ""
        self.banner = Adw.Banner(title=self.tr(self.banner_message))
        self.banner.connect("button-clicked", self.retry_daemon)
        self.banner.set_revealed(True)
        page.append(self.banner)

        self.content_stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            transition_duration=180,
        )
        self.content_stack.set_vexpand(True)
        page.append(self.content_stack)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.content_stack.add_named(scroller, "devices")

        clamp = Adw.Clamp(maximum_size=680, tightening_threshold=550)
        scroller.set_child(clamp)

        self.groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        self.groups_box.set_margin_top(24)
        self.groups_box.set_margin_bottom(24)
        self.groups_box.set_margin_start(12)
        self.groups_box.set_margin_end(12)
        clamp.set_child(self.groups_box)

        self.empty = Adw.StatusPage(
            icon_name="network-wireless-symbolic",
            title=self.tr("Searching for AirPlay Devices"),
            description=self.tr("Searching for available receivers on the same network."),
        )
        self.empty.set_vexpand(True)
        self.retry_button = Gtk.Button(label=self.tr("Search Again"), halign=Gtk.Align.CENTER)
        self.retry_button.add_css_class("pill")
        self.retry_button.connect("clicked", self.primary_retry)
        self.empty.set_child(self.retry_button)
        self.content_stack.add_named(self.empty, "empty")
        self.content_stack.set_visible_child_name("empty")

        GLib.timeout_add_seconds(2, self.poll)
        GLib.idle_add(self.initial_refresh)

    def rebuild_menu(self) -> None:
        section = Gio.Menu()
        section.append(self.tr("Settings"), "app.preferences")
        section.append(self.tr("About Doubletake"), "app.about")
        menu = Gio.Menu()
        menu.append_section(None, section)
        self.menu_button.set_menu_model(menu)

    def apply_language(self) -> None:
        self.tr = self.app.i18n.gettext
        self.client.translate = self.tr
        title = self.tr("AirPlay Mirroring")
        self.set_title(title)
        self.window_title.set_title(title)
        self.menu_button.set_tooltip_text(self.tr("Main Menu"))
        self.retry_button.set_label(self.tr("Search Again"))
        self.banner.set_title(self.tr(self.banner_message))
        self.banner.set_button_label(self.tr(self.banner_action) if self.banner_action else "")
        self.rebuild_menu()
        self.set_refreshing(self.is_refreshing)
        self.render_devices()

    def initial_refresh(self) -> bool:
        self.refresh_status()
        self.refresh_devices()
        self.discover()
        return GLib.SOURCE_REMOVE

    def start_daemon(self) -> None:
        if self.daemon_start_attempted:
            return
        self.daemon_start_attempted = True
        self.service_failed = False
        self.banner_message = "Starting the background service…"
        self.banner_action = ""
        self.banner.set_title(self.tr(self.banner_message))
        self.banner.set_button_label("")
        self.banner.set_revealed(True)
        self.render_devices()
        try:
            subprocess.run(
                ["systemctl", "--user", "start", "doubletake.service"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        GLib.timeout_add(800, self.retry_after_daemon_start)
        GLib.timeout_add(3000, self.check_daemon_start)

    def retry_after_daemon_start(self) -> bool:
        self.refresh_status()
        self.refresh_devices()
        return GLib.SOURCE_REMOVE

    def check_daemon_start(self) -> bool:
        if SOCKET_PATH.exists():
            return GLib.SOURCE_REMOVE
        self.service_failed = True
        self.banner_message = "The background service could not be started"
        self.banner_action = "Retry"
        self.banner.set_title(self.tr(self.banner_message))
        self.banner.set_button_label(self.tr(self.banner_action))
        self.banner.set_revealed(True)
        self.render_devices()
        return GLib.SOURCE_REMOVE

    def retry_daemon(self, _banner: Adw.Banner) -> None:
        self.daemon_start_attempted = False
        self.start_daemon()

    def primary_retry(self, _button: Gtk.Button) -> None:
        if self.service_failed:
            self.retry_daemon(self.banner)
        else:
            self.discover()

    def poll(self) -> bool:
        self.refresh_status()
        self.refresh_devices()
        return GLib.SOURCE_CONTINUE

    def set_refreshing(self, refreshing: bool) -> None:
        self.is_refreshing = refreshing
        if refreshing:
            self.refresh_button.set_child(Gtk.Spinner(spinning=True))
            self.refresh_button.set_tooltip_text(self.tr("Searching for AirPlay devices"))
        else:
            self.refresh_button.set_child(Gtk.Image.new_from_icon_name("view-refresh-symbolic"))
            self.refresh_button.set_tooltip_text(self.tr("Refresh AirPlay Devices"))
        self.refresh_button.set_sensitive(not refreshing)

    def run_request(
        self,
        cmd: str,
        target: str = "",
        credential: str = "",
        callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        key = f"{cmd}:{target}"
        if key in self.pending:
            return
        self.pending.add(key)

        def worker() -> None:
            try:
                response = self.client.request(cmd, target, credential)
                error = None
            except (OSError, TimeoutError, json.JSONDecodeError, RuntimeError) as exc:
                response = {}
                error = str(exc)
            GLib.idle_add(self.request_finished, key, cmd, response, error, callback)

        threading.Thread(target=worker, daemon=True).start()

    def request_finished(
        self,
        key: str,
        cmd: str,
        response: dict[str, Any],
        error: str | None,
        callback: Callable[[dict[str, Any]], None] | None,
    ) -> bool:
        self.pending.discard(key)
        if error:
            if cmd == "discover":
                self.set_refreshing(False)
            if isinstance(error, str) and ("No such file" in error or "Connection refused" in error):
                if not self.service_failed:
                    self.start_daemon()
            elif cmd not in {"status", "devices"}:
                self.toast(error)
            return GLib.SOURCE_REMOVE

        self.daemon_start_attempted = False
        self.service_failed = False
        self.banner.set_revealed(False)
        self.banner_message = "Connecting to the doubletake service…"
        self.banner_action = ""
        self.banner.set_button_label("")
        if not response.get("ok", False):
            message = str(response.get("error") or self.tr("The request could not be completed"))
            if cmd not in {"status", "devices"}:
                self.toast(message)
        if callback:
            callback(response)
        if cmd not in {"status", "devices"}:
            self.refresh_status()
            self.refresh_devices()
        return GLib.SOURCE_REMOVE

    def refresh_status(self) -> None:
        self.run_request("status", callback=self.handle_status)

    def refresh_devices(self) -> None:
        self.run_request("devices", callback=self.handle_devices)

    def discover(self) -> None:
        if self.service_failed:
            self.retry_daemon(self.banner)
            return
        self.set_refreshing(True)
        self.empty.set_title(self.tr("Searching for AirPlay Devices"))
        self.empty.set_description(self.tr("Searching for available receivers on the same network."))
        if not self.discovered:
            self.content_stack.set_visible_child_name("empty")
        self.run_request("discover", callback=self.handle_discover)

    def _device_name_for_ip(self, ip: str) -> str:
        if not ip:
            return ""
        for item in self.discovered:
            if str(item.get("ip") or "") == ip:
                return str(item.get("name") or ip)
        for item in self.cache.values():
            if str(item.get("ip") or "") == ip:
                return str(item.get("name") or ip)
        return ip

    def handle_status(self, response: dict[str, Any]) -> None:
        if response.get("ok"):
            self.streams = list(response.get("streams") or [])
            prompts = credential_prompts(
                response,
                fallback_target=self.last_connect_target,
                fallback_name=self._device_name_for_ip(self.last_connect_target),
            )
            waiting_targets: set[str] = set()
            for prompt in prompts:
                prompt_key = str(prompt.get("prompt_key") or prompt.get("device_ip") or "")
                if prompt_key:
                    waiting_targets.add(prompt_key)
                    if prompt_key not in self.prompted_targets:
                        self.prompted_targets.add(prompt_key)
                        self.show_credential_dialog(prompt)
            self.prompted_targets.intersection_update(waiting_targets)
            error = str(response.get("error") or "")
            if error:
                if error != self.last_status_error:
                    self.toast(error)
                self.last_status_error = error
            else:
                self.last_status_error = ""
            self.render_devices()

    def handle_devices(self, response: dict[str, Any]) -> None:
        if response.get("ok"):
            self.has_loaded_devices = True
            self.discovered = list(response.get("devices") or [])
            self.cache = update_device_cache(self.cache, self.discovered)
            try:
                save_cache(CACHE_PATH, self.cache)
            except OSError:
                pass
            self.render_devices()

    def handle_discover(self, response: dict[str, Any]) -> None:
        if response.get("devices") is not None:
            self.handle_devices(response)
        GLib.timeout_add(1600, self.finish_discovery)

    def finish_discovery(self) -> bool:
        self.set_refreshing(False)
        self.refresh_devices()
        self.render_devices()
        return GLib.SOURCE_REMOVE

    def render_devices(self) -> None:
        child = self.groups_box.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.groups_box.remove(child)
            child = following

        devices = merged_devices(
            self.discovered,
            self.streams,
            paired_device_ids(CREDENTIALS_PATH),
            self.cache,
        )
        if not devices:
            self.content_stack.set_visible_child_name("empty")
            if self.service_failed:
                self.empty.set_icon_name("dialog-error-symbolic")
                self.empty.set_title(self.tr("AirPlay Service Unavailable"))
                self.empty.set_description(
                    self.tr(
                        "Retry the service. If it still fails, check the installation guide and service logs."
                    )
                )
                self.retry_button.set_label(self.tr("Retry"))
            elif self.is_refreshing or not self.has_loaded_devices:
                self.empty.set_icon_name("network-wireless-symbolic")
                self.empty.set_title(self.tr("Searching for AirPlay Devices"))
                self.empty.set_description(self.tr("Searching for available receivers on the same network."))
                self.retry_button.set_label(self.tr("Search Again"))
            else:
                self.empty.set_icon_name("video-display-symbolic")
                self.empty.set_title(self.tr("No AirPlay Devices Found"))
                self.empty.set_description(
                    self.tr("Make sure the receiver is turned on and connected to the same network.")
                )
                self.retry_button.set_label(self.tr("Search Again"))
            return

        self.content_stack.set_visible_child_name("devices")
        active = [item for item in devices if item.get("state") != "idle"]
        paired = [item for item in devices if item.get("state") == "idle" and item.get("paired")]
        nearby = [item for item in devices if item.get("state") == "idle" and not item.get("paired")]
        self.add_device_group(self.tr("Now Mirroring"), active)
        self.add_device_group(
            self.tr("My Devices"),
            paired,
            self.tr("Previously paired AirPlay receivers"),
        )
        self.add_device_group(self.tr("Nearby Devices"), nearby)

    def add_device_group(
        self,
        title: str,
        devices: list[dict[str, Any]],
        description: str = "",
    ) -> None:
        if not devices:
            return
        group = Adw.PreferencesGroup(title=title)
        if description:
            group.set_description(description)
        for device in devices:
            group.add(self.make_device_row(device))
        self.groups_box.append(group)

    def connect_to(self, target: str) -> None:
        self.last_connect_target = target
        self.toast(
            self.tr("If a screen selection dialog appears, choose what you want to share."),
            timeout=6,
        )
        self.run_request("connect", target)

    def make_device_row(self, device: dict[str, Any]) -> Adw.ActionRow:
        name = str(device.get("name") or device.get("ip") or self.tr("AirPlay Device"))
        model = str(device.get("model") or "AirPlay")
        ip = str(device.get("ip") or "")
        state = str(device.get("state") or "idle")
        online = bool(device.get("online"))
        paired = bool(device.get("paired"))

        if model.startswith("AppleTV"):
            kind = "Apple TV"
        elif model.startswith("Mac"):
            kind = "Mac"
        else:
            kind = model or self.tr("AirPlay receiver")

        if state == "streaming":
            detail = self.tr("{kind} · Mirroring", kind=kind)
        elif state in {"connecting", "pin_required"}:
            detail = self.tr("{kind} · Connecting", kind=kind)
        elif paired and online:
            detail = self.tr("{kind} · Paired", kind=kind)
        elif paired:
            detail = self.tr("{kind} · Offline", kind=kind)
        else:
            detail = self.tr("{kind} · Available", kind=kind)

        row = Adw.ActionRow(title=name, subtitle=detail)
        row.set_tooltip_text(f"{model} · {ip}" if ip else model)
        icon = Gtk.Image.new_from_icon_name(
            "tv-symbolic" if model.startswith("AppleTV") else "computer-symbolic"
        )
        icon.set_pixel_size(24)
        if state == "streaming":
            icon.add_css_class("success")
        elif paired:
            icon.add_css_class("accent")
        elif not online:
            icon.add_css_class("dim-label")
        row.add_prefix(icon)

        if state == "streaming" and device.get("has_audio"):
            muted = bool(device.get("audio_muted"))
            audio = Gtk.Button.new_from_icon_name(
                "audio-volume-muted-symbolic" if muted else "audio-volume-high-symbolic"
            )
            audio.set_tooltip_text(self.tr("Unmute") if muted else self.tr("Mute"))
            audio.add_css_class("flat")
            audio.connect(
                "clicked",
                lambda *_args, target=ip, command="unmute" if muted else "mute":
                    self.run_request(command, target),
            )
            row.add_suffix(audio)

        active = state in {"streaming", "connecting", "pin_required"}
        if state in {"connecting", "pin_required"}:
            action = Gtk.Button()
            busy = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            busy.append(Gtk.Spinner(spinning=True))
            busy.append(Gtk.Label(label=self.tr("Connecting")))
            action.set_child(busy)
        else:
            action = Gtk.Button(label=self.tr("Disconnect") if active else self.tr("Connect"))
        action.set_valign(Gtk.Align.CENTER)
        action.set_tooltip_text(
            self.tr("Disconnect Mirroring")
            if active
            else self.tr("Mirror to {name}", name=name)
        )
        if state == "streaming":
            action.add_css_class("destructive-action")
        action.set_sensitive(active or online)
        if active:
            action.connect("clicked", lambda *_args, target=ip: self.run_request("disconnect", target))
        else:
            action.connect("clicked", lambda *_args, target=ip: self.connect_to(target))
        row.add_suffix(action)
        row.set_activatable_widget(action)
        return row

    def show_credential_dialog(self, stream: dict[str, Any]) -> None:
        target = str(stream.get("device_ip") or "")
        prompt_key = str(stream.get("prompt_key") or target)
        is_legacy = bool(stream.get("legacy"))
        name = str(stream.get("device") or target or "Apple TV")
        kind = str(stream.get("credential_kind") or "pin")
        is_password = kind == "password"
        dialog = Adw.AlertDialog(
            heading=self.tr("Password Required") if is_password else self.tr("AirPlay PIN"),
            body=(
                self.tr("Enter the AirPlay password configured for {name}.", name=name)
                if is_password
                else self.tr("Enter the 4-digit PIN shown on {name}.", name=name)
            ),
        )
        entry: Adw.EntryRow
        if is_password:
            entry = Adw.PasswordEntryRow(title=self.tr("AirPlay Password"))
        else:
            entry = Adw.EntryRow(title=self.tr("4-digit PIN"))
            entry.set_max_length(4)
            entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        entry_group = Adw.PreferencesGroup()
        entry_group.add(entry)
        dialog.set_extra_child(entry_group)
        dialog.add_response("cancel", self.tr("Cancel"))
        dialog.add_response("connect", self.tr("Connect"))
        dialog.set_response_appearance("connect", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("connect")
        dialog.set_close_response("cancel")

        def respond(_dialog: Adw.AlertDialog, response: str) -> None:
            value = entry.get_text()
            if response == "connect":
                valid = bool(value) if is_password else len(value) == 4 and value.isdigit()
                if not valid:
                    self.prompted_targets.discard(prompt_key)
                    self.toast(
                        self.tr("Enter a valid 4-digit PIN")
                        if not is_password
                        else self.tr("Enter a password")
                    )
                    return
                self.run_request("connect", target, value)
            elif is_legacy:
                # doubletake <= 0.4.0 clears pendingTarget only when disconnect
                # is sent without a target (which also stops active streams).
                if not self.streams:
                    self.run_request("disconnect")
            else:
                self.run_request("disconnect", target)

        dialog.connect("response", respond)
        dialog.present(self)

    def toast(self, message: str, timeout: int = 4) -> None:
        if message:
            self.toast_overlay.add_toast(Adw.Toast(title=message, timeout=timeout))


class LanguagePreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, application: "AirPlayApplication"):
        super().__init__()
        self.app = application

        self.page = Adw.PreferencesPage(icon_name="preferences-system-symbolic")
        self.group = Adw.PreferencesGroup()
        self.language_row = Adw.ComboRow(model=Gtk.StringList.new(list(LANGUAGE_NAMES)))
        self.language_row.set_selected(LANGUAGE_CODES.index(application.i18n.language))

        self.group.add(self.language_row)
        self.page.add(self.group)
        self.add(self.page)
        self.apply_language()
        self.language_row.connect("notify::selected", self.language_changed)

    def apply_language(self) -> None:
        tr = self.app.i18n.gettext
        self.set_title(tr("Settings"))
        self.page.set_title(tr("General"))
        self.group.set_title(tr("Language"))
        self.language_row.set_title(tr("Display Language"))
        self.language_row.set_subtitle(tr("Changes are applied immediately"))

    def language_changed(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected >= len(LANGUAGE_CODES):
            return
        language = LANGUAGE_CODES[selected]
        if language == self.app.i18n.language:
            return
        self.app.set_language(language)
        self.apply_language()


class AirPlayApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.i18n = I18n(SETTINGS_PATH, LOCALE_DIR)

        preferences = Gio.SimpleAction.new("preferences", None)
        preferences.connect("activate", self.show_preferences)
        self.add_action(preferences)

        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self.show_about)
        self.add_action(about)

        self.set_accels_for_action("app.preferences", ["<Primary>comma"])

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            window = AirPlayWindow(self)
        window.present()

    def set_language(self, language: str) -> None:
        self.i18n.set_language(language)
        for window in self.get_windows():
            if isinstance(window, AirPlayWindow):
                window.apply_language()

    def show_preferences(self, _action: Gio.SimpleAction, _parameter: object) -> None:
        window = self.props.active_window
        if window is None:
            return
        dialog = LanguagePreferencesDialog(self)
        dialog.present(window)

    def show_about(self, _action: Gio.SimpleAction, _parameter: object) -> None:
        window = self.props.active_window
        if window is None:
            return
        dialog = Adw.AboutDialog(
            application_name="Doubletake",
            application_icon=APP_ID,
            version=APP_VERSION,
            developer_name="Woonggi Min",
            comments=self.i18n.gettext("GTK frontend for AirPlay screen mirroring on Linux"),
            website="https://github.com/minpeter/doubletake-gtk",
            issue_url="https://github.com/minpeter/doubletake-gtk/issues",
            license_type=Gtk.License.LGPL_3_0,
        )
        dialog.present(window)


def main() -> int:
    Adw.init()
    return AirPlayApplication().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
