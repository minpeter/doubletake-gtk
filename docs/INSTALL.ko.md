# Doubletake GTK 설치 및 사용 가이드

Doubletake GTK는 Linux 화면을 Apple TV 등 AirPlay 수신기로 보내는
`doubletake` 백엔드의 GTK4/libadwaita 인터페이스입니다. 송신기와 수신기는
같은 로컬 네트워크에 있어야 합니다.

## 1. 필수 구성 요소

- Python 3 및 PyGObject
- GTK 4
- libadwaita 1.5 이상
- gettext (`msgfmt`)
- systemd 사용자 서비스
- [`doubletake`](https://github.com/omarroth/doubletake) 백엔드

Arch Linux에서 GUI 의존성을 설치하려면:

```sh
sudo pacman -S --needed python python-gobject gtk4 libadwaita gettext desktop-file-utils
```

Ubuntu 24.04 이상 또는 호환되는 Debian 계열에서는:

```sh
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gettext desktop-file-utils
```

Ubuntu 22.04의 기본 libadwaita는 요구 버전보다 오래되었으므로 지원하지 않습니다.
Fedora에서는 다음 패키지 이름을 사용합니다.

```sh
sudo dnf install python3-gobject gtk4 libadwaita gettext desktop-file-utils
```

`doubletake`는 AUR 패키지를 사용하거나 공식 저장소에서 빌드할 수 있습니다.
소스 빌드에 필요한 GStreamer 패키지와 명령은 upstream README를 따르세요.

```sh
git clone https://github.com/omarroth/doubletake.git
cd doubletake
make
make install PREFIX="$HOME/.local"
```

`~/.local/bin`이 `PATH`에 없다면 로그인 셸 설정에 추가한 뒤 다시 로그인하세요.

## 2. Doubletake GTK 설치

이 저장소의 최상위 디렉터리에서 실행합니다. `sudo`는 사용하지 않습니다.

```sh
./install.sh
```

백엔드가 일반적인 `PATH`에 없다면 절대 경로를 지정할 수 있습니다.

```sh
./install.sh --doubletake /absolute/path/to/doubletake
```

설치기는 다음 작업을 수행합니다.

1. GTK/libadwaita 및 gettext 의존성 확인
2. 앱과 번역 카탈로그를 사용자 데이터 디렉터리에 설치
3. GNOME 앱 메뉴에 `Doubletake` 등록
4. 실제 `doubletake` 경로를 사용하는 systemd 사용자 서비스 생성
5. 백그라운드 검색 서비스를 활성화하고 즉시 시작

## 3. 첫 연결

1. Apple TV와 Linux 컴퓨터를 같은 네트워크에 연결합니다.
2. 앱 메뉴에서 **Doubletake**를 실행합니다.
3. `내 기기` 또는 `근처 기기`에서 **연결**을 누릅니다.
4. GNOME 화면 선택 창이 열리면 공유할 모니터나 화면을 선택합니다.
5. TV에 PIN이 표시되면 앱의 PIN 입력 창에 입력합니다.
6. 연결 후 해당 행의 **연결 해제**로 미러링을 종료합니다.

최초 페어링 정보는 `~/.config/doubletake/credentials.json`에 권한 `0600`으로
저장됩니다. 이후에는 보통 PIN을 다시 입력하지 않아도 됩니다. 수신기 정책에
따라 매 연결 시 고정 비밀번호나 새 PIN을 요구할 수 있습니다.

## 4. 언어 변경

헤더의 기본 메뉴 → **설정**, 또는 `Ctrl+,`를 누릅니다. `English`, `한국어`,
`日本語` 중 하나를 선택하면 즉시 적용되며 다음 실행에도 유지됩니다.

## 5. 문제 해결

### 기기가 나타나지 않음

- Apple TV의 AirPlay가 켜져 있는지 확인합니다.
- 두 기기가 같은 Wi-Fi/VLAN에 있는지 확인합니다.
- 게스트 Wi-Fi의 클라이언트 격리 기능이 켜져 있지 않은지 확인합니다.
- 앱의 새로고침 버튼을 누릅니다.

### 서비스 상태 확인

```sh
systemctl --user status doubletake.service
journalctl --user -u doubletake.service -n 100 --no-pager
doubletake-ctl devices
```

서비스를 다시 시작하려면:

```sh
systemctl --user restart doubletake.service
```

### 화면 선택 창이 나타나지 않음

Wayland에서는 PipeWire와 `xdg-desktop-portal`이 필요합니다. 포털 서비스가
데스크톱 환경에 맞게 설치되어 있는지 확인하고 로그아웃 후 다시 로그인하세요.

### 연결되지만 영상이나 소리가 나오지 않음

upstream `doubletake`가 요구하는 GStreamer 플러그인과 H.264 인코더를 확인합니다.
오디오 장치와 PipeWire/PulseAudio 호환 계층도 정상인지 확인하세요.

## 6. 업데이트와 제거

새 소스를 받은 뒤 `./install.sh`를 다시 실행하면 설정과 페어링을 보존한 채
업데이트됩니다.

```sh
./uninstall.sh
```

일반 제거는 앱 설정과 페어링 정보를 보존합니다. 앱의 언어 설정과 기기 이름
캐시까지 제거하려면 `./uninstall.sh --purge`를 사용하세요. 어떤 경우에도
`doubletake` 백엔드와 AirPlay 페어링 자격 증명은 자동으로 삭제하지 않습니다.
