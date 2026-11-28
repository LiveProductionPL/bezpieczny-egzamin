#!/usr/bin/env bash
# Buduje Bezpieczny Egzamin na Linuxa (na Ubuntu; na GitHubie: .github/workflows/linux.yml):
#   wydanie/bezpieczny-egzamin_<wersja>_all.deb          pakiet dla Ubuntu, Debiana i Minta
#   wydanie/BezpiecznyEgzamin-<wersja>-x86_64.AppImage   jeden plik dla innych Linuxów
# i obok każdego plik .sha256. Potrzebne: dpkg-deb, mksquashfs i środowisko AppImage (type2-runtime 20251108)
# w pliku wskazanym przez APPIMAGE_RUNTIME (suma SHA-256 sprawdzana niżej).
# Program to skrypt Pythona 3 z GTK 3 (linux/bezpieczny_egzamin.py); w systemie muszą być python3-gi i gir1.2-gtk-3.0
# (są w Ubuntu, Mincie, Debianie i Fedorze z pulpitem; pakiet .deb sam je dociąga).
set -euo pipefail
cd "$(dirname "$0")/.."
WERSJA=$(sed -n "s/^APP_VERSION = '\(.*\)'$/\1/p" linux/bezpieczny_egzamin.py)
RUNTIME_SHA256=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
ROB=$(mktemp -d)
OUT=wydanie
rm -rf "$OUT"; mkdir -p "$OUT"
echo "Bezpieczny Egzamin $WERSJA na Linuxa"

# wspólne pliki: program, polecenie, wpis w menu, typ pliku .egz, ikony
wspolne() { # $1 = katalog główny (pakiet albo AppDir)
  local R=$1
  install -Dm644 linux/bezpieczny_egzamin.py "$R/usr/lib/bezpieczny-egzamin/bezpieczny_egzamin.py"
  install -Dm644 LICENSE "$R/usr/share/doc/bezpieczny-egzamin/copyright"
  for r in 16 32 48 64 128; do
    install -Dm644 "linux/ikony/bezpieczny-egzamin-$r.png" "$R/usr/share/icons/hicolor/${r}x${r}/apps/bezpieczny-egzamin.png"
  done
  install -Dm644 /dev/stdin "$R/usr/share/mime/packages/bezpieczny-egzamin.xml" <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-egzamin">
    <comment>Plik startowy sprawdzianu (Bezpieczny Egzamin)</comment>
    <glob pattern="*.egz"/>
  </mime-type>
</mime-info>
XML
  install -Dm644 /dev/stdin "$R/usr/share/applications/bezpieczny-egzamin.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Bezpieczny Egzamin
Comment=Aplikacja stanowiskowa dla ucznia (egzamin.info.pl)
Exec=bezpieczny-egzamin %u
Icon=bezpieczny-egzamin
Terminal=false
Categories=Education;
MimeType=application/x-egzamin;x-scheme-handler/egzamin;
Keywords=egzamin;sprawdzian;test;kiosk;
StartupWMClass=bezpieczny-egzamin
DESKTOP
}

# 1. pakiet .deb
D="$ROB/deb"
wspolne "$D"
install -Dm755 /dev/stdin "$D/usr/bin/bezpieczny-egzamin" <<'SH'
#!/bin/sh
# Bezpieczny Egzamin (pakiet .deb)
export BEZPIECZNY_EGZAMIN_IKONA=/usr/share/icons/hicolor/128x128/apps/bezpieczny-egzamin.png
export BEZPIECZNY_EGZAMIN_PROGRAM=/usr/bin/bezpieczny-egzamin
exec python3 /usr/lib/bezpieczny-egzamin/bezpieczny_egzamin.py "$@"
SH
mkdir -p "$D/DEBIAN"
cat > "$D/DEBIAN/control" <<EOF
Package: bezpieczny-egzamin
Version: $WERSJA
Section: education
Priority: optional
Architecture: all
Installed-Size: $(du -sk "$D/usr" | cut -f1)
Depends: python3 (>= 3.8), python3-gi, gir1.2-gtk-3.0, xdg-utils
Recommends: chromium | chromium-browser | google-chrome-stable | microsoft-edge-stable | firefox
Maintainer: Karol Kowalski <pomoc@egzamin.info.pl>
Homepage: https://egzamin.info.pl/
Description: Bezpieczny Egzamin - aplikacja stanowiskowa dla ucznia
 Uruchamia sprawdzian z egzamin.info.pl w przeglądarce na pełnym ekranie,
 z czystym profilem i podpisanym adresem startowym. Obsługuje pliki .egz
 i linki egzamin://. Autor i wydawca: Karol Kowalski. Licencja MIT.
EOF
install -Dm755 /dev/stdin "$D/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v update-mime-database >/dev/null 2>&1 && update-mime-database /usr/share/mime || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
exit 0
SH
cp "$D/DEBIAN/postinst" "$D/DEBIAN/postrm"
DEB="$OUT/bezpieczny-egzamin_${WERSJA}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$D" "$DEB"

# 2. AppImage (bez własnego Pythona: używa python3 i GTK z systemu)
[ -n "${APPIMAGE_RUNTIME:-}" ] && [ -f "$APPIMAGE_RUNTIME" ] || { echo "Brak APPIMAGE_RUNTIME (type2-runtime 20251108)"; exit 1; }
[ "$(sha256sum "$APPIMAGE_RUNTIME" | cut -d' ' -f1)" = "$RUNTIME_SHA256" ] || { echo "Środowisko AppImage ma inną sumę SHA-256"; exit 1; }
A="$ROB/BezpiecznyEgzamin.AppDir"
wspolne "$A"
install -Dm755 /dev/stdin "$A/AppRun" <<'SH'
#!/bin/sh
# Bezpieczny Egzamin (plik AppImage): program w Pythonie z GTK z systemu
export BEZPIECZNY_EGZAMIN_IKONA="$APPDIR/bezpieczny-egzamin.png"
if ! command -v python3 >/dev/null 2>&1; then
  T="Bezpieczny Egzamin potrzebuje Pythona 3 z GTK 3 (pakiety python3 i python3-gi)."
  command -v zenity >/dev/null 2>&1 && zenity --error --text "$T" || echo "$T" >&2
  exit 1
fi
exec python3 "$APPDIR/usr/lib/bezpieczny-egzamin/bezpieczny_egzamin.py" "$@"
SH
cp "$A/usr/share/applications/bezpieczny-egzamin.desktop" "$A/bezpieczny-egzamin.desktop"
cp linux/ikony/bezpieczny-egzamin-128.png "$A/bezpieczny-egzamin.png"
ln -s bezpieczny-egzamin.png "$A/.DirIcon"
mksquashfs "$A" "$ROB/obraz.squashfs" -root-owned -noappend -comp zstd -quiet
APP="$OUT/BezpiecznyEgzamin-${WERSJA}-x86_64.AppImage"
cat "$APPIMAGE_RUNTIME" "$ROB/obraz.squashfs" > "$APP"
chmod 755 "$APP"

# 3. sumy
for f in "$DEB" "$APP"; do (cd "$OUT" && sha256sum "$(basename "$f")" > "$(basename "$f").sha256" && cat "$(basename "$f").sha256"); done
rm -rf "$ROB"
echo "Gotowe: $OUT"
