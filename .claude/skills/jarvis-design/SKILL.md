---
name: jarvis-design
description: Projektowanie i implementacja UI w Jarvisie — motywy (tokeny w frontend/public/themes), komponenty @jarvis/ui (w tym Radix: Tabs, Switch, Dialog), style, dostępność i sprawdzanie każdego ekranu we WSZYSTKICH zainstalowanych motywach. Użyj przy każdej zmianie wyglądu, nowej stronie/komponencie modułu, nowym motywie albo gdy użytkownik prosi o „design", „wygląd", „motyw", „UI".
---

# Design i UI w Jarvisie

Zasada nadrzędna: **każdy ekran ma działać i być czytelny w każdym motywie z `frontend/public/themes/index.json`**,
na desktopie i na telefonie (390 px). Moduł nie jest skończony, dopóki tego nie sprawdzisz (krok 5).
Jeśli plugin `frontend-design` jest włączony, użyj go do pomysłów na układ i dopracowanie wyglądu — ale zawsze w granicach
tokenów i komponentów opisanych niżej (plugin nie zna naszych motywów, ta lista ma pierwszeństwo).

## 1. Tokeny motywu (jedyne źródło kolorów, fontów, odstępów)

Motyw = plik JSON w `frontend/public/themes/` + wpis w `index.json`. `theme.ts` zamienia tokeny na zmienne CSS:

| token | zmienna CSS | do czego |
|---|---|---|
| bg, panel, panel2, border | `--bg`, `--panel`, `--panel-2`, `--border` | tło strony, karty, pola/wyróżnienia, ramki |
| text, muted | `--text`, `--muted` | tekst, tekst drugorzędny |
| accent, accentContrast | `--accent`, `--accent-contrast` | linki, akcent, tło przycisku głównego / tekst na nim |
| danger, ok, warn | `--danger`, `--ok`, `--warn` | błąd, sukces, ostrzeżenie |
| focus | `--focus` | obwódka fokusu klawiatury |
| radius, borderWidth, space | `--radius`, `--border-width`, `--space` | zaokrąglenie, grubość ramek, jednostka odstępu (8px) |
| glow, shadow, bgImage | `--glow`, `--shadow`, `--bg-image` | poświata, cień kart, tło (gradient/wzór) |
| font, fontDisplay, fontMono, colorScheme | `--font`, `--font-display`, `--font-mono`, `color-scheme` | tekst, nagłówki, kod; natywne kontrolki jasne/ciemne |
| headingCase, headingTracking, headingWeight | `--heading-case`, `--heading-tracking`, `--heading-weight` | WIELKIE LITERY, rozstrzelenie, grubość nagłówków |
| controlRadius, controlHeight | `--control-radius`, `--control-height` | kształt i wysokość przycisków/pól (999px = pigułki; min. 32px) |

Fonty są w paczce (fontsource, bez zapytań do Google): `Inter Variable`, `Space Grotesk Variable`, `JetBrains Mono Variable`,
`Orbitron Variable` (import w `src/main.tsx`). Nowy krój: `npm install --save-exact @fontsource-variable/<nazwa>` + import.

### Charakter motywu (kształt UI, nie tylko kolory)

Motyw ustawia też 5 „osobowości" (`src/theme-personality.json`, pierwsza wartość = domyślna); `theme.ts` wstawia je jako
`data-*` na `<html>`, a `styles.css` (sekcja „theme personalities") zmienia według nich kształt elementów:
- `buttons`: `soft` | `solid` | `outline` | `pill` | `bracket` (`[ TEKST ]`, HUD/terminal) | `notched` (ścięte rogi, cyberpunk)
- `cards`: `elevated` | `flat` | `outline` | `brackets` (narożniki HUD) | `notched` (ścięty róg + pasek akcentu) | `terminal` (przerywana ramka, `## tytuł`)
- `nav` (menu boczne i `Tabs`): `pill` | `bar` (pionowa kreska, zakładki podkreślone) | `underline` | `prompt` (odwrócone kolory)
- `titles` (nagłówek strony `PageTitle`): `plain` | `rule` (linia z akcentem) | `prompt` (`> Tytuł_`) | `glitch`
- `motion` (ruch kafelków pulpitu przy przenoszeniu i zmianie rozmiaru; `frontend/src/motion.ts` mapuje wartość na przejście framer-motion):
  `spring` (miękka sprężyna) | `smooth` (łagodny tween) | `snappy` (krótki, ostry) | `overshoot` (z przestrzeleniem, cyberpunk) | `stepped` (krokowy, terminal) | `minimal` (krótki, bez wybicia, wysoki kontrast).
  Zmniejszony ruch systemu (`prefers-reduced-motion`) wyłącza animacje także w JS (`MotionConfig reducedMotion="user"`).
Nowy wariant: dopisz wartość do `theme-personality.json` i reguły `[data-<klucz>="<wartość>"] …` w `styles.css`, sprawdź
wszystkie motywy. Element, który ma zachować własny kształt (kafelek, przełącznik, dzień kalendarza), dostaje klasę `bare`
(całkowicie poza regułami przycisków) albo `icon-btn`/`item`/`day` (wyłączone z wybranych wariantów).

Reguły:
- **Żadnych zakodowanych kolorów, fontów, promieni ani cieni** w modułach i w `styles.css` poza `:root`. Tylko `var(--…)`.
  Półprzezroczystość: `color-mix(in srgb, var(--accent) 20%, transparent)`. Wyjątek z komentarzem (np. białe tło zdjęć
  produktów w `shopping`) tylko, gdy treść tego wymaga.
- Tekst na `--accent` zawsze w `--accent-contrast`. Tekst błędu w `--danger`, status w `--ok`/`--warn` + ikona/słowo
  (nie sam kolor — daltoniści, motyw wysokiego kontrastu).
- Duże pola (edytor, textarea, bloki kodu, karty listy) używają `--field-radius` (maks. 12px), nie `--control-radius` — motyw
  z przyciskami-pigułkami (`nord`) nie może robić owalnych pól tekstowych.
- Odstępy jako wielokrotności `--space` (`calc(var(--space) * 2)`), ramki `var(--border-width) solid var(--border)`.
- Nie stylizuj przycisków, kart ani nagłówków w module (inline `style`, własne klasy z kolorami/ramkami) — wtedy motyw nie zmieni
  ich kształtu. Inline `style` tylko do układu (szerokość, flex), nigdy do wyglądu.
- Nie zakładaj ciemnego tła: są motywy jasne (`light`, `solarized-light`). Nie zakładaj zaokrągleń ani poświaty (`terminal`
  ma `radius: 0`, `contrast` ma grube ramki) i proporcjonalnego fontu (`hud`, `terminal` są monospace — zostaw miejsce na szerszy tekst).

## 2. Komponenty: `@jarvis/ui`

Moduły składają strony z `@jarvis/ui` i nigdy nie importują `@radix-ui/*` bezpośrednio (Radix jest tylko w `frontend/src/ui`):
- `Card`, `Button` (`variant: default | primary | danger | ghost`; klasa `icon-btn` dla przycisku z samą ikoną + `aria-label`),
  `Field`, `Row`, `PageTitle` (`sub` = podtytuł, `actions` = przyciski po prawej — **każda strona zaczyna się od niego**),
  `Eyebrow`, `Muted`, `ErrorText`, `Tag`, `ModuleIcon`;
- `Tabs` — zakładki (strzałki na klawiaturze, `aria-selected`), panel renderujesz sam według `value`;
- `Switch` — trwałe ustawienie wł./wył. z etykietą (filtry widoku zostają checkboxami);
- `Dialog` — okno modalne (pułapka fokusu, Esc, klik obok zamyka), np. podgląd wiadomości w `mail`;
- `Menu` — rozwijane menu (pozycje, grupy radio, separatory, notka), np. menu ⋯ kafelka;
- `toast(text, {tone, action})` — krótkie potwierdzenie/błąd z opcjonalną akcją („Cofnij”, „Otwórz”); `Toaster` montuje powłoka.
  Uwaga: toast to najwyższa warstwa i przejmuje Esc — w otwartym oknie potwierdzaj w treści okna, nie toastem;
- `MarkdownEditor` — edytor tekstu (TipTap) zapisujący **Markdown**: nagłówki, pogrubienie/kursywa/przekreślenie/kod, linki
  (tylko http/https/mailto), listy, listy zadań, cytaty, bloki kodu, linie, tabele; skróty Markdown podczas pisania, Ctrl+K link,
  Ctrl+Enter `onSubmit`; `toolbar="compact"` w małych formularzach. Ładowany leniwie (osobny plik ~170 kB gzip) — nie importuj
  `@tiptap/*` w modułach. Bez podkreśleń, kolorów i wyrównania — świadomie, bo Markdown ich nie zapisze;
- `ErrorBoundary` — osłona: błąd jednego fragmentu (strona modułu, kafelek, formularz) nie wygasza całej aplikacji
  i sam trafia do logów serwera (`jarvis.frontend`); własne zgłoszenia: `reportError` z `@jarvis/sdk`;
- `confirmDialog("Pytanie?")` — potwierdzenie w motywie (obietnica `true/false`) **zamiast `window.confirm`**; przy usuwaniu wolisz toast z „Cofnij”;
- `ItemPicker` (wybór elementu dowolnego modułu przez wyszukiwanie), `RelatedPanel` (powiązania i backlinki elementu), `TagEditor` (tagi, sterowane) i `ItemTags` (tagi zapisanego
  elementu, zapis od razu), `CreateFrom` (menu „Utwórz z…” z formularzem szybkiej akcji i powiązaniem), `autofillTask` (AI uzupełnia priorytet i czas zadania, z „Cofnij”);
  `Menu` z `wide` to przycisk tekstowy zamiast ikony ⋯;
- Nazwy typów elementów („Zadanie”, „Alarm”) i menu „Utwórz z…” pochodzą z manifestów (`itemLabel`/`useRegistry` z `@jarvis/sdk`, `CreateFrom`): nie wpisuj ich w komponentach.
- `Skeleton` — szkielet ładowania zamiast „Ładowanie…”, `Kbd` — skrót klawiszowy, `Eyebrow` — mała etykieta grupy.
Brakuje komponentu? Dodaj go do `frontend/src/ui/index.tsx` (na Radix, jeśli to interakcja: menu, popover, select, toast),
style `.ui-*` w `styles.css` wyłącznie na tokenach, i użyj w module. Nowy pakiet Radix: `npm install --save-exact`
w `frontend/` (wersja wydana ≥ 2 tygodnie temu); nie potrzebuje aliasu, bo importuje go tylko `src/ui`.

## 3. Układ i dostępność

- Działa od 390 px: bez poziomego przewijania strony, długie teksty `overflow-wrap: anywhere`, siatki zwijają się w kolumnę
  (`@media (max-width: 720px)`). Na telefonie menu jest na dole — zostaw miejsce (`.shell` ma `padding-bottom`).
- Każdy przycisk ma czytelną etykietę (ikona → `aria-label`), pola mają `Field`/`label`, kolejność tabulacji logiczna,
  fokus widoczny (globalny `:focus-visible`, nie wyłączaj `outline`). Animacje szanują `prefers-reduced-motion`.
- Teksty w `locales/pl.json`, czas formatowany w przeglądarce — wspólne `formatWhen`, `hhmm`, `dayKey` z `@jarvis/sdk`, nie własne kopie.
- Nawigacja: ekranem startowym jest Pulpit; dolny pasek na telefonie to wybór użytkownika (`frontend/src/tabbar.ts`, Ustawienia), więc nie zakładaj, że moduł tam jest;
  górny pasek na telefonie ma „+” (Dodaj zdaniem) i wyszukiwanie. Toasty na telefonie są u góry (nie zasłaniają okien).
- Zmiana UX = **oglądaj uruchomioną aplikację** (zrzuty desktop i telefon, przejście czynności z liczeniem kroków), nie tylko czytaj kod.

## 4. Nowy motyw

1. Skopiuj `frontend/public/themes/default.json`, ustaw **wszystkie** tokeny (kolory jako `#rrggbb`), `colorScheme` zgodny z tłem,
   oraz charakter (`buttons`, `cards`, `nav`, `titles`, `motion`, fonty, `controlRadius`) — motyw ma się różnić kształtem, nie tylko kolorem.
2. Dopisz `{ "id", "name", "file" }` do `index.json` (nazwa po polsku).
3. `cd frontend && npm run check:themes` — walidator (`scripts/check-themes.mjs`, część `npm run build`) sprawdza komplet tokenów
   i kontrast WCAG: tekst/tekst drugorzędny/akcent/błąd ≥ 4.5:1 na tłach, tekst na akcencie ≥ 4.5:1, statusy i fokus ≥ 3:1.
   Nie obniżaj progów, żeby przeszło — popraw kolory.
4. Zrzuty wszystkich stron w nowym motywie (krok 5) i przejrzyj je.

## 5. Sprawdzenie we wszystkich motywach (obowiązkowe przy każdej zmianie UI)

Uruchom backend i frontend (komendy w `CLAUDE.md` → Pułapki / skill `jarvis-module` krok 8), utwórz konto testowe bez 2FA, potem:

```bash
cd frontend
JARVIS_URL=http://localhost:5173 JARVIS_USER=owner JARVIS_PASSWORD=… node scripts/theme-shots.mjs <katalog> [trasa,trasa]
```

Skrypt robi zrzuty każdej trasy (domyślnie: pulpit, wszystkie moduły, Dziennik, Ustawienia) w każdym motywie, desktop i telefon,
i kończy się błędem przy poziomym przepełnieniu na telefonie, błędzie JS albo niezastosowanym motywie. Do tego **obejrzyj**
zrzuty swojego ekranu (np. złóż je w jedną planszę) — skrypt nie widzi nieczytelnych elementów, złego wyrównania ani tekstu
zlewającego się z tłem w stanach pustych, błędów i wyłączonych przycisków. Sprawdź też stany: pusty, ładowanie, błąd, dialog otwarty.
W podsumowaniu napisz, w ilu motywach i na jakich trasach sprawdziłeś; jeśli czegoś nie dało się uruchomić, powiedz to wprost.

## Nie powielaj elementów UI

Powtarzający się wzorzec (znak statusu, przycisk ✕, pole kodu 2FA, „błąd + ponów”, nagłówek karty z akcjami) jest komponentem w `@jarvis/ui`, nie kopią JSX/CSS w kolejnej stronie. Zmieniasz wygląd takiego elementu w jednym miejscu i sprawdzasz we wszystkich motywach. Pełna lista klocków i reguła: `CLAUDE.md` → „Bez duplikacji”.
