"""Thème : chaque couleur d'accent teinte tous les neutres, avec des contrastes AA dans les deux thèmes."""

import re
from pathlib import Path

CSS = (Path(__file__).parent.parent / "web" / "css" / "popote.css").read_text(encoding="utf-8")
ACCENTS = ["terracotta", "olive", "blue", "plum", "fir", "graphite"]
NEUTRALS = {"bg", "surface", "text", "text-2", "border", "control", "neutral-soft", "glass"}
ACCENT_VARS = {"accent", "accent-soft", "accent-ink", "on-accent"}
PAIR = re.compile(r"--color-([\w-]+): light-dark\((#[0-9A-F]{6}|rgba\([^)]*\)), (#[0-9A-F]{6}|rgba\([^)]*\))\);")


def palette(accent):
    match = re.search(r'\[data-accent="%s"\] \{(.*?)\}' % accent, CSS, re.S)
    assert match, accent
    return {name: (light, dark) for name, light, dark in PAIR.findall(match.group(1))}


def luminance(color):
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_every_accent_defines_all_colors():
    for accent in ACCENTS:
        assert set(palette(accent)) == NEUTRALS | ACCENT_VARS, accent


def test_accents_tint_the_background():
    backgrounds = {palette(accent)["bg"] for accent in ACCENTS}
    assert len(backgrounds) == len(ACCENTS)


def test_contrast_aa_in_both_themes():
    checks = [
        ("text", "bg", 7), ("text", "surface", 7), ("text-2", "bg", 4.5), ("text-2", "surface", 4.5),
        ("text-2", "neutral-soft", 4.5), ("control", "bg", 3), ("control", "surface", 3),
        ("accent-ink", "bg", 4.5), ("accent-ink", "surface", 4.5), ("accent-ink", "accent-soft", 4.5),
        ("accent", "bg", 3), ("accent", "surface", 3), ("on-accent", "accent", 4.5),
    ]
    for accent in ACCENTS:
        colors = palette(accent)
        for theme in (0, 1):
            for fg, bg, minimum in checks:
                ratio = contrast(colors[fg][theme], colors[bg][theme])
                assert ratio >= minimum, f"{accent} {'sombre' if theme else 'clair'} {fg}/{bg} : {ratio:.2f}"


def test_no_zoom_on_double_tap():
    assert "html { touch-action: manipulation; }" in CSS
