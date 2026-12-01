from django.db import migrations

# Los comercios pasan a ser de cada hogar (el hogar es el tenant, módulo 70). Cada comercio global se reparte entre los
# hogares que lo usan: el primero se queda con la fila, los demás reciben una copia y sus movimientos apuntan a ella. Un
# comercio que no usa ningún movimiento no es de nadie y se borra (lo creó un ticket que luego se borró, o el seed).
# Con los modelos HISTÓRICOS (apps.get_model): Comercio.save() no rellena aquí nombre_normalizado, se copia a mano.


def repartir(apps, schema_editor):
    Comercio = apps.get_model("finanzas", "Comercio")
    Movimiento = apps.get_model("finanzas", "Movimiento")
    for comercio in Comercio.objects.order_by("pk").iterator():
        hogares = list(
            Movimiento.objects.filter(comercio=comercio)
            .values_list("hogar_id", flat=True)
            .distinct()
            .order_by("hogar_id")
        )
        if not hogares:
            comercio.delete()
            continue
        comercio.hogar_id = hogares[0]
        comercio.save(update_fields=["hogar"])
        for hogar_id in hogares[1:]:
            copia = Comercio.objects.create(
                hogar_id=hogar_id,
                nombre=comercio.nombre,
                nombre_normalizado=comercio.nombre_normalizado,
                nif=comercio.nif,
                categoria_sugerida=comercio.categoria_sugerida,
            )
            Movimiento.objects.filter(comercio=comercio, hogar_id=hogar_id).update(comercio=copia)


def juntar(apps, schema_editor):
    """Hacia atrás: un comercio por nombre normalizado (el primero), con los movimientos de todas las copias."""
    Comercio = apps.get_model("finanzas", "Comercio")
    Movimiento = apps.get_model("finanzas", "Movimiento")
    primeros = {}
    for comercio in Comercio.objects.order_by("pk").iterator():
        if (primero := primeros.setdefault(comercio.nombre_normalizado, comercio)) is not comercio:
            Movimiento.objects.filter(comercio=comercio).update(comercio=primero)
            comercio.delete()


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0003_comercios_por_hogar")]
    operations = [migrations.RunPython(repartir, juntar)]
