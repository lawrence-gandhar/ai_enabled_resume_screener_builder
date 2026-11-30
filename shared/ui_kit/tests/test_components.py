import re

import pytest
from jinja2 import Environment, FileSystemLoader

from ui_kit import (
    COMPONENT_DIR, TEMPLATE_DIR, Column, Field, NavItem, Page, Table, Tile, component_stylesheets,
)

NAMES = ["layout", "sidebar", "topbar", "table", "pagination", "offcanvas", "tile", "modal",
         "form_field", "toast", "empty_state", "auth_card"]


def render(source: str, **data) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=True)
    env.globals["component_stylesheets"] = component_stylesheets
    return env.from_string(source).render(**data)


@pytest.mark.parametrize("name", NAMES)
def test_component_has_its_own_template_and_css(name):
    assert (COMPONENT_DIR / name / f"{name}.html").is_file()
    assert (COMPONENT_DIR / name / f"{name}.css").is_file()


def use(name: str) -> str:
    return f'{{% from "{name}/{name}.html" import {name} %}}'


def test_table_renders_injected_rows():
    table = Table("t1", [Column("name", "Name")], [{"name": "Alpha"}, {"name": "Beta"}])
    html = render(use("table") + "{{ table(data) }}", data=table)
    assert "Name" in html and "Alpha" in html and "Beta" in html


def test_empty_table_shows_empty_state():
    html = render(use("table") + "{{ table(data) }}", data=Table("t1", [Column("name", "Name")], [], "Nothing yet"))
    assert "Nothing yet" in html and "<table" not in html


def test_injected_markup_is_shown_as_text():
    attack = "<script>alert(1)</script>"
    table = Table("t1", [Column("name", attack)], [{"name": attack}])
    html = render(use("table") + use("tile") + "{{ table(data) }}{{ tile(t) }}", data=table, t=Tile(attack, attack))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_password_field_never_renders_a_value():
    html = render(use("form_field") + "{{ form_field(f) }}", f=Field("pw", "Password", "password", "leak-me"))
    assert "leak-me" not in html and 'type="password"' in html


def test_pagination_links_and_bounds():
    html = render(use("pagination") + "{{ pagination(p) }}", p=Page(1, 3, "/runs"))
    assert "/runs?page=2" in html and "page=0" not in html


def test_offcanvas_and_modal_accept_injected_body():
    source = use("offcanvas") + use("modal") + (
        '{% call offcanvas("side", "Details") %}Panel body{% endcall %}'
        '{% call modal("dialog", "Confirm") %}Dialog body{% endcall %}'
    )
    html = render(source)
    assert 'id="side"' in html and "Panel body" in html and 'id="dialog"' in html and "Dialog body" in html


def test_layout_links_each_stylesheet_and_nothing_external():
    html = render('{% extends "layout/layout.html" %}{% block content %}Body{% endblock %}',
                  title="Home", nav=[NavItem("Home", "/", "la-home", True)], actor_name="admin", csrf_token="tok")
    assert "Body" in html
    for sheet in component_stylesheets():
        assert f'href="/static/{sheet}"' in html
    assert len(component_stylesheets()) == len(NAMES) + 1  # plus tokens
    assert not re.search(r'(href|src)="(https?:)?//', html)
