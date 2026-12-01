"""config/settings/prod.py y S3 (módulo 68): en AWS, sin claves ni endpoint (el rol de la EC2); fuera, con las suyas.

Los ajustes de producción se leen una vez, al arrancar: se cargan en otro proceso con las variables que les daría el
servidor (las del check --deploy del CI) y se mira lo que queda en STORAGES."""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
COMUNES = {
    "DJANGO_SETTINGS_MODULE": "config.settings.prod",
    "DJANGO_SECRET_KEY": "una-clave-larga-y-aleatoria-solo-para-este-test-0123456789",
    "DJANGO_ALLOWED_HOSTS": "gastos.example.com",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://gastos.example.com",
    "FRONTEND_URL": "https://gastos.example.com",
    "IA_API_KEY": "x",
    "BANCO_WEBHOOK_SECRET": "x",
    "SMTP_HOST": "x",
    "SMTP_USER": "x",
    "SMTP_PASSWORD": "x",
    "SENTRY_DSN": "",
    "DATABASE_URL": "postgres://gastos:x@db:5432/gastos",
    "S3_BUCKET": "gastos-archivos",
}
LEER = """
import django, json
django.setup()
from django.conf import settings
print(json.dumps(settings.STORAGES["default"]["OPTIONS"], default=str))
"""


def _s3(**variables):
    # Sin las variables del entorno de los tests: solo lo que tendría el servidor
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "S3_", "DATABASE_"))}
    salida = subprocess.run(
        [sys.executable, "-c", LEER], cwd=BACKEND, env=entorno | COMUNES | variables, capture_output=True, text=True
    )
    assert salida.returncode == 0, salida.stderr[-2000:]
    return json.loads(salida.stdout.strip().splitlines()[-1])


def test_en_aws_sin_claves_ni_endpoint():
    """Vacías o ausentes, None: boto3 usa entonces el rol de la EC2 (y el endpoint de AWS de la región)."""
    s3 = _s3(S3_ACCESS_KEY="", S3_SECRET_KEY="", S3_ENDPOINT_URL="")
    assert (s3["access_key"], s3["secret_key"], s3["endpoint_url"]) == (None, None, None)
    assert s3["region_name"] == "eu-west-1"


def test_un_s3_compatible_de_fuera_con_sus_claves():
    s3 = _s3(
        S3_ENDPOINT_URL="https://cuenta.r2.cloudflarestorage.com",
        S3_ACCESS_KEY="ak",
        S3_SECRET_KEY="sk",
        S3_REGION="auto",
    )
    assert (s3["endpoint_url"], s3["access_key"], s3["region_name"]) == (
        "https://cuenta.r2.cloudflarestorage.com",
        "ak",
        "auto",
    )
