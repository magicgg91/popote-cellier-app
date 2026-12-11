"""Lecture d'un PDF de recette avec pypdf : le texte des pages, ou leurs images.

Un PDF « texte » (exporté d'un traitement de texte ou d'un site) donne son texte, lu
quel que soit le service de lecture. Un PDF scanné n'a que des images : celle de chaque
page est reprise en JPEG, pour être lue comme une photo. Seules les premières pages
comptent. Rien n'est gardé : le fichier n'est lu qu'en mémoire.
"""

from __future__ import annotations

import io
import logging
import warnings

from PIL import Image

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 4
# En dessous, la page est tenue pour scannée (un titre ou un numéro de page ne suffit pas).
MIN_TEXT = 80
IMAGE_SIDE = 2000
MAX_PIXELS = 60_000_000

# pypdf signale au journal les petits défauts des fichiers : rien d'utile ici.
logging.getLogger("pypdf").setLevel(logging.ERROR)


class PdfError(Exception):
    """PDF illisible, expliqué par un code traduit dans l'interface."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _jpeg(image: Image.Image) -> bytes:
    if image.width * image.height > MAX_PIXELS:
        raise PdfError("pdf_image_too_big")
    if image.mode != "RGB":
        image = image.convert("RGB")
    image.thumbnail((IMAGE_SIDE, IMAGE_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def _page_image(page) -> bytes | None:
    """La plus grande image d'une page scannée, en JPEG ; None si la page n'en a pas."""
    best = None
    for found in page.images:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                image = found.image
        except Exception:  # image dans un format que Pillow ne lit pas : on passe
            continue
        if image is not None and (best is None or image.width * image.height > best.width * best.height):
            best = image
    return _jpeg(best) if best is not None else None


def read(content: bytes) -> dict:
    """Texte des premières pages, ou leurs images (JPEG) si le PDF est scanné.
    {"pages": nombre de pages du fichier, "read": pages lues, "text": str, "images": [bytes]}."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if len(content) > MAX_BYTES:
        raise PdfError("pdf_too_big")
    if not content.startswith(b"%PDF"):
        raise PdfError("pdf_invalid")
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfError("pdf_protected")
        pages = list(reader.pages)
        kept = pages[:MAX_PAGES]
        text = "\n".join((page.extract_text() or "").strip() for page in kept).strip()
        images: list[bytes] = []
        if len(text) < MIN_TEXT:
            text = ""
            images = [image for image in (_page_image(page) for page in kept) if image]
    except PdfError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        raise PdfError("pdf_invalid") from error
    if not text and not images:
        raise PdfError("pdf_empty")
    return {"pages": len(pages), "read": len(kept), "text": text, "images": images}
