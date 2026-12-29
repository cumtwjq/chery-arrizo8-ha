"""Build the shareable HA package without captures or local cache files."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).parent
DESTINATION = ROOT / "releases" / "chery_arrizo8-1.1.0.zip"
CARD_SOURCES = sorted(path for path in (ROOT / "www" / "arrizo8").rglob("*") if path.is_file())
SOURCES = [
    *sorted((ROOT / "custom_components" / "chery_arrizo8").rglob("*.py")),
    *sorted((ROOT / "custom_components" / "chery_arrizo8").rglob("*.json")),
    *CARD_SOURCES,
    ROOT / "INSTALL.md",
    ROOT / "DASHBOARD.md",
    ROOT / "CARD.md",
    ROOT / "README.md",
    ROOT / "THIRD_PARTY_NOTICES.md",
]

DESTINATION.parent.mkdir(exist_ok=True)
missing = [source for source in SOURCES if not source.is_file()]
if missing:
    raise SystemExit(f"Missing package files: {missing}")
with ZipFile(DESTINATION, "w", ZIP_DEFLATED) as archive:
    for source in SOURCES:
        archive.write(source, source.relative_to(ROOT))

print(f"Built {DESTINATION.name} with {len(SOURCES)} files")
