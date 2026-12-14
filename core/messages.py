"""Fixed message templates. No generation, no free text, no lab values.

Only {first_name}, {lab_list} and {clinic_phone} may appear. render() refuses
any other placeholder, so a template edit that adds one fails loudly.
"""
from __future__ import annotations

from string import Formatter

ALLOWED_PLACEHOLDERS = {"first_name", "lab_list", "clinic_phone"}

TEMPLATES = {
    "English": ("Hello {first_name}, this is your kidney care team. It is time to schedule: "
                "{lab_list}. Please call us at {clinic_phone} to book. Reply STOP to opt out."),
    "Spanish": ("Hola {first_name}, le escribe su equipo de cuidado renal. Es hora de programar: "
                "{lab_list}. Llámenos al {clinic_phone} para hacer una cita. Responda STOP para no recibir mensajes."),
}
LAB_NAMES = {
    "English": {"egfr": "kidney function blood test", "uacr": "urine test", "a1c": "blood sugar (A1c) test"},
    "Spanish": {"egfr": "análisis de sangre de función renal", "uacr": "análisis de orina",
                "a1c": "análisis de azúcar en la sangre (A1c)"},
}


def placeholders(template: str) -> set[str]:
    return {f for _, f, _, _ in Formatter().parse(template) if f}


def render(language: str, first_name: str, lab_keys: list[str], clinic_phone: str) -> str:
    """Render the SMS text. Raises ValueError if a template uses a forbidden placeholder."""
    if language not in TEMPLATES:
        raise ValueError(f"No template for language '{language}'.")
    template = TEMPLATES[language]
    bad = placeholders(template) - ALLOWED_PLACEHOLDERS
    if bad:
        raise ValueError(f"Template uses forbidden placeholder(s): {sorted(bad)}")
    names = [LAB_NAMES[language][k] for k in lab_keys]
    sep = " y " if language == "Spanish" else " and "
    lab_list = ", ".join(names[:-1]) + sep + names[-1] if len(names) > 1 else (names[0] if names else "")
    return template.format(first_name=first_name, lab_list=lab_list, clinic_phone=clinic_phone)
