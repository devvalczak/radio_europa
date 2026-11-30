#!/usr/bin/env python3
"""Szuka powtórzonych fragmentów kodu (okno N tych samych linii w co najmniej dwóch miejscach). Tylko stdlib.

    python3 scripts/dup_scan.py            # okno 5 linii: frontend, moduły, rdzeń
    python3 scripts/dup_scan.py 4 'frontend/src/**/*.tsx'

Wynik jest tropem, nie wyrokiem: powtórzone importy i typowe szkielety (`return (`, `</div>`) trafiają się legalnie. Powtórzona
LOGIKA albo powtórzony BLOK UI (dialog z kodem 2FA, znak statusu, formatowanie daty, walidacja strefy) to znak, że czegoś brakuje
we wspólnych klockach: `@jarvis/ui`, `@jarvis/sdk`, `app.security`, `app.timeutil` (patrz CLAUDE.md → „Bez duplikacji”)."""
import collections
import glob
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ["frontend/src/**/*.ts", "frontend/src/**/*.tsx", "modules/*/frontend/**/*.tsx", "core/app/**/*.py", "modules/*/backend/**/*.py"]
BORING = {"}", ");", "</div>", "</>", "});", "return (", "<>", ")", "]", "},", "),", "pass", '"""', "else:", "try:", "return", "{"}


def norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def main() -> None:
    args = sys.argv[1:]
    window = int(args.pop(0)) if args and args[0].isdigit() else 5
    patterns = args or DEFAULT
    files = sorted({f for p in patterns for f in glob.glob(str(ROOT / p), recursive=True) if "node_modules" not in f and "/tests/" not in f})
    data = {f: [norm(x) for x in Path(f).read_text(encoding="utf8").splitlines()] for f in files}
    seen: dict[int, list[tuple[str, int]]] = collections.defaultdict(list)
    for f, lines in data.items():
        for i in range(len(lines) - window + 1):
            w = lines[i:i + window]
            if sum(len(x) > 3 and x not in BORING and not x.startswith(("import ", "from ")) for x in w) < window - 1:
                continue
            seen[hash(tuple(w))].append((f, i + 1))
    used: set[tuple[str, int]] = set()
    groups = []
    for locs in sorted(seen.values(), key=lambda v: -len(v)):
        if len(locs) < 2 or all((f, n) in used for f, n in locs):
            continue
        for f, n in locs:
            used.update((f, n + j) for j in range(window))
        groups.append(locs)
    for locs in groups:
        f, n = locs[0]
        print(f"--- {len(locs)}x: " + ", ".join(f"{Path(a).relative_to(ROOT)}:{b}" for a, b in locs[:5]))
        print("\n".join("    " + data[f][n - 1 + j][:150] for j in range(min(window, 4))))
    print(f"\n{len(groups)} powtórzonych fragmentów (okno {window} linii, {len(files)} plików)")


if __name__ == "__main__":
    main()
