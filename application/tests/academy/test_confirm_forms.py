from pathlib import Path

import app.modules.academy as academy

TEMPLATES = Path(academy.__file__).parent / "templates"


def test_no_academy_template_uses_an_inline_handler():
    offenders = [p.name for p in TEMPLATES.glob("*.html") if "onsubmit=" in p.read_text()]
    assert offenders == []
