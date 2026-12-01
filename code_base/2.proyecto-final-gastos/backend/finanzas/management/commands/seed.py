import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from finanzas.models import Comercio, Cuenta, Movimiento, Presupuesto
from hogares.services import crear_hogar
from usuarios.models import Usuario

COMERCIOS = [
    ("Mercadona", "Supermercado", (-120, -8)),
    ("Lidl", "Supermercado", (-80, -5)),
    ("Repsol", "Combustible", (-70, -30)),
    ("Metro de Madrid", "Transporte público", (-20, -2)),
    ("Netflix", "Suscripciones", (-13, -13)),
    ("Farmacia Sol", "Farmacia", (-35, -4)),
    ("Bar Manolo", "Restaurantes", (-45, -6)),
    ("Zara", "Ropa", (-90, -15)),
]


class Command(BaseCommand):
    help = "Crea un usuario demo con un hogar y movimientos de ejemplo (solo desarrollo)."

    def add_arguments(self, parser):
        parser.add_argument("--movimientos", type=int, default=2000)
        parser.add_argument("--email", default="demo@example.com")
        parser.add_argument("--forzar", action="store_true", help="Sin DEBUG (la CI de producción, los tests)")

    @transaction.atomic
    def handle(self, *args, movimientos, email, forzar=False, **opciones):
        # Crea un usuario con una contraseña publicada en el curso: en producción, solo si se pide a sabiendas
        if not settings.DEBUG and not forzar:
            raise CommandError("seed crea demo@example.com con una contraseña conocida: solo con DEBUG, o --forzar.")
        usuario, creado = Usuario.objects.get_or_create(email=email, defaults={"nombre": "Demo", "is_active": True})
        if creado:
            usuario.set_password("demo12345-demo")
            usuario.save()
        hogar = crear_hogar(usuario=usuario, nombre="Casa demo")
        cuenta = Cuenta.objects.create(hogar=hogar, nombre="Cuenta común")
        categorias = {c.nombre: c for c in hogar.categorias.all()}
        comercios = [(Comercio.objects.get_or_create(hogar=hogar, nombre=n)[0], cat, r) for n, cat, r in COMERCIOS]

        hoy = date.today()
        nuevos = []
        for _ in range(movimientos):
            comercio, cat, (minimo, maximo) = random.choice(comercios)
            importe = Decimal(random.uniform(minimo, maximo)).quantize(Decimal("0.01"))
            nuevos.append(
                Movimiento(
                    hogar=hogar,
                    cuenta=cuenta,
                    fecha=hoy - timedelta(days=random.randint(0, 540)),
                    importe=importe,
                    concepto=comercio.nombre.upper(),
                    comercio=comercio,
                    categoria=categorias.get(cat),
                    creado_por=usuario,
                )
            )
        for mes in range(18):  # nóminas
            # restando meses de verdad: con "30 días por mes", desde el 1 de marzo saldrían enero y dos diciembres
            anio, indice = divmod(hoy.year * 12 + hoy.month - 1 - mes, 12)
            dia = date(anio, indice + 1, 28)
            if dia > hoy:  # la de este mes, solo si ya ha llegado el 28
                continue
            nuevos.append(
                Movimiento(
                    hogar=hogar,
                    cuenta=cuenta,
                    fecha=dia,
                    importe=Decimal("2150.00"),
                    concepto="NOMINA",
                    categoria=categorias["Nómina"],
                    creado_por=usuario,
                )
            )
        Movimiento.objects.bulk_create(nuevos, batch_size=1000)
        Presupuesto.objects.create(
            hogar=hogar, categoria=categorias["Supermercado"], mes=hoy.replace(day=1), importe=Decimal("400")
        )
        self.stdout.write(self.style.SUCCESS(f"Hogar {hogar.pk} con {len(nuevos)} movimientos para {email}"))
