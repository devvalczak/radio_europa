# Jarvis: uruchomienie produkcyjne (krok po kroku)

**Produkcja: Linux + Docker** — docelowy laptop, działa 24/7, dostęp z telefonu przez Cloudflare.
Pisanie i testowanie zmian (macOS + Docker + VS Code, bez Pythona i Node na hoście): [DEVELOPMENT.md](DEVELOPMENT.md).

Dla laptopa z Linuxem (Ubuntu/Debian/Mint; ≤ 8 GB RAM wystarczy). Całość działa w Dockerze: nie instalujesz Pythona ani Node.js.
Czas: ok. 15 minut, z czego większość to pierwsze budowanie obrazów.

> Uwaga: to pierwsze uruchomienie w historii projektu. Testy, build i E2E przechodzą w CI, ale samych obrazów Dockera
> nigdy nie zbudowano. Jeśli coś się wywali, skopiuj komunikat (punkt 10) — to jest właśnie cel tej rundy.

## 1. Wymagania (jednorazowo)

```bash
sudo apt update
sudo apt install -y git make python3 python3-cryptography docker.io docker-compose-v2
sudo usermod -aG docker $USER      # potem wyloguj się i zaloguj ponownie (albo: newgrp docker)
docker compose version             # ma wypisać wersję v2.x
```

Na starszym Ubuntu bez pakietu `docker-compose-v2` zainstaluj Dockera według docs.docker.com/engine/install/ubuntu
(pakiet `docker-compose-plugin`). `python3-cryptography` jest potrzebny tylko `make init` do wygenerowania sekretów (bez niego
`make init` zrobi to w kontenerze).

## 2. Pobranie kodu

```bash
git clone https://github.com/devvalczak/radio_europa.git jarvis    # repo prywatne: zaloguj się (gh auth login) albo użyj SSH
cd jarvis
git checkout main
```

## 3. Konfiguracja (`.env`)

```bash
make init
```

Tworzy `.env` z sekretami (klucz sesji, klucz szyfrowania haseł, klucze push VAPID) i wypisuje **token pierwszej konfiguracji** —
zapisz go na chwilę. Potem otwórz `.env` i ustaw:

- `JARVIS_VAPID_SUBJECT=mailto:twoj@adres` (wymóg usług push; nie jest nigdzie pokazywany),
- na czas testów tylko pod `http://localhost`: zostaw `JARVIS_COOKIE_SECURE=true`; jeśli po zalogowaniu wraca ekran logowania,
  ustaw `false` (i z powrotem `true`, gdy wejdziesz przez https z Cloudflare).

**Od razu skopiuj cały `.env` do menedżera haseł.** Kopie bazy nie zawierają klucza szyfrowania — bez niego hasła skrzynek,
hostów SSH i kalendarzy z kopii są nie do odczytania.

## 4. Start

```bash
make up          # pierwszy raz buduje obrazy: 5–10 min
make logs        # podgląd logów (Ctrl+C kończy podgląd, aplikacja działa dalej)
```

Wejdź na **http://localhost:8080**, podaj token z `make init`, wybierz login i hasło (min. 12 znaków). Potem usuń linię
`JARVIS_SETUP_TOKEN=…` z `.env` i zrób `make up` (Diagnostyka i tak o tym przypomni).

Jeśli w logach jest `PermissionError` / `unable to open database file` dla `/data`: kontener pracuje jako użytkownik o UID 1000,
a katalog `data` należy do kogoś innego. Napraw: `sudo chown -R 1000:1000 data && make up`.

## 5. Pierwsze 10 minut w aplikacji

1. **Diagnostyka** (menu → System → Diagnostyka): przejrzyj czerwone i żółte pozycje; wolne testy (sieć) uruchamia się przyciskiem.
2. **2FA:** Ustawienia → Weryfikacja dwuetapowa → „Włącz 2FA”, dodaj sekret w aplikacji (Aegis, Google Authenticator, 1Password).
3. **Pogoda:** moduł Pogoda → dodaj miejscowość (pierwsze prawdziwe połączenie z Open-Meteo — daj znać, jeśli coś nie gra).
4. **Zadania i Poranny brief:** dodaj zadanie na jutro, w module „Poranny brief” kliknij „Włącz” (strefa i godzina z przeglądarki).
5. **Kopie zapasowe:** Ustawienia → Kopie zapasowe → „Zrób kopię teraz”. Kopia poza laptopem: patrz README → „Kopie zapasowe”.
6. Opcjonalnie: Poczta (Gmail: hasło aplikacji), Kalendarz → „Kalendarze zewnętrzne” (iCloud: `https://caldav.icloud.com`
   + hasło aplikacji; Google: tajny adres iCal), Zakupy (sklep EMMA — najpierw sprawdzenie z punktu 9), Konsola SSH.

## 6. Telefon: https, PWA i push

Push i instalacja na telefonie wymagają https, więc potrzebny jest tunel Cloudflare.

**Szybki test (bez domeny):**
```bash
make up-quick && sleep 10 && make quick-url    # wypisze https://….trycloudflare.com (zmienia się przy każdym starcie)
```
Otwórz ten adres na telefonie → zaloguj się → menu przeglądarki „Dodaj do ekranu głównego” → otwórz z ekranu głównego →
Ustawienia → „Włącz powiadomienia” → „Wyślij testowe”. W Diagnostyce sekcja „To urządzenie” sprawdza push krok po kroku.
Na iPhonie push działa tylko z aplikacji dodanej do ekranu głównego (iOS 16.4+).

**Docelowo (własna domena w Cloudflare):** README → „Dostęp z internetu (Cloudflare)” — nazwany tunel (`make up-tunnel`)
i Cloudflare Access (z wyjątkiem Bypass dla `/api/public/calendar/*`, jeśli używasz subskrypcji iCal).

Port 8080 słucha tylko na `127.0.0.1` — z telefonu w tej samej sieci Wi‑Fi nie wejdziesz bezpośrednio, tylko przez tunel.

## 7. Codzienne użycie

```bash
make up          # start / restart po zmianie .env
make down        # zatrzymanie (dane zostają w ./data; zatrzymuje też Ollamę i tunele)
make logs        # logi; w aplikacji: Dziennik
make backup      # kopia bazy teraz (oprócz automatycznej co 24 h)
```

### Lokalny model AI (Ollama)

```bash
make up-ai                      # to samo co make up + kontener Ollamy (modele w ./data/ollama)
make ai-pull m=qwen2.5:3b       # opcjonalnie: pobranie wybranego modelu z terminala
```

`make up-ai` uruchamia tylko **pusty** kontener Ollamy: **nie pobiera żadnego modelu**. Model pobierasz sam, jeden lub kilka:
w aplikacji (**Ustawienia → AI → Modele lokalne** → „Pobierz” przy modelu z listy albo własna nazwa z ollama.com/library)
albo komendą `make ai-pull m=<model>`. Pobrane modele zostają w `./data/ollama` i przeżywają restart. Wybór modelu przy samym
uruchomieniu (`make up-ai m=…`) nie jest zrobiony.

W aplikacji wybierasz „Aktywny model” — przełączenie to jedno kliknięcie, a model, którego nie używasz, można usunąć z dysku.
Serwer sam tworzy połączenie „Ollama (lokalny)” (bez klucza, znacznik „lokalne”, więc działa też „Tylko lokalnie” dla poczty).
Na laptopie ≤ 8 GB RAM bez GPU wybieraj modele 1–4B; w pamięci jest jeden model naraz i zwalnia się po 5 minutach (`OLLAMA_KEEP_ALIVE`).

Ollama zainstalowana na samym laptopie (zamiast w kontenerze): ustaw `JARVIS_OLLAMA_URL=http://host.docker.internal:11434`
w `.env` i uruchamiaj zwykłe `make up`. Bez `make up-ai` strona „Modele lokalne” pokaże „Ollama nie odpowiada”, dopóki Ollama nie działa.

Docker uruchamia Jarvisa ponownie po restarcie laptopa (`restart: unless-stopped`), o ile usługa Docker startuje z systemem
(`sudo systemctl enable docker`).

## 8. Aktualizacja do nowej wersji

```bash
make backup                 # na wszelki wypadek
git pull
make up                     # przebudowuje obrazy; migracje bazy wykonują się same przy starcie
```

Przywrócenie kopii, gdyby coś poszło źle: `make restore f=data/backups/<plik>.db.gz` (odkłada obecną bazę obok).

## 9. Weryfikacja rzeczy sprawdzanych dotąd tylko na atrapach

Każdy punkt to osobna rzecz do zgłoszenia, jeśli nie działa (opis i zadanie w `docs/HANDOFF.md`, sekcja 4A):
Diagnostyka (wszystkie testy), Open-Meteo (pogoda), EMMA — zapisuje prawdziwe strony sklepu do `emma-pages/` i pokazuje, ile
produktów rozpoznał parser:
```bash
mkdir -p emma-pages && docker compose run --rm -v "$PWD/scripts:/srv/scripts:ro" -v "$PWD/emma-pages:/out" core \
  python /srv/scripts/emma_probe.py mleko /out
```
Dalej: IMAP/Gmail, push na telefonie, konsola SSH do własnego laptopa
(`sudo apt install openssh-server`, adres `host.docker.internal`), tunel Cloudflare, CalDAV (iCloud/Nextcloud/Fastmail),
tajny adres iCal Google, lokalny model Ollama (pobranie, przełączanie, czas odpowiedzi, „Sprawdź narzędzia”), Gemini (połączenie w Ustawieniach → AI albo `JARVIS_AI_PROVIDER=gemini` w `.env`).

## 10. Gdy coś nie działa

- `make logs` (albo `docker compose logs core --tail=200`) — skopiuj ostatnie ~50 linii, **bez** zawartości `.env`.
- Budowanie przerwane z braku pamięci (`Killed` przy `npm`): zamknij przeglądarkę na czas `make up` albo dodaj swap.
- Port zajęty: zmień `JARVIS_PORT` w `.env`.
- `permission denied … docker.sock`: nie wylogowałeś się po `usermod -aG docker`.
- Logowanie wraca do ekranu logowania: `JARVIS_COOKIE_SECURE` (punkt 3).

Z takim opisem nowa sesja Claude (prompt w `docs/HANDOFF.md`, sekcja 6) wie, od czego zacząć.
