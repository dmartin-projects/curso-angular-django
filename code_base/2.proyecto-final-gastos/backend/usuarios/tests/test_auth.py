import re

import pytest
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
A = "/api/v1/auth/"


@pytest.fixture(autouse=True)
def limpiar_cache():
    cache.clear()


def enlace_del_email() -> tuple[str, str]:
    return re.search(r"uid=(\S+)&token=(\S+)", mail.outbox[-1].body).groups()


@pytest.fixture
def registrar(django_capture_on_commit_callbacks):
    def registrar(email, **datos):
        with django_capture_on_commit_callbacks(execute=True):
            return APIClient().post(A + "registro/", {"email": email, **datos})

    return registrar


def completar(uid, token, password):
    return APIClient().post(A + "completar-registro/", {"uid": uid, "token": token, "password": password})


def entrar(email, password):
    return APIClient().post(A + "login/", {"email": email, "password": password})


def test_registro_completar_login_refresh_logout(registrar):
    r = registrar("Ana@Example.com", nombre="Ana", password="la-ignora-77")  # sin contraseña: se ignora
    assert r.status_code == 202, r.json()
    ana = Usuario.objects.get(email="ana@example.com")  # normalizado
    assert not ana.is_active and not ana.has_usable_password()
    assert entrar("ana@example.com", "la-ignora-77").status_code == 401
    assert mail.outbox[-1].subject == "Completa tu registro"
    assert "http://localhost:4200/completar-registro?uid=" in mail.outbox[-1].body
    uid, token = enlace_del_email()
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204
    assert completar(uid, token, "otra-clave-muy-larga").status_code == 400  # de un solo uso
    c = APIClient()
    r = c.post(A + "login/", {"email": "ana@example.com", "password": "una-clave-muy-larga-77"})
    assert r.status_code == 200 and "access" in r.json() and r.cookies["refresh"]["httponly"]
    c2 = APIClient()
    c2.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    assert c2.get(A + "me/").json()["email"] == "ana@example.com"
    assert c.post(A + "refresh/").status_code == 200
    assert c.post(A + "logout/").status_code == 204
    assert c.post(A + "refresh/").status_code == 401


def test_dos_registros_simultaneos_del_mismo_email(registrar, monkeypatch):
    """El segundo mira, no lo encuentra (el primero aún no ha guardado) y choca con la unique al guardar: la misma
    respuesta que un registro pendiente, no un 500 en un endpoint público."""
    registrar("luis@example.com")
    filtrar = Usuario.objects.filter
    vistas = []

    def aun_no_estaba(*args, **kwargs):  # la primera búsqueda, como si el otro registro no hubiera guardado
        vistas.append(kwargs)
        return Usuario.objects.none() if len(vistas) == 1 else filtrar(*args, **kwargs)

    monkeypatch.setattr(Usuario.objects, "filter", aun_no_estaba)
    r = registrar("luis@example.com")
    assert r.status_code == 202
    assert Usuario.objects.filter(email__iexact="luis@example.com").count() == 1
    assert [m.subject for m in mail.outbox] == ["Completa tu registro", "Completa tu registro"]


def test_registro_misma_respuesta_para_email_nuevo_pendiente_o_con_cuenta(registrar):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    nuevo = registrar("luis@example.com")
    pendiente = registrar("luis@example.com")
    con_cuenta = registrar("ana@example.com")
    assert nuevo.status_code == pendiente.status_code == con_cuenta.status_code == 202
    assert nuevo.json() == pendiente.json() == con_cuenta.json()
    assert [(m.to, m.subject) for m in mail.outbox] == [
        (["luis@example.com"], "Completa tu registro"),
        (["luis@example.com"], "Completa tu registro"),  # el mismo enlace, otra vez
        (["ana@example.com"], "Ya tienes una cuenta"),  # se lo decimos a Ana, no a quien rellena el formulario
    ]
    assert "http://localhost:4200/nueva-password?uid=" in mail.outbox[-1].body
    assert entrar("ana@example.com", "clave-segura-123").status_code == 200  # su cuenta no ha cambiado


def test_registrar_un_email_ajeno_no_da_acceso(registrar):
    # Alguien registra el email de Eva antes que ella, con una contraseña que conoce.
    registrar("eva@example.com", password="clave-del-otro-123")
    assert entrar("eva@example.com", "clave-del-otro-123").status_code == 401
    # Solo quien lee el buzón de Eva puede elegir la contraseña; y será la de Eva.
    uid, token = enlace_del_email()
    assert completar(uid, token, "clave-de-eva-456").status_code == 204
    assert entrar("eva@example.com", "clave-de-eva-456").status_code == 200
    assert entrar("eva@example.com", "clave-del-otro-123").status_code == 401


def test_completar_valida_la_password_sin_gastar_el_enlace(registrar):
    registrar("luisgarcia@example.com", nombre="Luis")
    uid, token = enlace_del_email()
    r = completar(uid, token, "luisgarcia")
    assert r.status_code == 400 and set(r.json()["errors"]) == {"password"}  # demasiado parecida al email
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204  # el enlace sigue valiendo


def test_el_enlace_de_otro_usuario_no_vale(registrar):
    registrar("luis@example.com")
    uid_luis, _ = enlace_del_email()
    registrar("eva@example.com")
    _, token_eva = enlace_del_email()
    assert completar(uid_luis, token_eva, "una-clave-muy-larga-77").status_code == 400


def test_recuperar_con_el_registro_pendiente_envia_el_de_completar(registrar, django_capture_on_commit_callbacks):
    registrar("luis@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "luis@example.com"})
    assert len(mail.outbox) == 2 and mail.outbox[-1].subject == "Completa tu registro"
    uid, token = enlace_del_email()
    datos = {"uid": uid, "token": token, "password": "una-clave-muy-larga-77"}
    assert APIClient().post(A + "recuperar-password/confirmar/", datos).status_code == 400  # no tiene qué recuperar
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204


def test_completar_no_vale_para_una_cuenta_activa(django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "ana@example.com"})
    uid, token = enlace_del_email()  # un enlace válido… de recuperar la contraseña
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 400


def test_cuenta_desactivada_no_recibe_enlaces(registrar, django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com", is_active=False)  # la desactivó soporte: nada la reactiva desde fuera
    assert registrar("ana@example.com").status_code == 202
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "ana@example.com"})
    assert mail.outbox == []


def test_cambiar_password_cierra_las_demas_sesiones_y_esta_sigue():
    from conftest import UsuarioFactory

    u = UsuarioFactory()
    otra = APIClient()  # el móvil, con su propia sesión
    assert otra.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    esta = APIClient()
    viejo = esta.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).json()["access"]
    esta.credentials(HTTP_AUTHORIZATION="Bearer " + viejo)
    r = esta.post(A + "cambiar-password/", {"actual": "clave-segura-123", "nueva": "otra-clave-larga-99"})
    assert r.status_code == 200
    assert esta.get(A + "me/").status_code == 401  # el access de antes ya no vale (CHECK_REVOKE_TOKEN)…
    esta.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    assert esta.get(A + "me/").status_code == 200  # …pero esta pestaña sigue dentro, con el nuevo
    assert esta.post(A + "refresh/").status_code == 200  # y con su cookie nueva
    assert otra.post(A + "refresh/").status_code == 401  # el móvil vuelve a entrar


def test_el_email_no_distingue_mayusculas():
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    r = APIClient().post(A + "login/", {"email": "ANA@Example.com", "password": "clave-segura-123"})
    assert r.status_code == 200 and "access" in r.json()  # get_by_natural_key del manager
    with pytest.raises(IntegrityError), transaction.atomic():  # y la BD no admite otra "Ana@…"
        Usuario.objects.create_user("Ana@Example.com", "otra-clave-larga-99")


def test_enlaces_y_contrasenas_con_el_formato_de_error(api):
    from conftest import UsuarioFactory
    from usuarios.enlaces import generar_enlace

    falso = {"uid": "MQ", "token": "falso"}
    for ruta in ("completar-registro/", "recuperar-password/confirmar/"):
        r = api.post(A + ruta, falso | {"password": "una-clave-muy-larga-77"})
        assert r.status_code == 400 and r.json()["type"] == "enlace_no_valido"
        assert r.json()["title"] == "Enlace no válido o caducado."
    enlace = generar_enlace(UsuarioFactory(), "nueva-password")
    uid, token = re.search(r"uid=(\S+)&token=(\S+)", enlace).groups()
    r = api.post(A + "recuperar-password/confirmar/", {"uid": uid, "token": token, "password": "123"})
    assert r.status_code == 400 and set(r.json()["errors"]) == {"password"}  # todos los motivos, en su campo


def test_refresh_con_una_cookie_forjada_sin_jti_es_401():
    import time

    import jwt

    # sin jti y firmado con otra clave: no hay nada que bloquear, y el serializer lo rechaza
    falso = jwt.encode({"token_type": "refresh", "exp": int(time.time()) + 60}, "una-clave-que-no-es-la-del-servidor")
    c = APIClient()
    c.cookies["refresh"] = falso
    assert c.post(A + "refresh/").status_code == 401


# transaction=True: cada hilo usa su propia conexión y solo ve lo confirmado (como dos requests reales)
@pytest.mark.django_db(transaction=True)
def test_dos_refresh_a_la_vez_con_la_misma_cookie_solo_uno_rota(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection
    from rest_framework_simplejwt.tokens import RefreshToken

    from conftest import UsuarioFactory

    u = UsuarioFactory()
    c = APIClient()
    assert c.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    cookie = c.cookies["refresh"].value

    # Ensancha la carrera: cada request espera (hasta 1 s) a que la otra también haya comprobado que la
    # cookie no está en la lista negra. Sin el bloqueo, las dos pasan y las dos rotan
    original, barrera = RefreshToken.check_blacklist, threading.Barrier(2, timeout=1)

    def comprobar_y_esperar(token):
        original(token)
        try:
            barrera.wait()
        except threading.BrokenBarrierError:
            pass  # la otra request está esperando el bloqueo: no llegará

    monkeypatch.setattr(RefreshToken, "check_blacklist", comprobar_y_esperar)

    def refrescar(_):
        cliente = APIClient()
        cliente.cookies["refresh"] = cookie
        try:
            return cliente.post(A + "refresh/").status_code
        finally:
            connection.close()  # la conexión de este hilo

    with ThreadPoolExecutor(max_workers=2) as hilos:
        assert sorted(hilos.map(refrescar, range(2))) == [200, 401]


def test_refresh_con_un_jti_que_la_bd_no_acepta_es_401():
    import time

    import jwt

    # un byte nulo en el jti: se rechaza al verificar la firma, antes de llegar a PostgreSQL (500)
    falso = jwt.encode(
        {"token_type": "refresh", "exp": int(time.time()) + 60, "jti": "a\x00b"}, "una-clave-ajena-de-mas-de-32-bytes!!"
    )
    c = APIClient()
    c.cookies["refresh"] = falso
    assert c.post(A + "refresh/").status_code == 401


def test_la_cola_no_guarda_el_enlace(django_capture_on_commit_callbacks):
    """Los argumentos de una task se quedan en la tabla de la cola: solo el id; el token lo genera la task."""
    from django.tasks.signals import task_enqueued

    from conftest import UsuarioFactory

    u, encoladas = UsuarioFactory(), []
    task_enqueued.connect(apuntar := lambda sender, task_result, **_: encoladas.append(task_result.args))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            APIClient().post(A + "recuperar-password/", {"email": u.email})
    finally:
        task_enqueued.disconnect(apuntar)
    assert encoladas == [[u.pk]]  # lo que guardaría django_tasks_db: el id, sin enlace
    assert enlace_del_email()  # y el email lleva su enlace


def test_recuperar_la_contrasena_cierra_las_sesiones(django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    u = UsuarioFactory()
    c = APIClient()
    assert c.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": u.email})
    uid, token = enlace_del_email()
    datos = {"uid": uid, "token": token, "password": "otra-clave-larga-99"}
    assert APIClient().post(A + "recuperar-password/confirmar/", datos).status_code == 204
    # quien recupera la contraseña suele creer que alguien más la tiene: la sesión de antes, fuera
    assert c.post(A + "refresh/").status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    "ruta, cuerpo",
    [
        ("completar-registro/", {"uid": [1], "token": "x", "password": "una-clave-muy-larga-77"}),
        ("recuperar-password/confirmar/", {"uid": "MQ", "token": 5, "password": ["x"]}),
        ("recuperar-password/", {"email": ["ana@example.com"]}),
    ],
)
def test_un_body_con_tipos_que_no_son_texto_es_400_y_no_500(ruta, cuerpo):
    # Con request.data.get, una lista o un número llegarían a los servicios y reventarían: un 500 en un endpoint público
    assert APIClient().post(A + ruta, cuerpo, format="json").status_code == 400


@pytest.mark.parametrize("ruta", ["/api/v1/auth/recuperar-password/confirmar/", "/api/v1/auth/completar-registro/"])
def test_los_enlaces_del_correo_tienen_limite_por_ip(api, ruta):
    # El token no se adivina, pero sin límite cada intento cuesta un hash de contraseña (y llena el log)
    from django.core.cache import cache

    cache.clear()
    codigos = [
        api.post(ruta, {"uid": "x", "token": "y", "password": "otra-clave-larga"}).status_code for _ in range(11)
    ]
    assert codigos[:10] == [400] * 10 and codigos[10] == 429


@pytest.fixture
def con_sesion():
    """Un navegador con la cookie del refresh."""
    from conftest import UsuarioFactory

    UsuarioFactory(email="eva@example.com")
    c = APIClient()
    assert c.post(A + "login/", {"email": "eva@example.com", "password": "clave-segura-123"}).status_code == 200
    return c


@pytest.mark.parametrize("cabeceras", [{"HTTP_ORIGIN": "http://testserver"}, {"HTTP_REFERER": "http://testserver/x"}])
def test_refresh_y_logout_desde_la_web_de_gastos(con_sesion, cabeceras):
    assert con_sesion.post(A + "refresh/", **cabeceras).status_code == 200
    assert con_sesion.post(A + "logout/", **cabeceras).status_code == 204


@pytest.mark.parametrize(
    "cabeceras",
    [
        {"HTTP_ORIGIN": "https://www.tudominio.com"},  # otro subdominio: el mismo *site*, la cookie viaja
        {"HTTP_ORIGIN": "null"},  # un iframe con sandbox, un documento sin origen
        {"HTTP_REFERER": "https://www.tudominio.com/tienda"},  # sin Origin, el Referer
        {"HTTP_ORIGIN": "https://www.tudominio.com", "HTTP_REFERER": "http://testserver/x"},  # manda Origin
    ],
)
def test_refresh_y_logout_desde_otra_pagina_son_403_y_la_sesion_sigue(con_sesion, cabeceras):
    assert con_sesion.post(A + "refresh/", **cabeceras).status_code == 403
    assert con_sesion.post(A + "logout/", **cabeceras).status_code == 403
    assert con_sesion.post(A + "refresh/").status_code == 200  # contraprueba: ni rotó ni cerró la sesión
