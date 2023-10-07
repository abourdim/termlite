"""
TermLite v5 — Theme Engine
Presets + custom CSS variable overrides.
"""
from backend.store import JsonStore

_themes = JsonStore("themes")

PRESETS = {
    "mosque-gold": {
        "name": "Mosque Gold", "bg": "#08091a", "fg": "#e4ddd0",
        "accent": "#d4a03c", "card": "#0b0d24", "border": "#2a2218", "dim": "#8a7e6e",
        "error": "#dc2626", "warn": "#eab308", "blue": "#0ea5e9",
        "term_bg": "#08091a", "term_fg": "#d4a03c", "term_cursor": "#d4a03c",
    },
    "zellige": {
        "name": "Zellige Blue", "bg": "#041c2c", "fg": "#d6eaf8",
        "accent": "#38bdf8", "card": "#06253a", "border": "#0e3a56", "dim": "#6b9cc0",
        "error": "#f87171", "warn": "#fbbf24", "blue": "#38bdf8",
        "term_bg": "#041c2c", "term_fg": "#38bdf8", "term_cursor": "#38bdf8",
    },
    "andalus": {
        "name": "Andalus Green", "bg": "#0a1a0a", "fg": "#d5eed5",
        "accent": "#4ade80", "card": "#0d200e", "border": "#1a3a1a", "dim": "#6b9e6b",
        "error": "#dc2626", "warn": "#eab308", "blue": "#3b82f6",
        "term_bg": "#0a1a0a", "term_fg": "#4ade80", "term_cursor": "#4ade80",
    },
    "alhambra": {
        "name": "Alhambra", "bg": "#faf6ef", "fg": "#2c1810",
        "accent": "#b8860b", "card": "#fff8f0", "border": "#d4b896", "dim": "#8b7355",
        "error": "#c0392b", "warn": "#d4a017", "blue": "#2980b9",
        "term_bg": "#faf6ef", "term_fg": "#2c1810", "term_cursor": "#b8860b",
    },
    "medina": {
        "name": "Medina", "bg": "#f0f5fa", "fg": "#1a2a3a",
        "accent": "#1a6fa0", "card": "#f8fbff", "border": "#b0c8d8", "dim": "#5a7a8a",
        "error": "#c0392b", "warn": "#d4a017", "blue": "#1a6fa0",
        "term_bg": "#f0f5fa", "term_fg": "#1a2a3a", "term_cursor": "#1a6fa0",
    },
}

CSS_VAR_MAP = {
    "bg": "--bg", "fg": "--fg", "accent": "--g", "card": "--card",
    "border": "--bdr", "dim": "--dim", "error": "--err", "warn": "--warn", "blue": "--blue",
}


def get_theme() -> dict:
    saved = _themes.find(key="active")
    if saved:
        return saved[0]
    return {"preset": "andalus", **PRESETS["andalus"]}


def set_theme(preset: str = "", custom: dict = None) -> dict:
    theme = {}
    if preset and preset in PRESETS:
        theme = dict(PRESETS[preset])
        theme["preset"] = preset
    elif custom:
        base = dict(PRESETS.get(custom.get("base", "andalus"), PRESETS["andalus"]))
        base.update({k: v for k, v in custom.items() if v})
        theme = base
        theme["preset"] = "custom"
    else:
        theme = dict(PRESETS["andalus"])
        theme["preset"] = "andalus"

    theme["key"] = "active"
    saved = _themes.find(key="active")
    if saved:
        _themes.update(saved[0]["id"], theme)
    else:
        _themes.add(theme)
    return theme


def get_css_vars(theme: dict = None) -> str:
    t = theme or get_theme()
    lines = []
    for key, var in CSS_VAR_MAP.items():
        if key in t:
            lines.append(f"{var}:{t[key]}")
    return ":root{" + ";".join(lines) + "}"


def list_presets() -> dict:
    return {k: v["name"] for k, v in PRESETS.items()}
