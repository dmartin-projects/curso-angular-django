# 15 · Signals

> **Objetivo:** dominar los *signals*: cómo funcionan, los de *model*, M2M, *request*, *authentication* y *management*; cómo crear *custom signals*; cómo combinarlos con *transactions*; y, sobre todo, **cuándo no usarlos**.
>
> **Documentación oficial:** [Signals](https://docs.djangoproject.com/en/6.1/topics/signals/) · [Built-in signals](https://docs.djangoproject.com/en/6.1/ref/signals/) · [Authentication signals](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#module-django.contrib.auth.signals)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas los módulos 06 y 09: el resto de este módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Cuando se guarda un libro hay que hacer "cosas de alrededor": recalcular su columna de búsqueda (módulo 11), borrar su entrada de la *cache* y apuntarlo en la auditoría. Y cuando se da de alta un usuario, crear su perfil de socio. La forma directa es llamar a todo desde donde se guarda:

```python
libro.save()
actualizar_busqueda(libro)      # ¿y en el admin? ¿y en la API? ¿y en el comando de importación?
invalidar_cache(libro)
auditar(libro)
```

1. **Hay muchos sitios que guardan.** La *view*, la API, el admin, un *management command*, el `shell`. Basta con que uno se olvide de llamar a `actualizar_busqueda()` para que el buscador mienta.
2. **Hay *models* que no son tuyos.** `User` lo crean `createsuperuser`, el admin y librerías de terceros: no puedes añadir llamadas en su código.
3. **Las *apps* se acoplan.** Si `prestamos.devolver()` llama a `notificaciones.avisar()` y a `estadisticas.sumar()`, `prestamos` tiene que conocer (e importar) todas las *apps* que se interesan por una devolución.

Los ***signals*** resuelven los tres con el *pattern* ***observer***: el que guarda (el ***sender***) solo avisa de que algo ha pasado, y los interesados (los ***receivers***) reaccionan, sin que el *sender* sepa quiénes son. Pero tienen un precio, y la mitad de este módulo es saber **cuándo no usarlos**.

### La idea en una imagen: aviso desacoplado, ejecución síncrona

![El sender avisa con post_save; los receivers se ejecutan dentro del save() y de la transaction](img/15-signal-observer.svg)

- Un *signal* es un **aviso con nombre** (`post_save`, `user_logged_in`, o uno tuyo como `prestamo_devuelto`). Los *receivers* se conectan con `@receiver(...)` en un módulo que importas desde **`AppConfig.ready()`**.
- **Son síncronos.** `save()` llama a cada *receiver*, uno detrás de otro, **antes de devolverte el control**. Si un *receiver* tarda, `save()` tarda; si lanza una *exception*, `save()` falla.
- **Van dentro de tu *transaction*.** Un `ROLLBACK` deshace lo que hicieron en la base de datos, pero no un email ya enviado. Por eso los efectos externos van en **`transaction.on_commit()`** (módulo 09).
- **No los emite todo.** `update()`, `bulk_create()` o el SQL directo no pasan por `save()`, así que se saltan los *receivers*:

![Qué operaciones emiten signals y cuáles no](img/15-que-emite.svg)

Piénsalo como el **timbre de una casa**: quien llama no sabe quién está dentro ni cuántos irán a abrir (desacoplado). Pero no puede irse hasta que alguien abre (síncrono). Y si entra por la ventana (`update()`), el timbre no suena.

| | *Signal* | *Service function* | `save()` / `clean()` del *model* |
|---|---|---|---|
| Se ve al leer el código | No: está en otro archivo | **Sí**: los pasos, uno detrás de otro | Sí, en el *model* |
| Se ejecuta con `update()` / `bulk_create()` | No | Si el servicio lo hace | No |
| Acopla las *apps* | **No**: el *sender* no conoce a los *receivers* | Sí: el servicio importa lo que llama | — |
| Para | Efectos secundarios, *models* ajenos, desacoplar *apps* | La lógica principal de un caso de uso ("prestar") | Reglas del propio *model* (normalizar un campo) |

### Pruébalo: el orden real de las cosas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/15-signals/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `signals.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/15-signals && cd ~/cursos/labs/15-signals
# crea signals.py con el código de abajo
uv run --with "django==6.1.*" python signals.py
```

```python
# signals.py — Django en un solo archivo, SQLite en memoria
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["__main__.Biblio"])
django.setup()
from django.db import connection, models, transaction
from django.db.models.signals import post_save
from django.dispatch import Signal, receiver

class Libro(models.Model):
    titulo = models.CharField(max_length=100)

@receiver(post_save, sender=Libro, dispatch_uid="libro_guardado")
def al_guardar(sender, instance, created, **kwargs):           # el receptor
    print(f"   post_save: {instance.titulo!r} created={created}")
    transaction.on_commit(lambda: print(f"   on_commit: avisar de {instance.titulo!r}"))

prestamo_devuelto = Signal()                                    # un signal propio

@receiver(prestamo_devuelto)
def notificar(sender, prestamo_id, **kwargs):                   # "app notificaciones"
    print(f"   notificaciones: préstamo {prestamo_id} devuelto")

@receiver(prestamo_devuelto)
def estadisticas(sender, prestamo_id, **kwargs):                # "app estadisticas"
    print(f"   estadísticas: +1 devolución")

with connection.schema_editor() as editor:
    editor.create_model(Libro)

print("1) create() dentro de un atomic:")
with transaction.atomic():
    libro = Libro.objects.create(titulo="Dune")
    print("   …la transacción sigue abierta")
print("2) save() sin atomic (autocommit):")
libro.titulo = "Dune (2026)"
libro.save()
print("3) update() y bulk_create():")
Libro.objects.filter(pk=libro.pk).update(titulo="Dune")
Libro.objects.bulk_create([Libro(titulo="Hyperion")])
print("   (nada)")
print("4) signal propio:")
prestamo_devuelto.send(sender=None, prestamo_id=7)
```

```text
1) create() dentro de un atomic:
   post_save: 'Dune' created=True
   …la transacción sigue abierta
   on_commit: avisar de 'Dune'
2) save() sin atomic (autocommit):
   post_save: 'Dune (2026)' created=False
   on_commit: avisar de 'Dune (2026)'
3) update() y bulk_create():
   (nada)
4) signal propio:
   notificaciones: préstamo 7 devuelto
   estadísticas: +1 devolución
```

Lo que tienes que ver:

- **`post_save` sale antes que "la transacción sigue abierta"**: el *receiver* se ejecuta dentro de `create()`. El `on_commit` espera al final del `atomic`; sin `atomic` (*autocommit*), el `COMMIT` es inmediato y el `on_commit` también.
- **`update()` y `bulk_create()` no avisan a nadie.** Si la búsqueda dependiera de este *receiver*, esos libros quedarían sin indexar.
- **`send()` llama a los dos *receivers*** y el que envía no sabe que existen: así se desacoplan las *apps*.
- Juega con ello: añade `raise ValueError("receptor roto")` al final de `al_guardar`. El `create()` del paso 1 falla con esa *exception*, el `atomic` hace `ROLLBACK` y el `on_commit` **no** se imprime.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `@receiver(signal, sender=Model)` | Reaccionar solo a ese *model* | Sin `sender`, el *receiver* se ejecuta con **todos** los *models* |
| Importar `signals` en `AppConfig.ready()` | Conectar los *receivers* al arrancar | El *receiver* nunca se conecta, y ningún error te avisa |
| `dispatch_uid` | No conectar dos veces el mismo *receiver* | Efectos duplicados (dos emails) si el módulo se importa con dos rutas distintas |
| `**kwargs` en la firma | Que no se rompa cuando Django añada argumentos | `TypeError` al actualizar Django |
| Comprobar `raw` | No reaccionar a `loaddata` | *Fixtures* que disparan emails o crean objetos duplicados |
| `transaction.on_commit()` | Efectos externos solo si la *transaction* se confirma | Emails de cosas que hicieron `ROLLBACK`; *tasks* que no encuentran el objeto |
| `Signal()` propio | Que una *app* avise sin conocer a quien escucha | `prestamos` importa `notificaciones`, `estadisticas`… |
| `send_robust()` | Que un *receiver* roto no rompa al *sender* | Una notificación que falla tumba la devolución |

### Dónde lo verás en Gastos

- **`finanzas/signals.py`** (módulos 72, 76 y 77): `post_save`/`post_delete` de `Movimiento` emite, **dentro de `on_commit`**, el *signal* propio `movimientos_cambiados`; de ella cuelgan la comprobación de presupuestos, la invalidación de la *cache* del dashboard y el aviso por WebSocket.
- **`importaciones/services.py`** (módulo 75): la importación de extractos crea movimientos con `bulk_create()`, que **no** emite `post_save`, así que envía `movimientos_cambiados` a mano (también en `on_commit`). Es la tabla de arriba aplicada.
- **`notificaciones/receivers.py`** (módulos 73-78): la *app* `notificaciones` escucha *signals* de las demás (`importacion_terminada`, `presupuesto_superado`, `informe_generado`…) sin que ellas sepan que existe. Es el desacoplamiento de §6.
- **`hogares/signals.py`** + **`finanzas/signals.py`**: `hogares` emite `hogar_creado` y `finanzas` crea las categorías por defecto. `hogares` no importa nada de `finanzas`.
- En la biblioteca de prácticas: el perfil de socio automático (`usuarios/signals.py`) y la columna de búsqueda (`catalogo/signals.py`) del ejercicio.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Entrevista: "¿Los <i>signals</i> de Django son síncronos o asíncronos?"</summary>

Síncronos: los *receivers* se ejecutan en el mismo hilo, dentro de la llamada que los emite (`save()`) y dentro de su *transaction*. No son una *queue*. Para trabajo lento, el *receiver* encola una *task* con `on_commit` (módulo 26). Desde Django 5.0 existen `asend()` y *receivers* `async`, pero siguen ejecutándose "en el momento", no en segundo plano.
</details>

<details>
<summary>2. Un script de importación crea 10.000 libros con <code>bulk_create()</code> y ninguno aparece en el buscador. ¿Por qué?</summary>

La columna de búsqueda se actualizaba en un *receiver* de `post_save`, y `bulk_create()` no emite `post_save`. Hay que recalcularla explícitamente después (un `update()` en lote) o llevar esa lógica a un servicio que la importación también use.
</details>

<details>
<summary>3. ¿Pondrías el cálculo de la fecha límite del préstamo en un <code>pre_save</code>?</summary>

No. Es la regla central del caso de uso "prestar": quien lea `prestar()` debe verla ahí. Además, en un *receiver* se la saltarían `bulk_create()` y `update()`. Los *signals* son para efectos secundarios, no para la lógica principal (§7).
</details>

<details>
<summary>4. En un <i>receiver</i> de <code>post_save</code> haces <code>instance.save()</code> para guardar un campo calculado. ¿Qué pasa?</summary>

Un bucle infinito: ese `save()` emite otro `post_save`, que vuelve a llamar al *receiver*… Usa `Model.objects.filter(pk=instance.pk).update(campo=…)`, que no emite *signals*, o calcula el campo en `pre_save` (antes de que se guarde).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué es un *signal* (§1), conectar *receivers* (§2), los de *model* y qué no los emite (§3), *signals* y *transactions* (§4), otros *signals* de Django (§5), *custom signals* (§6), cuándo no usarlos (§7) y cómo testearlos (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué es un *signal*

Una implementación del *pattern* ***observer***: un emisor (*sender*) avisa de que algo ha ocurrido y los receptores (*receivers*) suscritos reaccionan, **sin que el *sender* sepa quiénes son**.

```
Libro.save()  ──emite──▶  post_save(sender=Libro, instance=libro, created=True)
                                │
              ┌─────────────────┼──────────────────┐
              ▼                 ▼                  ▼
     invalidar_cache()   actualizar_busqueda()   auditar()
```

- Los *signals* son **síncronos**: los *receivers* se ejecutan uno tras otro, **dentro** de la misma *request* y *transaction* que el `save()`. Si un *receiver* tarda 2 segundos, el `save()` tarda 2 segundos. Si lanza una *exception*, el `save()` falla.
- No son una *message queue*. Para trabajo lento, el *receiver* **encola una *task*** (módulo 26).

---

## 2. Conectar un *receiver*

```python
# catalogo/signals.py
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Libro


@receiver(post_save, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
def actualizar_busqueda(sender, instance, created, raw, **kwargs):
    if raw:            # carga desde fixtures (loaddata): no hacer nada
        return
    ...
```

```python
# catalogo/apps.py
class CatalogoConfig(AppConfig):
    name = "catalogo"

    def ready(self):
        from . import signals  # noqa: F401  ← importar el módulo conecta los receptores
```

- **Firma**: siempre `sender` + `**kwargs` (Django puede añadir argumentos en el futuro).
- **`sender=Libro`**: sin él, el *receiver* se ejecuta para **todos** los *models*.
- **`dispatch_uid`**: evita conectar el mismo *receiver* dos veces si el módulo se importa con dos rutas distintas (`catalogo.signals` y `biblioteca.catalogo.signals`, típico en tests o con un `sys.path` mal puesto): Python lo ejecuta dos veces y `@receiver` conectaría dos funciones distintas.
- **Dónde conectarlas**: en `ready()`. Si los defines en `models.py`, funcionan, pero mezclas responsabilidades y es fácil crear *circular imports*.

Sin *decorator*:

```python
post_save.connect(actualizar_busqueda, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
post_save.disconnect(actualizar_busqueda, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
```

---

## 3. *Model signals*

| Signal | Cuándo | Argumentos útiles |
|---|---|---|
| `pre_init` / `post_init` | Al instanciar un *model* (también al leer de la BD) | `instance` — ⚠️ se dispara MUCHAS veces |
| `pre_save` / `post_save` | Antes / después de `save()` | `instance`, `created` (solo post), `raw`, `update_fields` |
| `pre_delete` / `post_delete` | Antes / después de borrar cada objeto | `instance`, `origin` |
| `m2m_changed` | Cambios en un `ManyToManyField` | `action`, `instance`, `model`, `pk_set`, `reverse`, `raw` (6.1) |
| `class_prepared` | Al definir una clase de *model* | Casi nunca |

### Lo que **no** emite *signals*

| Operación | `pre/post_save` | `pre/post_delete` |
|---|---|---|
| `obj.save()`, `Model.objects.create()` | ✅ | |
| `QuerySet.update()` | ❌ | |
| `bulk_create()` / `bulk_update()` | ❌ | |
| `libro.autores.add()/remove()/clear()/set()` | `m2m_changed` ✅ | |
| `Autoria.objects.create()` (el *through model* directamente) | ❌ (ni `m2m_changed`) | |
| `obj.delete()`, `QuerySet.delete()` | | ✅ (por cada objeto) |
| Borrado en cascada con `CASCADE` | | ✅ |
| Borrado con `DB_CASCADE` (6.1) | | ❌ (lo hace la base de datos) |
| `loaddata` | ✅ con `raw=True` | |
| SQL directo | ❌ | ❌ |

> Esta tabla es **la razón principal** para desconfiar de los *signals* en lógica crítica: cualquiera que haga un `update()` o un `bulk_create()` se las salta sin saberlo.

### `pre_save`: detectar qué ha cambiado

```python
@receiver(pre_save, sender=Ejemplar, dispatch_uid="ejemplar_cambio_estado")
def detectar_cambio_estado(sender, instance, **kwargs):
    if instance.pk is None:
        instance._estado_anterior = None
        return
    instance._estado_anterior = (
        sender.objects.filter(pk=instance.pk).values_list("estado", flat=True).first()
    )

@receiver(post_save, sender=Ejemplar, dispatch_uid="ejemplar_notificar_disponible")
def notificar_disponible(sender, instance, created, **kwargs):
    if (instance._estado_anterior == Ejemplar.Estado.PRESTADO
            and instance.estado == Ejemplar.Estado.DISPONIBLE):
        transaction.on_commit(lambda: avisar_lista_espera.delay(instance.libro_id))
```

### `m2m_changed`

```python
@receiver(m2m_changed, sender=Libro.generos.through, dispatch_uid="libro_generos_cambiados")
def generos_cambiados(sender, instance, action, reverse, pk_set, **kwargs):
    # action: "pre_add", "post_add", "pre_remove", "post_remove", "pre_clear", "post_clear"
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    if reverse:  # genero.libros.add(libro): instance es el Genero y pk_set, los libros
        for libro_id in pk_set or []:  # en post_clear, pk_set es None
            cache.delete(f"generos_libro_{libro_id}")
    else:  # libro.generos.add(genero): instance es el Libro
        cache.delete(f"generos_libro_{instance.pk}")
```

`sender` es la **tabla intermedia** (*through model*: `Libro.generos.through`), no `Libro`. Y el *signal* llega desde **los dos lados** de la relación: con `reverse=True`, `instance` es el otro *model* y `pk_set` trae los libros. En `post_clear`, `pk_set` es `None` (Django no sabe qué había); si desde el lado `reverse` necesitas los ids, léelos en `pre_clear`.

### `post_delete`: borrar archivos huérfanos

```python
@receiver(post_delete, sender=Libro, dispatch_uid="libro_borrar_portada")
def borrar_portada(sender, instance, **kwargs):
    if instance.portada:
        transaction.on_commit(lambda: instance.portada.delete(save=False))
```

---

## 4. *Signals* y *transactions*

`post_save` se ejecuta **antes del `COMMIT`**. Si haces algo "externo" en un *receiver* (email, *task* de Celery, notificación por WebSocket, llamada a una API) y luego la *transaction* falla, ese efecto ya ha ocurrido sobre algo que no existe. Y aunque no falle: `.delay()` encola una *task* de Celery (módulo 26), el *worker* es otro proceso con otra conexión y, hasta el `COMMIT`, no ve la fila (módulo 09).

```python
# ❌
@receiver(post_save, sender=Prestamo)
def enviar_confirmacion(sender, instance, created, **kwargs):
    if created:
        enviar_email_confirmacion.delay(instance.pk)   # el worker puede no encontrar el préstamo

# ✅
@receiver(post_save, sender=Prestamo, dispatch_uid="prestamo_confirmacion")
def enviar_confirmacion(sender, instance, created, **kwargs):
    if created:
        transaction.on_commit(lambda: enviar_email_confirmacion.delay(instance.pk))
```

> Regla: **todo efecto fuera de la base de datos en un *receiver* va dentro de `transaction.on_commit`.**

---

## 5. Otros *signals* incluidos (*built-in*)

| Módulo | Signal | Uso típico |
|---|---|---|
| `django.core.signals` | `request_started`, `request_finished` | *Metrics*, limpiar recursos por *request* |
| | `got_request_exception` | Enviar el error a un sistema de *monitoring* |
| `django.contrib.auth.signals` | `user_logged_in`, `user_logged_out`, `user_login_failed` | Auditoría de accesos, alertas de intentos fallidos |
| `django.db.models.signals` | `pre_migrate`, `post_migrate` | Crear datos tras migrar (así crea Django los *permissions*) |
| `django.test.signals` | `setting_changed` | Limpiar *caches* cuando un test cambia un *setting* |
| `django.db.backends.signals` | `connection_created` | Configurar cada conexión nueva |

```python
from django.contrib.auth.signals import user_login_failed

@receiver(user_login_failed, dispatch_uid="login_fallido")
def registrar_fallo(sender, credentials, request, **kwargs):
    logger.warning("Login fallido para %s desde %s",
                   credentials.get("username"), request.META.get("REMOTE_ADDR") if request else "?")
```

---

## 6. *Custom signals*

Útiles para **desacoplar *apps*** (*decoupling*): `prestamos` avisa de que un préstamo ha vencido y otras *apps* (notificaciones, estadísticas) reaccionan sin que `prestamos` las conozca.

```python
# prestamos/signals.py
from django.dispatch import Signal

prestamo_vencido = Signal()      # documenta los argumentos: prestamo, dias_retraso
prestamo_devuelto = Signal()
```

```python
# prestamos/services.py
from .signals import prestamo_devuelto

@transaction.atomic
def devolver(prestamo):
    prestamo.estado = Prestamo.Estado.DEVUELTO
    prestamo.fecha_devolucion = timezone.now()
    prestamo.save(update_fields=["estado", "fecha_devolucion"])
    prestamo_devuelto.send(sender=Prestamo, prestamo=prestamo)
```

```python
# notificaciones/receptores.py   (otra app)
@receiver(prestamo_devuelto, dispatch_uid="notif_devolucion")
def avisar_devolucion(sender, prestamo, **kwargs):
    transaction.on_commit(lambda: notificar_lista_espera.delay(prestamo.ejemplar.libro_id))
```

La convención de nombres: el `signals.py` de la *app* que emite define los `Signal()` (aquí, `prestamos/signals.py`); los *receivers* de otra *app* van en su `receptores.py`. En `catalogo` y `usuarios`, que solo escuchan *signals* de Django, el archivo de *receivers* se llama `signals.py` por costumbre.

- `send()` propaga las *exceptions* de los *receivers*. `send_robust()` las captura y devuelve `[(receptor, respuesta_o_excepción)]`: úsalo cuando un *receiver* que falla no deba romper al *sender*.
- Desde Django 5.0 hay `asend()` / `asend_robust()` y los *receivers* pueden ser `async def`.

---

## 7. Cuándo **no** usar *signals*

La documentación oficial lo advierte: los *signals* hacen el código **más difícil de seguir** (lees `prestamo.save()` y no ves que eso envía un email, recalcula estadísticas y escribe en otra tabla).

| Situación | En vez de un *signal* |
|---|---|
| La lógica pertenece al propio *model* (normalizar un campo) | `save()` o `clean()` del *model* |
| Un caso de uso (*use case*) que coordina varios pasos ("prestar", "devolver") | Una ***service function*** que hace los pasos explícitamente |
| Algo que debe ocurrir sí o sí, también en `update()`/`bulk_create()` | Una *constraint*, un `GeneratedField`, un *trigger* de BD o hacerlo en el *service* |
| Trabajo lento | El *service* encola una *task* (con `on_commit`) |

**Cuándo sí son la herramienta correcta:**

- **Reaccionar a *models* que no controlas**: el `User` de terceros, `user_logged_in`, *models* de librerías.
- **Desacoplar *apps***: la *app* emisora no debe conocer a las receptoras (*custom signals*).
- **Efectos transversales y secundarios** (*side effects*): invalidar la *cache*, auditoría, mantener *indexes* de búsqueda, borrar archivos huérfanos.
- **Crear objetos asociados** que siempre deben existir (el perfil de un usuario).

> 💡 Con tu experiencia en hexagonal/CQRS: piensa en los *custom signals* como ***domain events* síncronos e *in-process***. Válidas para efectos secundarios; nunca para la lógica principal del caso de uso.

---

## 8. Testear *signals*

```python
def test_perfil_creado_al_crear_usuario(db):
    usuario = Usuario.objects.create_user(email="a@a.com", password="x")
    assert PerfilSocio.objects.filter(usuario=usuario).exists()

def test_signal_propia_se_emite(db, prestamo):
    recibidos = []
    prestamo_devuelto.connect(                       # un receiver de prueba, solo en este test
        lambda sender, prestamo, **kw: recibidos.append(prestamo.pk), weak=False, dispatch_uid="t"
    )
    try:
        devolver(prestamo)
    finally:
        prestamo_devuelto.disconnect(dispatch_uid="t")
    assert recibidos == [prestamo.pk]
```

`weak=False`: los *signals* guardan *weak references* a los *receivers*, y una `lambda` que nadie más referencia se perdería al instante.

> ⚠️ `mock.patch("notificaciones.receptores.avisar_devolucion")` **no** sirve para saber si el *receiver* se ejecutó: `@receiver` guardó en el *signal* una referencia a la función original al importar el módulo, y parchear el nombre en el módulo no cambia lo que el *signal* llama. Para comprobar que el *signal* se emite, conecta un *receiver* de prueba como arriba. Para aislar lo que hace un *receiver* (enviar un email, encolar una *task*), parchea lo que **él** llama.

Desactivar un *signal* en un test concreto:

```python
post_save.disconnect(actualizar_busqueda, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
try:
    ...
finally:
    post_save.connect(actualizar_busqueda, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
```

> Si en los tests necesitas desconectar *signals* a menudo, es una señal de que esa lógica debería estar en un *service* explícito.

---

## ❌ Errores típicos

- *Receiver* sin `sender`: se ejecuta para todos los *models*.
- Olvidar importar `signals` en `ready()`: el *receiver* nunca se conecta (y no hay error).
- Llamar a `instance.save()` dentro de su propio `post_save`: bucle infinito (usa `QuerySet.update()`; o guarda con `save(update_fields=["campo"])` y empieza el *receiver* con `if update_fields and "campo" in update_fields: return`).
- Efectos externos sin `on_commit`.
- Lógica de negocio crítica en *signals* que luego se salta con `update()`/`bulk_create()`.
- *Receivers* lentos que ralentizan cada `save()`.

---

## 🏋️ Ejercicio

1. Crea el *signal* que genera `PerfilSocio` al crear un usuario (con número de socio `S-000001` correlativo).
   - **1b.** Con el perfil garantizado, haz que `prestar()` rechace el préstamo si el socio ya tiene `max_prestamos` activos (`LimitePrestamosAlcanzado`).
2. Implementa la actualización de la columna de *full-text search* del módulo 11 con `post_save` sobre `Libro` **y** `m2m_changed` sobre los autores.
3. Crea los *custom signals* `prestamo_devuelto` y `prestamo_vencido`, emítelos desde los *services* y conecta un *receiver* en una *app* nueva `notificaciones` que, de momento, haga `logger.info`.
4. Escribe en un comentario por qué el cálculo de la fecha límite del préstamo **no** debe ir en un *signal*.

<details>
<summary>Solución</summary>

**1.**

```python
# usuarios/signals.py
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import PerfilSocio


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="crear_perfil_socio")
def crear_perfil(sender, instance, created, raw, **kwargs):
    if not created or raw:
        return
    # el número sale del pk: único y sin carreras (dos altas simultáneas nunca comparten pk)
    PerfilSocio.objects.create(usuario=instance, numero=f"S-{instance.pk:06d}")
```

```python
# usuarios/apps.py
from django.apps import AppConfig


class UsuariosConfig(AppConfig):
    name = "usuarios"

    def ready(self):
        from . import signals  # noqa: F401  ← importar el módulo conecta los receptores
```

¿Por qué el número sale del `pk` y no de "el último más uno"? Porque `ultimo + 1` tiene una ***race condition***: dos altas simultáneas leen el mismo último número y la segunda falla con `IntegrityError` (`numero` es `unique`). El `pk` lo asigna la *sequence* de PostgreSQL, que nunca repite. El precio: si se borra un usuario, su número no se reutiliza (y en un carné de socio eso es justo lo deseable).

**1b.** Con el perfil garantizado para cada usuario, `prestar()` ya puede aplicar **la regla que el perfil define**: `max_prestamos`. Va en el *service* (no en un *signal* `pre_save` de `Prestamo`: el comentario del ejercicio 4 explica por qué):

```python
# prestamos/services.py
from usuarios.models import PerfilSocio, Usuario


class LimitePrestamosAlcanzado(Exception):
    pass


@transaction.atomic
def prestar(ejemplar_id: int, socio) -> Prestamo:
    # módulo 15: el perfil, bloqueado; dos préstamos a la vez del mismo socio no pasan los dos el límite
    perfil = PerfilSocio.objects.select_for_update().get(usuario=socio)
    if Prestamo.objects.activos().filter(socio=socio).count() >= perfil.max_prestamos:
        raise LimitePrestamosAlcanzado(
            f"Ya tienes {perfil.max_prestamos} préstamos activos, el máximo."
        )
    ejemplar = Ejemplar.objects.select_for_update().get(pk=ejemplar_id)
    ...  # el resto, como en el módulo 09
```

`select_for_update()` sobre el **perfil** es el *lock* por socio: sin él, dos `prestar()` simultáneos del mismo socio contarían los dos "2 activos" y los dos pasarían, dejando 4 con un máximo de 3. El del ejemplar (módulo 09) no basta, porque son ejemplares distintos.

> 🔎 Por eso los tests del módulo 12 preparan el perfil con `PerfilSocio.objects.update_or_create(usuario=u, defaults={"numero": "S-000001"})` y no con `create()`: con el *signal* conectado el perfil ya existe, y un segundo `create()` fallaría con *duplicate key… usuario_id*. `update_or_create` funciona con y sin el *signal*.

**2.** El cálculo, en una función reutilizable, y los *receivers*. El vector incluye ahora los nombres de los autores, que viven en otra tabla y cambian sin pasar por `Libro.save()`. Por eso el `save()` de `Libro` del módulo 11 ya no basta, y se quita: ahora calculan el vector los *receivers*, que cubren el libro y sus autores.

```python
# catalogo/busqueda.py
from django.contrib.postgres.search import SearchVector
from django.db.models import Value

from .models import Libro


def actualizar_busqueda(libro_id: int) -> None:
    """Recalcula el vector de un libro: título (A), autores (B) y sinopsis (C)."""
    nombres = " ".join(
        Libro.autores.through.objects.filter(libro_id=libro_id).values_list(
            "autor__nombre", flat=True
        )
    )
    vector = (
        SearchVector("titulo", weight="A", config="spanish")
        + SearchVector(Value(nombres), weight="B", config="spanish")
        + SearchVector("sinopsis", weight="C", config="spanish")
    )
    # update(): no vuelve a emitir post_save (llamar a save() aquí sería un bucle infinito)
    Libro.objects.filter(pk=libro_id).update(busqueda=vector)
```

```python
# catalogo/signals.py
from django.db.models.signals import m2m_changed, post_save
from django.dispatch import receiver

from .busqueda import actualizar_busqueda
from .models import Autor, Libro


@receiver(post_save, sender=Libro, dispatch_uid="libro_actualizar_busqueda")
def libro_guardado(sender, instance, raw, **kwargs):
    if raw:  # loaddata: los datos llegan tal cual
        return
    actualizar_busqueda(instance.pk)


@receiver(m2m_changed, sender=Libro.autores.through, dispatch_uid="libro_autores_busqueda")
def autores_cambiados(sender, instance, action, reverse, pk_set, **kwargs):
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    if reverse:  # autor.libros.add(libro): instance es el Autor y pk_set, los libros
        for libro_id in pk_set or []:
            actualizar_busqueda(libro_id)
    else:
        actualizar_busqueda(instance.pk)


@receiver(post_save, sender=Autor, dispatch_uid="autor_renombrado_busqueda")
def autor_guardado(sender, instance, created, raw, **kwargs):
    if created or raw:
        return
    for libro_id in instance.libros.values_list("pk", flat=True):  # su nombre está en el vector
        actualizar_busqueda(libro_id)
```

(Y `ready()` en `catalogo/apps.py`, como en `usuarios`.)

- Los autores están en **otra tabla**: `update()` no puede usar `SearchVector("autores__nombre")` (*"Joined field references are not permitted in this query"*), así que se leen los nombres y se pasan como `Value(...)`.
- `m2m_changed` llega desde los **dos lados**: `libro.autores.add(autor)` (`reverse=False`, `instance` es el libro) y `autor.libros.add(libro)` (`reverse=True`, `instance` es el autor y `pk_set`, los libros).
- Si se renombra un autor, su nombre ya está en el vector de sus libros: otro *receiver*.
- El cálculo está en una función (`actualizar_busqueda`) y no dentro del *receiver* por la advertencia de §0: `bulk_create()` no emite `post_save`. Quien cree libros en lote (el `seed` del módulo 19) la llama a mano para cada libro.
- ⚠️ Crear una `Autoria` directamente (`Autoria.objects.create(...)`) **no** emite `m2m_changed`. Es la tabla "Lo que no emite *signals*" de §3: un *signal* cubre el camino habitual, no todos.

**3.**

```python
# prestamos/signals.py
from django.dispatch import Signal

# Argumentos: prestamo
prestamo_devuelto = Signal()
# Argumentos: prestamo, dias_retraso
prestamo_vencido = Signal()
```

```python
# prestamos/services.py (al final)
# ── Módulo 15: los servicios emiten eventos de dominio ──
from .signals import prestamo_devuelto, prestamo_vencido  # noqa: E402


@transaction.atomic
def devolver(prestamo: Prestamo) -> Prestamo:
    prestamo.estado = Prestamo.Estado.DEVUELTO
    prestamo.fecha_devolucion = timezone.now()
    prestamo.save(update_fields=["estado", "fecha_devolucion"])
    # save() y no update(): así el ejemplar envía post_save, como cualquier otro cambio
    ejemplar = prestamo.ejemplar
    ejemplar.estado = Ejemplar.Estado.DISPONIBLE
    ejemplar.save(update_fields=["estado"])
    prestamo_devuelto.send(sender=Prestamo, prestamo=prestamo)
    return prestamo


def avisar_vencidos() -> int:
    """Emite prestamo_vencido por cada préstamo activo fuera de plazo (lo lanzará Celery Beat, módulo 26)."""
    ahora = timezone.now()
    vencidos = Prestamo.objects.vencidos()
    for prestamo in vencidos:
        dias = (ahora - prestamo.fecha_limite).days
        prestamo_vencido.send(sender=Prestamo, prestamo=prestamo, dias_retraso=dias)
    return len(vencidos)


# Por qué la fecha límite NO va en una signal pre_save de Prestamo:
# - es la regla central del caso de uso "prestar": quien lea prestar() debe verla ahí, no descubrir
#   que un receptor en otro archivo la rellena;
# - una signal no se ejecuta con bulk_create() ni con update(): un préstamo creado así quedaría sin
#   fecha límite (y la columna es NOT NULL: fallaría de forma poco clara);
# - depende del contexto del caso de uso (si es una renovación, el tipo de carné…), que conoce el
#   servicio y no un pre_save.
```

La *app* `notificaciones` (`uv run python manage.py startapp notificaciones`, en `LOCAL_APPS`; sin *models* de momento, puedes borrar `models.py`, `views.py`, `admin.py` y `migrations/`):

```python
# notificaciones/receptores.py
import logging

from django.dispatch import receiver

from prestamos.signals import prestamo_devuelto, prestamo_vencido

logger = logging.getLogger(__name__)


@receiver(prestamo_devuelto, dispatch_uid="notificaciones_devolucion")
def avisar_devolucion(sender, prestamo, **kwargs):
    # más adelante: avisar a la lista de espera del libro (con on_commit + una tarea, módulo 26)
    logger.info("Préstamo %s devuelto: %s", prestamo.pk, prestamo.ejemplar.libro)


@receiver(prestamo_vencido, dispatch_uid="notificaciones_vencido")
def avisar_vencido(sender, prestamo, dias_retraso, **kwargs):
    logger.info(
        "Préstamo %s vencido hace %s días (socio %s)", prestamo.pk, dias_retraso, prestamo.socio
    )
```

```python
# notificaciones/apps.py
from django.apps import AppConfig


class NotificacionesConfig(AppConfig):
    name = "notificaciones"

    def ready(self):
        from . import receptores  # noqa: F401
```

`prestamos` no importa nada de `notificaciones`: la *dependency* va en un solo sentido. Mañana puede haber una *app* `estadisticas` que escuche los mismos *signals* sin tocar `prestamos`.

**4.** El comentario está al final de `prestamos/services.py`, arriba.

Comprobado con tests:

```python
# notificaciones/tests/test_signals.py
"""Ejercicio del módulo 15."""

import logging
from datetime import timedelta

import pytest
from django.contrib.postgres.search import SearchQuery
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Libro
from prestamos.models import Prestamo
from prestamos.services import LimitePrestamosAlcanzado, avisar_vencidos, devolver, prestar
from prestamos.signals import prestamo_devuelto
from usuarios.models import PerfilSocio, Usuario

pytestmark = pytest.mark.django_db


def test_perfil_de_socio_automatico():
    ana = Usuario.objects.create_user("ana@example.com")
    luis = Usuario.objects.create_user("luis@example.com")
    assert ana.socio.numero == f"S-{ana.pk:06d}"
    assert luis.socio.numero == f"S-{luis.pk:06d}"
    ana.nombre = "Ana"
    ana.save()  # una edición no crea otro perfil
    assert PerfilSocio.objects.count() == 2


def test_prestar_respeta_el_maximo_del_perfil():
    ana = Usuario.objects.create_user("ana@example.com")  # el signal le crea el perfil
    ana.socio.max_prestamos = 1
    ana.socio.save(update_fields=["max_prestamos"])
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    primero, segundo = (Ejemplar.objects.create(libro=libro, codigo=c) for c in ("D1", "D2"))
    prestar(primero.pk, ana)
    with pytest.raises(LimitePrestamosAlcanzado):
        prestar(segundo.pk, ana)
    segundo.refresh_from_db()
    assert segundo.estado == Ejemplar.Estado.DISPONIBLE  # no se ha tocado nada


def encontrado(texto):
    return list(
        Libro.objects.filter(busqueda=SearchQuery(texto, config="spanish")).values_list(
            "titulo", flat=True
        )
    )


def test_busqueda_se_actualiza_con_el_libro_y_sus_autores():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793", sinopsis="Arena y especia.")
    assert encontrado("especia") == ["Dune"]
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    libro.autores.add(herbert)  # m2m_changed (post_add)
    assert encontrado("herbert") == ["Dune"]
    herbert.libros.remove(libro)  # m2m_changed desde el otro lado (reverse=True)
    assert encontrado("herbert") == []
    herbert.libros.add(libro)
    herbert.nombre = "Franklin Herbert"
    herbert.save()  # renombrar al autor también recalcula sus libros
    assert encontrado("franklin") == ["Dune"]


@pytest.fixture
def prestamo():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1", estado="prestado")
    socio = Usuario.objects.create_user("ana@example.com")
    ahora = timezone.now()
    return Prestamo.objects.create(
        ejemplar=ejemplar,
        socio=socio,
        fecha_inicio=ahora - timedelta(days=25),
        fecha_limite=ahora - timedelta(days=4),
    )


def test_devolver_emite_la_signal_y_la_app_notificaciones_reacciona(prestamo, caplog):
    recibidos = []
    prestamo_devuelto.connect(
        lambda sender, prestamo, **kw: recibidos.append(prestamo.pk), weak=False, dispatch_uid="t"
    )
    try:
        with caplog.at_level(logging.INFO, logger="notificaciones"):
            devolver(prestamo)
    finally:
        prestamo_devuelto.disconnect(dispatch_uid="t")
    assert recibidos == [prestamo.pk]
    assert f"Préstamo {prestamo.pk} devuelto: Dune" in caplog.text
    prestamo.ejemplar.refresh_from_db()
    assert prestamo.ejemplar.estado == Ejemplar.Estado.DISPONIBLE


def test_avisar_vencidos(prestamo, caplog):
    with caplog.at_level(logging.INFO, logger="notificaciones"):
        assert avisar_vencidos() == 1
    assert f"Préstamo {prestamo.pk} vencido hace 4 días (socio ana@example.com)" in caplog.text
```

```text
$ uv run pytest -q
55 passed
```

- `caplog` (de pytest) captura los mensajes de `logging`: así se comprueba que el *receiver* de otra *app* se ejecutó.
- Un *receiver* de prueba conectado con `weak=False` (una `lambda` sin `weak=False` se perdería al instante: los *signals* guardan *weak references*) y desconectado en `finally`.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Los *signals* de Django son síncronos o asíncronos?
2. ¿Qué operaciones del ORM no emiten `post_save`?
3. ¿Por qué hay que usar `transaction.on_commit` en un *receiver* que encola una *task*?
4. ¿Para qué sirve `dispatch_uid`?
5. ¿Cuándo usarías un *signal* y cuándo una *service function*?
