"""Canonical structure of the Charaka Samhita, shared by both spiders."""

# Canonical sthana names, in textual order, with expected chapter counts.
STHANAS = [
    ("Sutrasthana", 1, 30),
    ("Nidanasthana", 2, 8),
    ("Vimanasthana", 3, 8),
    ("Sharirasthana", 4, 8),
    ("Indriyasthana", 5, 12),
    ("Chikitsasthana", 6, 30),
    ("Kalpasthana", 7, 12),
    ("Siddhisthana", 8, 12),
]

STHANA_NUMBER = {name: number for name, number, _ in STHANAS}
STHANA_CHAPTERS = {name: count for name, _, count in STHANAS}
TOTAL_CHAPTERS = sum(count for _, _, count in STHANAS)  # 120

# Both sources spell the sthanas differently ("Cikitsasthana", "Chikitsa Sthana",
# "Sharira Sthana"...). Everything is normalised through this table.
_ALIASES = {
    "sutra": "Sutrasthana",
    "nidana": "Nidanasthana",
    "vimana": "Vimanasthana",
    "sharira": "Sharirasthana",
    "shareera": "Sharirasthana",
    "indriya": "Indriyasthana",
    "chikitsa": "Chikitsasthana",
    "cikitsa": "Chikitsasthana",
    "kalpa": "Kalpasthana",
    "siddhi": "Siddhisthana",
}


def normalize_sthana(raw: str) -> str | None:
    """Map any source spelling of a sthana heading to its canonical name.

    >>> normalize_sthana("Cikitsasthana (Cikitsa Sthana) - Section on Therapeutics")
    'Chikitsasthana'
    >>> normalize_sthana("[[Sharira Sthana| IV. Section on human being]]")
    'Sharirasthana'
    """
    if not raw:
        return None
    lowered = raw.lower()
    for stem, canonical in _ALIASES.items():
        if stem in lowered:
            return canonical
    return None


def slug(sthana: str, chapter_number: int, part: str = "") -> str:
    """Filename stem, e.g. ``sutrasthana_ch27a``."""
    return f"{sthana.lower()}_ch{chapter_number:02d}{part}"
