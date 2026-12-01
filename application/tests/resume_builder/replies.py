"""CV texts and what a well-behaved model would answer about them."""

import re

PYTHON_CV = ("Asha Rao", "asha@example.com", "Built Python services at Acme Ltd", "SQL reporting")
JAVA_CV = ("Ben Ode", "ben@example.com", "Wrote Java applications at Globex", "SQL tuning")
NURSE_CV = ("Cara Lim", "cara@example.com", "Nursing at City Hospital")

NAMES = ("Asha Rao", "Ben Ode", "Cara Lim", "Dev Nair")
SKILLS = ("Python", "Java", "SQL", "Nursing")


def numbered(prompt: str) -> list[tuple[int, str]]:
    """The numbered criteria of a judging prompt."""
    found = re.findall(r"^(\d+)\. (.*)$", prompt.split("\n\nRESUME")[0], re.MULTILINE)
    return [(int(number), text) for number, text in found]


def extraction(prompt: str) -> dict:
    email = re.search(r"[\w.]+@[\w.]+\.\w+", prompt)
    return {
        "name": next((n for n in NAMES if n in prompt), ""),
        "email": email.group() if email else "",
        "skills": [{"name": s} for s in SKILLS if re.search(rf"\b{s}\b", prompt, re.IGNORECASE)],
    }


def reply(schema: str, prompt: str) -> dict:
    if schema == "Extraction":
        return extraction(prompt)
    if schema == "Judgement":
        verdicts = {n: {"criterion": n, "verdict": "not_met"} for n, _ in numbered(prompt)}
        for index, (word, quote) in enumerate([("Python", "Python services"), ("SQL", "SQL")], 1):
            if index in verdicts and word in prompt.split("RESUME")[-1]:
                if quote not in prompt:
                    quote = f"{word} scripts"
                verdicts[index] = {"criterion": index, "verdict": "met", "quote": quote}
        return {"verdicts": list(verdicts.values())}
    return {"headline": "", "summary": "", "skills": ["Python", "Rust"], "experience": [], "education": [],
            "certifications": []}
