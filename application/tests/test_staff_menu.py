"""A module may say its staff menu items form a dropdown; the product collects them."""

from app.module import Module
from app.product import product


def module(name, **more):
    return Module(name=name, navigation=(), audit_actions={}, handlers=[], state={}, dashboard=None, templates=None,
                  **more)


def test_product_collects_the_staff_dropdowns_by_title():
    built = product([module("Academy", staff_menu_icon="la-graduation-cap",
                            staff_navigation=(("Catalog", "/academy/catalog", "la-th-list"),)),
                     module("Staff Learning", staff_navigation=(("Tests", "/staff/tests", "la-clipboard-check"),))])
    assert built.staff_menus == {"Academy": "la-graduation-cap"}
    assert ("Catalog", "/academy/catalog", "la-th-list", "Academy") in built.staff_navigation


def test_a_module_without_a_dropdown_adds_no_menu():
    assert product([module("Staff Learning")]).staff_menus == {}
