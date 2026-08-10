#!/bin/sh
set -eu

usage() {
    echo "Usage: ./install.sh [--doubletake PATH] [--no-start]"
    echo ""
    echo "Installs Doubletake GTK for the current user. No sudo is used."
}

doubletake_bin=""
start_service=true
while [ "$#" -gt 0 ]; do
    case "$1" in
        --doubletake)
            [ "$#" -ge 2 ] || { echo "--doubletake requires a path" >&2; exit 2; }
            doubletake_bin=$2
            shift 2
            ;;
        --no-start)
            start_service=false
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

[ -n "${HOME:-}" ] && [ "$HOME" != "/" ] || {
    echo "A valid HOME directory is required." >&2
    exit 1
}

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
data_home=${XDG_DATA_HOME:-"$HOME/.local/share"}
config_home=${XDG_CONFIG_HOME:-"$HOME/.config"}
bin_dir="$HOME/.local/bin"
app_dir="$data_home/doubletake-gtk"
desktop_dir="$data_home/applications"
metainfo_dir="$data_home/metainfo"
icon_dir="$data_home/icons/hicolor/scalable/apps"
symbolic_icon_dir="$data_home/icons/hicolor/symbolic/apps"
service_dir="$config_home/systemd/user"
credentials="$config_home/doubletake/credentials.json"

if [ -z "$doubletake_bin" ]; then
    doubletake_bin=$(command -v doubletake || true)
fi
if [ -z "$doubletake_bin" ] || [ ! -x "$doubletake_bin" ]; then
    echo "doubletake was not found." >&2
    echo "Install the backend first: https://github.com/omarroth/doubletake" >&2
    echo "Then rerun this installer, or pass --doubletake /absolute/path/to/doubletake." >&2
    exit 1
fi
case "$doubletake_bin" in
    /*) ;;
    *)
        echo "The doubletake path must be absolute: $doubletake_bin" >&2
        exit 1
        ;;
esac

command -v python3 >/dev/null || { echo "python3 is required." >&2; exit 1; }
command -v msgfmt >/dev/null || { echo "gettext (msgfmt) is required." >&2; exit 1; }
python3 - <<'PY'
try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk
except (ImportError, ValueError) as error:
    raise SystemExit(f"GTK 4, libadwaita, or PyGObject is missing: {error}")
if (Adw.get_major_version(), Adw.get_minor_version()) < (1, 5):
    raise SystemExit("libadwaita 1.5 or newer is required")
PY

install -d \
    "$bin_dir" "$app_dir" "$desktop_dir" "$metainfo_dir" \
    "$icon_dir" "$symbolic_icon_dir" "$service_dir"
install -m 755 "$project_dir/doubletake_gtk/app.py" "$app_dir/app.py"
install -m 644 "$project_dir/doubletake_gtk/model.py" "$app_dir/model.py"
install -m 644 "$project_dir/doubletake_gtk/i18n.py" "$app_dir/i18n.py"

for language in ko ja; do
    locale_dir="$app_dir/locale/$language/LC_MESSAGES"
    install -d "$locale_dir"
    msgfmt --check \
        -o "$locale_dir/doubletake-gtk.mo" \
        "$project_dir/doubletake_gtk/locale/$language/LC_MESSAGES/doubletake-gtk.po"
done

install -m 755 "$project_dir/packaging/doubletake-gtk" "$bin_dir/doubletake-gtk"
install -m 644 \
    "$project_dir/packaging/io.github.minpeter.DoubletakeGtk.desktop" \
    "$desktop_dir/io.github.minpeter.DoubletakeGtk.desktop"
install -m 644 \
    "$project_dir/data/io.github.minpeter.DoubletakeGtk.metainfo.xml" \
    "$metainfo_dir/io.github.minpeter.DoubletakeGtk.metainfo.xml"
install -m 644 "$project_dir/LICENSE" "$app_dir/LICENSE"
install -m 644 \
    "$project_dir/data/icons/hicolor/scalable/apps/io.github.minpeter.DoubletakeGtk.svg" \
    "$icon_dir/io.github.minpeter.DoubletakeGtk.svg"
install -m 644 \
    "$project_dir/data/icons/hicolor/symbolic/apps/io.github.minpeter.DoubletakeGtk-symbolic.svg" \
    "$symbolic_icon_dir/io.github.minpeter.DoubletakeGtk-symbolic.svg"

escape_sed() {
    printf '%s' "$1" | sed 's/[&|\\]/\\&/g'
}
doubletake_escaped=$(escape_sed "$doubletake_bin")
credentials_escaped=$(escape_sed "$credentials")
sed \
    -e "s|@DOUBLETAKE@|$doubletake_escaped|g" \
    -e "s|@CREDENTIALS@|$credentials_escaped|g" \
    "$project_dir/packaging/doubletake.service" > "$service_dir/doubletake.service"
chmod 644 "$service_dir/doubletake.service"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$desktop_dir"
fi

if [ "$start_service" = true ]; then
    command -v systemctl >/dev/null || {
        echo "systemctl is required to start the user service." >&2
        exit 1
    }
    systemctl --user daemon-reload
    systemctl --user enable --now doubletake.service
fi

echo ""
echo "Doubletake GTK is installed."
echo "Open ‘Doubletake’ from the app menu, or run: $bin_dir/doubletake-gtk"
if [ "$start_service" = false ]; then
    echo "The service was not started (--no-start)."
fi
