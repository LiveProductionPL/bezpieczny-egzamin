# Bezpieczny Egzamin (Windows i Linux)

**Bezpieczny Egzamin** to otwartoźródłowa aplikacja kliencka dla systemu Windows (C# / .NET WinForms), przeznaczona dla uczniów i szkół korzystających z platformy edukacyjnej [egzamin.info.pl](https://egzamin.info.pl/).

Aplikacja uruchamia dedykowane środowisko egzaminacyjne w trybie pełnoekranowym oraz przeprowadza diagnostykę połączenia ze stanowiskiem egzaminacyjnym.

---

## Informacje o projekcie / Project Information (Certum Open Source Verification)

Projekt jest indywidualnym projektem Karola Kowalskiego, rozwijanym prywatnie, poza działalnością gospodarczą. Autorem i wydawcą aplikacji jest Karol Kowalski, występujący o certyfikat jako osoba fizyczna. `LiveProductionPL` jest nazwą osobistego konta GitHub autora.

* **Nazwa projektu / Project Name:** Bezpieczny Egzamin
* **Autor / Author & Maintainer:** Karol Kowalski (osoba fizyczna / individual developer)
* **Strona projektu / Website:** [https://egzamin.info.pl/](https://egzamin.info.pl/)
* **Typ projektu / Project type:** Indywidualny projekt Open Source / Individual Open Source project
* **Konto autora w GitHub / Author's personal GitHub account:** [LiveProductionPL](https://github.com/LiveProductionPL)
* **Licencja / License:** MIT License (Open Source — see [LICENSE](./LICENSE))
* **Wersja / Version:** 2.1.1

---

## Funkcje programu / Features

1. **Automatyczne wykrywanie przeglądarek Chromium (Microsoft Edge / Google Chrome / Brave)** i uruchamianie natywnego trybu `--app` na pełnym ekranie.
2. **Obsługa kodów PIN sprawdzianów** przekazywanych bezpośrednio z nazwy pliku (np. `BezpiecznyEgzamin_2TI21.exe`) lub wpisanych w oknie startowym.
3. **Kryptograficzny token sesji (`EGZ-Kiosk-Guard/2.1`)** potwierdzający uruchomienie arkusza w dedykowanej aplikacji.

---

## Kompilacja ze źródeł / Building from Source

Wymagania: System Windows 10/11 z wbudowanym kompilatorem `.NET Framework 4.x` (`csc.exe`).

```powershell
powershell -ExecutionPolicy Bypass -File .\build_and_sign.ps1
```

---

## Linux

Wersja na Linuxa jest w folderze [`linux/`](./linux): ten sam program w Pythonie 3 z GTK 3 (okno z kodem PIN, pliki `.egz`,
linki `egzamin://`, sprawdzenie jednego ekranu, przeglądarka na pełnym ekranie z czystym profilem i podpisanym adresem
startowym, jak w Windows). Przeglądarka: Google Chrome, Microsoft Edge, Chromium albo Brave (`--kiosk`), a bez nich Firefox
(`--kiosk`, własny profil). Przeglądarki ze sklepu Snap (Ubuntu) dostają profil w `~/snap/<przeglądarka>/common`.

* `bezpieczny-egzamin_<wersja>_all.deb` — Ubuntu, Debian, Mint (dociąga `python3-gi` i `gir1.2-gtk-3.0`),
* `BezpiecznyEgzamin-<wersja>-x86_64.AppImage` — inne Linuxy z Pythonem 3 i GTK 3; przy starcie dopisuje obsługę `.egz`
  i `egzamin://` w `~/.local/share` (jak program w Windows do rejestru).

Budowa i próba (zrzuty ekranu) na Ubuntu GitHuba: `.github/workflows/linux.yml` (`linux/zbuduj.sh`).
Testy bez okien: `python3 linux/test_bezpieczny_egzamin.py`.
