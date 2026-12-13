"""Repli des couleurs light-dark() pour les navigateurs qui ne la connaissent pas (Safari
avant 17.5). Le bloc est généré à partir des déclarations de web/css/popote.css et rangé à
la fin du fichier, entre deux marqueurs ; tests/test_app.py vérifie qu'il est à jour.

Mettre à jour après un changement de couleur :  python -m tests.css_fallback
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "web" / "css" / "popote.css"
BEGIN = "/* ---------- Repli light-dark() (généré par tests/css_fallback.py, ne pas modifier) ---------- */"
END = "/* ---------- Fin du repli light-dark() ---------- */"
SUPPORTS = "@supports not (color: light-dark(#000, #fff))"


def _split(value: str, side: int) -> str:
    """Remplace chaque light-dark(clair, sombre) par l'une des deux couleurs."""
    out, i = [], 0
    while True:
        at = value.find("light-dark(", i)
        if at < 0:
            out.append(value[i:])
            return "".join(out)
        out.append(value[i:at])
        depth, j, comma = 0, at + len("light-dark("), None
        start = j
        while True:
            char = value[j]
            if char == "(":
                depth += 1
            elif char == ")":
                if depth == 0:
                    break
                depth -= 1
            elif char == "," and depth == 0 and comma is None:
                comma = j
            j += 1
        parts = (value[start:comma], value[comma + 1:j])
        out.append(parts[side].strip())
        i = j + 1


def _dark(selector: str, theme: str) -> str:
    """Le même sélecteur, sous <html data-theme="…"> : collé s'il vise déjà <html>."""
    result = []
    for part in (p.strip() for p in selector.split(",")):
        on_html = part.startswith(":root") or part.startswith("[data-")
        result.append(f'[data-theme="{theme}"]{part}' if on_html else f'[data-theme="{theme}"] {part}')
    return ", ".join(result)


def rules(css: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """(sélecteur, [(propriété, valeur)]) des règles qui emploient light-dark(), dans l'ordre."""
    css = css.split(BEGIN)[0]
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found = []
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selector, body = " ".join(match.group(1).split()), match.group(2)
        if selector.startswith("@") or "light-dark(" not in body:
            continue
        declarations = []
        for declaration in body.split(";"):
            if "light-dark(" in declaration:
                name, value = declaration.split(":", 1)
                declarations.append((name.strip(), " ".join(value.split())))
        found.append((selector, declarations))
    return found


def block(css: str) -> str:
    light, dark, auto = [], [], []
    for selector, declarations in rules(css):
        light.append(f"  {selector} {{ " + " ".join(f"{n}: {_split(v, 0)};" for n, v in declarations) + " }")
        dark_body = " ".join(f"{n}: {_split(v, 1)};" for n, v in declarations)
        dark.append(f"  {_dark(selector, 'dark')} {{ {dark_body} }}")
        auto.append(f"    {_dark(selector, 'auto')} {{ {dark_body} }}")
    return "\n".join([
        BEGIN,
        f"{SUPPORTS} {{",
        *light,
        *dark,
        "  @media (prefers-color-scheme: dark) {",
        *auto,
        "  }",
        "}",
        END,
    ])


def current(css: str) -> str | None:
    if BEGIN not in css:
        return None
    return css[css.index(BEGIN):css.index(END) + len(END)]


def write(path: Path = CSS) -> None:
    css = path.read_text(encoding="utf-8")
    fresh = block(css)
    old = current(css)
    css = css.replace(old, fresh) if old else css.rstrip("\n") + "\n\n" + fresh + "\n"
    path.write_text(css, encoding="utf-8")


if __name__ == "__main__":
    write()
    sys.exit(0)
