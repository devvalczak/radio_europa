# Jarvis (radio_europa)

Osobisty dashboard „do daily użycia": rdzeń (hub) + moduły. Produkcja: laptop z Linuxem w Dockerze, wystawiony przez
Cloudflare Tunnel. Rozwój: użytkownik pracuje na **macOS w VS Code i nie instaluje Pythona/Node na hoście** — wszystko
w kontenerze deweloperskim (`dev/Dockerfile`, `docker-compose.dev.yml`, `.devcontainer/`). Komendy uruchamiane na hoście
(Makefile `dev*`, `init`, `up`) muszą działać na BSD (macOS) i GNU (Linux): `sed -i.bak` zamiast `sed -i`, `$(PYTHON)` zamiast
`python`, bez `readlink -f`/`grep -P`. Start serwerów deweloperskich jest w jednym miejscu: `dev/api.sh` i `dev/web.sh`
(używane przez kontenery i przez `make dev-local`). Interfejs i teksty **po polsku**. Użytkownik jest devem (Python/TypeScript).

## Architektura w skrócie

```
core/        FastAPI: auth (argon2, sesja w ciasteczku, TOTP), hub, loader modułów, push, scheduler, Alembic
modules/     wtyczki według kontraktu v1: notes, calendar, … (każda: manifest.json, icon.svg, locales/, backend/, frontend/)
frontend/    Vite + React + TS (PWA), @jarvis/sdk, @jarvis/ui (+ Radix), dashboard z widgetami, motywy w public/themes/*.json
proxy/       Caddy (/api → core, reszta → frontend), docker-compose.yml, profile cloudflared (tunnel / quick)
docs/MODULE_CONTRACT.md   pełny opis kontraktu — czytaj przed zmianą czegokolwiek w modułach lub hubie
docs/PRODUCTION.md        uruchomienie produkcyjne na laptopie z Linuxem krok po kroku (dla użytkownika)
docs/DEVELOPMENT.md       tryb deweloperski (macOS, Docker, VS Code, lokalny model AI); docs/HANDOFF.md — stan i następne kroki
```

Przepływ: przeglądarka → Caddy → `/api` (core) lub frontend. Core ładuje `modules/*/manifest.json`, waliduje schematem
(`core/app/contract/manifest.schema.json`), importuje `modules.<id>.backend` i rejestruje akcje/widgety/zdarzenia w hubie.

## Komendy

```bash
make init                         # .env z sekretami (nie nadpisuje istniejącego)
make up | down | logs             # Docker compose; make up-quick / up-tunnel dla Cloudflare (krok po kroku: docs/PRODUCTION.md)
make backup | restore f=…         # kopia bazy teraz / przywrócenie (offline, odkłada obecną bazę obok)
make dev | dev-test | dev-build | dev-down   # rozwój w Dockerze (docker-compose.dev.yml): backend :8000 + Vite :5173, dane w data-dev/
make dev-local                    # to samo bez Dockera (w devcontainerze VS Code i w chmurze Claude); dev-local-init = .venv + npm
make test                         # pytest backendu ($(PYTHON) = .venv, jeśli jest, inaczej python3)
make migration m="opis"           # nowa migracja z różnic modeli (w kontenerze: make dev-migration m="opis")
make new-module name=pogoda       # szkielet modułu zgodny z kontraktem
cd frontend && npm run build      # tsc + vite build; npm run dev = serwer dev z proxy /api → :8000
node frontend/scripts/dash-motion.mjs   # pomiar siatki, uchwytu i dragu pulpitu we wszystkich motywach (JARVIS_USER/PASSWORD konta bez 2FA)
node frontend/scripts/dash-widgets.mjs  # każdy widget w presetach i rozmiarach pośrednich, 9 motywów + telefon: nic ucięte (nadpisuje układ pulpitu)
```

Zależności testów: `pip install -r core/requirements-dev.txt`. Testy same ustawiają env (`core/tests/conftest.py`),
używają SQLite w pamięci i uruchamiają prawdziwe migracje Alembic.

## Zasady, których się trzymamy

- **Kontrakt modułu jest źródłem prawdy.** Manifest i kod muszą się zgadzać (akcje, widgety, subskrypcje, elementy `items`, `capture`,
  `accepts`, `brief`, `ai`) — loader odrzuca niezgodny moduł. Moduły nie importują się nawzajem; komunikują się przez `ctx.call(...)`
  i zdarzenia (`ctx.emit`).
- **Integracja przez manifest, nie „per case”.** Co moduł udostępnia (`items`: typ elementu, deep link, search/resolve/agenda/reminders,
  akcje) i co przyjmuje (`accepts` = „Utwórz z…”, `capture` = „Dodaj zdaniem”) deklaruje w manifeście; rdzeń, UI i asystent czytają rejestr
  (`core/app/registry.py`, `GET /api/hub/registry`, `useRegistry()`/`itemType()` w SDK). **Nie dopisuj nazw modułów** do rdzenia ani UI
  (etykiety, listy `?id=`, domyślny pulpit, prompt asystenta, funkcje AI, sekcje briefu): dodaj deklarację w manifeście. Szczegóły:
  `docs/MODULE_CONTRACT.md` → „Integracja z resztą aplikacji”.
- **Bez duplikacji (DRY) — obowiązuje zawsze.** Zanim napiszesz komponent, helper, walidator, blok JSX/SQL albo logikę bezpieczeństwa, **poszukaj istniejącego**
  (`grep`, lista niżej). Powtórzenie w drugim miejscu = wyciągnij wspólny element *teraz* (nie „przy okazji kiedyś”) i podmień **wszystkie** użycia;
  nowy powtarzalny element UI od razu jako komponent w `@jarvis/ui`, a nie klasa CSS/JSX w jednej stronie. Nie kopiuj kawałka kodu, żeby „tylko trochę zmienić”:
  dodaj parametr. Po większej zmianie uruchom `make dup` (`scripts/dup_scan.py`) i usuń powtórzenia, które wprowadziłeś. Wspólne klocki (rozszerzaj je, nie omijaj):
  - UI `@jarvis/ui`: `Card` (nagłówek + akcje; nie surowy `<section className="card">`), `Button`, `Field`, `CodeField` (kod 2FA/hasło), `Dialog`, `Switch`, `Tabs`, `Tag`,
    `StatusMark`, `CloseButton`/`CloseIcon`, `LoadError` (błąd wczytania + ponów), `Skeleton`, `toast`, `confirmDialog`, `RelatedPanel`/`TagEditor`.
  - SDK `@jarvis/sdk`: błędy `errorMessage`/`errorInfo`/`errorWithDetail` (rdzeń: `apiError` w `i18n.ts`), strefa `browserTz()`, daty `formatWhen`/`formatDateTime`/`formatDay`/
    `formatDayTime`/`hhmm` (nie wołaj `toLocale*`/`Intl.DateTimeFormat` w stronach), ładowanie `useLoad`, deep link `useDeepLink`/`useHashParam`.
  - Backend: świeży 2FA `app.security.verify_second_factor`/`second_factor_kind`; strefy czasu `app.timeutil` (`Zone` w modelach, `zone`, `zone_or_422`, `zone_or_utc`);
    moduły działające `hub.running`/`hub.running_ids`; klucz szyfrowania `crypto.require()`; błąd AI w akcji `app.sdk.ai_failed`; czytanie odpowiedzi z limitem `http._read_capped`.
  Szkielety typu „ładowanie → błąd → pusty stan → lista” i podobne warianty tego samego dialogu to też duplikacja: złóż z istniejących klocków albo dodaj klocek.
- **Jakość pracy i raportowanie — obowiązuje zawsze.**
  1. **„Gotowe” = zmierzone, nie obejrzane.** Zmianę wyglądu uznaję za skończoną po pomiarze w DOM (odstępy, symetria, rozmiary), nie po „wygląda dobrze na zrzucie”.
     Czego nie da się zmierzyć, o tym piszę wprost, że sprawdziłem na oko.
  2. **Najpierw szukam klocka.** Przed napisaniem elementu UI, helpera czy walidatora `grep` po `@jarvis/ui`, SDK i `app.*`; własny kod dopiero, gdy nic nie pasuje.
  3. **Błąd = poprawka wzorca, nie jednego miejsca.** Naprawiając coś powtarzalnego (przełącznik, ikona, siatka, selektor) szukam wszystkich wystąpień tego wzorca i poprawiam je w tej samej turze.
  4. **Selektory CSS wąskie.** W komponentach współdzielonych nie piszę `.x span` / `.x div` (łapią elementy zagnieżdżone, np. ikonę w podsumowaniu); używam `.x > .klasa` albo własnej klasy.
  5. **Raport rozdziela poziomy pewności:** uruchomione i zmierzone / tylko `tsc`, testy, build / nieuruchamiane. Nie piszę „sprawdzone” o czymś innym niż to, co sprawdziłem.
  6. **Mówię, czego nie mogłem sprawdzić:** środowisko chmurowe to Chromium bez Dockera i telefonu (nie Safari na iPhonie, nie laptop użytkownika). Przy zmianach UI dopisuję jedno zdanie, co zostaje do sprawdzenia na urządzeniu.
  7. **Zmiana wspólnego komponentu = przegląd wszystkich użyć:** `grep` po użyciach i obejrzenie każdego typu kontekstu (karta, dialog, toast, lista, telefon).
  8. **Nowy wspólny klocek ma weryfikację zachowania** (test lub asercja geometrii, tam gdzie to wykonalne); jeśli jej nie ma, piszę to w raporcie.
  9. **Plan przy zmianie wielu plików:** krótka lista „co zmieniam i w jakiej kolejności” przed edycjami, żeby audyt nie szedł kilkoma zbyt wąskimi przebiegami.
- **Nowe moduły pisz przez skill `jarvis-module`** (`.claude/skills/jarvis-module/`), zaczynając od `make new-module`.
- **Schemat bazy tylko przez migracje.** Brak `create_all`. Po zmianie modeli `make migration`, plik z
  `core/migrations/versions/` idzie do commita. Test `test_models_and_migrations_agree` pilnuje tego.
- **Czas:** w bazie naive UTC (`app.timeutil`), w API ISO-8601 z `Z`; wejście musi mieć strefę (`AwareDatetime`).
  Widgety przekazują czas w polu `time`, a przeglądarka formatuje go lokalnie.
- **Bezpieczeństwo:** każda trasa modułu jest za `require_user`; zmiany stanu wymagają nagłówka `X-Jarvis`
  (`@jarvis/sdk` dodaje go sam). Nie dodawaj tras publicznych bez wyraźnej decyzji użytkownika; jeśli już, to tylko przez
  `Module(public_router=...)` (montowane pod `/api/public/<id>`, loader wymaga `public.reason` w manifeście), z tajnym tokenem
  w ścieżce (w bazie tylko skrót), limitem zapytań i 404 dla złego tokenu. Log żądań maskuje resztę ścieżki `/api/public/<id>/***`.
  Jedyna dziś: subskrypcja iCal kalendarza. Nigdy nie commituj `.env` ani sekretów.
  Akcje niszczące/nieodwracalne oznaczaj `confirm: true`.
- **Frontend modułów:** używaj `@jarvis/ui` i `@jarvis/sdk`, teksty z `locales/pl.json` przez `createT`. Moduł może importować
  tylko to, co frontend ma w `package.json` i aliasach (`vite.config.ts` + `tsconfig.json` paths) — nową zależność dodaj w obu.
- **Każdy nowy lub zmieniany moduł (i każdy ekran rdzenia) budujemy i sprawdzamy we WSZYSTKICH motywach zainstalowanych
  w aplikacji** (`frontend/public/themes/index.json` — dziś 9: ciemne, jasne, monospace, wysoki kontrast) oraz na telefonie.
  Motywy zmieniają nie tylko kolory, ale i kształt UI (fonty nagłówków, przyciski `soft/outline/pill/bracket/notched`, karty,
  menu, nagłówki stron) — dlatego moduły nie stylizują przycisków/kart/nagłówków same, tylko używają `PageTitle`, `Card`, `Button`.
  Tylko tokeny motywu (`var(--…)`), zero zakodowanych kolorów/fontów; interaktywne elementy z `@jarvis/ui` (Radix pod spodem:
  `Tabs`, `Switch`, `Dialog`), moduły nie importują `@radix-ui/*`. Znaki statusu i ✕ tylko przez `StatusMark` / `CloseButton` z `@jarvis/ui`, nie znakami tekstowymi ✓ ! ✕ (nie leżą pośrodku). Szczegóły, walidator kontrastu i zrzuty
  (`frontend/scripts/theme-shots.mjs`): **skill `jarvis-design`**. Plugin Claude Code `frontend-design` (jeśli włączony)
  służy do pomysłów, ale reguły `jarvis-design` mają pierwszeństwo. Nowy motyw musi przejść `npm run check:themes` (część buildu).
- **Pulpit ma być zrozumiały bez instrukcji:** widget ma `description`, sensowne `views`, treść zależną od rozmiaru (`WidgetOpts`)
  i pusty stan z następnym krokiem (przycisk `quick`/`href`); główna czynność modułu to `quick` w manifeście. Akcje użytkownika
  potwierdzaj `toast(...)` z `@jarvis/ui` (z „Cofnij” przy usuwaniu), błędy pokazuj po polsku z opcją ponowienia — bez emoji i ozdobników.
- **Widgety są deklaratywne** (bloki z `app/widgets.py`). Własny komponent React tylko jako wyjątek (`ModuleDef.widgets`; dziś kafelek „Dzisiaj”).
- **Najpierw popraw to, co jest.** Użytkownik nie chce nowych modułów ani ekranów, gdy da się ulepszyć istniejące (zadania, kalendarz, „Dodaj zdaniem”,
  asystent, Ustawienia); nowy moduł lub stronę proponuj i pytaj. Zmiany UX sprawdzaj uruchomioną aplikacją (zrzuty, liczenie kroków), nie tylko czytaniem kodu.
- Uprawnienia z manifestu w modułach w procesie to deklaracja, nie izolacja — nie traktuj ich jako granicy bezpieczeństwa.

## Powiązania, tagi, oś czasu

Rdzeń łączy elementy modułów (`core/app/links.py`; tabele `entity_links`, `entity_tags`, migracja 0014): panel „Powiązane” z backlinkami,
wzmianki `[[` w notatkach (zwykłe linki Markdown `#/moduł?id=N`), wspólne tagi (też w wyszukiwaniu i „Dodaj zdaniem”: `#tag`), menu „Utwórz z…”
(z manifestów `accepts`), nakładka zadań w kalendarzu z `GET /api/hub/agenda`. Typ elementu moduł deklaruje w `items` i daje hooki
`@module.resolve`/`@module.agenda`; `module.item(Model)` sprawia, że skasowanie obiektu (każdą drogą przez sesję) czyści powiązania i tagi,
a przed masowym `delete()` wołaj `links.forget_many`. Szczegóły: `docs/MODULE_CONTRACT.md`. Asystent używa
modułu `links`; moduł zamknięty dla AI (`assistant.gated`, poczta bez zgody) jest wycięty z jego odpowiedzi przez jedno miejsce,
`hub.assistant_hidden`. Nowy moduł z elementami: `items` + `module.item(Model)` + `resolve`, `ref`/`href ?id=`.
Ekran startowy to Pulpit (kafelek „Dzisiaj” w `modules/brief`), pasek kart na telefonie wybiera użytkownik w Ustawieniach (`frontend/src/tabbar.ts`).

## Sieć, AI, zadania w tle

- Zewnętrzne adresy tylko przez `app.http.get` (blokada SSRF, limity). Nigdy `httpx` wprost dla URL-i od użytkownika.
- AI przez `ctx.ai(...)` (uprawnienie `ai.complete`; `use=` = funkcja, domyślnie id modułu). **Wybór modelu w Ustawieniach → AI**: połączenia (dostawca
  + model + klucz + adres, klucz szyfrowany `app.crypto`, zmiana klucza/adresu po świeżym 2FA/haśle), model domyślny, osobny model per funkcja
  (funkcje deklarują moduły w manifeście `ai`, w rdzeniu zostają `capture` i `test`: `core/app/ai_uses.py`), zapasowe przy limicie, „tylko lokalnie” (poczta), dzienny limit wywołań,
  test połączenia/narzędzi i lista modeli. **Modele lokalne** (Ollama jako usługa compose w profilu `local-ai`: `make up-ai` / `make dev-ai`, alias `ollama.internal`,
  adres w `JARVIS_OLLAMA_URL`): `core/app/ai_local.py` (trasy `/api/system/ai/local`: lista, pobieranie z postępem, usuwanie, przełączenie modelu = pole `model`
  połączenia „Ollama (lokalny)” tworzonego przy pierwszym użyciu), UI `frontend/src/LocalModels.tsx`; **nieweryfikowane na żywo** (atrapa serwera w `core/tests/test_ai_local.py`). Kod: `core/app/ai.py` (`resolve`/`run`), `core/app/ai_settings.py` (trasy `/api/system/ai/*`, nie akcje hubu),
  `frontend/src/AiSettings.tsx`. `.env` (`JARVIS_AI_*`) zostaje jako połączenie „z pliku .env”. Bez żadnego połączenia moduły
  mają działać bez AI. Łap `AIError` i pokazuj `exc.user_message()`; `exc.code == "rate_limited"` → 429, bez ponawiania w pętli.
  Wysyłanie prywatnych danych (np. poczty) do AI wymaga zgody użytkownika zapisanej trasą HTTP modułu, nie akcją hubu.
  Poranny brief składa się bez AI, więc czyta pocztę bez tej zgody (nadawcy i tematy tylko na stronie, w push sama liczba).
  Treść z internetu w promptach jest niezaufana — model bez narzędzi, wynik jako zwykły tekst.
- **Asystent AI** (`modules/assistant`, `app/ai_chat.py`) używa akcji hubu jako narzędzi: `readonly: true` w manifeście = wykona
  sam, każda inna akcja czeka na kliknięcie „Wykonaj” użytkownika. Nowa akcja: zdecyduj świadomie o `readonly`; akcja, która sama
  woła AI, dostaje `assistant: false`; dane prywatne za `@module.assistant_access`. Wywołania narzędzi (tool calling) nie były
  sprawdzone na żywo u żadnego dostawcy — formaty z dokumentacji, testy na nagranych kształtach odpowiedzi.
- Dane zewnętrzne odświeża `@module.periodic` (manifest `tasks`), widgety czytają tylko z bazy. Scheduler ma osobne pętle dla
  przypomnień/alarmów i dla zadań, żeby wolna sieć nie opóźniała alarmów.

## Konsola SSH

Moduł `ssh` (asyncssh + xterm.js): hosty z hasłem lub kluczem (generowany Ed25519 albo wklejony) szyfrowanym `app.crypto`, odcisk
serwera akceptowany ręcznie (TOFU, zmiana klucza = odmowa), każde otwarcie powłoki wymaga świeżego kodu TOTP (albo hasła konta,
gdy 2FA wyłączone) → jednorazowy bilet 60 s → WebSocket `/api/m/ssh/ws`, który sam sprawdza ciasteczko, `Origin` i bilet
(`Module.ws_router`, bo `require_user` nie działa na socketach). Bezczynność 15 min, maks. 3 sesje, w audycie tylko
otwarcie/zamknięcie (nigdy treść). **Brak akcji hubu** — asystent AI ani żaden moduł nie mają drogi do powłoki; tak ma zostać.
Bilet w URL jest maskowany w logach (`ticket=***`). Prywatne adresy (LAN, `host.docker.internal`) są dozwolone z wyboru użytkownika.

## Diagnostyka

Strona **Diagnostyka** (`#/debug`, `core/app/diagnostics.py`, `frontend/src/Debug.tsx`): testy rdzenia (konfiguracja, migracje,
proxy/ciasteczko, zadania w tle ze stanem z `scheduler.task_status`, push, AI, moduły i czas widgetów, błędy przeglądarki) oraz
testy modułów (`@module.diagnostic`). Sekcja „To urządzenie” sprawdza w przeglądarce zegar, https, PWA i push krok po kroku
(zgoda, service worker, subskrypcja, zgodność klucza VAPID, rejestracja na serwerze, test na to urządzenie). Nowa funkcja,
która może się cicho zepsuć, dostaje test diagnostyczny.

## Zadania, brief, wyszukiwanie, kalendarze zewnętrzne

- **Zadania** (`modules/tasks`): termin z godziną (push `remind_minutes` przed) albo na cały dzień (bez własnego push — pokazuje je
  brief); **priorytet** (`high|normal|low`, `important` = wysoki, wyliczane) i **czas trwania** (`duration_minutes`); akcje `add_task`/`list_tasks` (readonly)/
  `update_task`/`complete_task` dla asystenta; `POST /api/m/tasks/{id}/autofill` (AI uzupełnia tylko domyślny priorytet i czas, po cichu, z „Cofnij”).
  „Dodaj zdaniem” rozumie też priorytet i czas („pilne”, „mało ważne”, „na 2 h”) oraz `#tag`. Kalendarz ma dla asystenta `update_event` i `delete_event` (`confirm`).
- **Poranny brief** (`modules/brief`): raz dziennie o godzinie lokalnej (strefa z przeglądarki, dni tygodnia, okno 3 h po godzinie,
  nigdy dwa razy na dzień; zapis ustawień po godzinie briefu = pierwszy jutro). Składany **bez AI** z akcji tylko-do-odczytu innych
  modułów, które deklarują sekcję w manifeście (`brief`: akcja, argumenty, kolejność; `ctx.call`, uprawnienie `hub.call`), wysyłany z zadania w tle `brief.send` (nie z pętli przypomnień — pogoda może raz
  sięgnąć do sieci). W push poczta to tylko liczba (ekran blokady); nadawcy/tematy tylko na stronie. Nowa sekcja = `brief` w manifeście modułu + piszący po id sekcji w `BUILDERS`.
  Te same deklaracje składa jeden endpoint `GET /api/m/brief/today?only=…` (surowy wynik akcji albo błąd per sekcja; moduł, który nie działa, nie ma sekcji):
  z niego biorą dane ekran „Dziś” (`frontend/src/Today.tsx`) i kafelek „Dzisiaj” (`modules/brief/frontend/today.tsx`), więc frontend nie woła akcji po nazwach
  (rysuje sekcje po id: tasks, calendar, weather, mail, shopping; odhaczenie, „Cofnij” i „Na jutro” zadań to dalej trasy modułu zadań).
- **Wyszukiwanie** (Ctrl+K): hak `@module.search` (wpisany w `items[].capabilities`; nie dla AI), `GET /api/hub/search`, filtr
  `text_match` z `app.sdk`; wynik ma `href` `#/<moduł>?id=N`, strona czyta go `useHashParam` i woła `clearHashParams` (`@jarvis/sdk`).
- **Wydarzenia cykliczne w Jarvisie** (`core/app/recurrence.py`, `modules/calendar/backend/series.py`): reguła (`repeat`: daily, weekdays, weekly,
  monthly, yearly + `repeat_tz`) zapisana raz w `calendar_events`, wystąpienia liczone przy odczycie na zegarze ściennym strefy serii (godzina stała
  przez zmianę czasu, miesięczne z 31. wraca po krótkim miesiącu). Wszystko, co czyta wydarzenia (lista, agenda, widgety, szukanie, powiązania,
  przypomnienia, kanał iCal, asystent, brief), bierze wystąpienia z `series.py` (`Occ`). Wystąpienie nie ma własnego id: to `id` serii + `occurrence`
  (ISO UTC). Edycja i usunięcie: `scope=this` (wyjątek w `exdates`, edytowane wystąpienie staje się osobnym wydarzeniem) albo `scope=series`
  (przesuwa całą serię na zegarze ściennym razem z wyjątkami). Seria zostaje w Jarvisie (nie jest wysyłana do CalDAV, nie można jej ustawić
  wydarzeniu z zewnętrznego kalendarza); kanał iCal rozwija ją na pojedyncze wydarzenia (bez RRULE). „Dodaj zdaniem”: powtarzanie z godziną = wydarzenie.
  Koniec serii (`until`) i trzy zakresy edycji (to / to i następne / cała) nie są zrobione. **Nieweryfikowane na żywo** (telefon, Google przez iCal).
- **Kalendarze zewnętrzne** (`modules/calendar/backend/caldav.py`, `sync.py`): CalDAV w obie strony (odkrywanie principal →
  calendar-home-set, REPORT z zakresem −30/+366 dni, PUT z `If-Match`/`If-None-Match: *`, DELETE z `If-Match`; konflikt = wygrywa
  serwer) i adres iCal tylko do odczytu (Google: tajny adres; Google CalDAV wymaga OAuth — nie obsługujemy). Hasło i URL szyfrowane
  `app.crypto`, nigdy w API. Powtarzające się wydarzenia rozwijane lokalnie (`recurring_ical_events`) i tylko do odczytu; edycja
  pojedynczego zachowuje pozostałe pola zasobu (`remote_ics`). Zsynchronizowane wydarzenia nie trafiają do eksportu iCal.
  Sieć przez `app.http.request` (SSRF jak `get`, LAN tylko z `JARVIS_ALLOW_PRIVATE_HOSTS`, bez poświadczeń po przekierowaniu na inny
  host). Testy: atrapa serwera `core/tests/fake_caldav.py` (`http._transport = httpx.MockTransport(...)`). **Nieweryfikowane na
  żywo** (iCloud, Nextcloud, Fastmail, Google iCal) — patrz Pułapki.

## Kopie zapasowe

`core/app/backup.py`: `VACUUM INTO` (tylko SQLite) → gzip → rotacja (doba + 7 dni + 4 tyg.) → opcjonalne lustro
`JARVIS_BACKUP_MIRROR_DIR`; scheduler woła `backup.auto()` w pętli zadań (sprawdza co 10 min, po błędzie odczekuje 1 h).
API `/api/system/backups` (nie akcje hubu — asystent AI nie ma dostępu), pobranie tylko ze świeżym TOTP/hasłem, audyt
`system.backup.*`. Przywracanie offline: `scripts/restore_backup.py` / `make restore` (tylko stdlib). Klucz szyfrowania nigdy
nie trafia do kopii. W testach `JARVIS_BACKUP_DIR=""`; test, który robi kopię, ustawia `settings.backup_dir` na `tmp_path`.

## CI

`.github/workflows/ci.yml`: pytest (Python 3.12), `npm run build` (Node 22), E2E `frontend/scripts/e2e-smoke.mjs`
(Playwright: konfiguracja konta w UI → pulpit z przypomnieniem 2FA → kopia w Ustawieniach → Diagnostyka) na `vite preview`
+ uvicorn. Lokalnie: świeża baza + `JARVIS_SETUP_TOKEN`, potem `JARVIS_URL=… JARVIS_SETUP_TOKEN=… node scripts/e2e-smoke.mjs`.

## Logi

- Loguj przez `logging.getLogger("jarvis.<moduł>")`; konfiguracja w `core/app/logs.py` (stdout + JSON z rotacją, `JARVIS_LOG_*`).
  Szczegóły przekazuj w `extra={...}` — trafiają jako pola do JSON-a i do widoku „Dziennik”.
- **Nie loguj sekretów, treści maili ani promptów/odpowiedzi AI.** Filtr maskujący (`password=`, `token:`, klucze `extra` o nazwach
  sekretów, tracebacki) to siatka bezpieczeństwa, nie zgoda. Log żądań zapisuje ścieżkę bez query stringa.
- **Błędy przeglądarki** (wyjątki JS, odrzucone obietnice, awarie złapane przez `ErrorBoundary`, API 5xx i brak sieci, niewczytane
  pliki aplikacji) trafiają do loggera `jarvis.frontend` przez `POST /api/system/client-errors` (tylko po zalogowaniu, limit
  120/min/użytkownika, query stringi obcinane). Kod: `frontend/src/errorReport.ts`; ręcznie `reportError(kind, {...})` z `@jarvis/sdk`.
  Nie wkładaj tam treści wpisanych przez użytkownika. W Dzienniku filtr „Tylko przeglądarka”. W trybie dev React dodatkowo
  zgłasza złapane błędy jako `[js]` — w buildzie produkcyjnym zostaje sam wpis `[react]`.
- Testy działają bez pliku logów (`JARVIS_LOG_DIR=""` w conftest); test, który go potrzebuje, ustawia `settings.log_dir` na `tmp_path`
  i woła `logs.setup_logging()` (patrz `core/tests/test_logs.py`).

## Sekrety i poczta

- Sekrety zapisywane w bazie (hasła skrzynek) szyfruje `app.crypto` (Fernet, `JARVIS_ENCRYPTION_KEY`; lista kluczy po przecinku = rotacja).
  Istniejący `.env` bez klucza: `make encryption-key`. Utrata klucza = ponowne wpisanie haseł.
- **Hasła i tokeny nigdy nie przechodzą przez akcje hubu** (trafiłyby do dziennika audytu i do wywołań narzędzi AI): konta tworzy się
  wyłącznie trasami HTTP modułu. API nigdy nie zwraca sekretów ani ich szyfrogramu.
- Moduł `mail` jest tylko do odczytu: `EXAMINE` + `BODY.PEEK`, żadnych STORE/EXPUNGE/COPY (pilnuje tego test z atrapą serwera IMAP
  `core/tests/fake_imap.py`). Treść wiadomości to niezaufany tekst: HTML nigdy nie jest przechowywany ani renderowany.
  Port IMAP tylko 993/143, TLS z weryfikacją, host publiczny (`JARVIS_ALLOW_PRIVATE_HOSTS=true` dla serwera w LAN).
- Nieprzetestowane na prawdziwym serwerze: handshake TLS/STARTTLS i konkretni dostawcy (Gmail). Testy używają `imaplib` przeciw
  atrapie w czystym TCP, a ścieżki TLS tylko przez podstawione klasy.

## Pułapki

- **AI w „Dodaj zdaniem”** (`POST /api/hub/capture/ai`) i dodawanie z rozmowy w asystencie nie były sprawdzone u żywego dostawcy AI (tylko
  nagrane kształty odpowiedzi i lokalny fałszywy serwer). Zdanie trafia do AI wyłącznie po kliknięciu „Zrozum z AI”; model bez narzędzi.
- **Przyciski w powiadomieniach, share target i dyktowanie nie były sprawdzone na telefonie** (sandbox: tylko testy backendu i Chromium bez push).
  Przyciski wywołują trasy `/api/m/…` z `sw.js` (`credentials: "same-origin"`, `X-Jarvis`); serwer wysyła tylko takie ścieżki.

- **EMMA (`modules/shopping/backend/emma.py`) jest nieweryfikowana na żywo**: sandbox nie ma dostępu do emmamarket.pl, selektory
  to założenia o standardowym motywie PrestaShop, a testy używają syntetycznego HTML-a. Na prawdziwej maszynie uruchom
  `PYTHONPATH=core:. python scripts/emma_probe.py mleko`, popraw `parse_search`/`parse_delivery` i zamień zapisane strony na fixture'y testów.
  Koszyk to lista linków (EMMA nie ma API koszyka), termin dostawy jest heurystyką tekstową.

- **CalDAV/iCal nieweryfikowane na żywo**: sandbox nie ma dostępu do iCloud/Nextcloud/Fastmail/Google. Odkrywanie i REPORT
  według RFC 4791 i testów na atrapie; prawdziwe serwery bywają kapryśne (iCloud: przekierowania na `pXX-caldav.icloud.com`,
  wymagane hasło aplikacji; Nextcloud: `/remote.php/dav`). Pierwsze podłączenie na prawdziwej maszynie sprawdź ręcznie.
- **Open-Meteo jest nieweryfikowane na żywo**: z sandboxa nie ma do niego dostępu, więc parsowanie (`modules/weather/backend/service.py`)
  opiera się na dokumentacji z pamięci, a testy używają atrapy. Pierwsze uruchomienie na prawdziwej maszynie trzeba sprawdzić ręcznie.
- Środowisko chmurowe Claude Code nie ma działającego demona Dockera: obrazów nie da się tu zbudować. Weryfikuj przez pytest,
  `npm run build` i `make dev-local-init && make dev-local` (te same `dev/api.sh` / `dev/web.sh`, które uruchamiają kontenery
  użytkownika; `docker compose -f docker-compose.dev.yml config` działa bez demona), E2E: `node frontend/scripts/e2e-smoke.mjs`
  z tokenem z `.env.dev` na świeżej bazie. Serwery zatrzymuj po porcie (8000, 5173), nie przez `pkill -f`. Pierwszy `make up` na prawdziwej maszynie może wykazać błędy Dockerfile.
- `docker compose` z `${VAR:?}` w serwisie z nieaktywnym profilem i tak wywala się — używaj `${VAR:-}`.
- Nie zabijaj procesów przez `pkill -f`/`pgrep -f <wzorzec>`: cała komenda to linia poleceń własnej powłoki, więc wzorzec (nawet
  w formie `[v]ite`), który pojawia się gdziekolwiek w tej samej komendzie, ubija powłokę (exit 144). Zapisuj PID-y przy starcie
  albo dopasowuj `argv[1]` procesu z `/proc` (powłoka ma `-c`), albo zabijaj po porcie.
- `ctx.call` wewnątrz akcji używa tej samej sesji DB — commit zostaje po stronie wywołującego. Pisząc do bazy z dwóch sesji
  naraz na SQLite łatwo o „database is locked".
- Zdarzenia hubu są w pamięci procesu; scheduler działa w jednym procesie (nie skaluj core na wiele workerów bez przeróbki).

## Git

- `main` to gałąź domyślna i stabilna: zawiera całą dotychczasową pracę (scalone z `claude/personal-dashboard-app-nted7h`).
- Pracuj na gałęzi wskazanej w zadaniu sesji, commity opisowe, push `-u origin <gałąź>`. Do `main` scalaj i twórz pull requesty
  tylko na wyraźną prośbę użytkownika; przed scaleniem: `make test` i `npm run build` muszą przechodzić.
- Bywa, że **dwie sesje Claude pracują równolegle** na tym repo (tak powstał moduł `shopping`). Przed pracą i przed `make migration`
  zrób `git pull`; numery migracji (`0001`…) muszą tworzyć jedną liniową historię. Autogenerate bez zainstalowanych zależności
  wszystkich modułów pominie moduł i wygeneruje `drop_table` jego tabel — zawsze przejrzyj plik migracji przed commitem.

## Stan i plan

Zrobione: rdzeń (logowanie argon2 + TOTP, hub, kontrakt modułu v1, Alembic, push, scheduler), logi aplikacji + Dziennik (logi, audyt,
historia logowań, retencja 90 dni), pulpit z szybkimi akcjami, paletą ⌘K, widokami i menu kafelków, notatki z edytorem TipTap (Markdown, tytuł = pierwsza linia), 9 motywów z walidatorem kontrastu, Radix w @jarvis/ui, AI: Anthropic / Gemini / zgodne z OpenAI, moduły: notatki, kalendarz, pogoda, newsy (RSS +
streszczenia AI), alarmy, poczta (IMAP, tylko odczyt, zgoda na AI), zakupy (EMMA, scraping), asystent AI (akcje hubu jako
narzędzia, zapis po potwierdzeniu), konsola SSH (2FA, TOFU, xterm.js), Diagnostyka, subskrypcja iCal, błędy przeglądarki w logach,
automatyczne kopie zapasowe (+ lustro, pobranie ze świeżym 2FA, `make restore`), przypomnienie o 2FA na pulpicie, CI na GitHubie (pytest,
build, E2E), zadania z terminami, poranny brief (push), wyszukiwanie we wszystkim (Ctrl+K), kalendarze zewnętrzne (CalDAV w obie
strony, iCal/Google do odczytu). ekran „Dziś”, szybkie dodawanie zdaniem (parser PL `core/app/capture.py`, skróty PWA i udostępnianie), powiadomienia z przyciskami (Zrobione/Drzemka), zadania cykliczne, asystent dodający wpisy z rozmowy, AI jako zapasowy parser zdań. ~522 testy backendu. Ostatnia migracja: `0018_calendar_event_series`.

Gałąź `claude/personal-dashboard-app-nted7h` (niescalona): **pulpit z płynnym ruchem** — siatka 12 kolumn, uchwyt zmiany rozmiaru w rogu, drag przez
dnd-kit + framer-motion, siatka pomocnicza w edycji, osobowość motywu `motion` (szczegóły: `docs/HANDOFF.md`, `docs/MODULE_CONTRACT.md`; pomiar: `frontend/scripts/dash-motion.mjs`).

Ostatnia sesja (scalona do `main`): **pełna integracja modułów przez manifest** (`items`, `accepts`, `capture`,
`assistant`, `ai`, `brief`, `nav`, rejestr `/api/hub/registry`, jedna ścieżka usuwania i jedna bramka AI, zdarzenia z tras REST, trwałe id maili, alarmy i newsy w powiązaniach);
patrz `docs/MODULE_CONTRACT.md` → „Integracja z resztą aplikacji” i `docs/HANDOFF.md`.

Zrobione we wcześniejszych sesjach (też w `main`): **UX Pulpitu i telefonu, spójność i integracja modułów** (powiązania, tagi, oś czasu, „Utwórz z…”), **priorytety i czas zadań,
AI w istniejących miejscach** (autofill, „Zaplanuj dzień”, edycja przez asystenta) i **Ustawienia → AI** (połączenia, model per funkcja); patrz wyżej i `docs/HANDOFF.md`. Opinie z używania i Diagnostyka dopiero, gdy użytkownik uruchomi aplikację
(jeszcze nie uruchomił; nie zgaduj wyników). Zmieniając sposób uruchamiania (Makefile, compose, `.env`), aktualizuj też
`docs/PRODUCTION.md` (produkcja) i `docs/DEVELOPMENT.md` (dev).
Dalej: weryfikacja na żywo (Gemini z narzędziami, OpenSSH, push na telefonie, Open-Meteo, EMMA, IMAP, CalDAV/iCloud/Google iCal),
Google Calendar w obie strony (wymaga aplikacji OAuth), agent hosta (zadania na komputerze z potwierdzeniami). Laptop docelowy: Linux, ≤ 8 GB RAM, brak GPU (lokalnie tylko bardzo małe modele).

Nic z tego nie było jeszcze uruchomione na prawdziwej maszynie w Dockerze ani przeciw prawdziwym usługom (Open-Meteo, EMMA,
serwery IMAP, dostawcy AI w tym Gemini) — patrz „Pułapki” i `docs/HANDOFF.md`.
