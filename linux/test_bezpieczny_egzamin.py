#!/usr/bin/env python3
# Testy wersji na Linuxa bez okien (GTK niepotrzebne):  python3 linux/test_bezpieczny_egzamin.py
# Z argumentem --php sprawdza też podpis tak, jak liczy go serwer (php hash_hmac), jeśli jest polecenie php.
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bezpieczny_egzamin as be  # noqa: E402

bledy = 0


def ok(nazwa, warunek, szczegoly=''):
    global bledy
    print(('OK   ' if warunek else 'BŁĄD ') + nazwa + ('' if warunek or not szczegoly else ' — ' + str(szczegoly)))
    if not warunek:
        bledy += 1


# 1. kod PIN jak w Windows: wielkie litery i cyfry
ok('kod: wielkie litery bez znaków', be.normalizuj_kod(' 2ti-21 ąx ') == '2TI21X')

# 2. podpisany adres: pola i podpis jak w BezpiecznyEgzamin.cs (ts|nonce|kod|ck, HMAC-SHA256)
a = be.podpisany_adres('https://egzamin.info.pl/', '2ti21', 'GLOBAL', ts=1764300000, nonce='0123456789abcdef')
q = urllib.parse.parse_qs(urllib.parse.urlsplit(a).query)
ok('adres: host i znaczniki programu', a.startswith('https://egzamin.info.pl/?egz_client=1&kiosk_app=1&code=2TI21&'), a)
ok('adres: ts, nonce, ck', q['egz_ts'] == ['1764300000'] and q['egz_nonce'] == ['0123456789abcdef'] and q['egz_ck'] == ['GLOBAL'])
oczekiwany = hmac.new(be.NATIVE_SECRET.encode(), b'1764300000|0123456789abcdef|2TI21|GLOBAL', hashlib.sha256).hexdigest()
ok('adres: podpis HMAC', q['egz_sig'] == [oczekiwany])
bez = be.podpisany_adres(None, '', '')
ok('adres bez kodu: bez code=, ck GLOBAL', '&code=' not in bez and 'egz_ck=GLOBAL' in bez and bez.startswith(be.DEFAULT_HOST + '/?'))
ok('adres: losowy nonce 16 znaków hex', len(urllib.parse.parse_qs(urllib.parse.urlsplit(bez).query)['egz_nonce'][0]) == 16)
ok('ck z ukośnikiem zakodowany jak Uri.EscapeDataString', 'egz_ck=a%2Fb%20c' in be.podpisany_adres(None, 'X', 'a/b c'))

if '--php' in sys.argv and shutil.which('php'):
    kod = "echo hash_hmac('sha256', '1764300000|0123456789abcdef|2TI21|GLOBAL', getenv('SEKRET'));"
    php = subprocess.run(['php', '-r', kod], capture_output=True, text=True, env={**os.environ, 'SEKRET': be.NATIVE_SECRET}).stdout.strip()
    ok('podpis taki sam jak w PHP na serwerze (hash_hmac)', php == oczekiwany, php)

# 3. link egzamin://
ok('link: kod, ck', be.dane_z_linku('egzamin://start?code=ab-12&ck=klucz1') == (be.DEFAULT_HOST, 'AB12', 'klucz1'))
ok('link: host https przyjęty', be.dane_z_linku('egzamin://start?host=https://test.egzamin.info.pl/')[0] == 'https://test.egzamin.info.pl')
ok('link: host http odrzucony', be.dane_z_linku('egzamin://start?host=http://zly.example/')[0] == be.DEFAULT_HOST)
ok('link: config_key zamiast ck', be.dane_z_linku('egzamin://x?config_key=K2')[2] == 'K2')
try:
    be.dane_z_linku('https://egzamin.info.pl/')
    ok('link: inny schemat odrzucony', False)
except ValueError:
    ok('link: inny schemat odrzucony', True)

# 4. plik .egz (taki, jaki robi seb_generate_egz na serwerze)
tmp = tempfile.mkdtemp()
egz = os.path.join(tmp, 'Sprawdzian.egz')
with open(egz, 'w', encoding='utf-8') as f:
    json.dump({'app': 'BezpiecznyEgzamin', 'version': 2, 'code': '2ti21', 'host': 'https://egzamin.info.pl',
               'config_key': 'abc123', 'block_multi_display': False}, f, ensure_ascii=False, indent=4)
ok('plik .egz: dane', be.dane_z_pliku(egz) == ('https://egzamin.info.pl', '2TI21', 'abc123', False))
with open(egz, 'w', encoding='utf-8') as f:
    f.write('{"code":"X1"}')
ok('plik .egz: domyślne host, ck i jeden ekran', be.dane_z_pliku(egz) == (be.DEFAULT_HOST, 'X1', 'GLOBAL', True))
with open(egz, 'w', encoding='utf-8') as f:
    f.write('to nie json')
try:
    be.dane_z_pliku(egz)
    ok('plik .egz: zły plik odrzucony', False)
except ValueError:
    ok('plik .egz: zły plik odrzucony', True)

# 5. przeglądarka: profil i polecenie
be.XDG_CACHE = tmp
p = be.nowy_profil('/usr/bin/google-chrome', 'chromium')
ok('profil Chromium: First Run i Preferences', os.path.exists(os.path.join(p, 'First Run')) and os.path.exists(os.path.join(p, 'Default', 'Preferences')))
pol = be.polecenie_przegladarki('/usr/bin/google-chrome', 'chromium', p, 'https://x/')
ok('Chromium: --kiosk, profil, User-Agent z BezpiecznyEgzamin/', '--kiosk' in pol and f'--user-data-dir={p}' in pol and any(x.startswith('--user-agent=') and 'BezpiecznyEgzamin/' in x for x in pol))
pf = be.nowy_profil('/usr/bin/firefox', 'firefox')
with open(os.path.join(pf, 'user.js'), encoding='utf-8') as f:
    ok('profil Firefoksa: User-Agent z BezpiecznyEgzamin/', 'BezpiecznyEgzamin/' in f.read())
ok('Firefox: --kiosk i osobny profil', be.polecenie_przegladarki('/usr/bin/firefox', 'firefox', pf, 'https://x/')[1:5] == ['--new-instance', '--profile', pf, '--kiosk'])
ok('Snap: profil w ~/snap/<przeglądarka>/common', be.katalog_profili('/snap/bin/firefox').endswith(os.path.join('snap', 'firefox', 'common', 'bezpieczny-egzamin')))
stary = os.path.join(tmp, 'bezpieczny-egzamin', 'profil-stary')
os.makedirs(stary)
os.utime(stary, (0, 0))
be.nowy_profil('/usr/bin/google-chrome', 'chromium')
ok('stare profile (starsze niż doba) usunięte', not os.path.exists(stary) and os.path.exists(p))
shutil.rmtree(tmp, ignore_errors=True)

print('\n' + (f'{bledy} BŁĘDÓW' if bledy else 'Wszystko OK'))
sys.exit(1 if bledy else 0)
