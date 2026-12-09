"""The one product: its name, menu and sign-in page, assembled from its modules."""

from service_kit.app import LoginPage, Product
from ui_kit import Brand, Step

from app.module import Module

STEPS = (("connect", "Connect"), ("upload", "Upload"), ("match", "Match"), ("cv", "CV"))


def group(module: Module) -> str:
    """The Admin menu group of a module's items: its dropdown title when it has one."""
    return (module.menu_name or module.name) if module.menu_icon else module.name


def product(modules: list[Module]) -> Product:
    navigation = [("Dashboard", "/", "la-th-large", "")]
    navigation += [(label, href, icon, group(module)) for module in modules for label, href, icon in module.navigation]
    navigation.append(("Audit log", "/audit", "la-history", "Administration"))
    staff_navigation = [(label, href, icon, *(group or (module.name,)))
                        for module in modules for label, href, icon, *group in module.staff_navigation]
    staff_navigation.sort(key=lambda item: item[3] != "")  # items outside any dropdown (the Dashboard) come first
    actions: dict[str, str] = {}
    for module in modules:
        actions |= module.audit_actions
    return Product(
        brand=Brand("Resume Screener", "Hiring workspace", "la-user-check"),
        cookie_prefix="app",
        navigation=tuple(navigation),
        staff_navigation=tuple(staff_navigation),
        staff_menus={module.name: module.staff_menu_icon for module in modules if module.staff_menu_icon},
        menus={group(module): module.menu_icon for module in modules if module.menu_icon},
        audit_actions=actions,
        login=LoginPage("Connect your data and find the strongest candidates, with the evidence for every score.",
                        "Your data and CVs", "Best candidates",
                        "Database passwords are encrypted before they are stored.",
                        tuple(Step(key, label) for key, label in STEPS)),
    )
