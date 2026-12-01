"""Cada variable que leen los scripts de infra/ está documentada en .env.example (módulos 66-68)."""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
# Variables de la llamada, no del .env: COMPOSE_EXTRA="-f compose.ensayo.yaml" ./infra/desplegar.sh
DE_LA_LLAMADA = {"COMPOSE_EXTRA"}


def test_env_example_declara_lo_que_leen_los_scripts():
    env = set(re.findall(r"(?m)^([A-Z][A-Z0-9_]*)=", (RAIZ / ".env.example").read_text()))
    faltan = {}
    for script in sorted((RAIZ / "infra").glob("*.sh")):
        texto = script.read_text()
        usadas = set(re.findall(r"\$\{?([A-Z][A-Z0-9_]*)", texto))
        propias = set(re.findall(r"(?m)^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=", texto))
        if resto := usadas - propias - env - DE_LA_LLAMADA:
            faltan[script.name] = sorted(resto)
    assert faltan == {}
