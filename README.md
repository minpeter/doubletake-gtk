# Doubletake GTK

GTK4/libadwaita frontend for the `doubletake` native AirPlay mirroring sender.

The project is licensed under the GNU Lesser General Public License v3.0 or
later. It is an independent frontend and is not affiliated with Apple Inc.

[한국어 설치 및 사용 가이드](docs/INSTALL.ko.md) ·
[사용자 경험 설계와 QA 체크리스트](docs/UX.ko.md) ·
[공개 릴리스 준비 사항](docs/RELEASING.ko.md)

It talks directly to the local daemon Unix socket and provides:

- AirPlay receiver discovery without hard-coded addresses
- paired-device status, including cached offline devices
- connect, disconnect, PIN/password entry, and audio mute controls
- immediate English, Korean, and Japanese language switching
- GNOME application launcher and a systemd user service

Pairing secrets remain in `~/.config/doubletake/credentials.json` with mode
`0600`. The UI only checks whether a complete pairing identity exists; it does
not display or log key material. PIN/password submissions go over the local
Unix socket rather than command-line arguments.

The display language is selected from the app's Settings dialog and saved in
`~/.config/doubletake-gtk/settings.json`. Translations use standard gettext
catalogs under `doubletake_gtk/locale`.

## Install

Install the [`doubletake`](https://github.com/omarroth/doubletake) backend first,
then run the user-local installer. It does not use `sudo`:

```sh
./install.sh
```

The installer validates GTK 4, libadwaita 1.5+, PyGObject, gettext, and the
backend binary. It installs the launcher and enables the `doubletake` systemd
user service. Run `./install.sh` again to update without losing settings or
pairing credentials.

Launch **Doubletake** from the app menu or run `doubletake-gtk`.

On Arch Linux, the AUR package is named `doubletake-gtk`. Packages built from
source use the plain project name; the `-bin` suffix is reserved for packages
that redistribute prebuilt binaries.

On the first connection, select the screen in the system sharing dialog and
enter the PIN shown by the receiver. Saved pairing credentials are reused on
later connections when the receiver allows it.

## Uninstall

```sh
./uninstall.sh
```

This preserves settings and pairing credentials. `./uninstall.sh --purge`
also removes this frontend's settings and device-name cache, but never removes
the `doubletake` backend or its pairing credentials.

## Development

Run from the source tree:

```sh
python3 doubletake_gtk/app.py
```

Run tests:

```sh
python3 -m unittest discover -s tests -v
```

## License

[LGPL-3.0-or-later](LICENSE). The underlying
[`doubletake`](https://github.com/omarroth/doubletake) backend is maintained as
a separate project.
