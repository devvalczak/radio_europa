# Kontrakt modułu (v1)

Moduł to katalog `modules/<id>/`. Core odkrywa go sam, waliduje i wpina w menu, pulpit oraz szynę akcji.
Nowy szkielet: `make new-module name=pogoda`.

```
modules/<id>/
  manifest.json        kontrakt (schemat: core/app/contract/manifest.schema.json)
  icon.svg             jednokolorowa ikona (kolor nadaje motyw)
  locales/pl.json      teksty modułu
  backend/__init__.py  `module = Module(...)` — akcje, widgety, subskrypcje, przypomnienia
  backend/models.py    (opcjonalnie) modele SQLAlchemy
  frontend/index.tsx   strona modułu: `export default { id, Page } satisfies ModuleDef`
```

Zasada działania: **manifest i kod muszą się zgadzać**. Akcja, widget albo subskrypcja zadeklarowana w jednym,
a brakująca w drugim, kończy się odrzuceniem modułu (status `error` z powodem w Ustawieniach).
Zły moduł nie przeszkadza w starcie core'a ani innych modułów.

## manifest.json

| Pole | Opis |
|---|---|
| `contract` | zawsze `1` |
| `id` | `^[a-z][a-z0-9_]{1,31}$`, musi równać się nazwie katalogu |
| `name`, `version`, `description` | wyświetlane w menu i Ustawieniach; wersja `x.y.z` |
| `permissions` | `push.send` (powiadomienia, przypomnienia), `hub.call` (wywoływanie akcji innych modułów), `ai.complete` (`ctx.ai(...)`) |
| `widgets[]` | `id`, `title`, `sizes` (`1x1`/`2x1`/`2x2`), `default` (musi być w `sizes`), `refresh` (sekundy, 0 = bez odświeżania), `description` (co pokazuje — widać w katalogu widgetów; pisz zawsze), `views` (opcjonalnie 2–6 × `{id, title}`, pierwszy = domyślny) |
| `quick[]` | szybkie akcje na pulpicie i w palecie ⌘K: `id`, `title` (krótko, np. „Notatka”), `action` (akcja modułu bez `confirm`), `fields[]` (`{name, label, placeholder?}` — pola wejścia akcji, po polsku), `success` (komunikat po zapisie) |
| `actions[]` | `name`, `description`, `confirm` (true = wymaga potwierdzenia przy wywołaniu), `readonly` (true = tylko czyta: asystent AI wykona ją bez pytania; domyślnie false = każde wywołanie przez asystenta czeka na kliknięcie „Wykonaj”), `assistant` (false = niedostępna dla asystenta, np. akcja, która sama woła AI) |
| `tasks[]` | zadania w tle: `id`, `every` (sekundy, 60–86400); kod: `@module.periodic("id")` |
| `events` | `emits`: nazwy zdarzeń modułu; `subscribes`: pełne nazwy `<modul>.<zdarzenie>` |
| `items`, `accepts`, `capture`, `assistant`, `ai`, `brief`, `nav`, `widgets[].dashboard_order` | integracja z resztą aplikacji (wszystko opcjonalne): co moduł udostępnia i co przyjmuje — sekcja „Integracja z resztą aplikacji” niżej |

Uprawnienia w modułach działających w procesie są **deklaracją** egzekwowaną przez SDK (`ctx.call`, `ctx.push`),
a nie granicą bezpieczeństwa: kod modułu ma pełny dostęp do procesu. Moduły piszemy sami.

## Backend (`app.sdk`)

```python
from app.sdk import Ctx, ListBlock, ListItem, Module, Reminder

router = APIRouter()                 # montowany pod /api/m/<id>, wymaga zalogowania
module = Module(router=router)

class CreateIn(BaseModel): ...

@module.action("create", input=CreateIn)      # wejście walidowane modelem; schemat JSON trafia do /api/hub/actions
def create(ctx: Ctx, data: CreateIn): ...    # zwraca dane serializowalne do JSON

@module.widget("recent")                      # zwraca listę bloków (patrz niżej)
def recent(ctx: Ctx): return [ListBlock(items=[ListItem(title="…")])]

@module.on("calendar.event_created")          # subskrypcja zdarzenia innego modułu
def on_event(ctx: Ctx, payload: dict): ...

@module.reminders                              # wymaga uprawnienia push.send; scheduler woła co ~30 s
def due(db, now) -> list[Reminder]: ...

@module.periodic("refresh")                    # zadanie w tle co `every` s (pierwszy raz od razu po starcie)
def refresh(ctx: Ctx): ...                     # tu odświeżaj dane zewnętrzne; widgety czytają tylko z bazy
```

Błąd, który użytkownik ma zobaczyć (zły adres, niedostępne API): `raise ActionError("komunikat po polsku", status, "kod")`.
Hub zamienia go na odpowiedź HTTP; trasy modułu mogą go przechwycić i zwrócić `HTTPException(status, str(exc))`.

`Ctx` daje: `ctx.db` (sesja SQLAlchemy), `ctx.actor` (kto wywołał akcję: `user:<login>` / `module:<id>`, w widgetach i zadaniach puste), `ctx.call("modul.akcja", {...})`, `ctx.emit("zdarzenie", {...})`, `ctx.push(Reminder(...))`, `ctx.ai(system, prompt, use=…)` (uprawnienie `ai.complete`, zgłasza `AIError`; `use` to funkcja w Ustawieniach → AI, domyślnie id modułu — każdy moduł może więc mieć własny model; zapasowe połączenie i „tylko lokalnie” działają bez zmian w module), `ctx.ai_available`.
Przy zagnieżdżonym `ctx.call` używana jest ta sama sesja, więc commit zostaje po stronie wywołującego.
Błąd subskrybenta zdarzenia jest logowany i nie psuje emitenta.

## Asystent AI (akcje jako narzędzia)

Moduł `assistant` daje modelowi akcje hubu jako narzędzia (`app/ai_chat.py`: Anthropic, OpenAI-zgodne, Gemini; nazwy
`<moduł>__<akcja>`). `readonly: true` → wykonanie od razu; reszta → karta „Jarvis chce wykonać akcję” i dopiero „Wykonaj”
uruchamia akcję (`confirmed=True`, aktor `module:assistant` w audycie). Opis akcji jest tym, co widzi model — pisz go dla
człowieka i dla modelu jednocześnie. Moduł z danymi prywatnymi ukrywa się przed asystentem `@module.assistant_access`
(`fn(ctx) -> bool`, np. poczta tylko ze zgodą). Hasła/tokeny nigdy nie są akcjami — więc nigdy nie trafią do modelu.

## Diagnostyka

`@module.diagnostic("id", "Tytuł", slow=False)` dodaje test do strony **Diagnostyka**: `fn(ctx) -> Check | list[Check]`,
gdzie `Check(status, detail, hint="", title="")`, `status` ∈ `ok | warn | error | skip`. `detail` mówi, co stwierdzono,
`hint` — co użytkownik ma zrobić (po polsku, konkretnie). Lista = jeden wiersz na element (np. skrzynkę). Testy szybkie
(tylko baza/konfiguracja) uruchamiają się przy otwarciu strony; `slow=True` (sieć, zewnętrzne API) tylko po kliknięciu.
Wyjątek w teście zamienia się w wynik `error`. Nie zwracaj sekretów (tylko „ustawiony / brak”). Nie ma tego w manifeście:
diagnostyka nie jest dostępna dla AI ani hubu. Każdy moduł z zewnętrzną usługą ma mieć test „zapisane dane” i test „na żywo”.

## Wyszukiwanie (`@module.search`)

`@module.search` → `fn(ctx, q, limit) -> list[ListItem]`: wyniki modułu w globalnym wyszukiwaniu (paleta Ctrl/⌘+K,
`GET /api/hub/search?q=&limit=`, min. 2 znaki). Tylko baza (bez sieci), szybko, najwyżej `limit` pozycji, każda z `href`,
który otwiera ten element: `#/<moduł>?id=<id>` (strona czyta go `useHashParam("id")` z `@jarvis/sdk` i woła
`clearHashParams()`), albo `https://…` (otwierany w nowej karcie). Filtr przez `text_match(q, kol1, kol2…)` z `app.sdk`
(każde słowo musi wystąpić w którejś kolumnie, `%`/`_` są dosłowne). Hook wyszukiwania **nie wymaga** deklaracji (wyniki
mogą być linkami zewnętrznymi, jak w newsach), ale moduł z typem elementu wpisuje `search` w `items[].capabilities`. Służy tylko
zalogowanemu użytkownikowi, nie jest akcją hubu ani narzędziem AI. Błąd jednego modułu jest logowany i pomijany.

## Powiązania, tagi i oś czasu (`@module.resolve`, `@module.agenda`)

Elementy różnych modułów łączy rdzeń (`app/links.py`, tabele `entity_links` i `entity_tags`), a moduły nie importują się nawzajem.
Element ma adres **ref** `<moduł>:<id>` (np. `tasks:5`). Moduł, którego elementy mają się dać powiązywać i otagować, deklaruje `items` (patrz „Integracja z resztą aplikacji”) i daje:

- `@module.resolve` → `fn(ctx, ids) -> {id: ListItem}`: tytuł, podtytuł, czas i `href` (`#/<moduł>?id=N`) elementów, które **jeszcze istnieją**
  (brak id = element usunięty, powiązanie znika z widoku). `ListItem.ref` jest opcjonalny; wyniki `@module.search` z `href` w postaci
  `#/<moduł>?id=N` dostają `ref` automatycznie.
- `@module.agenda` → `fn(ctx, start, end, tz) -> list[AgendaItem]` (UTC, `[start, end)`): elementy z datą dla wspólnej osi czasu
  (`GET /api/hub/agenda?from&to&tz`; nakładka zadań w kalendarzu). `AgendaItem.done_action` = akcja hubu, którą odhacza element.
  Tylko baza, ograniczona liczba elementów.
- Usuwanie elementu: `module.item(Model)` wskazuje klasę ORM typu z `items`, a skasowanie obiektu tej klasy (trasa, akcja, synchronizacja:
  każda droga przez sesję) samo usuwa powiązania i tagi. **Masowe** `delete(Model).where(...)` omija zdarzenie ORM: najpierw
  `links.forget_many(db, "<moduł>", ids)`. Siatką bezpieczeństwa zostaje `scheduler.housekeeping` raz na dobę (`links.purge_orphans`).
- Tagi: `links.set_tags/get_tags/tags_for/tag_filter`; w wyszukiwaniu `text_match(q, kolumny…, tags=("<moduł>", Model.id))`
  dopasowuje też tagi. Notatki oddają `tags: list[str]` z tej tabeli (kolumna `notes.tags` jest nieużywana).
- HTTP (za logowaniem): `GET/POST /api/hub/links`, `DELETE /api/hub/links/{id}`, `GET/PUT /api/hub/tags`, `GET /api/hub/tags/{tag}/items`.
  Wzmianki: link Markdown `[tytuł](#/<moduł>?id=N)` w notatce staje się powiązaniem `kind=mention` (synchronizowane przy zapisie).
  Powiązanie utworzone z innego elementu (menu „Utwórz z…”) ma `kind=from`.
- **Asystent AI** ma je przez moduł `links` (akcje `list_tags`, `find_by_tag`, `list_links` tylko do odczytu; `link`, `set_tags` po kliknięciu
  „Wykonaj”). Moduły z zamkniętą bramką `assistant_access` (poczta bez zgody) są wycięte ze wszystkich odpowiedzi.
- Frontend: `RelatedPanel`, `ItemTags`/`TagEditor`, `ItemPicker`, `CreateFrom` i `confirmDialog` z `@jarvis/ui` (jedno miejsce, jeden wygląd).

## Integracja z resztą aplikacji (rejestr możliwości)

Moduł **deklaruje w manifeście**, co udostępnia i co przyjmuje; rdzeń, UI i asystent czytają to z rejestru (`core/app/registry.py`,
`GET /api/hub/registry`, w SDK `useRegistry()`, `itemType()`, `itemLabel()`), zamiast mieć listy modułów wpisane na sztywno.
Loader sprawdza deklaracje z kodem tak jak akcje i widgety (niezgodność = moduł odrzucony). Wszystko jest opcjonalne i zgodne
wstecz (kontrakt zostaje `1`); nowe pole musi być dopisane do `manifest.schema.json`.

### Udostępnia: `items`

```jsonc
"items": [{
  "type": "task", "label": "Zadanie",             // nazwa typu dla ludzi (panel „Powiązane”, wyszukiwanie)
  "href": "#/tasks?id={id}",                      // deep link: musi otwierać stronę TEGO modułu z ?id=
  "capabilities": ["search", "resolve", "agenda", "reminders"],   // 1:1 z hookami w kodzie
  "open": "edit",                                 // co robi ?id= na stronie: edit (otwiera do edycji) | highlight
  "actions": {"create": "add_task", "update": "update_task", "complete": "complete_task", "id_field": "id"},
  "autofill": true                                // po dodaniu woła POST /api/m/<moduł>/{id}/autofill (zadania)
}]
```

- Na razie **jeden typ elementu na moduł** (adres elementu to `<moduł>:<id>` bez typu). Moduł bez własnych elementów (pogoda, SSH)
  nie ma `items`.
- Kod: `module.item(Model)` (klasa ORM typu) i hooki z `capabilities`. Hook `resolve`/`agenda`/`reminders` bez deklaracji albo
  deklaracja bez hooka = odrzucenie. `search` samo (np. linki zewnętrzne) deklaracji nie wymaga.
- `actions.update/delete/complete` + `id_field`: akcje zmieniające istniejący element; asystent pokazuje przez nie nazwę elementu
  na karcie zatwierdzenia (`GET /api/hub/resolve?ref=`), a loader sprawdza, że wejście akcji ma to pole.
- Ścieżka usuwania i `links.forget`: patrz „Powiązania” wyżej.

### Przyjmuje: `accepts` i `capture`

```jsonc
"accepts": [{ "id": "from_item", "from": ["item"], "title": "Zadanie", "quick": "new",
              "map": {"title": "title"}, "order": 10 }]    // „Utwórz z…”: pola źródła (title, text, body) -> pola formularza quick
"capture": { "kind": "task", "title": "Zadanie", "keywords": ["zadanie"], "action": "add_task", "saved": "Dodano zadanie",
             "map": {"title": "title", "due": "due", "all_day": "all_day", "priority": "priority"}, "requires": [], "order": 10 }
```

- `accepts`: menu „Utwórz z…” na stronie dowolnego elementu (`CreateFrom`) wylicza wszystkie wpisy z rejestru, otwiera formularz `quick`
  z wypełnionymi polami (limity długości z schematu akcji) i łączy oba elementy (`kind=from`). Wejście tylko przez zwykłą akcję hubu
  (X-Jarvis, audyt, zgody), nigdy bokiem.
- `capture` („Dodaj zdaniem”): parser polskich dat zostaje w rdzeniu (`core/app/capture.py`), a z manifestu pochodzą: rodzaj
  (**zamknięty słownik parsera: `task`, `event`, `shopping`, `note`**), słowa wymuszające rodzaj, akcja i mapowanie pól sparsowanych
  (`title`, `due`, `all_day`, `end`, `priority`, `duration_minutes`, `repeat`, `tz`, `quantity`) na wejście akcji. `requires: ["due"]` =
  bez daty `problem: no_date`. Brak modułu dla rodzaju: zdanie spada na zadanie albo `problem: unavailable`, bez wyjątku.
  Nowy rodzaj zdania wymaga najpierw obsługi w parserze.
- Walidacja: akcja istnieje i **nie ma `confirm`**; pola z `map` istnieją w wejściu akcji; wymagane pola akcji są pokryte; `quick` istnieje,
  a `map` wskazuje jego pola; rodzaj i słowa-klucze należą do jednego modułu.

### Asystent, AI, pulpit, brief

- `assistant`: `hint` (jak model ma używać narzędzi modułu; wchodzi do promptu tylko dla modułów, których asystent może użyć; **nazywa
  prawdziwe narzędzia** `moduł__akcja`, test to sprawdza), `gated: true` ⇔ `@module.assistant_access` w kodzie (jedna decyzja:
  `hub.assistant_hidden(db)`; zamknięty moduł jest wycięty z narzędzi, promptu i odpowiedzi `links`), `gate_notice` (co model ma
  powiedzieć użytkownikowi o zamkniętej bramce).
- `ai`: funkcje w Ustawienia → AI, które moduł dodaje (`key`, `label`, `description`, `private`, `needs_tools`, `order`); wymaga
  `ai.complete`. W rdzeniu zostają `capture` i `test`.
- `widgets[].dashboard_order`: kafelek wchodzi do układu domyślnego pulpitu (rosnąco). `nav: {tabbar_default, order}`: strona w domyślnym
  pasku kart telefonu.
- `brief`: sekcja porannego briefu (`section`, `title`, `action`, `input`, `order`, `default`). Brief woła akcję bez pytania, więc loader
  wymaga `readonly` i braku `confirm` oraz waliduje `input` modelem akcji. **Napisanie** sekcji (zamiana wyniku na linie) zostaje w module `brief`,
  po id sekcji. Ta sama deklaracja zasila `GET /api/m/brief/today` (surowe wyniki dla ekranu „Dziś” i kafelka): dane sekcji ma więc jeden właściciel,
  a `input` musi dawać dość danych dla wszystkich odbiorców (pogoda prosi o 3 dni, brief używa dzisiejszego).
- Własne komponenty zostają wyjątkiem: ekran „Dziś” i kafelek „Dzisiaj” wołają akcje po nazwach.

### Bezpieczeństwo

Rejestr nie daje drogi omijającej zgody: „Utwórz z…”, `capture` i brief używają zwykłych akcji hubu (audyt, `confirm`, `readonly`),
sekrety nadal tylko trasami HTTP, a moduł bez akcji (SSH) nie ma żadnej powierzchni hubu (test `test_ssh_has_no_hub_surface`).
Brief nie używa AI, więc czyta pocztę bez zgody `allow_ai`; zgoda dotyczy ścieżek do AI (asystent, `links`, streszczenia).

### Zdarzenia

`events.emits` ma być prawdą dla każdej drogi: trasa HTTP, przycisk w powiadomieniu i akcja emitują to samo (wspólny emiter `Ctx` modułu).
Dziś emitują `tasks.task_created`, `tasks.task_done`, `calendar.event_created`; subskrybentów w kodzie nie ma (`@module.on`).

## WebSockety (`Module.ws_router`)

`module.ws_router = APIRouter()` montuje się pod `/api/m/<id>` **bez** `require_user` (zależność oparta o `Request` nie działa
na socketach). Każdy endpoint musi sam sprawdzić: `app.auth.same_origin(ws)` (ochrona przed przejęciem socketu przez inną
stronę), `app.auth.user_from_connection(ws, db)` (ciasteczko sesji) i krótkotrwały, jednorazowy bilet wydany przez zwykłą
trasę HTTP (tam działa `require_user`, `X-Jarvis` i ewentualny drugi składnik). Wzorzec: `modules/ssh`.

## Trasy publiczne (wyjątek)

Domyślnie każda trasa modułu wymaga zalogowania. Gdy zewnętrzny klient nie umie się logować (np. kalendarz w telefonie),
moduł może dać `Module(public_router=APIRouter())` — powłoka montuje go pod `/api/public/<id>` **bez** `require_user`.
Warunek: manifest `public: {"reason": "…"}` (min. 20 znaków uzasadnienia; loader odrzuca moduł, jeśli router i manifest się
nie zgadzają). Zasady: tajny token w ścieżce (`secrets.token_urlsafe(32)`, w bazie tylko SHA-256, porównanie `hmac.compare_digest`),
404 dla złego/wyłączonego tokenu, limit zapytań na IP, tylko odczyt, możliwość wygenerowania nowego tokenu i wyłączenia.
Log żądań zapisuje ścieżkę jako `/api/public/<id>/***`. Przy Cloudflare Access ścieżka potrzebuje wyjątku (Bypass).

## Szyna huba

- `GET /api/hub/actions` — lista akcji ze schematami wejścia (to samo posłuży jako zestaw narzędzi dla AI).
- `POST /api/hub/actions/<modul>.<akcja>` z `{"input": {...}, "confirmed": false}`. Akcja z `confirm: true`
  bez `confirmed: true` zwraca 409 `confirmation_required`.
- Każde wywołanie trafia do dziennika audytu (`GET /api/hub/audit`): kto (`user:…` / `module:…`), co, wynik.
- Zdarzenia są w pamięci procesu (bez trwałej kolejki); emitować można tylko zdeklarowane w `events.emits`.

## Widgety

Handler może przyjąć drugi argument `opts: WidgetOpts` (`size`: `1x1`/`2x1`/`2x2`, `view`: id widoku albo `None`,
`opts.limit(mały, szeroki, duży)`, `opts.small`, `opts.large`) — **dopasuj treść do rozmiaru** (mały kafelek: 1–2 wiersze
bez podtytułów) i do wybranego widoku. Hub sprawdza `size`/`view` z manifestem (422 przy złych). Handler `fn(ctx)` bez
`opts` też działa. Odpowiedź API: `{blocks, updated_at}`; użytkownik zmienia widok i rozmiar w menu ⋯ kafelka.

**Puste stany:** zamiast samego „Brak danych” powiedz, co zrobić dalej — `TextBlock` + `ButtonsBlock` z przyciskiem
`quick: "<moduł>.<quick id>"` (otwiera formularz szybkiej akcji) albo `href` do modułu; `primary: true` wyróżnia przycisk.

Backend zwraca bloki, powłoka je renderuje (wspólny wygląd, motywy, brak JS po stronie modułu):

| Blok | Pola |
|---|---|
| `ListBlock` | `items[]` (`title`, `subtitle`, `badge`, `href`, `time` ISO UTC + `all_day` — czas pokazywany w strefie użytkownika), `empty` |
| `StatBlock` | `label`, `value`, `hint` |
| `TextBlock` | `text` |
| `ProgressBlock` | `label`, `value` 0–1 |
| `ButtonsBlock` | `buttons[]` (`label` + `href` albo `action` + `input` albo `quick` = „<moduł>.<quick id>”; `primary`) |

`href` musi zaczynać się od `#/`, `/` lub `https://`. Wyjątek awaryjny: `widgets: { <id>: Component }` w
`ModuleDef` zastępuje renderowanie bloków własnym komponentem React.
Układ pulpitu (kolejność, rozmiary, widoki, które widgety) zapisuje się od razu po każdej zmianie (`PUT /api/hub/layout`,
`DELETE` = przywróć domyślny); nowe widgety pojawiają się w katalogu „Dodaj widget” z opisem.
Siatka pulpitu ma 12 kolumn (6 na telefonie); jednostka to 1/3 dawnej komórki, więc preset `1x1`/`2x1`/`2x2` to 3×3, 6×3 i 6×6
jednostek (`GRID_UNIT` w `core/app/hub_api.py`, `UNIT` w `frontend/src/dashGrid.ts`). Element układu ma opcjonalne `w`/`h`
(dokładny rozmiar w jednostkach, ustawiany uchwytem w rogu kafelka; oba albo żaden). `size` zostaje presetem (z `sizes` widgetu),
dla którego liczona jest treść (`?size=`), a frontend wylicza go jako najbliższy preset. Dozwolony zakres `w`/`h` to ramka
obejmująca zadeklarowane presety (`bounds` w `GET /api/hub/widgets`; poza nią `PUT` zwraca 422, a `GET` odrzuca stare wartości);
widget z jednym presetem nie zmienia rozmiaru. Manifest się nie zmienia.

## Szybkie akcje (`quick`)

Formularz buduje powłoka ze schematu wejścia akcji (`GET /api/hub/quick`): `string` → pole tekstowe (`maxLength` > 500 →
pole wieloliniowe), `integer`/`number` → liczba, `boolean` → przełącznik, `format: date-time` → data i godzina (wysyłana jako
ISO UTC), `format: time` → godzina (`Field(json_schema_extra={"format": "time"})`), `format: markdown` → edytor tekstu
z paskiem narzędzi (`MarkdownEditor`, zapis w Markdownie), `enum` → lista. Pole `tz` akcji
uzupełnia przeglądarka (strefa użytkownika), więc nie musi być w `fields`. Wymagane pola akcji muszą być w `fields`
(loader to sprawdza), akcje z `confirm: true` nie mogą być szybkie. Zapis idzie zwykłym `POST /api/hub/actions/…`
(audyt), potem kafelki modułu odświeżają się same (`notifyChanged(module)` w `@jarvis/sdk`).

## Frontend

Strona modułu składa się z komponentów `@jarvis/ui` (`Card`, `Button`, `Field`, `Row`, …) i API
`moduleApi("<id>")` z `@jarvis/sdk`; teksty przez `createT(pl)` z `locales/pl.json`.
Frontend jest wkompilowany w build, więc nowy moduł wymaga przebudowania frontendu (`make up` robi to sam).

## Baza danych i migracje

Modele dziedziczą po `app.db.Base`. Po zmianie modeli: `make migration m="opis"` i zatwierdź plik z
`core/migrations/versions/`. Test `test_models_and_migrations_agree` zawiedzie, jeśli o tym zapomnisz.
Migracje są jedną wspólną historią w core (moduły nie mają własnych).

## Zmiany kontraktu

Pole `contract` w manifeście wersjonuje kontrakt. Zmiana niekompatybilna = `contract: 2`; core będzie wtedy
ładował oba, a stare moduły przejdą migrację osobno.

## Dostęp do sieci i AI

- **Zewnętrzne adresy:** zawsze przez `app.http.get(url, params=...)`. Ma limit rozmiaru i czasu oraz blokadę SSRF
  (odrzuca `localhost`, sieci prywatne, adresy link-local także po przekierowaniach). Nie używaj `httpx`/`requests` bezpośrednio
  dla adresów podanych przez użytkownika. Błędy: `http.FetchError`. W testach podmieniaj `app.http.get`.
- **AI:** `ctx.ai()` korzysta z dostawcy skonfigurowanego w `JARVIS_AI_*` (Anthropic albo dowolne API zgodne z OpenAI, w tym
  lokalna Ollama). Bez konfiguracji `ctx.ai_available` jest `False` — moduł ma się wtedy zdegradować, a nie wywalić.
  Tekst z zewnętrznych stron jest **niezaufany**: model nie dostaje narzędzi, a wynik pokazuj jako zwykły tekst. W prompcie
  systemowym zaznacz, że treść to dane, nie polecenia (patrz `modules/news/backend/service.py`).
- Wywołania kosztowne (AI) wystawiaj jako akcje z `confirm: true`; zadanie w tle powinno wołać AI tylko, gdy są nowe dane.

## Sekrety w bazie

- Szyfruj je `app.crypto.encrypt/decrypt` (Fernet, `JARVIS_ENCRYPTION_KEY`); trzymaj szyfrogram w kolumnie `*_enc`, nigdy jawny tekst.
- API i widgety **nie zwracają** sekretów ani szyfrogramów.
- **Nie rób akcji hubu przyjmującej sekret** (hasło, token): wejście akcji trafia do dziennika audytu i do wywołań narzędzi AI.
  Konta/poświadczenia dodawaj trasami HTTP modułu, a akcje oferuj tylko do odczytu danych (patrz `modules/mail`).
- Połączenia do hostów podanych przez użytkownika (IMAP itp.): `app.http.check_host(host, port)` przed otwarciem gniazda oraz
  lista dozwolonych portów.
