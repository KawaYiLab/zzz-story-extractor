"""Compatibility imports for callers of the original completion extractors."""

from .domains.cinema import extract_cinema_extra
from .domains.codex import extract_glossary_codex
from .domains.collectibles import extract_equipment_extra
from .domains.news import extract_interknot_extra
from .domains.npcs import extract_npc_profiles, load_bmw_character_entries

__all__ = [
    "extract_cinema_extra",
    "extract_glossary_codex",
    "extract_equipment_extra",
    "extract_interknot_extra",
    "extract_npc_profiles",
    "load_bmw_character_entries",
]
