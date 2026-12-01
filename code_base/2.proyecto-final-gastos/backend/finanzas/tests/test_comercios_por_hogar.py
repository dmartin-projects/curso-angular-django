"""Módulo 70: los comercios pasan a ser de cada hogar. La migración reparte los globales entre quienes los usan."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

ANTES, DESPUES = [("finanzas", "0002_categorias_hogares_existentes")], [("finanzas", "0005_comercio_unico_por_hogar")]


@pytest.mark.django_db(transaction=True)
def test_la_migracion_da_a_cada_hogar_su_copia_y_borra_los_de_nadie():
    executor = MigrationExecutor(connection)
    executor.migrate(ANTES)
    apps = executor.loader.project_state(ANTES).apps  # modelos HISTÓRICOS: sin save() que normalice
    Hogar, Cuenta = apps.get_model("hogares", "Hogar"), apps.get_model("finanzas", "Cuenta")
    Comercio, Movimiento = apps.get_model("finanzas", "Comercio"), apps.get_model("finanzas", "Movimiento")
    a, b = Hogar.objects.create(nombre="A"), Hogar.objects.create(nombre="B")
    mercadona = Comercio.objects.create(nombre="Mercadona", nombre_normalizado="mercadona", categoria_sugerida="Súper")
    Comercio.objects.create(nombre="Nadie", nombre_normalizado="nadie")
    for hogar in (a, b):
        cuenta = Cuenta.objects.create(hogar=hogar, nombre="Común")
        Movimiento.objects.create(
            hogar=hogar, cuenta=cuenta, fecha="2026-10-01", importe="-10", concepto="MERCADONA", comercio=mercadona
        )

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(DESPUES)
    apps = executor.loader.project_state(DESPUES).apps
    Comercio, Movimiento = apps.get_model("finanzas", "Comercio"), apps.get_model("finanzas", "Movimiento")

    assert sorted(Comercio.objects.values_list("hogar_id", "nombre", "categoria_sugerida")) == [
        (a.pk, "Mercadona", "Súper"),
        (b.pk, "Mercadona", "Súper"),
    ]
    for m in Movimiento.objects.select_related("comercio"):
        assert m.comercio.hogar_id == m.hogar_id  # cada movimiento, con el comercio de su hogar

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())  # y la base de datos, como la esperan los demás tests
