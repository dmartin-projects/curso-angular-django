import django.db.models.deletion
from django.db import migrations, models

# Los comercios pasan a ser de cada hogar (el hogar es el tenant, módulo 70). Los datos, en 0004; la unicidad, en 0005.


class Migration(migrations.Migration):
    """1 de 3: la columna (vacía) y sin la unicidad global. Tres migraciones y no una: los movimientos apuntan a los
    comercios con una FK diferida, y PostgreSQL no deja hacer ALTER TABLE en la misma transacción que acaba de cambiar
    filas con triggers pendientes ("pending trigger events")."""

    dependencies = [("finanzas", "0002_categorias_hogares_existentes"), ("hogares", "0002_initial")]

    operations = [
        migrations.AddField(
            model_name="comercio",
            name="hogar",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE, related_name="comercios", to="hogares.hogar"
            ),
        ),
        migrations.AlterField(
            model_name="comercio",
            name="nombre_normalizado",
            field=models.CharField(editable=False, max_length=120),
        ),
    ]
