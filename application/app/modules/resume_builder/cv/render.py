"""One built-in CV layout, used on screen and for the PDF."""

import weasyprint
from jinja2 import Environment, FileSystemLoader
from ui_kit import COMPONENT_DIR

from app.modules.resume_builder.cv.schema import CVContent


def _refuse_fetch(url: str, *args, **kwargs):
    raise ValueError("External resources are not loaded")


class PdfRenderer:
    def __init__(self) -> None:
        self._templates = Environment(loader=FileSystemLoader(COMPONENT_DIR), autoescape=True)

    def render(self, name: str, email: str, content: CVContent) -> bytes:
        css = (COMPONENT_DIR / "cv_document" / "cv_document.css").read_text(encoding="utf-8")
        template = self._templates.from_string(
            '{% from "cv_document/cv_document.html" import cv_document %}'
            "<!doctype html><html><head><meta charset='utf-8'><title>{{ name }}</title>"
            "<style>@page { size: A4; margin: 16mm; }\n{{ css | safe }}</style></head>"
            "<body>{{ cv_document(name, email, content) }}</body></html>")
        html = template.render(name=name, email=email, content=content, css=css)
        return weasyprint.HTML(string=html, url_fetcher=_refuse_fetch).write_pdf()
