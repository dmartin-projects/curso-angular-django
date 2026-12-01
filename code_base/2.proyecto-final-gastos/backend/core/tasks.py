from celery import shared_task
from django.core.management import call_command

from core.idempotencia import purgar_caducadas


@shared_task(ignore_result=True)
def limpiar_resultados_de_tareas() -> None:
    """Los resultados de django.tasks se guardan en la BD (django-tasks-db): sin limpiar, la tabla crece sin fin."""
    call_command("prune_db_task_results", queue_name="*", min_age_days=14, failed_min_age_days=30)


@shared_task(ignore_result=True)
def purgar_claves_idempotencia() -> int:
    """Cada noche, las Idempotency-Key de hace más de 24 h: ya no hay reintentos que las usen (módulo 39)."""
    return purgar_caducadas()
