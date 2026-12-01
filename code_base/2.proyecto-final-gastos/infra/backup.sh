#!/usr/bin/env bash
# infra/backup.sh — cron diario en el servidor (módulos 67 y 68): copia de PostgreSQL a S3
set -euo pipefail
umask 077                                      # el volcado, solo legible por este usuario (en /tmp lo vería cualquiera)
cd /opt/gastos
FECHA=$(date +%F-%H%M)
ARCHIVO="/tmp/gastos-${FECHA}.dump"
trap 'rm -f "$ARCHIVO"' EXIT

docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner > "$ARCHIVO"

# Otro bucket que el de los archivos. Sin claves: el rol de la EC2 (módulo 68), que solo puede ESCRIBIR aquí (una
# máquina comprometida no puede borrar las copias). Las de más de 30 días las borra la regla de ciclo de vida del bucket
aws s3 cp "$ARCHIVO" "s3://${S3_BACKUP_BUCKET:?Falta S3_BACKUP_BUCKET}/postgres/" --only-show-errors

if [ -n "${HEALTHCHECK_BACKUP_UUID:-}" ]; then           # "la copia se hizo" (healthchecks.io, módulo 68)
  curl -fsS -m 10 --retry 3 "https://hc-ping.com/${HEALTHCHECK_BACKUP_UUID}" >/dev/null
fi
