# Jarvis: tryb deweloperski (macOS, Docker, VS Code)

Uruchomienie produkcyjne na Linuxie (docelowy laptop, telefon, Cloudflare): [PRODUCTION.md](PRODUCTION.md).

Do pisania i testowania zmian. Na Macu potrzebujesz tylko **Dockera** (Docker Desktop albo lżejszy OrbStack) i **VS Code**.
Python, Node, git i make są w kontenerze deweloperskim (`dev/Dockerfile`); kod jest podmontowany z Twojej kopii repo, więc
zapis pliku w VS Code od razu przeładowuje backend albo stronę. Dane deweloperskie leżą w `data-dev/` (osobno od produkcyjnego `data/`).

## Raz

1. Zainstaluj Docker Desktop (docker.com) albo OrbStack (orbstack.dev) i uruchom go.
2. W VS Code zainstaluj rozszerzenie **Dev Containers** (Microsoft).
3. Pobierz repo z VS Code: paleta poleceń (Cmd+Shift+P) → „Git: Clone” → `https://github.com/devvalczak/radio_europa.git`.
   (Jeśli macOS zaproponuje „Command Line Tools” dla gita — to mały pakiet, nie Xcode; możesz też pominąć ten krok, wybierając
   „Dev Containers: Clone Repository in Container Volume…”: repo trafi wtedy prosto do kontenera.)
4. Otwórz folder repo w VS Code → w prawym dolnym rogu „Reopen in Container” (albo paleta → „Dev Containers: Reopen in Container”).
   Pierwsze budowanie obrazu trwa kilka minut.

## Na co dzień (w VS Code, w kontenerze)

Terminal VS Code działa już w kontenerze:

```bash
make dev-local      # backend :8000 + Vite :5173; VS Code sam otworzy http://localhost:5173 (Ctrl+C zatrzymuje)
make test           # testy backendu (także z panelu Testing w VS Code)
cd frontend && npm run build    # motywy + typecheck + build (to samo co CI)
make migration m="opis"         # po zmianie modeli bazy
```

Pierwsze wejście na stronę: token wypisany przy starcie (`first login token`, jest też w `.env.dev`). Podpowiedzi Pythona
(Pylance) i TypeScriptu działają, bo VS Code widzi interpreter i pakiety z kontenera. Git (commit, push) działa i z panelu VS Code,
i z terminala.

## Bez VS Code w kontenerze (sam terminal na Macu)

Wystarczy Docker; komendy w nawiasach działają bez `make`:

```bash
make dev            # (docker compose -f docker-compose.dev.yml up --build) → http://localhost:5173, Ctrl+C zatrzymuje
make dev-test       # testy w kontenerze
make dev-build      # build frontendu w kontenerze
make dev-migration m="opis"
make dev-sh         # powłoka w kontenerze
make dev-down       # zatrzymanie kontenerów (także Ollamy z make dev-ai)
```

`make` na Macu jest w Command Line Tools; bez niego używaj komend `docker compose -f docker-compose.dev.yml …` (patrz
`Makefile`, cele `dev-*`).

## Lokalny model AI (Ollama) w trybie dev

```bash
make dev-ai      # to samo co make dev + kontener Ollamy (modele w wolumenie Dockera `ollama`)
```

`make dev-ai` uruchamia tylko **pusty** kontener Ollamy: **nie pobiera żadnego modelu**. Model (jeden lub kilka) pobierasz w aplikacji:
**Ustawienia → AI → Modele lokalne** → „Pobierz” przy modelu z listy albo własna nazwa z ollama.com/library; potem „Aktywny model”
przełącza go jednym kliknięciem. `make ai-pull` działa tylko w wersji produkcyjnej (patrz [PRODUCTION.md](PRODUCTION.md)), w dev odpowiednika nie ma.
Pobrane modele zostają w wolumenie `ollama`; `make dev-down` ich nie usuwa. Wybór modelu przy samym uruchomieniu nie jest zrobiony.

Trzy warianty, zależnie od tego, gdzie ma działać Ollama:
- **Kontener (`make dev-ai`):** adres `http://ollama.internal:11434` ustawia compose, nic nie konfigurujesz. Na Macu bez GPU jest wolna.
- **Ollama zainstalowana na Macu** (ollama.com, używa Metal, dużo szybsza): uruchom ją na Macu i dopisz do `.env.dev`
  `JARVIS_OLLAMA_URL=http://host.docker.internal:11434`, potem zwykłe `make dev`. Działa w Docker Desktop i OrbStack; compose dev
  nie dodaje `extra_hosts`, więc na Linuxie ten adres nie zadziała.
- **Bez Dockera (`make dev-local`):** `dev/api.sh` domyślnie łączy się z `http://localhost:11434`, czyli z Ollamą uruchomioną na tym samym komputerze
  (w devcontainerze VS Code ustaw `JARVIS_OLLAMA_URL` na adres Ollamy widoczny z kontenera).

Gdy Ollama nie działa, strona „Modele lokalne” pokazuje „Ollama nie odpowiada”. Reszta aplikacji działa bez AI. Wyniki z prawdziwej
maszyny (pobranie, czas odpowiedzi, „Sprawdź narzędzia”) są jeszcze niezweryfikowane.

## Dobrze wiedzieć

- **Push na Macu:** `localhost` to dla przeglądarki bezpieczny kontekst, więc powiadomienia działają też lokalnie (Chrome,
  Safari 16+ na macOS 13+).
- **Czysta baza:** zatrzymaj serwery, usuń `data-dev/jarvis.db`, uruchom ponownie (znów poprosi o token).
- **AI / serwery w sieci domowej w trybie dev:** dopisz `JARVIS_AI_*` albo `JARVIS_ALLOW_PRIVATE_HOSTS=true` do `.env.dev` (lokalny model: sekcja wyżej).
- **Pakiety npm** w kontenerze leżą w osobnym wolumenie Dockera (binarki Linuksa), więc nie mieszają się z plikami na Macu;
  `dev/web.sh` doinstalowuje je sam po zmianie `package-lock.json`.
- **Bez Dockera** (Linux albo Mac z Pythonem 3.12 i Node 22): `make dev-local-init` raz, potem `make dev-local`.
- **Zrzuty ekranów we wszystkich motywach** (skill `jarvis-design`) wymagają Chromium — rób je na Linuxie albo zostaw Claude.
- Produkcja na Macu „na próbę”: te same `make init` / `make up` co na Linuxie ([PRODUCTION.md](PRODUCTION.md), punkty 3–4) — dobry test Dockerfile'i, ale docelowo Linux.

`.env.dev`, `.venv/` i `data-dev/` są w `.gitignore` i `.dockerignore` — nie trafiają do repo ani do obrazów.
