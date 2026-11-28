#!/usr/bin/env python3
# Bezpieczny Egzamin — aplikacja stanowiskowa dla ucznia platformy egzamin.info.pl (Linux).
# Autor i wydawca: Karol Kowalski. Licencja MIT (plik LICENSE).
#
# To samo co BezpiecznyEgzamin.exe w Windows:
#  - okno z kodem PIN sprawdzianu, przyciskami „Uruchom stanowisko” i „Otwórz plik .egz”,
#  - obsługa plików .egz i linków egzamin://,
#  - sprawdzenie, czy jest tylko jeden ekran,
#  - uruchomienie przeglądarki (Chrome, Edge, Chromium, Brave, a bez nich Firefox) na pełnym ekranie (--kiosk)
#    z czystym, tymczasowym profilem i podpisanym adresem startowym (HMAC-SHA256, jak w Windows).
#
# Uruchom:  bezpieczny-egzamin [kod PIN | plik.egz | egzamin://start?code=…]
#           bezpieczny-egzamin --register      (dopisuje obsługę .egz i egzamin:// dla tego użytkownika)
#           bezpieczny-egzamin --adres [kod]   (tylko wypisuje podpisany adres startowy, do sprawdzania)

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

APP_VERSION = '2.1.1'
APP_BUILD_DATE = '2026-11-28'
APP_AUTHOR = 'Karol Kowalski'
APP_CONTACT = 'pomoc@egzamin.info.pl'
DEFAULT_HOST = 'https://egzamin.info.pl'
NATIVE_SECRET = 'EgzaminInfoPl_NativeGuard_2026_SecretKey_#9f8a7b6c5d4e3f2a1b0c'
# serwer rozpoznaje program po „BezpiecznyEgzamin/” w nagłówku User-Agent (tak samo jak w Windows)
UA_CHROMIUM = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 '
               'Safari/537.36 BezpiecznyEgzamin/2.1 (EGZ-Native)')
UA_FIREFOX = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0 BezpiecznyEgzamin/2.1 (EGZ-Native)'

PRZEGLADARKI_CHROMIUM = ['google-chrome-stable', 'google-chrome', 'microsoft-edge-stable', 'microsoft-edge',
                         'chromium', 'chromium-browser', 'brave-browser']
PRZEGLADARKI_FIREFOX = ['firefox', 'firefox-esr']

DOM = os.path.expanduser('~')
XDG_DATA = os.environ.get('XDG_DATA_HOME') or os.path.join(DOM, '.local', 'share')
XDG_CACHE = os.environ.get('XDG_CACHE_HOME') or os.path.join(DOM, '.cache')


# ---------------------------------------------------------------- adres startowy (jak w BezpiecznyEgzamin.cs)

def normalizuj_kod(kod):
    return re.sub(r'[^A-Z0-9]', '', str(kod or '').upper())


def _escape(s):
    # jak Uri.EscapeDataString w .NET: zostają tylko znaki niezastrzeżone (RFC 3986)
    return urllib.parse.quote(str(s), safe='-_.~')


def podpis(dane):
    return hmac.new(NATIVE_SECRET.encode('utf-8'), dane.encode('utf-8'), hashlib.sha256).hexdigest()


def podpisany_adres(host, kod, ck, ts=None, nonce=None):
    host = (host or DEFAULT_HOST).rstrip('/')
    kod = normalizuj_kod(kod)
    ck = ck or 'GLOBAL'
    ts = int(time.time()) if ts is None else int(ts)
    nonce = nonce or secrets.token_hex(8)
    sig = podpis(f'{ts}|{nonce}|{kod}|{ck}')
    adres = host + '/?egz_client=1&kiosk_app=1'
    if kod:
        adres += '&code=' + _escape(kod)
    adres += f'&egz_ts={ts}&egz_nonce={nonce}&egz_ck={_escape(ck)}&egz_sig={sig}'
    return adres


def poprawny_host(h):
    # tylko https (Windows przyjmuje też http; tu nie wysyłamy podpisanego adresu bez szyfrowania)
    try:
        u = urllib.parse.urlsplit(h)
    except ValueError:
        return False
    return u.scheme == 'https' and bool(u.hostname)


def dane_z_linku(link):
    """egzamin://start?code=…&ck=…&host=https://… → (host, kod, ck)"""
    u = urllib.parse.urlsplit(link)
    if u.scheme.lower() != 'egzamin':
        raise ValueError('to nie jest link egzamin://')
    q = urllib.parse.parse_qs(u.query, keep_blank_values=True)
    kod = normalizuj_kod((q.get('code') or [''])[0])
    ck = (q.get('ck') or q.get('config_key') or ['GLOBAL'])[0] or 'GLOBAL'
    host = DEFAULT_HOST
    h = (q.get('host') or [''])[0]
    if h and poprawny_host(h):
        host = h.rstrip('/')
    return host, kod, ck


def dane_z_pliku(sciezka):
    """plik .egz (JSON ze strony egzamin.info.pl) → (host, kod, ck, sprawdzaj_ekrany)"""
    with open(sciezka, 'r', encoding='utf-8-sig') as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError('plik nie zawiera danych sprawdzianu')
    host = str(d.get('host') or DEFAULT_HOST).rstrip('/')
    if not poprawny_host(host):
        host = DEFAULT_HOST
    kod = normalizuj_kod(d.get('code'))
    ck = str(d.get('config_key') or 'GLOBAL')
    sprawdzaj = d.get('block_multi_display', True) is not False
    return host, kod, ck, sprawdzaj


# ---------------------------------------------------------------- przeglądarka

def znajdz_przegladarke():
    """(ścieżka, 'chromium'|'firefox') albo (None, None)"""
    for nazwa in PRZEGLADARKI_CHROMIUM:
        p = shutil.which(nazwa)
        if p:
            return p, 'chromium'
    for nazwa in PRZEGLADARKI_FIREFOX:
        p = shutil.which(nazwa)
        if p:
            return p, 'firefox'
    return None, None


def katalog_profili(przegladarka):
    # przeglądarki ze sklepu Snap (Ubuntu) widzą tylko swój folder w ~/snap, nie /tmp ani ukryte foldery
    prawdziwa = os.path.realpath(przegladarka)
    if '/snap/' in prawdziwa or przegladarka.startswith('/snap/'):
        nazwa = os.path.basename(przegladarka)
        nazwa = 'firefox' if 'firefox' in nazwa else ('chromium' if 'chromium' in nazwa else nazwa)
        return os.path.join(DOM, 'snap', nazwa, 'common', 'bezpieczny-egzamin')
    return os.path.join(XDG_CACHE, 'bezpieczny-egzamin')


def sprzataj_profile(katalog, starsze_niz=24 * 3600):
    # profile z poprzednich sprawdzianów (przeglądarka pracuje na kopii, więc usuwamy dopiero dzień później)
    try:
        for n in os.listdir(katalog):
            p = os.path.join(katalog, n)
            if n.startswith('profil-') and time.time() - os.path.getmtime(p) > starsze_niz:
                shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


def nowy_profil(przegladarka, rodzaj):
    katalog = katalog_profili(przegladarka)
    os.makedirs(katalog, exist_ok=True)
    sprzataj_profile(katalog)
    profil = tempfile.mkdtemp(prefix='profil-', dir=katalog)
    if rodzaj == 'chromium':
        open(os.path.join(profil, 'First Run'), 'w').close()
        os.makedirs(os.path.join(profil, 'Default'), exist_ok=True)
        with open(os.path.join(profil, 'Default', 'Preferences'), 'w', encoding='utf-8') as f:
            # bez propozycji tłumaczenia strony (na komputerze z angielskim Linuxem zasłaniała arkusz)
            json.dump({'browser': {'has_seen_welcome_page': True}, 'devtools': {'preferences': {'currentDockState': '"undocked"'}},
                       'translate': {'enabled': False}, 'translate_blocked_languages': ['pl']}, f)
    else:
        with open(os.path.join(profil, 'user.js'), 'w', encoding='utf-8') as f:
            for k, v in [('general.useragent.override', UA_FIREFOX), ('browser.shell.checkDefaultBrowser', False),
                         ('browser.aboutwelcome.enabled', False), ('datareporting.policy.dataSubmissionEnabled', False),
                         ('toolkit.telemetry.reportingpolicy.firstRun', False), ('browser.startup.homepage_override.mstone', 'ignore'),
                         ('extensions.enabledScopes', 0), ('browser.translations.enable', False)]:
                f.write(f'user_pref({json.dumps(k)}, {json.dumps(v)});\n')
    return profil


def polecenie_przegladarki(przegladarka, rodzaj, profil, adres):
    if rodzaj == 'chromium':
        return [przegladarka, f'--user-data-dir={profil}', '--kiosk', '--start-fullscreen', adres, '--no-first-run', '--no-default-browser-check',
                '--disable-extensions', '--disable-plugins-discovery', '--disable-sync', '--disable-translate',
                '--disable-features=Translate,EdgeSidebar,msEdgeSidebarV2,msHubApps,msWelcomePage',
                f'--user-agent={UA_CHROMIUM}']
    return [przegladarka, '--new-instance', '--profile', profil, '--kiosk', adres]


# ---------------------------------------------------------------- menu programów: .egz i egzamin:// (AppImage i --register)

TYP_EGZ = '''<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-egzamin">
    <comment>Plik startowy sprawdzianu (Bezpieczny Egzamin)</comment>
    <glob pattern="*.egz"/>
  </mime-type>
</mime-info>
'''


def _zapisz_jesli_inny(plik, tresc, tryb='w'):
    try:
        with open(plik, 'r', encoding='utf-8') as f:
            if f.read() == tresc:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(plik), exist_ok=True)
    with open(plik, tryb, encoding='utf-8') as f:
        f.write(tresc)
    return True


def zarejestruj(program, ikona):
    """Wpis w menu programów, typ pliku .egz i obsługa linków egzamin:// dla tego użytkownika (jak rejestr w Windows)."""
    cytuj = lambda s: '"' + re.sub(r'(["`$\\\\])', r'\\\\\1', s) + '"'
    wpis = '\n'.join([
        '[Desktop Entry]', 'Type=Application', 'Name=Bezpieczny Egzamin',
        'Comment=Aplikacja stanowiskowa dla ucznia (egzamin.info.pl)',
        f'Exec={cytuj(program)} %u', 'Icon=bezpieczny-egzamin', 'Terminal=false', 'Categories=Education;',
        'MimeType=application/x-egzamin;x-scheme-handler/egzamin;', 'StartupWMClass=bezpieczny-egzamin', ''])
    apps = os.path.join(XDG_DATA, 'applications')
    zmiany = _zapisz_jesli_inny(os.path.join(apps, 'bezpieczny-egzamin.desktop'), wpis)
    typ = _zapisz_jesli_inny(os.path.join(XDG_DATA, 'mime', 'packages', 'bezpieczny-egzamin.xml'), TYP_EGZ)
    if ikona and os.path.exists(ikona):
        cel = os.path.join(XDG_DATA, 'icons', 'hicolor', '128x128', 'apps', 'bezpieczny-egzamin.png')
        if not os.path.exists(cel) or os.path.getsize(cel) != os.path.getsize(ikona):
            os.makedirs(os.path.dirname(cel), exist_ok=True)
            shutil.copyfile(ikona, cel)
    for pol in ([['update-desktop-database', apps]] if zmiany else []) + ([['update-mime-database', os.path.join(XDG_DATA, 'mime')]] if typ else []) \
            + [['xdg-mime', 'default', 'bezpieczny-egzamin.desktop', 'x-scheme-handler/egzamin', 'application/x-egzamin']]:
        try:
            subprocess.run(pol, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass


# ---------------------------------------------------------------- okna (GTK 3)

def gtk():
    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('Gdk', '3.0')
    from gi.repository import Gtk, Gdk
    return Gtk, Gdk


def komunikat(tekst, tytul='Bezpieczny Egzamin', rodzaj='info', przyciski=None):
    """Okienko z komunikatem; przyciski: lista (napis, odpowiedź). Zwraca odpowiedź."""
    Gtk, _ = gtk()
    typy = {'info': Gtk.MessageType.INFO, 'uwaga': Gtk.MessageType.WARNING, 'blad': Gtk.MessageType.ERROR}
    d = Gtk.MessageDialog(message_type=typy.get(rodzaj, Gtk.MessageType.INFO), buttons=Gtk.ButtonsType.NONE, text=tytul)
    d.format_secondary_text(tekst)
    d.set_title(tytul)
    for napis, odp in (przyciski or [('OK', Gtk.ResponseType.OK)]):
        d.add_button(napis, odp)
    odp = d.run()
    d.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    return odp


def liczba_ekranow():
    try:
        _, Gdk = gtk()
        return max(1, Gdk.Display.get_default().get_n_monitors())
    except Exception:
        return 1


def uruchom_stanowisko(host, kod, ck, sprawdzaj_ekrany=True):
    Gtk, _ = gtk()
    while sprawdzaj_ekrany and liczba_ekranow() > 1:
        odp = komunikat(
            'Podczas sprawdzianu dozwolona jest praca wyłącznie na jednym ekranie.\n'
            'Odłącz dodatkowy monitor albo w ustawieniach ekranów wybierz tylko ekran komputera (np. klawisz Super + P), '
            'a następnie kliknij „Ponów próbę”.',
            'Wykryto drugi monitor lub projektor', 'uwaga',
            [('Anuluj', Gtk.ResponseType.CANCEL), ('Ponów próbę', Gtk.ResponseType.OK)])
        if odp != Gtk.ResponseType.OK:
            return False
    adres = podpisany_adres(host, kod, ck)
    przegladarka, rodzaj = znajdz_przegladarke()
    try:
        if not przegladarka:
            subprocess.Popen(['xdg-open', adres], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        profil = nowy_profil(przegladarka, rodzaj)
        subprocess.Popen(polecenie_przegladarki(przegladarka, rodzaj, profil, adres), start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as e:
        komunikat('Błąd uruchamiania stanowiska: ' + str(e), rodzaj='blad')
        return False


def o_programie():
    komunikat(
        'Aplikacja stanowiskowa dla ucznia\n\n'
        f'Wersja programu:  {APP_VERSION} (Linux, {APP_BUILD_DATE})\n'
        f'Autor i wydawca:  {APP_AUTHOR}\n'
        'Strona systemu:   https://egzamin.info.pl\n'
        f'Kontakt / pomoc:  {APP_CONTACT}\n'
        'Kod źródłowy:     https://github.com/LiveProductionPL/bezpieczny-egzamin\n\n'
        f'© 2023–2026 {APP_AUTHOR}. Licencja MIT.',
        f'O programie — Bezpieczny Egzamin v{APP_VERSION}')


CSS = b'''
#naglowek { background-color: #0f172a; padding: 16px 22px; }
#tytul { color: #ffffff; font-size: 17pt; font-weight: bold; }
#wersja { color: #86efac; background-color: #14532d; font-family: monospace; font-weight: bold; padding: 2px 6px; border-radius: 4px; }
#podtytul { color: #bfdbfe; font-size: 9pt; }
#tresc { background-color: #f8fafc; padding: 16px 22px; }
#stan-ok { color: #166534; font-weight: bold; }
#stan-zly { color: #b91c1c; font-weight: bold; }
#etykieta { color: #1e293b; font-weight: bold; }
#pin { font-family: monospace; font-size: 15pt; font-weight: bold; }
#uruchom { background-image: none; background-color: #16a34a; color: #ffffff; font-weight: bold; padding: 10px; border: none; }
#otworz { background-image: none; background-color: #2563eb; color: #ffffff; font-weight: bold; padding: 8px; border: none; }
#stopka { background-color: #f1f5f9; border: 1px solid #cbd5e1; padding: 8px 10px; }
#stopka label { color: #475569; font-size: 8.5pt; }
'''


def okno_startowe():
    Gtk, Gdk = gtk()
    styl = Gtk.CssProvider()
    styl.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), styl, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    okno = Gtk.Window(title=f'Bezpieczny Egzamin v{APP_VERSION} — egzamin.info.pl')
    okno.set_wmclass('bezpieczny-egzamin', 'Bezpieczny Egzamin')
    okno.set_default_size(540, -1)
    okno.set_resizable(False)
    okno.set_position(Gtk.WindowPosition.CENTER)
    ikona = os.environ.get('BEZPIECZNY_EGZAMIN_IKONA')
    if ikona and os.path.exists(ikona):
        okno.set_icon_from_file(ikona)
    okno.connect('destroy', Gtk.main_quit)

    pion = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    okno.add(pion)

    naglowek = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, name='naglowek')
    rzad = Gtk.Box(spacing=12)
    rzad.pack_start(Gtk.Label(label='🛡️ Bezpieczny Egzamin', name='tytul', xalign=0), False, False, 0)
    rzad.pack_start(Gtk.Label(label='v' + APP_VERSION, name='wersja'), False, False, 0)
    naglowek.pack_start(rzad, False, False, 0)
    naglowek.pack_start(Gtk.Label(label='Autor i wydawca: ' + APP_AUTHOR, name='podtytul', xalign=0), False, False, 0)
    pion.pack_start(naglowek, False, False, 0)

    tresc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, name='tresc')
    pion.pack_start(tresc, True, True, 0)
    ekrany = liczba_ekranow()
    tresc.pack_start(Gtk.Label(
        label=f'✓ Obsługa plików .egz i linków egzamin://  |  Liczba ekranów: {ekrany}' + (' (Odłącz 2. ekran!)' if ekrany > 1 else ' (OK)'),
        name='stan-zly' if ekrany > 1 else 'stan-ok', xalign=0), False, False, 0)
    tresc.pack_start(Gtk.Label(label='Kod PIN sprawdzianu (opcjonalnie — możesz też wpisać go na ekranie):', name='etykieta', xalign=0), False, False, 4)
    pin = Gtk.Entry(name='pin')
    pin.connect('changed', lambda e: (e.get_text() != e.get_text().upper()) and e.set_text(e.get_text().upper()))
    tresc.pack_start(pin, False, False, 0)

    def uruchom(*_):
        okno.hide()
        uruchom_stanowisko(DEFAULT_HOST, pin.get_text().strip(), 'GLOBAL', True)
        Gtk.main_quit()

    przycisk = Gtk.Button(label='🚀 Uruchom stanowisko egzaminacyjne (Pełny ekran)', name='uruchom')
    przycisk.connect('clicked', uruchom)
    pin.connect('activate', uruchom)
    tresc.pack_start(przycisk, False, False, 4)

    def otworz(*_):
        d = Gtk.FileChooserDialog(title='Wybierz plik startowy sprawdzianu (.egz)', parent=okno, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons('Anuluj', Gtk.ResponseType.CANCEL, 'Otwórz', Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name('Pliki sprawdzianu (*.egz)')
        f.add_pattern('*.egz')
        d.add_filter(f)
        wszystkie = Gtk.FileFilter()
        wszystkie.set_name('Wszystkie pliki')
        wszystkie.add_pattern('*')
        d.add_filter(wszystkie)
        odp = d.run()
        plik = d.get_filename()
        d.destroy()
        if odp == Gtk.ResponseType.OK and plik:
            okno.hide()
            otworz_plik(plik)
            Gtk.main_quit()

    rzad2 = Gtk.Box(spacing=10)
    b1 = Gtk.Button(label='📂 Otwórz plik sprawdzianu (.egz) z dysku', name='otworz')
    b1.connect('clicked', otworz)
    b2 = Gtk.Button(label='ℹ️ O programie')
    b2.connect('clicked', lambda *_: o_programie())
    rzad2.pack_start(b1, True, True, 0)
    rzad2.pack_start(b2, False, False, 0)
    tresc.pack_start(rzad2, False, False, 0)

    stopka = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, name='stopka')
    stopka.pack_start(Gtk.Label(label=f'Autor i wydawca: {APP_AUTHOR}  •  Wersja: {APP_VERSION} (Linux)', xalign=0), False, False, 0)
    stopka.pack_start(Gtk.Label(label=f'Wsparcie techniczne: {APP_CONTACT}   •   Zamknięcie po teście: Alt + F4', xalign=0), False, False, 0)
    tresc.pack_start(stopka, False, False, 6)

    okno.show_all()
    pin.grab_focus()
    Gtk.main()


def otworz_plik(sciezka):
    try:
        host, kod, ck, sprawdzaj = dane_z_pliku(sciezka)
    except (OSError, ValueError) as e:
        komunikat('Wybrany plik .egz jest nieprawidłowy: ' + str(e), rodzaj='blad')
        return
    uruchom_stanowisko(host, kod, ck, sprawdzaj)


def otworz_link(link):
    try:
        host, kod, ck = dane_z_linku(link)
    except ValueError as e:
        komunikat('Nie udało się otworzyć linku egzaminacyjnego: ' + str(e), rodzaj='uwaga')
        return
    uruchom_stanowisko(host, kod, ck, True)


def main(argv):
    arg = argv[1].strip() if len(argv) > 1 else ''
    if arg in ('--wersja', '--version'):
        print(f'Bezpieczny Egzamin {APP_VERSION} (Linux)')
        return 0
    if arg == '--adres':
        print(podpisany_adres(DEFAULT_HOST, argv[2] if len(argv) > 2 else '', 'GLOBAL'))
        return 0
    program = os.environ.get('APPIMAGE') or os.environ.get('BEZPIECZNY_EGZAMIN_PROGRAM')
    # plik AppImage dopisuje obsługę .egz i egzamin:// przy każdym starcie (jak program w Windows do rejestru)
    if os.environ.get('APPIMAGE') or arg == '--register':
        zarejestruj(program or os.path.abspath(argv[0]), os.environ.get('BEZPIECZNY_EGZAMIN_IKONA'))
    try:
        gtk()
    except (ImportError, ValueError):
        tekst = 'Bezpieczny Egzamin potrzebuje Pythona 3 z biblioteką GTK 3 (pakiety python3-gi i gir1.2-gtk-3.0).'
        print(tekst, file=sys.stderr)
        for pol in (['zenity', '--error', '--text', tekst], ['notify-send', 'Bezpieczny Egzamin', tekst]):
            if shutil.which(pol[0]):
                subprocess.run(pol)
                break
        return 1
    if arg == '--register':
        komunikat(f'Program Bezpieczny Egzamin v{APP_VERSION} został zarejestrowany w systemie.\n'
                  f'Autor i wydawca: {APP_AUTHOR}\nPliki .egz oraz linki egzamin:// są gotowe do użycia.',
                  'Bezpieczny Egzamin — Rejestracja')
        return 0
    if arg.lower().startswith('egzamin://'):
        otworz_link(arg)
        return 0
    if arg and os.path.isfile(arg):
        otworz_plik(arg)
        return 0
    okno_startowe()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
