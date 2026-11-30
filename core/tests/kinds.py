"""What "Dodaj zdaniem" accepts, read from the real manifests (the same source the core uses), for the pure parser tests."""
import json
from pathlib import Path

from app.registry import capture_kinds_from

ROOT = Path(__file__).parents[2]
KINDS = capture_kinds_from(json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "modules").glob("*/manifest.json")))
