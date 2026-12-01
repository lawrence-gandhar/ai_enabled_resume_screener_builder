"""CV texts and what a well-behaved model would answer about them."""

import re

PYTHON_CV = ("Asha Rao", "asha@example.com", "Built Python services at Acme Ltd", "SQL reporting")
JAVA_CV = ("Ben Ode", "ben@example.com", "Wrote Java applications at Globex", "SQL tuning")
NURSE_CV = ("Cara Lim", "cara@example.com", "Nursing at City Hospital")

NAMES = ("Asha Rao", "Ben Ode", "Cara Lim", "Dev Nair")
SKILLS = ("Python", "Java", "SQL", "Nursing")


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
        verdicts = []
        for index, (word, quote) in enumerate([("Python", "Python services"), ("SQL", "SQL")]):
            if word in prompt.split("RESUME")[-1]:
                if quote not in prompt:
                    quote = f"{word} scripts"
                verdicts.append({"criterion": index + 1, "verdict": "met", "quote": quote})
        return {"verdicts": verdicts}
    return {"headline": "", "summary": "", "skills": ["Python", "Rust"], "experience": [], "education": [],
            "certifications": []}
