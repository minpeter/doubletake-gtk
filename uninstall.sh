#!/bin/sh
set -eu

purge=false
stop_service=true
while [ "$#" -gt 0 ]; do
    case "$1" in
        --purge) purge=true ;;
        --no-stop) stop_service=false ;;
        -h|--help)
            echo "Usage: ./uninstall.sh [--purge] [--no-stop]"
            echo "--purge removes Doubletake GTK settings and the device-name cache."
            echo "Pairing credentials and the doubletake backend are always preserved."
            exit 0
            ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

[ -n "${HOME:-}" ] && [ "$HOME" != "/" ] || {
    echo "A valid HOME directory is required." >&2
    exit 1
}

data_home=${XDG_DATA_HOME:-"$HOME/.local/share"}
config_home=${XDG_CONFIG_HOME:-"$HOME/.config"}
app_dir="$data_home/doubletake-gtk"
settings_dir="$config_home/doubletake-gtk"
desktop_file="$data_home/applications/io.github.minpeter.DoubletakeGtk.desktop"
metainfo_file="$data_home/metainfo/io.github.minpeter.DoubletakeGtk.metainfo.xml"
service_file="$config_home/systemd/user/doubletake.service"
app_icon="$data_home/icons/hicolor/scalable/apps/io.github.minpeter.DoubletakeGtk.svg"
symbolic_icon="$data_home/icons/hicolor/symbolic/apps/io.github.minpeter.DoubletakeGtk-symbolic.svg"

case "$app_dir" in */doubletake-gtk) ;; *) echo "Unsafe app path" >&2; exit 1 ;; esac
case "$settings_dir" in */doubletake-gtk) ;; *) echo "Unsafe settings path" >&2; exit 1 ;; esac

if [ "$stop_service" = true ] && command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now doubletake.service >/dev/null 2>&1 || true
fi

rm -f \
    "$HOME/.local/bin/doubletake-gtk" \
    "$desktop_file" \
    "$metainfo_file" \
    "$service_file" \
    "$app_icon" \
    "$symbolic_icon"
rm -rf "$app_dir"
if [ "$purge" = true ]; then
    rm -rf "$settings_dir"
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$data_home/applications" >/dev/null 2>&1 || true
fi

echo "Doubletake GTK was removed."
if [ "$purge" = false ]; then
    echo "Settings were preserved. Run with --purge to remove them."
fi
echo "AirPlay pairing credentials and the doubletake backend were not removed."
