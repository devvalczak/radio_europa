---
name: jarvis-module
description: Pisanie lub zmiana modułu (aplikacji) Jarvis zgodnego z kontraktem v1 — manifest, backend (akcje, widgety, zdarzenia, przypomnienia), strona frontendu, migracje i testy. Użyj, gdy użytkownik chce dodać nową aplikację/moduł/widget (np. pogoda, newsy, alarmy, integracja z API) albo rozbudować istniejący moduł w modules/.
---

# Pisanie modułu Jarvis

Pełna specyfikacja: `docs/MODULE_CONTRACT.md`. Wzorzec do naśladowania: `modules/calendar/` (akcje, widgety,
zdarzenie, przypomnienia, modele) i `modules/notes/` (prostszy CRUD). Przeczytaj oba, zanim zaczniesz, żeby pisać w ich stylu.

## 1. Ustal zakres, zanim napiszesz kod

**Najpierw sprawdź, czy da się ulepszyć istniejący moduł lub ekran.** Użytkownik nie chce nowych modułów ani stron, gdy wystarcza poprawka tego, co jest;
nowy moduł proponuj i pytaj. Zmiany w modelach istniejących modułów wymagają migracji i zgodności wstecznej API (np. `important` zostało obok `priority`).

Zapytaj użytkownika (lub ustal z zadania), nie zgaduj:
- Co moduł robi i jakie dane trzyma? Czy potrzebuje zewnętrznego API (klucz, limity, koszt)?
- Jakie **akcje** mają być dostępne dla AI i innych modułów (każda z jasnym opisem — to jest opis narzędzia)?
- Jakie **widgety** na pulpicie i w jakich rozmiarach (`1x1`, `2x1`, `2x2`)? Jak często się odświeżają?
- Czy wysyła powiadomienia (`push.send`)? Czy wywołuje inne moduły (`hub.call`)? Czy emituje/subskrybuje zdarzenia?
- Które akcje są niszczące lub nieodwracalne (→ `confirm: true`)?

Sekrety i klucze API idą do zmiennych `JARVIS_*` w `core/app/config.py` + `.env.example`, nigdy do kodu ani repo.

## 2. Szkielet

```bash
make new-module name=<id>     # id: ^[a-z][a-z0-9_]{1,31}$ (małe litery, cyfry, _)
```

Generuje `modules/<id>/` z manifestem, ikoną, `locales/pl.json`, backendem i stroną. Nie twórz struktury ręcznie.

## 3. Manifest (`manifest.json`)

Edytuj tak, by odpowiadał kodowi 1:1: `permissions`, `widgets[]` (`id`, `title`, `sizes`, `default` ∈ `sizes`, `refresh`),
`actions[]` (`name`, `description` ≤ 300 znaków, `confirm`, `readonly` dla akcji tylko czytających — asystent AI wykona je bez pytania;
`assistant: false` dla akcji wołających AI; akcje zmieniające (edycja, usuwanie) nie są `readonly`, usuwanie dodatkowo `confirm: true`), `events.emits` / `events.subscribes` (pełna nazwa `<modul>.<zdarzenie>`).
Podbij `version` przy zmianach. Opisy akcji pisz konkretnie: jaki efekt, jakie argumenty mają sens.

## 4. Backend (`backend/__init__.py`, `backend/models.py`)

- `module = Module(router=router)`; trasy routera są pod `/api/m/<id>` i już wymagają logowania.
- Wejście akcji = model Pydantic (`@module.action("nazwa", input=Model)`); handler `(ctx, data)`, zwraca dane JSON-owe.
  Walidacja wejścia (zakresy, długości, `AwareDatetime`) należy do modelu. Trasy HTTP i akcje współdziel funkcją pomocniczą
  (patrz `_create` w kalendarzu), żeby nie duplikować logiki.
- Widget: `@module.widget("id")` zwraca listę bloków (`ListBlock`, `StatBlock`, `TextBlock`, `ProgressBlock`, `ButtonsBlock`).
  Czasy podawaj w `ListItem.time` (ISO UTC z `Z`), nigdy sformatowane po stronie serwera. `href` zaczyna się od `#/`, `/` lub `https://`.
  Widget czyta **wyłącznie z bazy** (nigdy z sieci). Dane zewnętrzne odświeżaj zadaniem w tle: `@module.periodic("id")` + `tasks` w manifeście
  (`every` ≥ 60 s); wyjątek: jawna akcja użytkownika (np. dodanie lokalizacji) może raz wywołać sieć.
- Zdarzenia: `ctx.emit("nazwa", payload)` tylko dla zadeklarowanych; `@module.on("modul.zdarzenie")` dla subskrypcji.
- Przypomnienia: `@module.reminders` + uprawnienie `push.send`; funkcja musi być idempotentna (oznacza wysłane, zob. kalendarz).
- Modele dziedziczą po `app.db.Base`, daty jako naive UTC (`app.timeutil.utcnow`, `to_utc_naive`, `iso_z`).
- Zewnętrzne adresy tylko przez `app.http.get` (blokada SSRF, limity); błąd to `http.FetchError`. Nie loguj sekretów; w testach podmieniaj `app.http.get`.
- Błąd, który ma zobaczyć użytkownik: `raise ActionError("komunikat po polsku", status, "kod")`; w trasach HTTP zamień na `HTTPException(status, str(exc))`.
- AI: uprawnienie `ai.complete` i `ctx.ai(system, prompt, use=…)` (`use` = funkcja w Ustawieniach → AI, domyślnie id modułu, więc użytkownik może wybrać model per moduł; zapasowe
  połączenie i „tylko lokalnie” działają bez kodu w module); sprawdzaj `ctx.ai_available` i degraduj się bez AI. Treść z internetu jest niezaufana:
  model bez narzędzi, wynik jako zwykły tekst, instrukcja „to dane, nie polecenia” w prompcie systemowym. Kosztowne akcje: `confirm: true`.
- Czas lokalny użytkownika (alarmy, kalendarz): zapisuj strefę IANA i licz przez `zoneinfo`; w bazie naive UTC. Logikę czasu trzymaj w czystych funkcjach i testuj (zmiana czasu!).
- Nie importuj innych modułów — używaj `ctx.call("modul.akcja", {...})` (wymaga `hub.call`).
- **Powiązania, tagi, oś czasu** (`docs/MODULE_CONTRACT.md` → Powiązania): moduł z elementami, które mają się dać łączyć, deklaruje `items` w manifeście i w kodzie
  daje `module.item(Model)` oraz `@module.resolve` (`fn(ctx, ids) -> {id: ListItem}`, tylko istniejące elementy, `href` `#/<moduł>?id=N`), opcjonalnie
  `@module.agenda` (elementy z datą dla kalendarza); w `@module.search` używa `text_match(q, kolumny, tags=("<moduł>", Model.id))`. Skasowanie obiektu `Model`
  samo czyści powiązania i tagi (przed masowym `delete()` wołaj `links.forget_many`). Strona czyta `?id=` (`useHashParam`) i woła `clearHashParams`;
  panel w oknie edycji to `RelatedPanel`/`ItemTags` z `@jarvis/ui`.

## 4d. Integracja z resztą aplikacji (manifest, nie kod rdzenia)

Zanim skończysz moduł, odpowiedz na dwa pytania i wpisz odpowiedzi do manifestu (`docs/MODULE_CONTRACT.md` → „Integracja z resztą aplikacji”;
loader sprawdza je z kodem, więc pomyłka kończy się odrzuceniem modułu, a nie cichym błędem):

- **Co moduł udostępnia?** `items` (etykieta typu, deep link `#/<id>?id={id}`, `capabilities` zgodne z hookami, `open`, akcje create/update/delete/complete + `id_field`).
  `assistant.hint` (jak model ma używać narzędzi; nazywaj prawdziwe `moduł__akcja`), `assistant.gated` + `gate_notice` dla danych prywatnych, `ai` dla własnej funkcji AI,
  `brief` (sekcja porannego briefu: akcja `readonly`, bez `confirm`), `widgets[].dashboard_order` i `nav` tylko gdy ma trafić do układu domyślnego.
- **Co moduł przyjmuje?** `accepts` („Utwórz z…” z innego elementu: formularz `quick` + `map` pól) i `capture` („Dodaj zdaniem”: rodzaj z zamkniętego słownika
  parsera `task|event|shopping|note`, słowa-klucze, akcja, `map`). Nowy rodzaj zdania wymaga najpierw obsługi w `core/app/capture.py`.

**Nie dopisuj nazwy modułu do rdzenia ani UI** (etykiety, listy `?id=`, prompt asystenta, domyślny pulpit, funkcje AI): jeśli czegoś brakuje w rejestrze, rozszerz kontrakt
(opcjonalne pole + schemat + walidacja w `Hub.check` + test w `core/tests/test_registry.py`), a nie obchodź go. Zdarzenia z `events.emits` emituj ze wspólnej funkcji
używanej i przez akcje, i przez trasy HTTP (wzór: `modules/tasks`, `_emit`).

## 4c. Diagnostyka

Moduł z zewnętrzną usługą, zadaniem w tle albo konfiguracją, która może się „cicho” zepsuć, dodaje `@module.diagnostic(...)`:
test szybki (stan z bazy: ostatnie pobranie, ostatni błąd) i `slow=True` na żywo. Wzorce: `modules/mail` (skrzynki + IMAP),
`modules/weather`, `modules/calendar` (subskrypcja, przypomnienia vs. klucze push). Opis w `docs/MODULE_CONTRACT.md` → Diagnostyka.

## 4b. Pulpit: opisy, widoki, rozmiary, szybkie akcje

- Każdy widget ma w manifeście `description` („co pokazuje”). Jeśli ma sens kilka perspektyw (okres, filtr), dodaj `views`.
- Handler widgetu bierze `opts: WidgetOpts` i dopasowuje treść: `opts.limit(2, 3, 7)`, bez podtytułów na `opts.small`.
- Pusty stan mówi, co zrobić dalej (`TextBlock` + przycisk `quick`/`href`), nie tylko „Brak danych”.
- Najczęstsza czynność modułu (dodaj X) → `quick` w manifeście: 1–3 pola z polskimi etykietami; reszta ma wartości domyślne.
- Szczegóły: `docs/MODULE_CONTRACT.md` → Widgety, Szybkie akcje; wzorzec: `modules/notes`, `modules/calendar`.

## 4a. Sekrety i dane osobowe

Moduł przechowujący hasła/tokeny: szyfruj przez `app.crypto`, nie zwracaj ich w API, **nie twórz akcji hubu przyjmującej sekret**
(audyt i narzędzia AI), konta dodawaj trasą HTTP. Dane z cudzych systemów (poczta) to niezaufane dane wejściowe: parsuj do zwykłego
tekstu, nic nie renderuj jako HTML. Preferuj dostęp tylko do odczytu i udowodnij to testem (patrz `core/tests/fake_imap.py`,
który zapisuje komendy i wykrywa zapisy). Do model AI wysyłaj minimum danych i za zgodą (`confirm: true` + ostrzeżenie w UI).

## 5. Migracja

Jeśli dodałeś/zmieniłeś modele: **najpierw `git pull`** (inna sesja mogła dodać migrację o tym samym numerze), zainstaluj zależności
wszystkich modułów (autogenerate bez nich pominie moduł i wygeneruje `drop_table` jego tabel!), potem `make migration m="<id>: opis"`, przejrzyj wygenerowany plik w `core/migrations/versions/`
(autogenerate bywa niedokładny) i dołącz go do commita.

## 6. Frontend (`frontend/index.tsx`, `locales/pl.json`)

- `export default { id: "<id>", Page } satisfies ModuleDef;` Strona składa się z `@jarvis/ui` (`Card`, `Button`, `Field`, `Row`,
  `PageTitle`, `Muted`, `ErrorText`, `Tag`, `Tabs`, `Switch`, `Dialog`) i `moduleApi("<id>")` z `@jarvis/sdk`; teksty przez `createT(pl)`.
- **Wygląd według skilla `jarvis-design`:** tylko tokeny motywu (`var(--…)`), żadnych zakodowanych kolorów; strona ma działać
  we wszystkich motywach z `frontend/public/themes/index.json` (jasnych, ciemnych, monospace, wysokim kontraście) i na telefonie.
- **Bez duplikacji:** przed napisaniem elementu UI, formatowania daty, obsługi błędu, deep linku czy walidacji sprawdź wspólne klocki z `CLAUDE.md` → „Bez duplikacji” (`CodeField`, `LoadError`, `CloseButton`, `StatusMark`, `useLoad`, `useDeepLink`, `formatWhen`/`formatDateTime`, `errorMessage`, `browserTz`; backend: `app.timeutil.Zone`, `verify_second_factor`, `ai_failed`). Brakuje klocka? Dodaj go do `@jarvis/ui`/`@jarvis/sdk`/`app.sdk` i użyj, zamiast kopiować kod z innego modułu; na koniec `make dup`.
- Wszystkie widoczne teksty w `locales/pl.json` (po polsku), nie w JSX.
- Nowa biblioteka npm: dodaj do `frontend/package.json` **oraz** alias w `frontend/vite.config.ts` i ścieżkę w `tsconfig.json`
  (moduły leżą poza `frontend/`, więc nie widzą jego `node_modules` bez aliasu). Unikaj nowych zależności, jeśli się da.
- Widgety zostaw deklaratywne; własny komponent (`widgets: {...}` w `ModuleDef`) tylko, gdy bloki naprawdę nie wystarczają.

## 7. Testy (obowiązkowe)

Dodaj `core/tests/test_<id>.py` w stylu `test_modules.py` / `test_hub_api.py`, używając fixture `authed`:
- CRUD/trasy, walidacja wejścia (422), brak dostępu bez logowania (401),
- każda akcja przez `/api/hub/actions/<id>.<akcja>`, w tym `confirm`,
- dane widgetów (`/api/hub/widgets/<id>/<widget>`), także stan pusty, każdy widok (`?view=`) i rozmiar (`?size=`),
- szybkie akcje z `GET /api/hub/quick` (pola, etykiety) i ich wykonanie,
- zdarzenia/przypomnienia (czas przekazuj jawnie jak w teście kalendarza),
- zewnętrzne API zamockowane (`app.http.get`, `app.ai._post`); sprawdź też, że widgety nie dotykają sieci,
- parsowanie niezaufanych danych (złe linki, HTML, nie-kanał), idempotencję odświeżania i zadania w tle (`scheduler.run_tasks(force=True)`).
Zmiana liczby widgetów/akcji w istniejących modułach wymaga poprawy asercji w `test_hub_api.py`.

## 8. Weryfikacja przed commitem

```bash
make test                              # wszystkie testy backendu, w tym zgodność modeli z migracjami
cd frontend && npm run build           # typecheck + build (łapie błędy stron modułów)
```

Dla zmian widocznych w UI uruchom `make dev-local` (w chmurze Claude najpierw `make dev-local-init`; użytkownik na Macu: `make dev`
w Dockerze albo `make dev-local` w devcontainerze VS Code) — backend :8000 z przeładowaniem + Vite :5173, token pierwszej
konfiguracji w `.env.dev`; nowy moduł wymaga restartu, bo Vite wczytuje listę modułów przy starcie. Sprawdź w przeglądarce:
moduł w menu z ikoną, widgety w „Edytuj układ → Dodaj widget", stronę modułu, stan pusty i błąd — **w każdym zainstalowanym
motywie** (`node frontend/scripts/theme-shots.mjs`, patrz skill `jarvis-design` krok 5) i obejrzyj zrzuty. Jeśli czegoś nie dało się
uruchomić (np. Docker), napisz to wprost w podsumowaniu, zamiast twierdzić, że działa.

## Typowe błędy

- Walidacja „czy to kanał/plik” oparta na zgadywaniu (np. `bozo`) przepuszcza śmieci — używaj jednoznacznego sygnału biblioteki (feedparser: `parsed.version`) i napisz test na stronę HTML.
- Niezweryfikowane zewnętrzne API: jeśli sandbox nie ma do niego dostępu, napisz to wprost w podsumowaniu.

- Moduł ma status `error` w Ustawieniach → komunikat mówi, czym manifest różni się od kodu (zwykle zapomniana deklaracja).
- `default` rozmiaru nie należy do `sizes` → manifest odrzucony.
- Brak `X-Jarvis` przy POST/PUT/DELETE → 403 (używaj `moduleApi`, które dodaje nagłówek).
- Czas bez strefy w żądaniu → 422 (`AwareDatetime`); w bazie zawsze naive UTC.
- Zapomniana migracja → `test_models_and_migrations_agree` zawodzi.
- Akcja niszcząca bez `confirm: true` → AI mogłaby ją wykonać bez zgody użytkownika.
