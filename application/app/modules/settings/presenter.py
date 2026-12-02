"""The settings as data for the shared components. Keys appear only as the draft's mask."""

from collections.abc import Mapping

from ui_kit import Field

from app.modules.settings.fields import FIELDS
from app.modules.settings.fields import Field as Setting
from app.modules.settings.service import Draft, Status

PATH = "/settings"
SECTIONS = (("api", "API Management"), ("files", "File Management"), ("portal", "Portal Management"))
INPUTS = {"url": "url", "text": "text", "int": "number", "secret": "password"}
VECTORIZE_BEFORE = "The embedding model changes when you reload. Vectorize documents and CVs again afterwards."
VECTORIZE_AFTER = "The embedding model changed. Vectorize documents and CVs again."
NOTICES = {
    "saved": "Settings saved. Press Reload settings to apply them.",
    "reloaded": "Settings reloaded.",
    "reloaded_embedding": f"Settings reloaded. {VECTORIZE_AFTER}",
}
GATEWAY_WARNING = ("Both API keys are sent to this address on every test, reload check and job. "
                   "An http:// address sends them in clear text.")
TESTED = "The gateway answered: the chat model is offered and the embedding model returns 768 numbers."


def _help(setting: Setting, draft: Draft) -> str:
    if setting.secret:
        stored = draft.values[setting.name]
        text = (f"Stored key {stored}. Type a new key to replace it, or leave the box empty to keep it."
                if stored else "No key is stored. Type the key.")
    elif setting.name == "gateway_url":
        text = GATEWAY_WARNING
    elif setting.kind == "int":
        text = f"From {setting.low} to {setting.high}."
    else:
        text = ""
    if setting.name in draft.from_env:
        text = f"{text} Starting value from .env.".strip()
    return text


def _field(setting: Setting, draft: Draft, values: Mapping[str, str], errors: Mapping[str, str]) -> Field:
    if setting.secret:  # a key box starts empty and never shows what was typed
        return Field(setting.name, setting.label, "password", autocomplete="new-password",
                     placeholder=draft.values[setting.name] or "No key stored", help=_help(setting, draft),
                     error=errors.get(setting.name, ""))
    return Field(setting.name, setting.label, INPUTS[setting.kind], str(values.get(setting.name, "")),
                 required=True, help=_help(setting, draft), error=errors.get(setting.name, ""))


def form(draft: Draft, values: Mapping[str, str] | None = None,
         errors: Mapping[str, str] | None = None) -> dict:
    """The form's context: its three sections, shown from the draft or from what was submitted."""
    values, errors = draft.values if values is None else values, errors or {}
    sections = [(title, [_field(s, draft, values, errors) for s in FIELDS if s.section == key])
                for key, title in SECTIONS]
    return {"path": PATH, "sections": sections, "errors": errors, "keys_unreadable": draft.keys_unreadable}


def listens_on(environ: Mapping[str, str]) -> str:
    """Where Docker publishes the portal; fixed at start-up, so only shown."""
    return f"{environ.get('PORTAL_BIND') or 'unknown'}:{environ.get('PORTAL_PORT') or 'unknown'}"


def in_force(status: Status) -> str:
    if status.live_revision:
        return f"In force: revision {status.live_revision}."
    return "In force: the values from .env. Nothing has been reloaded yet."


def env_note(status: Status) -> str:
    if status.live_revision:
        return ".env is ignored for these values since the first Reload: change them here."
    return "These start as the values from .env. After the first Reload, .env is ignored for them: change them here."


def vectorize(status: Status, notice: str) -> str:
    if status.embed_model_changed:
        return VECTORIZE_BEFORE
    return VECTORIZE_AFTER if notice == "reloaded_embedding" else ""
