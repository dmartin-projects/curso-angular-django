import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """3 de 3: cada comercio, de un hogar, y su nombre, único dentro de él."""

    dependencies = [("finanzas", "0004_repartir_comercios")]

    operations = [
        migrations.AlterField(
            model_name="comercio",
            name="hogar",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="comercios", to="hogares.hogar"
            ),
        ),
        migrations.AddConstraint(
            model_name="comercio",
            constraint=models.UniqueConstraint(fields=("hogar", "nombre_normalizado"), name="comercio_unico_por_hogar"),
        ),
    ]
