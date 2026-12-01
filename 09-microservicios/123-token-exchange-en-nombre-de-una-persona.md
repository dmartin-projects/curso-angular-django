# 123 · Microservicios (VI): en nombre de una persona, *token exchange* (RFC 8693)

> **Parte 9 · Microservicios.** Se lee después del 122. El §0 del 118 es el mapa de la Parte; este módulo desarrolla la fila que quedaba, Django → estadísticas **por una persona** (*on-behalf-of*), y la última parte de "Autenticación entre servicios": las tres opciones cuando un servicio llama en nombre de alguien. El 119 dejó el informe del día 1 como ***trusted subsystem*** (Django en su propio nombre, sin persona) y la vista previa **sin** la sección de estadísticas, a la espera de este módulo.
>
> **Objetivo:** que la vista previa del informe lleve la sección de estadísticas pedida **en nombre de la persona que la mira**, y que estadísticas decida con **esa** persona, no con Django. Django cambia el *token* con el que la persona le ha llamado —el JWT (*JSON Web Token*) de la SPA (*single-page application*) y, con el ejercicio 3, también el `gst_at_` de una aplicación— por uno nuevo para estadísticas, con `sub` = la persona y `act` = `gastos-backend`: el ***token exchange*** de RFC 8693, que en las entrevistas se llama ***on-behalf-of*** (OBO). El *authorization server* del 90 aprende el *grant* (ni django-oauth-toolkit ni oauthlib lo traen), valida el `subject_token` con la **misma** autenticación que la API (sesión no cerrada, 92b), aplica una **política** del dominio de `oauth` denegada por defecto (qué cliente puede actuar por una persona, para qué servicio y con qué *scopes*, siempre iguales o menos) y **audita** cada decisión. El *token* emitido es un JWT de RFC 9068 de 5 minutos como mucho, que no vive más que el de partida y lleva el `sid` de la sesión: cerrarla lo corta en estadísticas en cuanto le llega el evento de `gastos.sesiones`. Estadísticas acepta las dos identidades de Django en el mismo *endpoint*: el *trusted subsystem* del 119 y la persona con su actor, con la pertenencia al hogar de siempre (404), solo el actor de **fuera** para decidir y la cadena de `act` en la auditoría. Y la regla de las colas: **nunca un *bearer token* de persona en un mensaje**.
>
> **El código de referencia** está en los *commits* `123` (`504d746`) y `123 ejercicios` (`86b8a28`) del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Los *diffs* se generan sobre ese repo, que también tiene las Partes 7 y 8 y los ejercicios de los módulos anteriores: si no hiciste alguno de esos ejercicios, alguna línea de contexto no estará en tu archivo: el *device code* del ejercicio 3 del 90 en `OAUTH2_GRANT_TYPES_SUPPORTED`; del ejercicio 1 del 119, `introspection_endpoint` en el *discovery* y, en el *router* interno de estadísticas, el *endpoint* de purgar una proyección con `servicio_con_introspeccion`, `ProyeccionBorrada` y `Servicio` (sin ese ejercicio, tras el *diff* del §7.5 el *router* ya no importa nada de `servicio_actual` ni `Servicio`: borra esas líneas); del ejercicio 2 del 119, `jwks`, `guardar_jwks` y `cambiar_claves_de_cliente` en el repositorio de clientes, su *fake* y el *container* de `oauth`; y `OAUTH_CLIENT_CERT_SECRETO` del ejercicio 1 del 120 en `base.py`. Lo que añades son las líneas con `+`.
>
> **Módulos que se aplican:** 35 (el JWT de la SPA: *access* en memoria, *refresh* en *cookie* `HttpOnly`), 85 (estadísticas valida en local el JWT de la SPA), 86 (`anonimizar`, el despliegue), 90 (el *authorization server*, los `gst_at_` opacos guardados por su *hash*, `gastos-cli`, la revocación), 92b (las sesiones: `JWTConSesion`, `sesiones_cerradas` y el *topic* `gastos.sesiones`), 118 (la vista previa síncrona), 119 (`private_key_jwt`, los JWT de RFC 9068, `TokensDeServicioOAuth`, `EstadisticasPorHttp`, el *endpoint* interno y su *trusted subsystem*), 120 (mTLS, *mutual TLS*, del *endpoint* interno) y 122 (`datos_del_mes`, compartido con los encargos de la cola).
>
> **Documentación oficial:** [RFC 8693: *OAuth 2.0 Token Exchange*](https://www.rfc-editor.org/rfc/rfc8693) (§1.1 delegación y suplantación, §2 la petición y la respuesta, §3 tipos de *token*, §4.1 `act`, §4.4 `may_act`) · [RFC 9068: *JWT Profile for OAuth 2.0 Access Tokens*](https://www.rfc-editor.org/rfc/rfc9068) · [RFC 8707: *Resource Indicators*](https://www.rfc-editor.org/rfc/rfc8707) · [RFC 6749 §5.2: errores del *token endpoint*](https://www.rfc-editor.org/rfc/rfc6749#section-5.2) · [RFC 8414: *Authorization Server Metadata*](https://www.rfc-editor.org/rfc/rfc8414) (`grant_types_supported`) · [RFC 7662: *Token Introspection*](https://www.rfc-editor.org/rfc/rfc7662) · [RFC 10017 (BCP 212): *OAuth 2.0 for Browser-Based Applications*](https://www.rfc-editor.org/rfc/rfc10017) · [IANA: *OAuth URI* (los tipos de *token*)](https://www.iana.org/assignments/oauth-parameters/oauth-parameters.xhtml#uri) · [oauthlib: *grant types*](https://oauthlib.readthedocs.io/en/latest/oauth2/grants/grants.html) · [django-oauth-toolkit: ajustes (`OAUTH2_SERVER_CLASS`)](https://django-oauth-toolkit.readthedocs.io/en/latest/settings.html) · [Microsoft Entra: *On-Behalf-Of flow*](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-on-behalf-of-flow) · [Keycloak: *Token exchange*](https://www.keycloak.org/securing-apps/token-exchange) · [OWASP: *Authorization Cheat Sheet*](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son unos quince minutos, y cubren una pregunta que sale en casi todas las entrevistas de microservicios: **"service A calls service B on behalf of a user: how do you propagate the identity?"**. Las tres respuestas posibles (reenviar el *token*, *trusted subsystem* y *token exchange*), el *confused deputy*, `act` y `may_act`, delegación frente a suplantación, cómo se revoca un JWT ya emitido y por qué un *token* de persona nunca va en una cola. Todo con la vista previa del informe de Gastos.

### El problema, con un ejemplo que ya conoces

Ana es miembro (lectora) del hogar 3. Abre la vista previa del informe de octubre (118): Django reúne los datos del mes, el maquetador hace el PDF y el navegador lo enseña. El informe del día 1 lleva, desde el 119, una sección con la tendencia de seis meses y el día de más gasto, que **no** calcula Django: la pide al servicio de estadísticas por REST. La vista previa tendría que llevar la misma sección. La pregunta es **con qué identidad** la pide Django.

- **Con la suya, como el día 1** (el ***trusted subsystem*** del 119): Django llama como `gastos-backend` con el *scope* `estadisticas:informes` y dice "el hogar 3". Estadísticas no comprueba nada de Ana: **se fía de Django**. Para una tarea de Beat, sin persona, es lo correcto. Con una persona delante es un riesgo: si una *view* nueva de Django olvida comprobar el rol (o toma el hogar de un parámetro que no es el de la URL), Luis, que solo es del hogar 3, pide `…/hogares/9/…` y Django, con **su** identidad, lee el hogar 9 en estadísticas. El fallo está en Django; el dato sale de **otro** servicio que no podía saberlo. Es el ***confused deputy***.
- **Reenviando el JWT (*JSON Web Token*) de Ana**: funciona a medias. El *access token* de la SPA (*single-page application*) ya lleva la audiencia `gastos-estadisticas` (el 85 lo usa para los gráficos), pero estadísticas **no sabe que llama Django** (para él, es Ana), ese mismo *token* vale contra las dos APIs, y el día que la vista previa la pide `gastos-cli` con su `gst_at_` (opaco, 90) no hay nada que reenviar: estadísticas no puede validarlo.
- Lo que hace falta: que Django **cambie** el *token* de Ana por uno **nuevo**, solo para estadísticas, que diga a la vez **por quién** se pide (Ana: `sub`) y **quién** lo pide (Django: `act`). Estadísticas decide con Ana (¿es del hogar 3?) y deja escrito que fue Django en su nombre. Eso es el ***token exchange*** de RFC 8693. En entrevistas lo oirás como ***on-behalf-of*** (OBO), el nombre que le da Microsoft Entra a la misma idea.

Y en cuanto un servicio puede conseguir *tokens* en nombre de otros, aparecen las preguntas de seguridad:

- **¿Quién puede pedirlo, para qué servicio y con qué permisos?** Si cualquier servicio con credenciales pudiera cambiar el *token* de cualquier persona, el *authorization server* (AS) sería un fabricante de suplantaciones.
- **¿Qué *token* de partida vale?** Uno caducado, uno de una sesión cerrada (92b), un ID token, un *refresh*… cada uno es una forma de colarse.
- **¿Puede el *token* nuevo más que el de partida?** Un `gst_at_` de solo lectura no debería salir convertido en uno de escritura.
- **¿Y si Ana cierra la sesión** con el *token* nuevo ya entregado?
- **¿Qué hace estadísticas** con un *token* que dice "Django por Ana", y con uno que dice "X por Django por Ana"?
- **¿Y en lo asíncrono?** El informe del día 1 y los encargos del 122 van por colas: ¿viaja ahí el *token* de alguien?

Cada pieza del módulo responde a una:

- **El *grant*** `urn:ietf:params:oauth:grant-type:token-exchange` en el AS, con sus reglas en orden y un error de RFC para cada una (§2).
- **El `subject_token`, validado como lo valida la API**: el JWT de la SPA con `JWTConSesion` (la sesión no cerrada y la contraseña no cambiada) y el `gst_at_` por su *hash* (§3).
- **El *token* emitido**: un JWT de RFC 9068 con `sub` = la persona, `act` = el actor, `sid` de la sesión y un `exp` que no pasa del de partida (§4).
- **La política** en el dominio de `oauth`: denegada por defecto, por cliente, audiencia y *scopes* iguales o menos, y **auditada** (§5).
- **La sesión cerrada** corta lo intercambiado (§6), y **estadísticas** decide con la persona y el actor de fuera (§7).
- **Django** elige en el *composition root* con qué identidad llama, sin cambiar el *adapter* (§8), y nunca mete un *token* de persona en una cola.

### El servicio en su nombre o en nombre de alguien

Django llama a otros servicios con **dos** identidades: la suya (119) y la de la persona (este módulo). Son dos preguntas distintas, y cada una tiene su *grant*:

| | **En su propio nombre** (119) | **En nombre de una persona** (este módulo) |
|---|---|---|
| Ejemplo en Gastos | El informe del día 1: una tarea de Beat, no hay nadie | La vista previa: Ana espera delante de la pantalla |
| *Grant* | *Client credentials* | *Token exchange* (RFC 8693) |
| `sub` del *token* | `gastos-backend` | La persona (`"7"`) |
| `act` | No hay | `{"sub": "gastos-backend"}` |
| *Scope* ante estadísticas | `estadisticas:informes` (solo lo tiene `gastos-backend`) | `gastos:leer` (el de leer los datos de la persona) |
| Quién decide si puede leer ese hogar | **Django**: estadísticas se fía (*trusted subsystem*) | **Estadísticas**, con la persona: si no es miembro, 404 |
| Si Django tiene un fallo | Lee cualquier hogar (*confused deputy*) | Solo lo que esa persona ya podía ver |

En una tarea **no hay** persona en cuyo nombre actuar, y eso no es un defecto del diseño: es la naturaleza de la tarea. Lo que no debe pasar es usar la identidad del servicio **cuando sí hay una persona**.

### Las tres opciones, lado a lado

![Las tres opciones cuando Django llama a estadísticas por la persona 7: reenviar el JWT de la SPA (decide estadísticas con la persona, pero no sabe que llama Django; el token vale contra dos APIs y un gst_at_ opaco no se puede reenviar); trusted subsystem (Django llama con su token y el hogar; decide Django y estadísticas se fía; riesgo de confused deputy); token exchange (Django llama con un token nuevo con sub 7 y act gastos-backend; decide estadísticas con la persona y sabe quién actúa; cuesta un grant y una política). Cuándo: un salto en el mismo dominio, sin persona (el día 1) y con persona delante (la vista previa)](img/123-opciones.svg)

| | **Reenviar el JWT de la persona** | ***Trusted subsystem*** | ***Token exchange*** (OBO) |
|---|---|---|---|
| Qué manda Django | El JWT que recibió, tal cual | **Su** *token* de servicio y "el hogar 3" | Un *token* nuevo: `sub` = la persona, `act` = Django, `aud` = solo estadísticas |
| Quién decide el permiso | El destino, con la persona | **Django** (el destino se fía) | El destino, con la persona, sabiendo quién actúa |
| ¿Sabe el destino que llama Django? | No | Sí, pero no por quién | Sí, y por quién |
| *Tokens* opacos (`gst_at_`) | No se pueden reenviar: el destino no los valida | Da igual: no se usan | Sí: el AS los valida y emite un JWT |
| El *token* que llega al destino | Vale también en las otras audiencias que lleve (aquí, la API de Django) | Vale para cualquier hogar | Solo para estadísticas, solo para esa persona, 5 minutos como mucho |
| Riesgo principal | Reutilización del *token* contra otra API; el destino no puede auditar al intermediario | ***Confused deputy***: un fallo en Django da acceso a todo | Más piezas: un *grant* y una política que hay que mantener y auditar |
| **Cuándo** | Un salto, el mismo dominio de confianza y el `aud` ya correcto (la SPA → estadísticas del 85, sin intermediario) | Procesos **sin persona** (el día 1) | Hay una persona delante y el *token* cruza a otro servicio, o los *tokens* de partida son variados, o hace falta auditar quién actuó por quién |

En Gastos se usan **las tres**, cada una donde toca: la SPA habla con estadísticas con su propio JWT (85), el día 1 es *trusted subsystem* (119) y la vista previa, *token exchange* (este módulo).

### El *confused deputy*, con un ejemplo de Gastos

El nombre viene de un artículo de 1988 (Norm Hardy): un compilador con permiso para escribir en un archivo de facturación aceptaba de sus usuarios el nombre del archivo de salida, y alguien le pidió que escribiera su salida **encima** del de facturación. El compilador (el "ayudante") tenía el permiso; el usuario, no; y el compilador lo usó **por** el usuario sin darse cuenta.

En Gastos el ayudante sería Django con su identidad de servicio:

1. Luis es lector del hogar 3. No es nada del hogar 9.
2. Una acción nueva de `InformeViewSet` olvida la comprobación del rol (o la hace con el hogar de la URL y luego usa otro que llega en el cuerpo).
3. Django pide a estadísticas el resumen del hogar 9 **como `gastos-backend`**, con `estadisticas:informes`.
4. Estadísticas comprueba el *token*: firma, `aud`, *scope*. Todo bien. **No puede** comprobar nada de Luis: el *token* no habla de él.
5. Luis recibe el resumen del hogar 9.

Con *token exchange*, el paso 3 lleva un *token* con `sub` = Luis y `act` = `gastos-backend`, y en el paso 4 estadísticas pregunta lo de siempre: ¿es Luis miembro del hogar 9? No: **404**. El fallo de Django se queda en Django. La defensa no es "que Django no falle", sino que **el permiso lo compruebe quien tiene el dato, con la persona**.

### RFC 8693 en una petición

El *token exchange* es una petición más al *token endpoint* (el mismo del 90 y el 119), con otro `grant_type`. La de Django para la vista previa de Ana:

```http
POST /api/oauth/token/
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:token-exchange
&client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer
&client_assertion=eyJhbGciOiJSUzI1NiIs…                       ← quién actúa: gastos-backend (private_key_jwt, 119)
&subject_token=eyJhbGciOiJSUzI1NiIs…                          ← por quién: el access token de la SPA de Ana
&subject_token_type=urn:ietf:params:oauth:token-type:jwt
&resource=https://estadisticas.gastos.internal                ← para qué servicio: una audiencia
&scope=gastos:leer                                            ← con qué permisos: iguales o menos
&requested_token_type=urn:ietf:params:oauth:token-type:access_token
```

```http
HTTP/1.1 200 OK
Content-Type: application/json

{"access_token": "eyJhbGciOiJSUzI1NiIsIm…", "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
 "token_type": "Bearer", "expires_in": 300, "scope": "gastos:leer"}
```

| Parámetro | En RFC 8693 | En Gastos |
|---|---|---|
| `subject_token` | **Obligatorio**: el *token* de la parte **en cuyo nombre** se pide | El JWT de la SPA o un `gst_at_` |
| `subject_token_type` | **Obligatorio**: una URI de tipo (§3): `…:access_token`, `…:refresh_token`, `…:id_token`, `…:jwt`, `…:saml1`, `…:saml2` | Solo dos: `…:jwt` (el de la SPA, un JWT sin más) y `…:access_token` (un `gst_at_` del AS). Cada *token* con **su** tipo |
| `resource` / `audience` | Opcionales: el destino como URI (RFC 8707) o como nombre lógico | Uno de los dos y **una** audiencia: un *token* por destino. Varias, o ninguna: `invalid_target` |
| `scope` | Opcional | Obligatorio en Gastos ("sin *scope* no hay *token*", como en el 119) y **iguales o menos** que el de partida |
| `requested_token_type` | Opcional: qué tipo de *token* se quiere | Solo `…:access_token`. Otro (un ID token, un *refresh*): `invalid_request` |
| `actor_token` / `actor_token_type` | Opcionales: un *token* del actor | **No se admiten**: el actor es el cliente autenticado (abajo, por qué) |
| `issued_token_type` (respuesta) | **Obligatorio** | `…:access_token` |
| `expires_in` (respuesta) | Recomendado | El mínimo entre 300 s y lo que le queda al de partida |
| `refresh_token` (respuesta) | Opcional | Nunca: un *token* de paso no se renueva; se pide otro con un *subject* vigente |

**¿Por qué no `actor_token`?** RFC 8693 deja al cliente presentar un segundo *token* que represente al actor. Aquí el actor **ya está probado**: es quien se ha autenticado en el *token endpoint* con su aserción `private_key_jwt`. Un `actor_token` sería otro *token* que validar (otro formato, otra firma, otra caducidad) y un camino más para que alguien declare a **otro** actor sin decir nada nuevo. `actor_token` tiene sentido cuando quien llama al AS no es el actor (una pasarela que pide en nombre de un servicio que no tiene credenciales propias); no es el caso.

**Los errores** son los de RFC 6749 y 8693, y cada regla tiene el suyo:

| Error | Cuándo |
|---|---|
| `invalid_client` (401) | El cliente no se autentica (sin aserción, o mala). Ni se audita: no se sabe quién es |
| `invalid_request` | La petición está mal (faltan los obligatorios, un tipo no admitido, `actor_token`) o el `subject_token` no vale. RFC 8693 no define un código para "tipo de *token* no admitido" y deja usar otros; Gastos usa `invalid_request` con la descripción |
| `unauthorized_client` | Este cliente no puede actuar en nombre de nadie (no tiene política) |
| `invalid_target` | El destino no es uno, o este cliente no puede pedir *tokens* para él |
| `invalid_scope` | Un *scope* que la política no da para ese destino, o que el *token* de partida no tenía |

### La idea en una imagen

![La secuencia de la vista previa con token exchange: 1, el navegador pide la vista previa con el JWT de la SPA (aud gastos-api, sid), que vive en memoria; 2, Django lo valida con JWTConSesion y comprueba que Ana es lectora del hogar 3; 3, Django manda al authorization server un POST al token endpoint con grant_type token-exchange, el JWT de Ana como subject_token, resource estadísticas, scope gastos:leer y su aserción private_key_jwt; 4, el AS comprueba en orden el actor, la forma, la audiencia y la política (antes de abrir el token de Ana), el subject con JWTConSesion y aud gastos-api, los scopes y la caducidad, y lo audita sin tokens; 5, devuelve un JWT at+jwt de 300 s como mucho con sub 7, act gastos-backend, aud estadísticas, scope gastos:leer, sid y jti; 6, Django llama al endpoint interno de estadísticas con mTLS y ese token, sin caché; 7, estadísticas valida typ, firma, iss, aud y exp, que el actor de fuera está permitido, el scope, que la sesión no está cerrada y que la persona es miembro del hogar (si no, 404); 8, devuelve el resumen y lo audita con la cadena de act; 9, Django devuelve el PDF. El token intercambiado no llega nunca al navegador](img/123-secuencia.svg)

- **Tres comprobaciones, cada una donde está el dato.** Django comprueba que Ana puede ver el informe (el rol en el hogar, como siempre). El AS comprueba que `gastos-backend` puede actuar por alguien, para **ese** servicio y con **esos** permisos, y que el *token* de Ana es bueno. Estadísticas comprueba que Ana es del hogar.
- **El AS no abre el *token* de la persona hasta saber que el cliente puede.** Si no, un cliente sin permiso podría usar el *token endpoint* para sondear qué *tokens* valen.
- **El *token* nuevo es más estrecho que el de partida**: una audiencia (no dos), un *scope* (o menos), 5 minutos (o menos).
- **Nadie guarda el *token* nuevo.** Django lo pide para esta petición y lo tira. El navegador nunca lo ve.

Una analogía: es **la autorización firmada para recoger un paquete**. Ana no le da a su vecino su DNI (reenviar el *token*), ni el vecino va a correos diciendo "soy de confianza, dame el paquete del 3.º B" (*trusted subsystem*). Ana firma una autorización: "autorizo a Pedro a recoger **este** paquete, **hoy**". Correos comprueba la firma de Ana, el DNI de Pedro y que el paquete es de Ana, y apunta que lo recogió Pedro por ella.

### `act` y `may_act`; delegación frente a suplantación

RFC 8693 distingue dos maneras de actuar por otro (§1.1):

| | **Delegación** (*delegation*) | **Suplantación** (*impersonation*) |
|---|---|---|
| Qué dice el *token* | "A **en nombre de** B": `sub` = B, `act` = A | "B", sin más: `sub` = B, sin `act` |
| ¿Sabe el destino que actúa otro? | Sí | No: no puede distinguirlo de B |
| Auditoría del destino | "gastos-backend por Ana" | "Ana" |
| Control de acceso | Puede exigir **también** que el actor esté permitido | Solo puede mirar a B |
| En Gastos | Siempre | Nunca (el ejercicio 1 lo construye para ver la diferencia) |

Los dos *claims* de RFC 8693 para esto:

| | **`act`** (§4.1) | **`may_act`** (§4.4) |
|---|---|---|
| Dónde va | En el *token* **emitido** | En el *token* **de partida** (el del `subject_token`) |
| Qué dice | Quién **está actuando** (y, anidado, quién actuó antes) | Quién **puede** llegar a actuar por el sujeto |
| Quién lo lee | El *resource server* de destino | El AS, al decidir el intercambio |
| En Gastos | `{"sub": "gastos-backend"}` | No se usa: los JWT de la SPA no lo llevan y los `gst_at_` son opacos. La política vive **en el AS**, como una tabla por cliente |

`may_act` encaja cuando quien emite el *token* de partida y quien hace el intercambio son sistemas distintos (un *identity provider* que dice "esta API puede cambiar mi *token*" a un AS que no tiene esa política). En Gastos es el mismo AS, así que la tabla es más simple y se cambia sin reemitir *tokens*.

**`act` anidado.** Si el servicio A recibe un *token* "B por Ana" y lo vuelve a cambiar para llamar a C, el nuevo lleva `act: {sub: A, act: {sub: B}}`. RFC 8693 es tajante: **para el control de acceso solo cuentan los *claims* de arriba y el actor de fuera** (el actual); los de dentro son **informativos**. Si se mirara toda la cadena, cualquier servicio por el que hubiera pasado un *token* de `gastos-backend` heredaría su permiso. En Gastos no hay cadenas (el AS no vuelve a cambiar un *token* ya cambiado, §3.2): `informes-worker` es un servicio inventado para el ejemplo, y "`gastos-backend` por el maquetador" también:

![Un token con act anidado: sub 7, aud estadísticas, scope gastos:leer, client_id informes-worker y act con sub informes-worker que lleva dentro otro act con sub gastos-backend. El control de acceso mira sub, aud, scope y el act de fuera (el actor actual); los act de dentro solo van a la auditoría. Con delegacion_actores igual a gastos-backend, el actor actual informes-worker no está permitido: 403, aunque gastos-backend esté dentro; la auditoría dice act informes-worker ← gastos-backend. Abajo, tres casos con las dos formas de decidir: solo el de fuera da PERMITIDO, PERMITIDO y DENEGADO (correcto); cualquiera de la cadena da PERMITIDO en los tres (el tercero, mal)](img/123-act.svg)

### La política: en el dominio de `oauth`, denegada por defecto y auditada

RFC 8693 deja la política al servidor: cómo valida el *token* de partida y a quién deja cambiarlo por qué. La de Gastos es una tabla por cliente (`ClienteOAuth.intercambios`), validada en el dominio de `oauth` como las audiencias del 119:

```text
gastos-backend → {"https://estadisticas.gastos.internal": {"gastos:leer"}}
```

- **Denegada por defecto.** Un cliente sin entradas no cambia *tokens* (`unauthorized_client`); con entradas, solo para esas audiencias (`invalid_target`) y esos *scopes* (`invalid_scope`). `gastos-backend` se registró en el 119 **sin** política: la vista previa no lleva la sección hasta que alguien, a propósito, le da la suya (`intercambios_de_cliente`, §5.5, y el paso del *runbook*, §9).
- **Solo *scopes* de la API de una persona.** Un *token* en nombre de alguien no lleva `estadisticas:informes` ni `maquetador:maquetar`: esos son de un servicio en su propio nombre.
- **Iguales o menos, nunca más.** RFC 8693 no lo impone (deja los *scopes* a la política), pero es la regla que hace seguro el intercambio: el *token* emitido no puede más que **la política** y que **el de partida**. Un `gst_at_` con `gastos:escribir` puede dar uno con `gastos:leer` (escribir incluye leer: `con_implicados`); uno con `gastos:leer` no da `gastos:escribir`, aunque la política lo permitiera. La sesión de la SPA no lleva *scopes* (es la persona misma), así que puede los de la API, dentro de la política.
- **La audiencia antes que el *token* de la persona.** El orden importa: si el cliente no puede, el `subject_token` ni se abre.
- **Auditada.** Cada decisión con un cliente autenticado, concedida o no, queda en una tabla (`IntercambioDeToken`: actor, persona, audiencia, *scopes*, tipo de *subject*, `sid`, resultado, motivo, `jti`) y en el *logger* `oauth.auditoria`. **Nunca un *token***: del emitido, su `jti` y la fila de DOT (django-oauth-toolkit) con su *hash*. Al cliente, el motivo de un *subject* que no vale no se le explica ("El subject_token no vale."); a la auditoría, sí (`JWT: sesion_cerrada`).

La política es la mitad de la autorización. La otra mitad está en el destino: estadísticas tiene su propia lista de actores que acepta en nombre de alguien (`delegacion_actores`). Las dos tienen que decir que sí.

### La sesión cerrada (92b) y el límite honesto de un JWT de 5 minutos

En el 92b, cerrar una sesión (el *logout*, "Cerrar las demás", cambiar la contraseña…) corta el *access token* de la SPA **al momento**: `JWTConSesion` lo rechaza en Django, y estadísticas lo sabe por el *topic* `gastos.sesiones`. ¿Qué pasa con lo intercambiado desde esa sesión?

| Momento | Qué pasa | Por qué |
|---|---|---|
| **Antes** de emitir | El intercambio falla (`invalid_request`, motivo `JWT: sesion_cerrada`) | El `subject_token` se valida con `JWTConSesion`, la misma autenticación de la API |
| **Después**, en el AS | Las filas de DOT de lo emitido desde esa sesión se **borran**: la introspección (RFC 7662, el ejercicio 1 del 119) dice `active: false` | Un *receiver* de `sesiones_cerradas` busca en la auditoría los `sid` cerrados |
| **Después**, en estadísticas | Lo rechaza **en cuanto le llega el evento** por `gastos.sesiones` (segundos; más si el *relay* o su consumidor están parados), con 401 `invalid_token` | El *token* lleva `sid`, y estadísticas lo cruza con su proyección de `gastos.sesiones` |
| **Después**, en un servicio que solo valida en local | Vale **hasta su `exp`** (5 minutos como mucho) | Un JWT firmado es válido para quien solo comprueba la firma: "revocado en el servidor" no es "rechazado en local" |

Ese último renglón es el **límite honesto** de cualquier JWT: no se puede "des-firmar". Se acota de tres formas, y Gastos usa las tres: **vida corta** (5 minutos, y nunca más que el de partida), **audiencia estrecha** (solo vale en estadísticas, que sí mira el `sid`) y **un canal de revocación** para quien lo necesite (el `sid` por Kafka, o preguntar al AS con introspección en las operaciones de alto riesgo, como en el ejercicio 1 del 119). Y las vidas encajan: estadísticas guarda cada `sid` cerrado hasta que caduca el último *access* de esa sesión (`hasta`, 92b), y el *token* intercambiado nunca vive más que su *access* de partida.

Un `gst_at_` no tiene sesión de la SPA (no lleva `sid`): su corte es la revocación (90). Revocarlo impide intercambios nuevos al momento; lo ya emitido desde él vive sus 5 minutos, también para la introspección (sus filas de DOT no se borran: no hay `sid` por el que encontrarlas).

### Por qué el *token* delegado no se cachea

El *token* de servicio del 119 se guarda por proceso y se renueva al 80 % con *single flight*: hay uno por audiencia, sirve a todas las peticiones y pedirlo cuesta. El delegado **no** se guarda:

- **¿Con qué clave se guardaría?** No basta con (persona, audiencia, *scope*): dos peticiones de Ana pueden venir de **sesiones distintas** (el móvil y el portátil; una se cierra) o de **tokens con *scopes* distintos** (la SPA y `gastos-cli`). Un *token* emitido desde una sesión cerrada no puede servir a otra petición. La clave tendría que ser el propio *token* de partida: un secreto usado como clave de caché, para ahorrar solo las vistas previas repetidas con ese mismo *access* en sus 10 minutos.
- **¿Qué se ahorra?** Un POST por la red interna, de milisegundos, en una acción con *throttle* de 30 por hora (la vista previa, 118).
- **Lo que se gana sin caché**: el *token* delegado no sobrevive a la petición que lo pidió. No hay un secreto más en memoria ni en Redis.

### Nunca un *token* de persona en una cola

El informe del día 1, los informes pedidos (`generar_informe`, Celery) y los encargos al maquetador (122) son asíncronos. Ninguno lleva el *token* de nadie:

- **Caduca antes de procesarse.** El JWT de la SPA vive 10 minutos; una cola con retraso, un reintento a la hora o un encargo que espera a que el maquetador vuelva, no.
- **Queda guardado.** En el *broker*, en la DLQ (*dead letter queue*), en el *outbox*, en un *log* de depuración: cualquiera que lea el mensaje tiene un *bearer token*, que vale **para quien lo tenga**.
- **La identidad viaja como datos del encargo**: `hogar_id`, `usuario_id` (quién lo pidió). La confianza la da el *broker* autenticado (quién puede encolar: 121, 122), y el trabajo se hace en nombre del **servicio**. Por eso `generar_informe` pide la sección de estadísticas como `gastos-backend`, y los encargos del 122 no llevan ningún *token*.

Si un proceso asíncrono necesitara de verdad actuar por una persona horas después, la herramienta es otra: un permiso explícito y de larga duración que la persona concede (un *refresh token* de una aplicación, con su consentimiento, como `gastos-cli` en el 90), nunca su *access token* metido en un mensaje.

### Qué ve cada uno, y dónde viven los *tokens* en el navegador

| Quién | Qué *token* tiene | Qué comprueba |
|---|---|---|
| El navegador | El *access* de la SPA **en memoria** (10 min) y el *refresh* en una *cookie* `HttpOnly` que JavaScript no lee (35) | Nada: lo manda |
| Django (API) | El *access* de la SPA (o un `gst_at_`, en los *endpoints* que aceptan aplicaciones), solo durante la petición | La sesión, el rol en el hogar |
| El AS | El `subject_token` y la aserción de `gastos-backend` | El actor, la política, el *subject*, los *scopes* y la vida |
| Estadísticas | Solo el delegado | Firma, `aud`, el actor de fuera, el *scope*, el `sid` y la pertenencia de la persona al hogar |

**El *token* intercambiado nunca llega al navegador**: lo pide Django, lo usa Django y se queda en Django. Lo que sí está en el navegador es el *access token* de la SPA, en memoria: el compromiso habitual del 35 (un XSS, *cross-site scripting*, puede usarlo mientras la página está abierta, pero no llevarse el *refresh*). Lo más estricto, y lo que recomienda RFC 10017 (BCP 212, *OAuth 2.0 for Browser-Based Applications*) para datos sensibles, es que el navegador no tenga **ningún** *token*: el patrón **BFF** (*Backend for Frontend*). Lo verás en el 124.

### Pruébalo: `act` anidado y qué mira el control de acceso

Un AS de juguete firma, con PyJWT, *tokens* "en nombre de la persona 7" con distintas cadenas de actores, y un *resource server* (como estadísticas) los valida y decide **solo con el actor de fuera**. Al final, la misma decisión mal hecha: buscar el actor permitido en cualquier punto de la cadena.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/123-token-exchange/`, fuera de Gastos. Crea ahí `pruebalo.py` con el código de abajo y ejecútalo con el comando. Lleva sus dependencias en la cabecera (PEP 723), así que `uv run` las instala solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00). No necesita red ni Docker.

```bash
uv run pruebalo.py
```

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["pyjwt[crypto]==2.15.1"]
# ///
"""Pruébalo del módulo 123: `act` anidado (RFC 8693 §4.1) y qué mira el control de acceso.

    uv run pruebalo.py

El servidor de autorización firma tokens en nombre de la persona 7 con distintas cadenas de actores; el resource
server (como estadísticas) los valida y decide con el actor de FUERA. Al final, el error típico: buscar el actor
permitido en cualquier punto de la cadena.
"""

import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EMISOR, AUDIENCIA = "http://localhost:8000/api/oauth", "https://estadisticas.gastos.internal"
PERMITIDOS = {"gastos-backend"}  # quién puede leer en nombre de una persona


def emitir(act: dict | None, sub="7", scope="gastos:leer") -> str:
    ahora = int(time.time())
    claims = {"iss": EMISOR, "sub": sub, "aud": AUDIENCIA, "scope": scope, "iat": ahora, "exp": ahora + 300}
    claims |= {"jti": uuid.uuid4().hex, "client_id": (act or {}).get("sub", sub)}
    if act is not None:
        claims["act"] = act
    return jwt.encode(claims, CLAVE, algorithm="RS256", headers={"typ": "at+jwt"})


def validar(token: str) -> dict:
    if jwt.get_unverified_header(token).get("typ") != "at+jwt":
        raise ValueError("no es un access token")
    return jwt.decode(token, CLAVE.public_key(), algorithms=["RS256"], audience=AUDIENCIA, issuer=EMISOR)


def cadena(act: dict | None) -> list[str]:
    actores = []
    while act:
        actores.append(act["sub"])
        act = act.get("act")
    return actores


def decidir(claims: dict) -> str:
    """Lo que hace estadísticas: el actor ACTUAL es el `act` de fuera; los de dentro solo van a la auditoría."""
    if "act" not in claims:
        return f"servicio {claims['sub']} en su propio nombre (trusted subsystem)"
    actores = cadena(claims["act"])
    veredicto = "PERMITIDO" if actores[0] in PERMITIDOS else "DENEGADO"
    return f"{veredicto}: actúa {actores[0]} por la persona {claims['sub']}  (auditoría: act {' ← '.join(actores)})"


def decidir_mal(claims: dict) -> str:
    """El error: aceptar si el actor permitido aparece EN CUALQUIER punto de la cadena."""
    ok = any(a in PERMITIDOS for a in cadena(claims.get("act")))
    return "PERMITIDO" if ok else "DENEGADO"


CASOS = [
    ("gastos-backend por la persona", {"sub": "gastos-backend"}),
    ("gastos-backend por el maquetador", {"sub": "gastos-backend", "act": {"sub": "maquetador"}}),
    ("informes-worker por gastos-backend", {"sub": "informes-worker", "act": {"sub": "gastos-backend"}}),
    ("sin act", None),
]

if __name__ == "__main__":
    anidado = validar(emitir({"sub": "informes-worker", "act": {"sub": "gastos-backend"}}))
    print("A (informes-worker) actúa por B (gastos-backend), que actuaba por la persona 7:")
    print(json.dumps({k: anidado[k] for k in ("sub", "client_id", "act", "scope")}, ensure_ascii=False))
    print()
    for nombre, act in CASOS:
        claims = validar(emitir(act, sub="gastos-backend" if act is None else "7"))
        print(f"{nombre:36} {decidir(claims)}")
    print()
    print("Con el control de acceso mal hecho (el actor permitido en cualquier punto de la cadena):")
    for nombre, act in CASOS[:3]:
        print(f"{nombre:36} {decidir_mal(validar(emitir(act)))}")
```

```text
A (informes-worker) actúa por B (gastos-backend), que actuaba por la persona 7:
{"sub": "7", "client_id": "informes-worker", "act": {"sub": "informes-worker", "act": {"sub": "gastos-backend"}}, "scope": "gastos:leer"}

gastos-backend por la persona        PERMITIDO: actúa gastos-backend por la persona 7  (auditoría: act gastos-backend)
gastos-backend por el maquetador     PERMITIDO: actúa gastos-backend por la persona 7  (auditoría: act gastos-backend ← maquetador)
informes-worker por gastos-backend   DENEGADO: actúa informes-worker por la persona 7  (auditoría: act informes-worker ← gastos-backend)
sin act                              servicio gastos-backend en su propio nombre (trusted subsystem)

Con el control de acceso mal hecho (el actor permitido en cualquier punto de la cadena):
gastos-backend por la persona        PERMITIDO
gastos-backend por el maquetador     PERMITIDO
informes-worker por gastos-backend   PERMITIDO
```

Lo que tienes que ver:

- **El `act` anidado es una cadena de quién actuó.** `informes-worker` actúa ahora (el de fuera); antes, `gastos-backend` (dentro). `sub` sigue siendo la persona 7 de principio a fin.
- **Solo cuenta el de fuera.** Con `PERMITIDOS = {"gastos-backend"}`, "gastos-backend por el maquetador" pasa (el actual es `gastos-backend`) e "informes-worker por gastos-backend" no, aunque `gastos-backend` esté en la cadena. La auditoría guarda la cadena entera.
- **Sin `act`, es otra identidad**: un servicio en su propio nombre, el *trusted subsystem*, que tiene su propio *scope* y sus propias reglas.
- **El cambio pequeño ya está en la salida**: con `decidir_mal` (el actor permitido en **cualquier** punto), los tres casos pasan. Un servicio no permitido hereda el permiso de quien actuó antes.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **El *grant* de *token exchange*** en el AS | Django consigue un *token* para otro servicio en nombre de la persona | *Trusted subsystem* con una persona delante, o reenviar su *token* |
| **El actor = el cliente autenticado** (sin `actor_token`) | El actor está probado por su aserción | Un segundo *token* que validar y un camino para declarar a otro actor |
| **Política por cliente, denegada por defecto** | Solo quien debe actúa por alguien, y para lo que debe | Cualquier servicio con credenciales cambia el *token* de cualquier persona |
| **La audiencia antes de abrir el *subject*** | El *token endpoint* no sirve para sondear *tokens* | Un cliente sin permiso averigua qué *tokens* valen |
| **Validar el *subject* como la API** (`JWTConSesion`) | Las reglas del 92b (sesión, contraseña, algoritmo) valen también aquí | Un JWT de una sesión cerrada sigue dando *tokens* |
| **El `aud` del *subject* = la API de Django** | Solo se cambia lo que la SPA mandó a Django | Un *token* emitido para otro servicio se canjea aquí |
| **Cada *token* con su tipo** | Un `gst_at_` no pasa por JWT ni al revés | Confusión de tipos: se valida con las reglas equivocadas |
| ***Scopes* iguales o menos** | El *token* nuevo no puede más que el de partida | Un `gst_at_` de solo lectura sale con escritura |
| **`exp` ≤ el de partida y ≤ 5 min** | Lo intercambiado no sobrevive a lo que lo originó | Un *token* que vale cuando el de la persona ya caducó |
| **`act` en el *token*** | Delegación: el destino sabe que actúa otro | Suplantación: el destino ve a la persona y no al servicio |
| **Solo el `act` de fuera para decidir** | Un actor no hereda el permiso de los anteriores | Cualquier servicio de la cadena pasa (el Pruébalo) |
| **La pertenencia al hogar en estadísticas, con la persona** | El permiso lo comprueba quien tiene el dato | *Confused deputy*: Django pide cualquier hogar |
| **`delegacion_actores` en estadísticas** | El destino también elige qué actores acepta | Basta con que el AS se equivoque una vez |
| **`sid` en el *token* + `gastos.sesiones`** | Cerrar la sesión lo corta en estadísticas en cuanto le llega el evento | 5 minutos de *token* válido tras el *logout* |
| **Borrar las filas de DOT al cerrar la sesión** | La introspección dice `active: false` | La introspección diría "activo" |
| **Auditoría (tabla y *log*) sin *tokens*** | Se sabe quién actuó por quién, y por qué se denegó | Nadie sabe quién vio qué, o los *tokens* acaban en un *log* |
| **Sin caché del delegado** | El *token* no sobrevive a su petición | Un *token* de una sesión cerrada, o con otros *scopes*, servido a otra petición |
| **El *container* elige la identidad** | El mismo *adapter* para las dos; el *use case* no sabe nada | Dos *adapters* casi iguales, o el *use case* decidiendo con qué *token* llamar |
| **Sin *token* de persona, sin sección** | Nunca en nombre propio con una persona delante | La vista previa por una sesión de Django volvería al *trusted subsystem* |
| **Un delegado no abre *endpoints* de servicio** | Cada identidad, sus *endpoints* | "gastos-backend en nombre de Ana" purga un hogar (el ejercicio 1 del 119) |
| **Nunca un *token* de persona en una cola** | La identidad viaja como datos; el *broker* da la confianza | Caduca antes de procesarse y queda guardado en el *broker* |

### Lo que la plataforma no hace por ti

| Lo que no hace | Por qué importa | Cómo se resuelve |
|---|---|---|
| Ni django-oauth-toolkit 3.4.1 ni oauthlib 4.0 traen RFC 8693 | No hay *grant* que activar | Un *grant* de oauthlib (`GrantTypeBase`) que `ServidorGastos` registra por su `grant_type` (§2) |
| El *discovery* de OpenID Connect de DOT no publica `grant_types_supported` | Un cliente no sabría que el *grant* existe (RFC 8414) | `DescubrimientoView` lo añade (§2.4) |
| Una FK al `AccessToken` de DOT (*swappable*) pide su ajuste | `makemigrations` falla sin `OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL` | El ajuste en `base.py`, como el `APPLICATION_MODEL` del 90 (§10) |
| DOT se queda con el último de un parámetro repetido | Dos `subject_token` en el cuerpo pasan como uno sin que nadie lo vea (RFC 6749 §3.2 prohíbe repetirlos) | `TokenView` rechaza los repetidos (§2.4) |
| RFC 8693 no tiene código para "tipo de *token* no admitido" | Hay que elegir uno | `invalid_request` con la descripción (el RFC deja usar otros) |
| RFC 8693 no obliga a que el *scope* sea igual o menor | Un AS ingenuo podría ampliar | La política lo exige (§5.1) |

### Qué cambiaría en una empresa

| | **Gastos** | **Un *identity provider* (IdP) de mercado** | **Una plataforma grande** |
|---|---|---|---|
| El *grant* | Propio, sobre oauthlib | De serie: Keycloak (*standard token exchange*), Microsoft Entra (*On-Behalf-Of*, sobre el *grant* `jwt-bearer` con `requested_token_use=on_behalf_of`), Okta, Auth0 | Igual, o *tokens* de transacción emitidos en la entrada (*Transaction Tokens*, un borrador del grupo OAuth del IETF) que viajan por toda la cadena |
| La política | Una tabla por cliente en el AS | Configuración del IdP por cliente y audiencia | Un motor de políticas aparte (OPA, Cedar) |
| La auditoría | Tabla + *log* | Los eventos del IdP, a un SIEM (*security information and event management*) | Igual, con la traza distribuida (el 124) |
| La revocación | `sid` por Kafka; introspección en lo de alto riesgo | *Back-channel logout*, eventos de seguridad compartidos (CAEP, *Continuous Access Evaluation Profile*) | Igual |
| El navegador | *Access* en memoria + *refresh* en *cookie* `HttpOnly` | BFF | BFF |

### Dónde encaja en Gastos

- **Antes**: el JWT de la SPA (35) y su sesión (92b, `JWTConSesion`, `gastos.sesiones`); el AS y los `gst_at_` (90); estadísticas validando en local (85); la vista previa síncrona (118); la identidad de servicio, los JWT de RFC 9068, `TokensDeServicioOAuth`, `EstadisticasPorHttp` y el *endpoint* interno como *trusted subsystem* (119); mTLS (120); `datos_del_mes` y los encargos sin *token* (122).
- **En este módulo**: el *grant* de *token exchange* en el AS (`oauth/infrastructure/server/`), la política y su auditoría (`oauth/domain/services/intercambio.py`, `IntercambioDeToken`), el corte al cerrar la sesión, las dos identidades en estadísticas (`acceso_al_resumen.py`) y en Django (`AuthDelegada`, el *container*), la vista previa con la sección.
- **Después**: el 124, la observabilidad, el E2E y el despliegue entre servicios, y el BFF.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un fallo en una <i>view</i> de Django hace que pida el resumen del hogar 9 para Luis, que solo es del 3. ¿Qué pasa con el <i>trusted subsystem</i> y qué pasa con el <i>token exchange</i>?</summary>

Con el *trusted subsystem*, Django llama como `gastos-backend` con `estadisticas:informes`: el *token* no dice nada de Luis, estadísticas no puede comprobar su pertenencia y devuelve el hogar 9. Es el *confused deputy*: el permiso de Django se usa por alguien que no lo tiene. Con *token exchange*, el *token* lleva `sub` = Luis y `act` = `gastos-backend`; estadísticas comprueba que Luis es miembro del hogar 9, no lo es, y responde 404. El fallo de Django no sale de Django.
</details>

<details>
<summary>2. Llega a estadísticas un <i>token</i> con <code>act: {sub: "informes-worker", act: {sub: "gastos-backend"}}</code>. Solo <code>gastos-backend</code> puede leer en nombre de alguien. ¿Pasa?</summary>

No. El actor actual es el `act` de fuera, `informes-worker`, que no está permitido: 403. El `gastos-backend` de dentro es un actor anterior, y RFC 8693 §4.1 dice que los anteriores son informativos y no cuentan para el control de acceso: van a la auditoría ("act informes-worker ← gastos-backend"). Si contaran, cualquier servicio por el que hubiera pasado un *token* de `gastos-backend` heredaría su permiso.
</details>

<details>
<summary>3. Ana cierra la sesión un minuto después de que Django obtuviera el <i>token</i> intercambiado. ¿Quién lo rechaza y quién no?</summary>

El AS ya no da más *tokens* desde esa sesión (`JWTConSesion` rechaza el *subject*) y borra las filas de DOT de lo emitido, así que la introspección dice `active: false`. Estadísticas lo rechaza en cuanto le llega el evento (segundos), porque el *token* lleva `sid` y lo cruza con las sesiones cerradas que le llegan por `gastos.sesiones`. Un servicio que solo comprobara la firma lo aceptaría hasta su `exp`, como mucho 5 minutos: un JWT no se puede "des-firmar". Por eso la vida es corta y la audiencia, solo la de estadísticas.
</details>

<details>
<summary>4. Pregunta de entrevista: "Why not just put the user's token in the message so the worker can call the other service as the user?"</summary>

Because a bearer token in a message is a credential at rest in places you don't control: the broker, its dead letter queue, the outbox table, logs. Anyone who reads the message can use it until it expires. And it will probably expire before the message is processed: user access tokens live minutes, while queues can be delayed for hours by retries or an outage. Instead, the identity travels as data in the command, like the household and the requesting user's ID, the broker's authentication and permissions tell you who could enqueue it, and the worker acts as its own service identity. If an asynchronous job really must act as the user later, that needs an explicit long-lived grant the user consented to, not their access token.
</details>

> **Ahora sí, el detalle.** Qué se construye (§1); el *grant* y su registro en el *token endpoint* (§2); el `subject_token` (§3); el *token* emitido (§4); la política y la auditoría en el dominio de `oauth`, con sus órdenes (§5); la sesión cerrada (§6); estadísticas con sus dos identidades (§7); Django: el *port*, `AuthDelegada`, el *container* y la vista previa (§8); el *runbook* (§9); los tests, un ataque por regla (§10); cómo arrancarlo (§11); lo que se comprobó (§12) y lo que cambiaría en una empresa (§13).

---
## 1. Qué se construye

```text
backend/
  config/settings/base.py                         M  el grant en OAUTH2_GRANT_TYPES_SUPPORTED y OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL
  oauth/
    infrastructure/server/intercambio_de_tokens.py      A  el grant de RFC 8693 (GrantTypeBase): las reglas, en orden
    infrastructure/server/sujeto_del_intercambio.py     A  el subject_token: el JWT de la SPA o un gst_at_
    infrastructure/server/tokens_de_servicio.py         M  firmar_en_nombre_de: el JWT con sub = la persona y act
    infrastructure/server/servidor_gastos.py            M  registra el grant
    infrastructure/web/views/{token_view,descubrimiento_view}.py   M  sin repetidos; grant_types_supported
    domain/services/intercambio.py                      A  la política: denegada por defecto, iguales o menos
    domain/exceptions/intercambio_{denegado,no_valido}_exception.py   A
    domain/bo/cliente_nuevo.py, domain/repositories/i_cliente_command_repository.py   M  la política de cada cliente
    application/cambiar_intercambios_de_cliente_use_case/   A  dar o quitar la política a un cliente ya registrado
    application/registrar_cliente_use_case/             M
    infrastructure/database/models/{cliente_oauth,intercambio_de_token}_model.py   M/A  la política y la auditoría
    infrastructure/database/repositories/cliente_command_repository_orm.py   M
    infrastructure/signals/receivers.py, apps.py        A/M  una sesión cerrada revoca lo intercambiado
    infrastructure/api/authentication/credencial_de_persona.py   A  el token con el que la persona ha llamado
    management/commands/{crear_cliente_oauth,intercambios_de_cliente}.py   M/A  --intercambio y --poner/--quitar
    migrations/0005_intercambios_de_tokens.py           A
  core/
    domain/enums/tipo_de_token.py, domain/vo/credencial_de_persona.py   A
    application/ports/i_token_delegado.py               A  un token para otro servicio en nombre de una persona
    infrastructure/identidad/auth_delegada.py           A  httpx.Auth con el token delegado
    infrastructure/identidad/{tokens_de_servicio_oauth,fabrica}.py   M  en_nombre_de, sin caché
    management/commands/anonimizar.py                   M  la auditoría nueva
  informes/
    infrastructure/container.py                         M  la identidad, elegida en el composition root
    infrastructure/estadisticas/estadisticas_por_http.py   M  recibe el httpx.Auth
    infrastructure/api/v1/views/informe_viewset.py      M  la vista previa saca la credencial
    application/ver_vista_previa_use_case/…             M  la sección, con la degradación del día 1
    infrastructure/tasks/generar_informe_task.py        M  la regla de las colas
estadisticas/
  estadisticas/ajustes.py                         M  delegacion_actores
  estadisticas/infrastructure/security/token_de_servicio.py   M  EnNombreDe y la cadena de act
  estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py   A  las dos identidades del resumen
  estadisticas/infrastructure/api/dependencies/servicio_actual.py     M  un delegado no vale en los de servicio
  estadisticas/infrastructure/api/v1/routers/interno_router.py        M
docs/runbook.md                                   M  el paso de cada entorno
```

Lo que **no** cambia: el informe del día 1 (sigue en nombre de `gastos-backend`, con *client credentials*), los encargos por RabbitMQ (no llevan *token* de nadie), el contrato del *endpoint* interno de estadísticas (Pact sin diferencias), la API pública y Angular, y el maquetador (solo gana un test de ataque).

## 2. El *grant*: un tipo más en el *token endpoint*

El *token endpoint* de DOT (`TokenView`) no sabe de *grants*: le pasa la petición a un **servidor de oauthlib**, que mira `grant_type` y elige el objeto que la atiende (`TokenEndpoint.grant_types`, un diccionario). Para añadir uno no hace falta tocar la *view*: basta con un objeto más en ese diccionario. 🔎 Ni django-oauth-toolkit 3.4.1 ni oauthlib 4.0 traen RFC 8693 (comprobado en los paquetes instalados), así que el *grant* es nuestro.

### 2.1 Los ajustes

El `grant_type` en `OAUTH2_GRANT_TYPES_SUPPORTED` y el modelo del *access token* de DOT, que la auditoría referencia (§5.4). 🔎 Esa lista es **solo lo que se anuncia** (RFC 8414; el propio DOT lo dice en `checks.py`): no decide qué acepta el *token endpoint*. Lo que acepta lo decide el servidor de oauthlib con sus *grants* (§2.2), y el *discovery* lo cuenta (§2.4):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -324,6 +324,8 @@ SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/api/oauth/"
 # El modelo Application de django-oauth-toolkit es "swappable": la migración de oauth (ClienteOAuth) lo referencia
 # por este ajuste, que tiene que existir aunque usemos el de serie
 OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"
+# Módulo 123: y el AccessToken, por la auditoría del token exchange (IntercambioDeToken.token)
+OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL = "oauth2_provider.AccessToken"
 
 
 def urls_del_emisor(emisor: str) -> dict:
@@ -358,6 +360,7 @@ OAUTH2_PROVIDER = {
         "refresh_token",
         "client_credentials",
         "urn:ietf:params:oauth:grant-type:device_code",  # ejercicio 3
+        "urn:ietf:params:oauth:grant-type:token-exchange",  # módulo 123 (RFC 8693): ServidorGastos lo registra
     ],
     "DEVICE_FLOW_INTERVAL": 5,  # segundos entre consultas del dispositivo (más deprisa: slow_down)
     "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
```

🔎 `AccessToken` es un modelo ***swappable*** de DOT, como `Application`: una FK a él se escribe con el ajuste, y `makemigrations` falla si el ajuste no existe, aunque se use el de serie. Es lo mismo que pasó con `OAUTH2_PROVIDER_APPLICATION_MODEL` en el 90.

### 2.2 `ServidorGastos` lo registra

`ServidorGastos` (el `OAUTH2_SERVER_CLASS` de DOT, del 119) da otra vida a los *tokens* de servicio, y registra el *grant* después del `super().__init__`, que es donde oauthlib monta los de serie:

```diff
diff --git a/backend/oauth/infrastructure/server/servidor_gastos.py b/backend/oauth/infrastructure/server/servidor_gastos.py
--- a/backend/oauth/infrastructure/server/servidor_gastos.py
+++ b/backend/oauth/infrastructure/server/servidor_gastos.py
@@ -1,11 +1,14 @@
-# oauth/infrastructure/server/servidor_gastos.py — el servidor de oauthlib con lo que Gastos cambia (módulo 119)
+# oauth/infrastructure/server/servidor_gastos.py — el servidor de oauthlib con lo que Gastos cambia (módulos 119 y 123)
 #
 # OAUTH2_SERVER_CLASS: el de OpenID Connect de oauthlib (el que DOT usa con OIDC_ENABLED), con una vida distinta para
 # los tokens de servicio. oauthlib la pide ANTES de generar el token (BearerToken.create_token: `expires_in` →
 # `token_generator`), así que el JWT y la fila de AccessToken caducan a la vez.
+# Módulo 123: y un grant más, el token exchange (RFC 8693), que ni oauthlib ni DOT traen.
 from django.conf import settings
 from oauthlib.openid import Server
 
+from oauth.infrastructure.server.intercambio_de_tokens import GRANT, IntercambioDeTokens
+
 
 class ServidorGastos(Server):
     def __init__(self, request_validator, token_expires_in=None, *args, **kwargs):
@@ -17,3 +20,6 @@ class ServidorGastos(Server):
             return token_expires_in(request) if callable(token_expires_in) else token_expires_in
 
         super().__init__(request_validator, vida, *args, **kwargs)
+        # El token endpoint elige el grant por `grant_type` (TokenEndpoint.grant_types): este se añade a los de serie.
+        # Calcula él mismo la vida del token (la del de partida manda), así que no usa la de arriba
+        self.grant_types[GRANT] = IntercambioDeTokens(request_validator)
```

### 2.3 `IntercambioDeTokens`: las reglas, en orden

Un *grant* de oauthlib es una subclase de `GrantTypeBase` con `create_token_response(request, token_handler)`, que devuelve cabeceras, cuerpo y código. Este no usa el `token_handler` de oauthlib (que generaría un `gst_at_` o el JWT de servicio): firma su propio JWT (§4) y lo guarda con el `save_bearer_token` de DOT, así que la revocación y la introspección del 119 valen también para él.

```python
# oauth/infrastructure/server/intercambio_de_tokens.py — el grant de token exchange (RFC 8693) (módulo 123)
#
# Ni django-oauth-toolkit 3.4.1 ni oauthlib 4.0 lo traen: es un grant de oauthlib (GrantTypeBase) que ServidorGastos
# registra con su grant_type. El token endpoint de DOT no cambia: oauthlib elige el grant por `grant_type`.
#
#   POST /api/oauth/token/
#     grant_type=urn:ietf:params:oauth:grant-type:token-exchange
#     client_assertion_type=…jwt-bearer & client_assertion=…      el ACTOR: el cliente autenticado (private_key_jwt)
#     subject_token=<el token de la persona> & subject_token_type=urn:ietf:params:oauth:token-type:jwt|access_token
#     resource=https://estadisticas.gastos.internal (o audience=…)  UNA audiencia
#     scope=gastos:leer                                             igual o menos que el token de la persona
#     requested_token_type=urn:ietf:params:oauth:token-type:access_token   (opcional; es el único que se emite)
#   → 200 {"access_token": "<JWT>", "issued_token_type": "…:access_token", "token_type": "Bearer", "expires_in": 300,
#          "scope": "gastos:leer"}
#
# Sin actor_token: el actor es quien se autentica en el token endpoint, y eso ya está probado con su aserción. Un
# actor_token añadiría otro token que validar (y un camino más para colar a otro actor) sin decir nada nuevo.
#
# Las reglas, en orden (y un test de ataque por cada una):
#   1. el cliente se autentica (invalid_client);
#   2. la petición está completa y es de lo que se admite (invalid_request): subject_token y su tipo, de los dos
#      admitidos; requested_token_type, si viene, access_token; sin actor_token;
#   3. una sola audiencia, y la política del cliente la permite (unauthorized_client si no puede cambiar tokens;
#      invalid_target si no para ese servicio). Hasta aquí no se ha mirado el token de la persona;
#   4. el token de la persona vale (invalid_request; sujeto_del_intercambio.py);
#   5. los scopes caben en la política y en lo que tenía la persona (invalid_scope);
#   6. se emite un JWT (tokens_de_servicio.firmar_en_nombre_de) que no vive más de 5 minutos ni más que el de
#      partida, se guarda como cualquier token (su hash, con la persona y el cliente) y queda en la auditoría.
import hashlib
import json
import logging
import time

from django.conf import settings
from oauth2_provider.models import get_access_token_model
from oauthlib.oauth2.rfc6749 import errors
from oauthlib.oauth2.rfc6749.grant_types.base import GrantTypeBase

from core.domain.enums.tipo_de_token import TipoDeToken
from oauth.domain.exceptions.intercambio_denegado_exception import IntercambioDenegadoException
from oauth.domain.services.audiencias import canonica
from oauth.domain.services.intercambio import exigir_audiencia, scopes_concedidos, scopes_del_sujeto
from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth as ClienteOAuthModel
from oauth.infrastructure.database.models.intercambio_de_token_model import IntercambioDeToken
from oauth.infrastructure.server import sujeto_del_intercambio, tokens_de_servicio

GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
auditoria = logging.getLogger("oauth.auditoria")


class IntercambioDeTokens(GrantTypeBase):
    def create_token_response(self, request, token_handler):
        headers = self._get_default_headers()
        request.auditoria = {"tipo_de_sujeto": str(getattr(request, "subject_token_type", "") or "")[:60]}
        try:
            self.validate_client_confidential(request)  # 1. el actor (si no, ni se audita: no sabemos quién es)
        except errors.OAuth2Error as e:
            headers.update(e.headers)
            return headers, e.json, e.status_code
        try:
            vida, jti, token = self._emitir(request)
        except errors.OAuth2Error as e:
            _auditar(request, e.error, e.description)
            headers.update(e.headers)
            return headers, e.json, e.status_code
        cuerpo = {
            "access_token": token,
            "issued_token_type": TipoDeToken.ACCESS_TOKEN.value,  # RFC 8693 §2.2.1: obligatorio
            "token_type": "Bearer",
            "expires_in": vida,
            "scope": " ".join(request.scopes),
        }
        self.request_validator.save_bearer_token(cuerpo, request)  # la fila de DOT: su hash, persona, cliente, aud
        _auditar(request, "concedido", "", jti=jti, token=token)
        return headers, json.dumps(cuerpo), 200

    def _emitir(self, request) -> tuple[int, str, str]:
        # 2. La forma de la petición
        if getattr(request, "actor_token", None) or getattr(request, "actor_token_type", None):
            raise _error("invalid_request", "Sin actor_token: el actor es el cliente autenticado.", request)
        token, tipo = getattr(request, "subject_token", None), getattr(request, "subject_token_type", None)
        if not token or not tipo:
            raise _error("invalid_request", "Faltan subject_token y subject_token_type.", request)
        try:
            tipo = TipoDeToken(tipo)
        except ValueError:
            raise _error("invalid_request", "subject_token_type no admitido.", request) from None
        pedido = getattr(request, "requested_token_type", None)
        if pedido not in (None, TipoDeToken.ACCESS_TOKEN):
            raise _error("invalid_request", "requested_token_type no admitido: solo access_token.", request)

        # 3. La audiencia y la política, antes de abrir el token de la persona
        audiencia = self._audiencia(request)
        request.auditoria["audiencia"] = audiencia
        request.auditoria["scopes"] = " ".join(sorted(request.scopes or []))[:200]
        politica = _politica(request.client)
        try:
            exigir_audiencia(politica, audiencia)
        except IntercambioDenegadoException as e:
            raise _error(e.error, e.mensaje, request) from None

        # 4. El token de la persona
        try:
            sujeto = sujeto_del_intercambio.validar(token, tipo)
        except sujeto_del_intercambio.SujetoNoValido as e:
            request.auditoria["motivo"] = e.motivo  # a la auditoría; al cliente, sin detalles
            raise _error("invalid_request", "El subject_token no vale.", request) from None
        request.auditoria |= {"usuario_id": sujeto.usuario.pk, "sid": sujeto.sid or ""}

        # 5. Los scopes: iguales o menos
        try:
            scopes = scopes_concedidos(
                politica, audiencia, frozenset(request.scopes or []), scopes_del_sujeto(sujeto.scopes)
            )
        except IntercambioDenegadoException as e:
            raise _error(e.error, e.mensaje, request) from None

        # 6. El token: no vive más que el de partida, ni más de 5 minutos
        vida = min(settings.OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS, sujeto.caduca - int(time.time()))
        if vida <= 0:
            request.auditoria["motivo"] = "el subject_token caduca ya"
            raise _error("invalid_request", "El subject_token no vale.", request)
        request.user, request.scopes, request.resource = sujeto.usuario, sorted(scopes), [audiencia]
        token, jti = tokens_de_servicio.firmar_en_nombre_de(
            actor=request.client.client_id,
            persona=sujeto.usuario.pk,
            audiencia=audiencia,
            scopes=request.scopes,
            vida=vida,
            sid=sujeto.sid,
        )
        return vida, jti, token

    def _audiencia(self, request) -> str:
        """RFC 8693 deja pedir el destino como `resource` (una URI, RFC 8707) o como `audience` (un nombre). Aquí,
        los dos son la misma URL (la audiencia de la política), y una sola: un token por audiencia."""
        self.request_validator._check_and_set_request_resource(request)  # el de DOT: cada una, URI absoluta con host
        nombres = [v for k, v in (request.decoded_body or []) if k == "audience"]
        destinos = {canonica(d) for d in [*request.resource, *nombres]}
        if len(destinos) != 1:
            raise _error("invalid_target", "Una audiencia: pide un solo resource (o audience).", request)
        return destinos.pop()


def _politica(aplicacion) -> dict[str, frozenset[str]]:
    cliente = ClienteOAuthModel.objects.filter(aplicacion=aplicacion).first()
    return {a: frozenset(s) for a, s in ((cliente.intercambios if cliente else None) or {}).items()}


def _error(error: str, descripcion: str, request) -> errors.OAuth2Error:
    if error == "unauthorized_client":
        return errors.UnauthorizedClientError(description=descripcion, request=request)
    return errors.CustomOAuth2Error(error=error, description=descripcion, request=request)


def _auditar(request, resultado: str, descripcion: str, *, jti: str = "", token: str | None = None) -> None:
    """Cada decisión con un cliente autenticado: en la tabla (para consultarla) y en el log (para las alertas). Nunca
    un token: del emitido, su jti y la fila de DOT."""
    datos = request.auditoria
    motivo = (datos.get("motivo") or descripcion or "")[:200]
    access = None
    if token is not None:
        checksum = hashlib.sha256(token.encode()).hexdigest()
        access = get_access_token_model().objects.filter(token_checksum=checksum).first()
    IntercambioDeToken.objects.create(
        actor=request.client.client_id,
        usuario_id=datos.get("usuario_id"),
        audiencia=datos.get("audiencia", "")[:200],
        scopes=" ".join(request.scopes) if access else datos.get("scopes", ""),
        tipo_de_sujeto=datos["tipo_de_sujeto"],
        sid=datos.get("sid", ""),
        resultado=resultado,
        motivo=motivo,
        jti=jti,
        token=access,
    )
    auditoria.info(
        "token-exchange %s por usuario=%s → %s [%s]: %s%s",
        request.client.client_id,
        datos.get("usuario_id", "?"),
        datos.get("audiencia", "?"),
        " ".join(request.scopes or []),
        resultado,
        f" ({motivo})" if motivo else f" (jti {jti})",
        extra={"client_id": request.client.client_id, "resultado": resultado},
    )
```

Lo que hay que saber leer:

- **El orden de las reglas es parte de la seguridad.** Primero el actor (si no se autentica, `invalid_client` y **ni se audita**: no se sabe quién es, y auditarlo dejaría a cualquiera llenar la tabla). Después la forma de la petición, sin abrir nada. Después **la audiencia y la política**: un cliente sin permiso recibe `unauthorized_client` o `invalid_target` sin que el `subject_token` se haya mirado. Solo entonces el *token* de la persona, los *scopes* y la vida.
- **El actor es `request.client`**, el que autenticó `validate_client_confidential` con el `authenticate_client` del 119 (`private_key_jwt`). Por eso un `actor_token` es `invalid_request`.
- **Una audiencia.** `_audiencia` deja que el destino llegue como `resource` (RFC 8707, validado por el `_check_and_set_request_resource` de DOT: URI absoluta con *host*) o como `audience` (RFC 8693), y exige que entre los dos haya **uno** (en su forma canónica, la de las audiencias del 119). Un *token* por destino, como en *client credentials*.
- **La vida**: el mínimo entre `OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS` (300) y lo que le queda al *token* de partida. Si ya no le queda nada, el *subject* no vale.
- **La respuesta**, la de RFC 8693 §2.2.1: `issued_token_type` (obligatorio), `token_type` `Bearer`, `expires_in`, `scope` (el concedido) y **sin `refresh_token`**.
- **`request.user` = la persona** antes de guardar: la fila de DOT queda con la persona, la aplicación `gastos-backend` y el `resource` del destino. Es lo que permite revocarla (§6) y que la introspección diga de quién es.
- **La auditoría** (`_auditar`) escribe en la tabla y en el *log* en cada decisión con un cliente autenticado: concedida o con su código de error. Del *token* emitido, el `jti` y la FK a su fila; nunca el *token*.

### 2.4 Parámetros repetidos y el *discovery*

El *token endpoint* rechaza los parámetros repetidos (119): DOT lee el cuerpo con un diccionario y se queda con el último, así que oauthlib nunca vería que había dos, y RFC 6749 §3.2 los prohíbe. Los del *token exchange* entran en la lista. `resource` y `audience` no: el *grant* ya exige uno solo, y lo dice con `invalid_target`:

```diff
diff --git a/backend/oauth/infrastructure/web/views/token_view.py b/backend/oauth/infrastructure/web/views/token_view.py
--- a/backend/oauth/infrastructure/web/views/token_view.py
+++ b/backend/oauth/infrastructure/web/views/token_view.py
@@ -1,9 +1,15 @@
 # oauth/infrastructure/web/views/token_view.py — el token endpoint, con los errores de RFC 8707 en JSON (módulo 104)
 # y, desde el 119, sin parámetros de autenticación repetidos
+# (y, desde el 123, tampoco los del token exchange)
 from django.http import JsonResponse
 from oauth2_provider import views as dot
 
-REPETIBLES_NO = ("client_assertion", "client_assertion_type", "client_id", "client_secret", "grant_type", "scope")
+REPETIBLES_NO = (
+    *("client_assertion", "client_assertion_type", "client_id", "client_secret", "grant_type", "scope"),
+    # Módulo 123 (RFC 8693 §2.1): el token de la persona y los tipos. resource y audience sí se pueden repetir (el
+    # grant exige uno solo, y lo dice con invalid_target)
+    *("subject_token", "subject_token_type", "requested_token_type", "actor_token", "actor_token_type"),
+)
 
 
 class TokenView(dot.TokenView):
```

Y el *discovery* publica los *grants* (RFC 8414 §2, `grant_types_supported`). 🔎 El *discovery* de OpenID Connect de DOT no lo emite (tampoco el *device code* del 90): un cliente que quisiera saber si el AS hace *token exchange* no tendría dónde mirarlo.

```diff
diff --git a/backend/oauth/infrastructure/web/views/descubrimiento_view.py b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
--- a/backend/oauth/infrastructure/web/views/descubrimiento_view.py
+++ b/backend/oauth/infrastructure/web/views/descubrimiento_view.py
@@ -1,6 +1,7 @@
-# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulos 90, 92 y 119)
+# oauth/infrastructure/web/views/descubrimiento_view.py — /.well-known/openid-configuration (módulos 90, 92, 119 y 123)
 import json
 
+from oauth2_provider.settings import oauth2_settings
 from oauth2_provider.views import ConnectDiscoveryInfoView
 
 from oauth.infrastructure.server.asercion_de_cliente import ALGORITMOS
@@ -28,5 +29,8 @@ class DescubrimientoView(ConnectDiscoveryInfoView):
         datos["token_endpoint_auth_signing_alg_values_supported"] = list(ALGORITMOS)
         # Ejercicio 1 del 119: dónde pregunta un resource server si un token sigue vivo (RFC 7662, RFC 8414 §2)
         datos["introspection_endpoint"] = self._get_endpoint_url(request, "introspect", required=True)
+        # Módulo 123: los grants que admite el token endpoint (RFC 8414 §2), con el token exchange (RFC 8693). Sin
+        # esto, un cliente no sabría que existe (el discovery de OIDC de DOT no lo publica)
+        datos["grant_types_supported"] = list(oauth2_settings.OAUTH2_GRANT_TYPES_SUPPORTED)
         respuesta.content = json.dumps(datos)
         return respuesta
```

## 3. El `subject_token`: de quién es y hasta cuándo vale

### 3.1 Los dos tipos que admite Gastos

Son URIs del registro de la IANA (RFC 8693 §3). Viven en `core/domain` porque los usan los dos lados: el AS para validar, y Django como cliente para decir qué *token* presenta (§8.1):

```python
# core/domain/enums/tipo_de_token.py — los tipos de token del token exchange (RFC 8693 §3) que usa Gastos (módulo 123)
from enum import StrEnum


class TipoDeToken(StrEnum):
    """Lo que dice `subject_token_type` (y `issued_token_type` en la respuesta). Son URIs del registro de la IANA."""

    JWT = "urn:ietf:params:oauth:token-type:jwt"  # el access token de la SPA (simplejwt): un JWT sin más
    ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"  # un access token del authorization server (gst_at_)
```

### 3.2 `sujeto_del_intercambio.py`

```python
# oauth/infrastructure/server/sujeto_del_intercambio.py — el `subject_token` del token exchange: de quién es y hasta
# cuándo vale (módulo 123)
#
# RFC 8693 §2.1: el servidor valida el subject_token según su tipo. Gastos admite dos, los dos con los que una persona
# llama a Django:
#   …:token-type:jwt           el access token de la SPA (simplejwt, RS256, 10 min). Lo comprueba la MISMA
#                              autenticación que la API (JWTConSesion): firma con la clave de la SPA y solo RS256 (un
#                              alg=none o un ID token del authorization server, firmado con otra clave y de otro
#                              emisor, no pasan), emisor, caducidad, que es un access y no un refresh, que su sesión no
#                              se ha cerrado (92b) y que la contraseña no ha cambiado. Además, su `aud` tiene que
#                              incluir la API de Django: es el token que la SPA le mandó a Django, no otro.
#   …:token-type:access_token  un gst_at_ de una aplicación (gastos-cli, el agente): opaco, se busca por su hash. Ni
#                              caducado ni revocado (DOT borra la fila al revocar), de una persona (uno de client
#                              credentials no tiene a nadie en cuyo nombre actuar) y para la API (sin `resource`: uno
#                              emitido para otro recurso, como el servidor MCP o un token ya intercambiado, no vale).
# Cualquier fallo es el mismo SujetoNoValido: el motivo va a la auditoría, no a quien pregunta.
import hashlib
from dataclasses import dataclass

from oauth2_provider.models import get_access_token_model
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken

from core.domain.enums.tipo_de_token import TipoDeToken
from oauth.infrastructure.server.generadores_de_tokens import PREFIJO_ACCESS
from usuarios.infrastructure.api.authentication.jwt_con_sesion import JWTConSesion

AUDIENCIA_DE_LA_API = "gastos-api"  # la de la API de Django en los JWT de la SPA (SIMPLE_JWT["AUDIENCE"])


class SujetoNoValido(Exception):  # noqa: N818 — el motivo va a la auditoría
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True, slots=True)
class Sujeto:
    usuario: object  # el User de Django
    scopes: frozenset[str] | None  # los del gst_at_; None: la sesión de la SPA (la persona misma, sin scopes)
    caduca: int  # epoch: el token emitido no puede vivir más
    sid: str | None  # la sesión de la SPA (92b); None con un gst_at_


def validar(token: str, tipo: TipoDeToken) -> Sujeto:
    if tipo is TipoDeToken.JWT:
        return _de_la_spa(token)
    return _de_una_aplicacion(token)


def _de_la_spa(token: str) -> Sujeto:
    if token.startswith(PREFIJO_ACCESS):
        raise SujetoNoValido("un gst_at_ con subject_token_type jwt")
    autenticacion = JWTConSesion()
    try:
        validado = autenticacion.get_validated_token(token.encode())
        usuario = autenticacion.get_user(validado)  # que existe, está activa y no ha cambiado la contraseña
    except InvalidToken as e:
        raise SujetoNoValido(f"JWT: {_mensaje(e)}") from None
    except AuthenticationFailed as e:  # la sesión cerrada (código sesion_cerrada), la cuenta, la contraseña…
        raise SujetoNoValido(f"JWT: {e.get_codes()}") from None
    aud = validado.get("aud")
    if AUDIENCIA_DE_LA_API not in ([aud] if isinstance(aud, str) else aud or []):
        raise SujetoNoValido(f"JWT para otra audiencia ({aud})")
    return Sujeto(usuario, None, int(validado["exp"]), str(validado["sid"]) if validado.get("sid") else None)


def _de_una_aplicacion(token: str) -> Sujeto:
    if not token.startswith(PREFIJO_ACCESS):
        raise SujetoNoValido("no es un gst_at_")
    checksum = hashlib.sha256(token.encode()).hexdigest()  # en la base de datos, solo el hash
    access = get_access_token_model().objects.select_related("user").filter(token_checksum=checksum).first()
    if access is None:
        raise SujetoNoValido("gst_at_ desconocido o revocado")
    if access.is_expired():
        raise SujetoNoValido("gst_at_ caducado")
    if access.user is None:
        raise SujetoNoValido("gst_at_ de un servicio: no hay persona")
    if not access.user.is_active:
        raise SujetoNoValido("cuenta desactivada")
    if access.resource:
        raise SujetoNoValido(f"gst_at_ para otro recurso ({', '.join(access.resource)})")
    return Sujeto(access.user, frozenset(access.scope.split()), int(access.expires.timestamp()), None)


def _mensaje(e: InvalidToken) -> str:
    detalle = e.detail if isinstance(e.detail, dict) else {}
    mensajes = detalle.get("messages") or []
    return str(mensajes[0].get("message")) if mensajes else str(detalle.get("detail", "no válido"))
```

- **El JWT de la SPA se valida con `JWTConSesion`**, la misma clase que autentica la API desde el 92b: `get_validated_token` (firma con la clave de la SPA, solo RS256, `iss`, `exp`, que es un *access* y no un *refresh*, y que su sesión no está cerrada, con la caché del 92b) y `get_user` (que la cuenta existe y está activa, y que la contraseña no ha cambiado). Reutilizarla no es comodidad: es la garantía de que **no hay dos formas de decidir si un *token* de la SPA vale**. Un ID token del AS (otra clave, otro emisor), un `alg=none` o un HS256 firmado con la clave pública caen ahí.
- **El `aud` tiene que incluir `gastos-api`.** El JWT de la SPA lleva dos audiencias (`gastos-api` y `gastos-estadisticas`), y solo se cambia el que la SPA mandó **a Django**. Un JWT firmado de verdad pero solo para estadísticas no vale (un test lo prueba). `JWTConSesion` no lo descarta: la API espera las dos audiencias (`SIMPLE_JWT["AUDIENCE"]`, 85), y PyJWT da por bueno el *token* que lleve **cualquiera** de ellas. Para la API es correcto; para cambiarlo, no: aquí se exige la de Django.
- **El `gst_at_` se busca por su *hash***, como hace la API (90): en la base de datos no hay *tokens*. Ni desconocido ni revocado (DOT borra la fila al revocar), ni caducado, **de una persona** (uno de *client credentials* no tiene a nadie en cuyo nombre actuar), de una cuenta activa y **sin `resource`**: uno emitido para otro recurso (el servidor MCP del 104, o un *token* ya intercambiado) no es un *token* de la API.
- **Cada *token* con su tipo.** Un `gst_at_` presentado como `jwt`, o un JWT como `access_token`, no vale: cada tipo se valida con sus reglas, y un tipo equivocado es un intento de que se aplique otra.
- **No hay cadenas en el servidor.** Un *token* ya intercambiado no es ni de la SPA ni un `gst_at_` sin `resource`: no se vuelve a cambiar. El `act` anidado del §0 es lo que verías si otro AS lo permitiera, y estadísticas está preparada para leerlo (§7).
- **Un solo error para todo** (`SujetoNoValido`), con el motivo para la auditoría. Al cliente, "El subject_token no vale.": decirle *por qué* (caducado, sesión cerrada, cuenta desactivada) es darle información sobre la cuenta de otra persona.

## 4. El *token* emitido

El mismo formato que el de servicio del 119 (RFC 9068: `typ: at+jwt`, la clave de OpenID Connect y su `kid`, `iss`, `aud`, `exp`, `jti`, `client_id`), con dos diferencias: el sujeto es **la persona** y `act` dice **quién actúa** por ella.

```diff
diff --git a/backend/oauth/infrastructure/server/tokens_de_servicio.py b/backend/oauth/infrastructure/server/tokens_de_servicio.py
index 0440570..635a223 100644
--- a/backend/oauth/infrastructure/server/tokens_de_servicio.py
+++ b/backend/oauth/infrastructure/server/tokens_de_servicio.py
@@ -1,4 +1,5 @@
-# oauth/infrastructure/server/tokens_de_servicio.py — el access token de un servicio: un JWT (RFC 9068) (módulo 119)
+# oauth/infrastructure/server/tokens_de_servicio.py — el access token de un servicio: un JWT (RFC 9068) (módulo 119);
+# desde el 123, también el de un servicio en nombre de una persona (token exchange, RFC 8693)
 #
 # Para los resource servers que NO son Django (el maquetador, estadísticas): lo comprueban en local, con la clave
 # pública del JWKS del servidor, sin preguntar a nadie. Los demás tokens siguen siendo opacos (gst_at_…): la API de
@@ -45,3 +46,32 @@ def firmar(request) -> str:
     if huella := huella_del_certificado(request.headers):
         claims["cnf"] = {"x5t#S256": huella}
     return jwt.encode(claims, pem, algorithm="RS256", headers={"typ": TYP, "kid": _kid(pem)})
+
+
+def firmar_en_nombre_de(
+    *, actor: str, persona: int, audiencia: str, scopes: list[str], vida: int, sid: str | None
+) -> tuple[str, str]:
+    """Módulo 123: el JWT de un token exchange (RFC 8693 §4.1) y su jti. El mismo formato que los de servicio (RFC
+    9068: typ, iss, aud, exp, jti, client_id), pero el sujeto es la PERSONA y `act` dice quién actúa por ella:
+
+        {"sub": "7", "client_id": "gastos-backend", "act": {"sub": "gastos-backend"}, "aud": …, "scope": "gastos:leer"}
+
+    Es delegación, no suplantación: el servicio que lo recibe sabe que no es la persona quien llama, sino
+    gastos-backend en su nombre. `sid`, si el token de partida era de una sesión de la SPA: un servicio que recibe las
+    sesiones cerradas (estadísticas, por gastos.sesiones) lo rechaza en cuanto se cierra, sin esperar a su exp."""
+    pem = oauth2_settings.OIDC_RSA_PRIVATE_KEY
+    ahora, jti = int(time.time()), uuid.uuid4().hex
+    claims = {
+        "iss": oauth2_settings.OIDC_ISS_ENDPOINT,
+        "sub": str(persona),
+        "client_id": actor,  # RFC 9068 §2.2: el cliente que pidió el token (aquí, el actor)
+        "act": {"sub": actor},  # RFC 8693 §4.1: el actor ACTUAL; uno anidado dentro serían actores anteriores
+        "aud": audiencia,
+        "scope": " ".join(scopes),
+        "iat": ahora,
+        "exp": ahora + vida,  # vida: ni más de 5 minutos ni más que el token de partida (IntercambioDeTokens)
+        "jti": jti,
+    }
+    if sid:
+        claims["sid"] = sid
+    return jwt.encode(claims, pem, algorithm="RS256", headers={"typ": TYP, "kid": _kid(pem)}), jti
```

- **`sub` = la persona**, como texto (RFC 7519: `sub` es una cadena). Estadísticas lo convierte en número y rechaza uno que no lo sea (§7.2).
- **`client_id` = el actor.** RFC 9068 §2.2 lo exige (el cliente que pidió el *token*), y coincide con `act.sub`.
- **`act` = `{"sub": "gastos-backend"}`**: el actor actual. Es lo que hace de esto una **delegación** y no una suplantación (el ejercicio 1 quita `act` para ver la diferencia).
- **`sid`**, si el *token* de partida era de una sesión de la SPA: es lo que deja a estadísticas cortarlo cuando la sesión se cierra (§6, §7).
- **Sin un *claim* del hogar.** Estadísticas resuelve la pertenencia como siempre, con la persona y el hogar de la URL. Poner el hogar en el *token* sería volver a que Django decida.

## 5. La política y la auditoría, en el dominio de `oauth`

### 5.1 La política: `intercambio.py`

Funciones puras del dominio, sin Django, como las de audiencias del 119:

```python
# oauth/domain/services/intercambio.py — la política de token exchange (RFC 8693): qué cliente puede pedir un token
# EN NOMBRE de una persona, para qué servicio y con qué scopes (módulo 123)
#
# RFC 8693 deja la política al servidor: cómo valida el token de partida y a quién deja cambiarlo por qué (§2.1, §5).
# La de Gastos, como una tabla por cliente (ClienteOAuth.intercambios):
#
#   gastos-backend → {"https://estadisticas.gastos.internal": {"gastos:leer"}}
#
# Denegado por defecto: un cliente sin entradas no cambia tokens (unauthorized_client), y uno con entradas, solo para
# esas audiencias (invalid_target) y esos scopes (invalid_scope). Es la alternativa a `may_act` (§4.4), que pondría la
# lista de actores DENTRO del token de la persona: los JWT de la SPA no lo llevan y los gst_at_ son opacos, así que
# aquí manda el servidor.
#
# Y el scope del token emitido nunca pasa de lo que la persona tenía: el de un gst_at_ es el suyo (con sus implicados:
# gastos:escribir incluye gastos:leer); la sesión de la SPA no lleva scopes (es la propia persona), así que puede los
# de la API. El rol en el hogar lo sigue decidiendo el servicio de destino con la persona.
from collections.abc import Iterable, Mapping

from oauth.domain.exceptions.audiencia_no_valida_exception import AudienciaNoValidaException
from oauth.domain.exceptions.intercambio_denegado_exception import IntercambioDenegadoException
from oauth.domain.exceptions.intercambio_no_valido_exception import IntercambioNoValidoException
from oauth.domain.services.audiencias import validar_audiencia
from oauth.domain.services.scopes import DE_LA_API, con_implicados

Politica = Mapping[str, frozenset[str]]


def validar_politica(intercambios: Mapping[str, Iterable[str]]) -> dict[str, frozenset[str]]:
    """La política en forma canónica (las audiencias como validar_audiencia), o IntercambioNoValidoException. Solo
    scopes de la API de una persona: un token en nombre de alguien no lleva scopes de servicio."""
    canonica = {}
    for audiencia, scopes in intercambios.items():
        scopes = frozenset(scopes)
        if not scopes or not scopes <= DE_LA_API:
            raise IntercambioNoValidoException(f"{audiencia}: solo scopes de la API ({', '.join(sorted(DE_LA_API))}).")
        try:
            canonica[validar_audiencia(audiencia)] = scopes
        except AudienciaNoValidaException as e:  # el mismo error, con el campo de esta tabla
            raise IntercambioNoValidoException(f"{audiencia}: no es una audiencia válida.") from e
    if len(canonica) != len(intercambios):
        raise IntercambioNoValidoException("Dos audiencias que son la misma URL.")
    return canonica


def exigir_audiencia(politica: Politica, audiencia: str) -> None:
    """Antes de mirar el token de la persona: si el cliente no puede, ni se abre."""
    if not politica:
        raise IntercambioDenegadoException("unauthorized_client", "Este cliente no puede actuar en nombre de nadie.")
    if audiencia not in politica:
        raise IntercambioDenegadoException("invalid_target", "Este cliente no puede pedir tokens para ese servicio.")


def scopes_del_sujeto(scopes: frozenset[str] | None) -> frozenset[str]:
    """Lo máximo que puede llevar un token en nombre de la persona. None: la sesión de la SPA (sin scopes)."""
    return DE_LA_API if scopes is None else frozenset(con_implicados(scopes)) & DE_LA_API


def scopes_concedidos(
    politica: Politica, audiencia: str, pedidos: frozenset[str], del_sujeto: frozenset[str]
) -> frozenset[str]:
    """Los scopes del token emitido: los pedidos, si caben en la política Y en lo que tenía la persona. Iguales o
    menos, nunca más: RFC 8693 deja a la política del servidor qué scopes concede (§2.1, §5), y la nuestra no deja
    ampliar (el token emitido no puede más que el de partida)."""
    exigir_audiencia(politica, audiencia)
    if not pedidos:
        raise IntercambioDenegadoException("invalid_scope", "Pide los scopes: sin scope no hay token.")
    if not pedidos <= politica[audiencia]:
        raise IntercambioDenegadoException("invalid_scope", "Un scope que la política no da para ese servicio.")
    if not pedidos <= del_sujeto:
        raise IntercambioDenegadoException("invalid_scope", "Más scopes que los del token de la persona.")
    return pedidos
```

```python
# oauth/domain/exceptions/intercambio_denegado_exception.py (módulo 123)
from core.domain.exceptions.dominio_exception import DominioException


class IntercambioDenegadoException(DominioException):
    """La política de token exchange dice que no. `error` es el código de RFC 6749/8693 con el que responde el token
    endpoint (unauthorized_client, invalid_target o invalid_scope); `mensaje`, el porqué (va a la auditoría)."""

    codigo = "intercambio_denegado"
    status = 400
    mensaje = "Este cliente no puede pedir ese token en nombre de nadie."

    def __init__(self, error: str, mensaje: str):
        super().__init__(mensaje)
        self.error = error
```

```python
# oauth/domain/exceptions/intercambio_no_valido_exception.py (módulo 123)
from core.domain.exceptions.validacion_exception import ValidacionException


class IntercambioNoValidoException(ValidacionException):
    campo = "intercambios"
    mensaje = "Intercambio no válido: una audiencia (https://servicio…) y scopes de la API de una persona."
```

- **`exigir_audiencia`** es la que el *grant* llama **antes** de abrir el *subject*; `scopes_concedidos` la repite (una función que concede tiene que poder llamarse sola sin saltarse la política).
- **`scopes_del_sujeto`**: lo máximo que puede llevar un *token* en nombre de esa persona. Con un `gst_at_`, sus *scopes* con los implicados (`gastos:escribir` incluye `gastos:leer`, la regla del 90), limitados a los de la API; con la sesión de la SPA, todos los de la API.
- **Tres comprobaciones de *scopes*, tres mensajes**: sin *scope*, uno que la política no da, uno que el *token* de partida no tenía. Los tres son `invalid_scope` para el cliente; el mensaje distinto va a la auditoría.

### 5.2 La política al registrar un cliente

`ClienteNuevo` (90, 119) gana `intercambios`, validados con `validar_politica` y **solo para clientes de servicio**: una aplicación de una persona (`gastos-cli`) no actúa en nombre de otras.

```diff
diff --git a/backend/oauth/domain/bo/cliente_nuevo.py b/backend/oauth/domain/bo/cliente_nuevo.py
index 9184c21..378adaf 100644
--- a/backend/oauth/domain/bo/cliente_nuevo.py
+++ b/backend/oauth/domain/bo/cliente_nuevo.py
@@ -1,4 +1,5 @@
-# oauth/domain/bo/cliente_nuevo.py — una aplicación cliente que se registra en el authorization server (módulos 90 y 119)
+# oauth/domain/bo/cliente_nuevo.py — una aplicación cliente que se registra en el authorization server (módulos 90, 119 y
+# 123)
 import re
 from collections.abc import Mapping
 from dataclasses import dataclass, field
@@ -10,6 +11,7 @@ from oauth.domain.exceptions.nombre_obligatorio_exception import NombreObligator
 from oauth.domain.exceptions.redirect_uri_no_valida_exception import RedirectUriNoValidaException
 from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
 from oauth.domain.services.audiencias import validar_audiencia
+from oauth.domain.services.intercambio import validar_politica
 from oauth.domain.services.jwks import validar_jwks
 from oauth.domain.services.redirect_uris import validar_redirect_uri
 
@@ -30,6 +32,9 @@ class ClienteNuevo:
     audiencias: Mapping[str, frozenset[str]] = field(default_factory=dict)
     # Módulo 119, solo los de SERVICIO: sus claves PÚBLICAS (private_key_jwt, RFC 7523). Con ellas, ni secreto
     jwks: dict | None = None
+    # Módulo 123, solo los de SERVICIO: para qué servicios puede pedir un token EN NOMBRE de una persona (token
+    # exchange) y con qué scopes de la API. Vacío: ninguno (denegado por defecto)
+    intercambios: Mapping[str, frozenset[str]] = field(default_factory=dict)
 
     def __post_init__(self):
         if not self.nombre.strip():
@@ -47,8 +52,8 @@ class ClienteNuevo:
             raise RedirectUriNoValidaException("Hace falta al menos una redirect URI.")
         for uri in self.redirect_uris:
             validar_redirect_uri(uri)
-        if (self.audiencias or self.jwks is not None) and self.tipo is not TipoCliente.SERVICIO:
-            raise ScopesNoValidosException("Solo un cliente de servicio tiene audiencias y claves propias.")
+        if (self.audiencias or self.jwks is not None or self.intercambios) and self.tipo is not TipoCliente.SERVICIO:
+            raise ScopesNoValidosException("Solo un cliente de servicio tiene audiencias, claves e intercambios.")
         canonicas = {}
         for audiencia, scopes in self.audiencias.items():
             if not scopes or not scopes <= self.scopes:  # los de cada audiencia, de entre los del cliente
@@ -59,6 +64,7 @@ class ClienteNuevo:
         object.__setattr__(self, "audiencias", canonicas)  # frozen: se guardan ya en su forma canónica
         if self.jwks is not None:
             object.__setattr__(self, "jwks", validar_jwks(self.jwks))
+        object.__setattr__(self, "intercambios", validar_politica(self.intercambios))
 
     @property
     def con_claves(self) -> bool:
```

```diff
diff --git a/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py b/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
index d9e2bf8..f88791f 100644
--- a/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
+++ b/backend/oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py
@@ -1,4 +1,4 @@
-# oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py (módulos 90 y 119)
+# oauth/application/registrar_cliente_use_case/dtos/registrar_cliente_input_dto.py (módulos 90, 119 y 123)
 from collections.abc import Mapping
 from dataclasses import dataclass, field
 
@@ -14,3 +14,4 @@ class RegistrarClienteInputDTO:
     client_id: str | None = None
     audiencias: Mapping[str, frozenset[str]] = field(default_factory=dict)  # módulo 119: resource → scopes
     jwks: dict | None = None  # módulo 119: sus claves públicas (private_key_jwt)
+    intercambios: Mapping[str, frozenset[str]] = field(default_factory=dict)  # módulo 123: audiencia → scopes
```

```diff
diff --git a/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py b/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
index e5380a8..3f2483b 100644
--- a/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
+++ b/backend/oauth/application/registrar_cliente_use_case/registrar_cliente_use_case.py
@@ -23,6 +23,7 @@ class RegistrarClienteUseCase(IRegistrarClienteUseCase):
             client_id=entrada.client_id,
             audiencias=dict(entrada.audiencias),
             jwks=entrada.jwks,
+            intercambios=dict(entrada.intercambios),
         )
         with self.uow:
             if cliente.client_id is not None and self.clientes.existe(cliente.client_id):
```

### 5.3 Dar o quitar la política a un cliente ya registrado

`gastos-backend` existe desde el 119, sin política. Dársela es una decisión de quien opera el servidor, con las mismas reglas que al registrarlo, y es un *use case* propio (con su interfaz y su DTO, como todos desde el 88):

```python
# oauth/application/cambiar_intercambios_de_cliente_use_case/dtos/cambiar_intercambios_de_cliente_input_dto.py
# (módulo 123)
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CambiarIntercambiosDeClienteInputDTO:
    client_id: str
    poner: Mapping[str, frozenset[str]] = field(default_factory=dict)  # audiencia → scopes (sustituye los que tenga)
    quitar: tuple[str, ...] = ()  # audiencias que ya no
```

```python
# oauth/application/cambiar_intercambios_de_cliente_use_case/i_cambiar_intercambios_de_cliente_use_case.py (módulo 123)
from abc import ABC, abstractmethod

from oauth.application.cambiar_intercambios_de_cliente_use_case.dtos.cambiar_intercambios_de_cliente_input_dto import (
    CambiarIntercambiosDeClienteInputDTO,
)


class ICambiarIntercambiosDeClienteUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: CambiarIntercambiosDeClienteInputDTO) -> dict[str, frozenset[str]]:
        """La política que le queda."""
```

```python
# oauth/application/cambiar_intercambios_de_cliente_use_case/cambiar_intercambios_de_cliente_use_case.py — la política
# de token exchange de un cliente ya registrado (módulo 123)
#
# Un cliente registrado antes (gastos-backend, desde el 119) no tiene política: no cambia tokens (denegado por
# defecto). Darle una entrada, o quitársela, es una decisión de quien opera el servidor, con las mismas reglas que al
# registrarlo (validar_politica: solo de servicio, audiencias válidas, scopes de la API de una persona).
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from oauth.application.cambiar_intercambios_de_cliente_use_case.dtos.cambiar_intercambios_de_cliente_input_dto import (
    CambiarIntercambiosDeClienteInputDTO,
)
from oauth.application.cambiar_intercambios_de_cliente_use_case.i_cambiar_intercambios_de_cliente_use_case import (
    ICambiarIntercambiosDeClienteUseCase,
)
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
from oauth.domain.services.audiencias import canonica
from oauth.domain.services.intercambio import validar_politica


class CambiarIntercambiosDeClienteUseCase(ICambiarIntercambiosDeClienteUseCase):
    def __init__(self, *, clientes: IClienteCommandRepository, uow: IUnidadDeTrabajo):
        self.clientes, self.uow = clientes, uow

    def ejecutar(self, entrada: CambiarIntercambiosDeClienteInputDTO) -> dict[str, frozenset[str]]:
        with self.uow:
            tipo, politica = self.clientes.intercambios(entrada.client_id)
            if not entrada.poner and not entrada.quitar:
                return politica
            if tipo is not TipoCliente.SERVICIO:
                raise ScopesNoValidosException("Solo un cliente de servicio tiene intercambios.")
            nueva = {a: s for a, s in politica.items() if a not in {canonica(q) for q in entrada.quitar}}
            nueva = validar_politica(nueva | validar_politica(entrada.poner))
            self.clientes.guardar_intercambios(entrada.client_id, nueva)
            return nueva
```

Los dos ficheros `__init__.py` del paquete del *use case* y de `dtos/` están vacíos. El repositorio gana dos métodos; el del ORM lee la fila con `select_for_update` (dos cambios a la vez no se pisan) y guarda los *scopes* ordenados. `intercambios()` lanza `ClienteNoEncontradoException` (la del §2.3 del 119) si el cliente no existe, así que el repositorio la importa (si hiciste el ejercicio 2 del 119, ese `import` ya lo tienes):

```diff
diff --git a/backend/oauth/domain/repositories/i_cliente_command_repository.py b/backend/oauth/domain/repositories/i_cliente_command_repository.py
index efb5ef8..2e5f97e 100644
--- a/backend/oauth/domain/repositories/i_cliente_command_repository.py
+++ b/backend/oauth/domain/repositories/i_cliente_command_repository.py
@@ -1,7 +1,8 @@
-# oauth/domain/repositories/i_cliente_command_repository.py — las aplicaciones registradas (módulos 90 y 119)
+# oauth/domain/repositories/i_cliente_command_repository.py — las aplicaciones registradas (módulos 90, 119 y 123)
 from abc import ABC, abstractmethod
 
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
+from oauth.domain.enums.tipo_cliente import TipoCliente
 from oauth.domain.vo.credenciales import Credenciales
 
 
@@ -22,3 +23,11 @@ class IClienteCommandRepository(ABC):
 
     @abstractmethod
     def guardar_jwks(self, client_id: str, jwks: dict) -> None: ...
+
+    # Módulo 123: la política de token exchange de un cliente
+    @abstractmethod
+    def intercambios(self, client_id: str) -> tuple[TipoCliente, dict[str, frozenset[str]]]:
+        """Su tipo y su política (vacía: ninguna). ClienteNoEncontradoException si no existe."""
+
+    @abstractmethod
+    def guardar_intercambios(self, client_id: str, intercambios: dict[str, frozenset[str]]) -> None: ...
```

```diff
diff --git a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
--- a/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
+++ b/backend/oauth/infrastructure/database/repositories/cliente_command_repository_orm.py
@@ -1,10 +1,11 @@
-# oauth/infrastructure/database/repositories/cliente_command_repository_orm.py — IClienteCommandRepository con las Application de django-oauth-toolkit (módulos 90 y 119)
+# oauth/infrastructure/database/repositories/cliente_command_repository_orm.py — IClienteCommandRepository con las Application de django-oauth-toolkit (módulos 90, 119 y 123)
 from django.db import IntegrityError, transaction
 from oauth2_provider.generators import generate_client_secret
 from oauth2_provider.models import get_application_model
 
 from oauth.domain.bo.cliente_nuevo import ClienteNuevo
 from oauth.domain.enums.tipo_cliente import TipoCliente
+from oauth.domain.exceptions.cliente_no_encontrado_exception import ClienteNoEncontradoException
 from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
 from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
 from oauth.domain.vo.credenciales import Credenciales
@@ -57,6 +58,7 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
             scopes=sorted(cliente.scopes),
             audiencias={a: sorted(s) for a, s in cliente.audiencias.items()},
             jwks=cliente.jwks,
+            intercambios={a: sorted(s) for a, s in cliente.intercambios.items()},
         )
         return Credenciales(client_id=aplicacion.client_id, client_secret=visible or None)
 
@@ -69,3 +71,14 @@ class ClienteCommandRepositoryORM(IClienteCommandRepository):
 
     def guardar_jwks(self, client_id, jwks):
         ClienteOAuthModel.objects.filter(aplicacion__client_id=client_id).update(jwks=jwks)
+
+    # ── Módulo 123 ──
+    def intercambios(self, client_id):
+        cliente = ClienteOAuthModel.objects.select_for_update().filter(aplicacion__client_id=client_id).first()
+        if cliente is None:
+            raise ClienteNoEncontradoException()
+        return TipoCliente(cliente.tipo), {a: frozenset(s) for a, s in (cliente.intercambios or {}).items()}
+
+    def guardar_intercambios(self, client_id, intercambios):
+        datos = {a: sorted(s) for a, s in intercambios.items()}
+        ClienteOAuthModel.objects.filter(aplicacion__client_id=client_id).update(intercambios=datos)
```

```diff
diff --git a/backend/oauth/infrastructure/container.py b/backend/oauth/infrastructure/container.py
index 500024a..2c7e2ae 100644
--- a/backend/oauth/infrastructure/container.py
+++ b/backend/oauth/infrastructure/container.py
@@ -1,4 +1,4 @@
-# oauth/infrastructure/container.py — composition root del authorization server (módulo 90)
+# oauth/infrastructure/container.py — composition root del authorization server (módulos 90, 119 y 123)
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
 from oauth.application.cambiar_claves_de_cliente_use_case.cambiar_claves_de_cliente_use_case import (
     CambiarClavesDeClienteUseCase,
@@ -6,6 +6,12 @@ from oauth.application.cambiar_claves_de_cliente_use_case.cambiar_claves_de_clie
 from oauth.application.cambiar_claves_de_cliente_use_case.i_cambiar_claves_de_cliente_use_case import (
     ICambiarClavesDeClienteUseCase,
 )
+from oauth.application.cambiar_intercambios_de_cliente_use_case.cambiar_intercambios_de_cliente_use_case import (
+    CambiarIntercambiosDeClienteUseCase,
+)
+from oauth.application.cambiar_intercambios_de_cliente_use_case.i_cambiar_intercambios_de_cliente_use_case import (
+    ICambiarIntercambiosDeClienteUseCase,
+)
 from oauth.application.listar_aplicaciones_conectadas_use_case.i_listar_aplicaciones_conectadas_use_case import (
     IListarAplicacionesConectadasUseCase,
 )
@@ -37,3 +43,7 @@ def listar_aplicaciones_conectadas() -> IListarAplicacionesConectadasUseCase:  #
 
 def cambiar_claves_de_cliente() -> ICambiarClavesDeClienteUseCase:  # ejercicio 2 del 119
     return CambiarClavesDeClienteUseCase(clientes=ClienteCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
+
+
+def cambiar_intercambios_de_cliente() -> ICambiarIntercambiosDeClienteUseCase:  # módulo 123
+    return CambiarIntercambiosDeClienteUseCase(clientes=ClienteCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
```

### 5.4 Persistencia: la política y la auditoría

La política, en la fila de `ClienteOAuth` (un JSON audiencia → *scopes*, vacío por defecto):

```diff
diff --git a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
index 58bed3f..911ac3b 100644
--- a/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
+++ b/backend/oauth/infrastructure/database/models/cliente_oauth_model.py
@@ -1,4 +1,4 @@
-# oauth/infrastructure/database/models/cliente_oauth_model.py — lo que Gastos añade a cada Application de django-oauth-toolkit (módulos 90 y 119)
+# oauth/infrastructure/database/models/cliente_oauth_model.py — lo que Gastos añade a cada Application de django-oauth-toolkit (módulos 90, 119 y 123)
 from django.contrib.postgres.fields import ArrayField
 from django.db import models
 from django.utils import timezone
@@ -25,6 +25,9 @@ class ClienteOAuth(models.Model):
     # Módulo 119: sus claves PÚBLICAS (un JWKS, RFC 7517) para private_key_jwt. Varias a la vez, cada una con su kid:
     # así se rota sin cortes (se añade la nueva, el cliente pasa a firmar con ella y se retira la vieja)
     jwks = models.JSONField(_("claves públicas (JWKS)"), null=True, blank=True)
+    # Módulo 123, los de servicio: la política de token exchange (RFC 8693). {"https://estadisticas.gastos.internal":
+    # ["gastos:leer"]}: para qué servicio puede pedir un token EN NOMBRE de una persona y con qué scopes. Vacío: nada
+    intercambios = models.JSONField(_("intercambios de tokens"), default=dict, blank=True)
     creado = models.DateTimeField(default=timezone.now)
 
     class Meta:
```

La auditoría, un modelo nuevo. `usuario_id` es un número y no una FK: la auditoría no depende de que la cuenta siga existiendo. La FK es al *token* emitido, con `SET_NULL`: borrar la fila de DOT (revocar) deja la auditoría.

```python
# oauth/infrastructure/database/models/intercambio_de_token_model.py — la auditoría del token exchange (módulo 123)
from django.db import models
from django.utils import timezone


class IntercambioDeToken(models.Model):
    """Cada petición de token exchange de un cliente autenticado, concedida o no: quién actuó (el cliente), en nombre
    de quién, para qué servicio, con qué scopes y qué se decidió. Nunca un token: de lo emitido, su jti.

    `sid`: la sesión de la SPA del token de partida. Al cerrarla, los tokens emitidos desde ella se borran (los que
    se comprueban preguntando al servidor dejan de valer al momento; un JWT ya entregado vale hasta su exp, como mucho
    5 minutos, salvo en los servicios que reciben las sesiones cerradas, como estadísticas, que también lo rechazan)."""

    creado = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.CharField(max_length=100)  # el client_id autenticado: quien actúa
    usuario_id = models.BigIntegerField(null=True)  # la persona; None si se denegó antes de leer su token
    audiencia = models.CharField(max_length=200)
    scopes = models.CharField(max_length=200, blank=True)  # los pedidos (concedido: los del token)
    tipo_de_sujeto = models.CharField(max_length=60, blank=True)  # subject_token_type
    sid = models.CharField(max_length=64, blank=True, db_index=True)
    resultado = models.CharField(max_length=30)  # "concedido" o el código de error (invalid_request…)
    motivo = models.CharField(max_length=200, blank=True)
    jti = models.CharField(max_length=64, blank=True)
    # El token emitido (la fila de DOT, con su hash): borrarlo es revocarlo (introspección: active=false)
    token = models.ForeignKey(
        "oauth2_provider.AccessToken", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        verbose_name = "intercambio de token"
        verbose_name_plural = "intercambios de tokens"

    def __str__(self):
        return f"{self.actor} por {self.usuario_id} → {self.audiencia}: {self.resultado}"
```

```diff
diff --git a/backend/oauth/models.py b/backend/oauth/models.py
index 69a392e..e290b5c 100644
--- a/backend/oauth/models.py
+++ b/backend/oauth/models.py
@@ -1,6 +1,7 @@
 # oauth/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models). Viven en
-# infrastructure/database/models/, uno por archivo; este módulo es la puerta de entrada (módulos 87, 90 y 92).
+# infrastructure/database/models/, uno por archivo; este módulo es la puerta de entrada (módulos 87, 90, 92 y 123).
 from oauth.infrastructure.database.models.autenticacion_de_concesion_model import AutenticacionDeConcesion
 from oauth.infrastructure.database.models.cliente_oauth_model import ClienteOAuth
+from oauth.infrastructure.database.models.intercambio_de_token_model import IntercambioDeToken
 
-__all__ = ["AutenticacionDeConcesion", "ClienteOAuth"]
+__all__ = ["AutenticacionDeConcesion", "ClienteOAuth", "IntercambioDeToken"]
```

Con el ajuste del §2.1 y los dos modelos, genera la migración desde `backend/`:

```bash
uv run python manage.py makemigrations oauth --name intercambios_de_tokens
```

En el repo es `oauth/migrations/0005_intercambios_de_tokens.py` (el número y la dependencia son los de tu última migración de `oauth`: la `0002_dispositivo` es del ejercicio 3 del 90):

```python
# backend/oauth/migrations/0005_intercambios_de_tokens.py
# Generated by Django 6.1.2 on 2026-11-26 13:41

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("oauth", "0004_audiencias_y_claves"),
        migrations.swappable_dependency(settings.OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="clienteoauth",
            name="intercambios",
            field=models.JSONField(
                blank=True, default=dict, verbose_name="intercambios de tokens"
            ),
        ),
        migrations.CreateModel(
            name="IntercambioDeToken",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "creado",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.now
                    ),
                ),
                ("actor", models.CharField(max_length=100)),
                ("usuario_id", models.BigIntegerField(null=True)),
                ("audiencia", models.CharField(max_length=200)),
                ("scopes", models.CharField(blank=True, max_length=200)),
                ("tipo_de_sujeto", models.CharField(blank=True, max_length=60)),
                ("sid", models.CharField(blank=True, db_index=True, max_length=64)),
                ("resultado", models.CharField(max_length=30)),
                ("motivo", models.CharField(blank=True, max_length=200)),
                ("jti", models.CharField(blank=True, max_length=64)),
                (
                    "token",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "intercambio de token",
                "verbose_name_plural": "intercambios de tokens",
            },
        ),
    ]
```

Y aplícala, que las órdenes del §5.5 y el *grant* ya leen las columnas nuevas:

```bash
uv run python manage.py migrate
```

En *staging* y en producción la aplica el paso `migrate` del despliegue.

### 5.5 Las órdenes

`crear_cliente_oauth --intercambio`, para registrar un cliente ya con política (la misma forma `URL=scope` que `--audiencia`):

```diff
diff --git a/backend/oauth/management/commands/crear_cliente_oauth.py b/backend/oauth/management/commands/crear_cliente_oauth.py
index bd85a35..379d53a 100644
--- a/backend/oauth/management/commands/crear_cliente_oauth.py
+++ b/backend/oauth/management/commands/crear_cliente_oauth.py
@@ -1,11 +1,13 @@
-# oauth/management/commands/crear_cliente_oauth.py — registrar una aplicación cliente (módulos 90 y 119)
+# oauth/management/commands/crear_cliente_oauth.py — registrar una aplicación cliente (módulos 90, 119 y 123)
 #
 # Módulo 119, el cliente de Django para llamar a los otros servicios (sin secreto: private_key_jwt):
 #   manage.py generar_clave_de_servicio --jwks gastos-backend.jwks.json      (la privada, a GASTOS_BACKEND_CLAVE_OAUTH)
 #   manage.py crear_cliente_oauth "Gastos (backend)" --tipo servicio --client-id gastos-backend \
 #     --scopes "maquetador:maquetar estadisticas:informes" \
 #     --audiencia https://maquetador.gastos.internal=maquetador:maquetar \
-#     --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks gastos-backend.jwks.json
+#     --audiencia https://estadisticas.gastos.internal=estadisticas:informes --jwks gastos-backend.jwks.json \
+#     --intercambio https://estadisticas.gastos.internal=gastos:leer       (módulo 123: la vista previa, en nombre de
+#                                                                           la persona que la pide)
 import json
 import sys
 
@@ -34,13 +36,22 @@ class Command(BaseCommand):
             metavar="URL=SCOPE[,SCOPE…]",
             help="módulo 119, servicios: un resource que puede pedir y sus scopes (se repite por cada servicio)",
         )
+        parser.add_argument(
+            "--intercambio",
+            action="append",
+            default=[],
+            dest="intercambios",
+            metavar="URL=SCOPE[,SCOPE…]",
+            help="módulo 123, servicios: un servicio para el que puede pedir tokens en nombre de una persona (token "
+            "exchange) y con qué scopes de la API; se repite",
+        )
         parser.add_argument(
             "--jwks",
             metavar="ARCHIVO",
             help="módulo 119, servicios: sus claves públicas (private_key_jwt); - lee stdin",
         )
 
-    def handle(self, nombre, tipo, scopes, redirect_uris, client_id, audiencias, jwks, **opciones):
+    def handle(self, nombre, tipo, scopes, redirect_uris, client_id, audiencias, intercambios, jwks, **opciones):
         entrada = RegistrarClienteInputDTO(
             nombre,
             TipoCliente(tipo),
@@ -49,6 +60,7 @@ class Command(BaseCommand):
             client_id,
             audiencias=_audiencias(audiencias),
             jwks=_jwks(jwks),
+            intercambios=_audiencias(intercambios, opcion="--intercambio"),
         )
         try:
             credenciales = container.registrar_cliente().ejecutar(entrada)
@@ -60,12 +72,12 @@ class Command(BaseCommand):
             self.stdout.write(self.style.WARNING("Guárdalo ahora: solo se guarda su hash y no se puede volver a ver."))
 
 
-def _audiencias(valores: list[str]) -> dict[str, frozenset[str]]:
+def _audiencias(valores: list[str], opcion="--audiencia") -> dict[str, frozenset[str]]:
     audiencias = {}
     for valor in valores:
         url, signo, scopes = valor.partition("=")
         if not signo or not scopes:
-            raise CommandError(f"--audiencia {valor!r}: URL=scope[,scope…]")
+            raise CommandError(f"{opcion} {valor!r}: URL=scope[,scope…]")
         audiencias[url] = frozenset(scopes.split(","))
     return audiencias
 
```

Y `intercambios_de_cliente`, para los ya registrados. Sin opciones, lista la política; con `--poner` o `--quitar`, la cambia y la lista:

```python
# oauth/management/commands/intercambios_de_cliente.py — la política de token exchange de un cliente ya registrado
# (módulo 123; el paso, en docs/runbook.md)
#
#   manage.py intercambios_de_cliente gastos-backend                                         # la que tiene
#   manage.py intercambios_de_cliente gastos-backend --poner https://estadisticas.gastos.internal=gastos:leer
#   manage.py intercambios_de_cliente gastos-backend --quitar https://estadisticas.gastos.internal
from django.core.management import BaseCommand, CommandError

from core.domain.exceptions.dominio_exception import DominioException
from oauth.application.cambiar_intercambios_de_cliente_use_case.dtos.cambiar_intercambios_de_cliente_input_dto import (
    CambiarIntercambiosDeClienteInputDTO,
)
from oauth.infrastructure import container
from oauth.management.commands.crear_cliente_oauth import _audiencias


class Command(BaseCommand):
    help = "Lista, pone o quita para qué servicios puede un cliente pedir tokens en nombre de una persona."

    def add_arguments(self, parser):
        parser.add_argument("client_id")
        parser.add_argument("--poner", action="append", default=[], metavar="URL=SCOPE[,SCOPE…]")
        parser.add_argument("--quitar", action="append", default=[], metavar="URL")

    def handle(self, client_id, poner, quitar, **opciones):
        entrada = CambiarIntercambiosDeClienteInputDTO(client_id, _audiencias(poner, "--poner"), tuple(quitar))
        try:
            politica = container.cambiar_intercambios_de_cliente().ejecutar(entrada)
        except DominioException as e:
            raise CommandError(e.mensaje) from e
        for audiencia, scopes in sorted(politica.items()):
            self.stdout.write(f"{audiencia}={','.join(sorted(scopes))}")
```

### 5.6 `anonimizar`

La auditoría guarda quién vio qué y desde qué sesión: el `anonimizar` del 86 la borra. 🔎 Si no se clasifica, `test_cada_modelo_con_texto_esta_clasificado` (86) falla: el test que obliga a decidir qué se hace con cada modelo nuevo con texto hace exactamente su trabajo.

```diff
diff --git a/backend/core/management/commands/anonimizar.py b/backend/core/management/commands/anonimizar.py
index 242f96f..83c16b6 100644
--- a/backend/core/management/commands/anonimizar.py
+++ b/backend/core/management/commands/anonimizar.py
@@ -43,7 +43,7 @@ from finanzas.models import Cuenta, Movimiento
 from hogares.models import Hogar, Invitacion
 from importaciones.models import Importacion
 from notificaciones.models import Notificacion
-from oauth.models import AutenticacionDeConcesion
+from oauth.models import AutenticacionDeConcesion, IntercambioDeToken
 from tickets.models import Ticket
 from usuarios.models import (
     CodigoRecuperacion,
@@ -76,6 +76,7 @@ TRATADOS = {
     "notificaciones.Notificacion",
     "eventos.EventoPendiente",
     "oauth.AutenticacionDeConcesion",
+    "oauth.IntercambioDeToken",
     "asistente.Carpeta",
     "asistente.Conversacion",
     "asistente.Mensaje",
@@ -158,6 +159,8 @@ class Command(BaseCommand):
                 "passkeys": Passkey.objects.all().delete()[0] + ManijaWebAuthn.objects.all().delete()[0],
                 "sesiones de Gastos": Sesion.objects.all().delete()[0],
                 "autenticaciones OAuth": AutenticacionDeConcesion.objects.all().delete()[0],
+                # Módulo 123: la auditoría del token exchange dice quién vio qué y desde qué sesión
+                "intercambios de tokens": IntercambioDeToken.objects.all().delete()[0],
                 # Módulo 29: los intentos de login de django-axes guardan el email y la IP de quien lo intentó
                 "intentos de login": AccessAttempt.objects.all().delete()[0]
                 + AccessFailureLog.objects.all().delete()[0]
```

## 6. La sesión cerrada también corta lo intercambiado

Desde el 92b, `SesionesORM._cerrar` es el único sitio que cierra sesiones, y envía la *signal* `sesiones_cerradas` con los `sid`. `oauth` la escucha y borra las filas de DOT de lo emitido desde esas sesiones (las encuentra por la auditoría, que guarda el `sid`). El paquete `oauth/infrastructure/signals/` es nuevo, con su `__init__.py` vacío:

```python
# oauth/infrastructure/signals/receivers.py — lo que oauth hace cuando pasa algo en otra app (módulo 123)
from django.dispatch import receiver
from oauth2_provider.models import get_access_token_model

from oauth.infrastructure.database.models.intercambio_de_token_model import IntercambioDeToken
from usuarios.infrastructure.signals.usuarios_signals import sesiones_cerradas


@receiver(sesiones_cerradas, dispatch_uid="oauth_sesiones_cerradas")
def revocar_los_intercambiados(sender, sids, **kwargs):
    """Una sesión cerrada (92b) corta también lo que se consiguió con ella por token exchange: las filas de DOT de
    esos tokens se borran (revocados: la introspección dice active=false). El JWT ya entregado sigue firmado hasta su
    exp (5 minutos como mucho); lo rechaza al momento quien recibe las sesiones cerradas y mira su `sid`
    (estadísticas, por gastos.sesiones)."""
    tokens = IntercambioDeToken.objects.filter(sid__in=sids, token__isnull=False).values_list("token_id", flat=True)
    get_access_token_model().objects.filter(pk__in=list(tokens)).delete()
```

```diff
diff --git a/backend/oauth/apps.py b/backend/oauth/apps.py
index 54bf359..bde0ef4 100644
--- a/backend/oauth/apps.py
+++ b/backend/oauth/apps.py
@@ -8,3 +8,4 @@ class OauthConfig(AppConfig):
     def ready(self):
         # La extensión de drf-spectacular que documenta el security scheme oauth2 se registra al importarla
         from .infrastructure.api.schema import esquema_oauth  # noqa: F401
+        from .infrastructure.signals import receivers  # noqa: F401 — módulo 123: las sesiones cerradas
```

El efecto, y su límite (el del §0): la introspección dice `active: false` al momento; el JWT ya entregado sigue firmado hasta su `exp` para quien solo lo compruebe en local. Estadísticas no es de esos: mira el `sid` contra las sesiones cerradas que le llegan por `gastos.sesiones` (92b) y lo rechaza en cuanto le llega el evento, segundos después (§7.4).
## 7. Estadísticas: dos identidades en el mismo *endpoint*

El *endpoint* interno del 119 (`GET /estadisticas/v1/interno/hogares/{id}/resumen-informe`) acepta los dos *tokens* que el AS emite para estadísticas: el de `gastos-backend` en su propio nombre (el día 1) y el de `gastos-backend` en nombre de una persona (la vista previa). Mismo contrato, misma respuesta; lo que cambia es **cómo se decide** si puede leer ese hogar.

### 7.1 Los ajustes: qué actores acepta

La otra mitad de la política: el AS decide quién puede **pedir** estos *tokens*; estadísticas decide de quién los **acepta**. Si alguna vez el AS se equivocara (una política demasiado ancha), estadísticas no lo seguiría:

```diff
diff --git a/estadisticas/estadisticas/ajustes.py b/estadisticas/estadisticas/ajustes.py
index 88e6322..953c03a 100644
--- a/estadisticas/estadisticas/ajustes.py
+++ b/estadisticas/estadisticas/ajustes.py
@@ -47,6 +47,9 @@ class Ajustes(BaseSettings):
     interno_tls_dir: Path | None = None  # desarrollo: ../infra/local/ca/estadisticas; en la imagen, /run/tls
     # Quién puede conectar (el SAN de su certificado de cliente), además de su token
     interno_clientes: frozenset[str] = frozenset({"gastos-backend"})
+    # Módulo 123: qué servicios pueden leer el resumen del informe EN NOMBRE de una persona (el `act` de fuera de un
+    # token exchange). El authorization server ya decide quién puede pedir esos tokens; esto es la otra mitad
+    delegacion_actores: frozenset[str] = frozenset({"gastos-backend"})
     # Ejercicio 1 del 119: la introspección (RFC 7662) de las operaciones de alto riesgo. Sin URL, esas operaciones
     # no se hacen (503). Estadísticas pregunta como cliente `estadisticas` (scope introspection) con su secreto
     oauth_introspeccion_url: str = ""  # http://web:8000/api/oauth/introspect/
```

### 7.2 El validador: `Servicio` o `EnNombreDe`

Las comprobaciones de RFC 9068 §4 del 119 (`typ`, algoritmo, firma, `iss`, `aud`, `exp`) son las mismas para los dos. Después, sin `act` es un `Servicio`; con `act`, un `EnNombreDe` con la persona, el actor actual (el `act` de fuera), los anteriores (solo para la auditoría), el `sid` y el `jti`:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/security/token_de_servicio.py b/estadisticas/estadisticas/infrastructure/security/token_de_servicio.py
index b25ee12..0fb45ae 100644
--- a/estadisticas/estadisticas/infrastructure/security/token_de_servicio.py
+++ b/estadisticas/estadisticas/infrastructure/security/token_de_servicio.py
@@ -1,9 +1,15 @@
 # estadisticas/infrastructure/security/token_de_servicio.py — un JWT de servicio (RFC 9068) del authorization server de
-# Gastos: quién llama cuando no es una persona (módulo 119)
+# Gastos: quién llama cuando no es una persona (módulo 119), o un servicio EN NOMBRE de una persona (módulo 123)
 #
 # Las comprobaciones de RFC 9068 §4, en local, con la pública del JWKS del servidor (ClavesDeDjango, la misma clase que
 # para los JWT de la SPA, con otra URL: son otras claves y otro emisor). `typ` = at+jwt es lo que impide que un ID token
 # (firmado con la misma clave) pase por un access token; `aud`, que un token del maquetador valga aquí.
+#
+# Módulo 123: los dos tipos de token que emite el servidor para estadísticas, con las mismas comprobaciones:
+#   sin `act`  un servicio en su propio nombre (client credentials): Servicio
+#   con `act`  un token exchange (RFC 8693): `sub` es la PERSONA y `act.sub`, el servicio que actúa por ella: EnNombreDe
+# Un `act` puede llevar dentro otro `act` (A actúa por B, que actuaba por la persona). RFC 8693 §4.1: el de fuera es el
+# actor ACTUAL; los de dentro son historia, para la auditoría, y no cuentan para el control de acceso.
 from dataclasses import dataclass
 
 import jwt
@@ -26,12 +32,30 @@ class Servicio:
     jti: str
 
 
+@dataclass(frozen=True, slots=True)
+class EnNombreDe:
+    """Un servicio (`actor`, el `act.sub` de fuera) en nombre de una persona (`persona`, el `sub`)."""
+
+    persona: int
+    actor: str
+    client_id: str
+    scopes: frozenset[str]
+    jti: str
+    sid: str | None  # la sesión de la SPA de la que salió (si salió de una): cerrada, el token ya no vale
+    anteriores: tuple[str, ...]  # los actores de los `act` de dentro, del más reciente al primero: solo auditoría
+
+    @property
+    def cadena(self) -> str:
+        """Para el log: «gastos-backend» o «informes ← gastos-backend» (el actual primero)."""
+        return " ← ".join((self.actor, *self.anteriores))
+
+
 class ValidadorDeServicio:
     def __init__(self, claves: jwt.PyJWKClient, *, emisor: str, audiencia: str):
         self.claves, self.emisor, self.audiencia = claves, emisor, audiencia
 
-    def validar(self, token: str) -> Servicio:
-        """El servicio que llama, o TokenNoValido. PyJWKClientConnectionError sube: no se sabe (503)."""
+    def validar(self, token: str) -> Servicio | EnNombreDe:
+        """Quién llama, o TokenNoValido. PyJWKClientConnectionError sube: no se sabe (503)."""
         try:
             cabecera = jwt.get_unverified_header(token)
         except jwt.PyJWTError:
@@ -58,4 +82,32 @@ class ValidadorDeServicio:
             )
         except jwt.PyJWTError as e:
             raise TokenNoValido(type(e).__name__) from None
-        return Servicio(str(claims["client_id"]), frozenset(str(claims.get("scope", "")).split()), str(claims["jti"]))
+        scopes = frozenset(str(claims.get("scope", "")).split())
+        if "act" not in claims:
+            return Servicio(str(claims["client_id"]), scopes, str(claims["jti"]))
+        actores = _actores(claims["act"])
+        if not str(claims["sub"]).isdigit():
+            raise TokenNoValido("act sin una persona en sub")
+        sid = claims.get("sid")
+        return EnNombreDe(
+            persona=int(claims["sub"]),
+            actor=actores[0],
+            client_id=str(claims["client_id"]),
+            scopes=scopes,
+            jti=str(claims["jti"]),
+            sid=str(sid) if sid else None,
+            anteriores=tuple(actores[1:]),
+        )
+
+
+def _actores(act) -> list[str]:
+    """Los `sub` de la cadena de `act`, de fuera adentro. Cada uno, un objeto con `sub` (RFC 8693 §4.1)."""
+    actores = []
+    while act is not None:
+        if not isinstance(act, dict) or not isinstance(act.get("sub"), str) or not act["sub"]:
+            raise TokenNoValido("act mal formado")
+        actores.append(act["sub"])
+        act = act.get("act")
+        if len(actores) > 8:
+            raise TokenNoValido("act demasiado anidado")
+    return actores
```

- **Un `act` mal formado es un *token* que no vale** (401): cada nivel tiene que ser un objeto con un `sub` de texto no vacío. Uno que no se entiende no se adivina.
- **Como mucho ocho niveles.** Un `act` anidado sin límite es una forma barata de hacer trabajar al validador; ocho son muchos más de los que tendrá una cadena real.
- **Con `act`, `sub` tiene que ser una persona** (un número). Un *token* "servicio por servicio" no tiene sentido aquí.

### 7.3 Los *endpoints* de servicio siguen siendo de servicio

En el cuerpo del 119 el único *endpoint* interno es el resumen; si hiciste su ejercicio 1, tienes otro, el de purgar una proyección, que es de un servicio **en su propio nombre**. `servicio_con` se queda para esos *endpoints*, los que haya hoy y los que vengan: un delegado no vale ahí, porque es otra identidad, aunque lo haya pedido el mismo cliente (un test lo prueba con una ruta propia, §10.6). La comprobación del *token* y la del *scope* salen a dos funciones que comparte el resumen:

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py b/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
index 0f640c1..d13aa5a 100644
--- a/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
+++ b/estadisticas/estadisticas/infrastructure/api/dependencies/servicio_actual.py
@@ -1,6 +1,8 @@
 # estadisticas/infrastructure/api/dependencies/servicio_actual.py — quién llama a los endpoints internos: un SERVICIO,
 # con su JWT de client credentials (módulo 119)
 #
+# Módulo 123: un token en nombre de una persona (token exchange, con `act`) tampoco vale en los endpoints que son de un
+# servicio en su propio nombre: es otra identidad. Solo el resumen del informe acepta los dos (acceso_al_resumen.py).
 # Los endpoints de /v1/interno/ no son para personas: el JWT de la SPA no vale (otro emisor, otra audiencia y sin
 # `typ: at+jwt`), ni el de un servicio para otra audiencia. Un fallo de autenticación es 401 con `invalid_token` (RFC
 # 6750 §3.1: el cliente sabe que debe pedir otro), y la falta de scope, 403 con `insufficient_scope`.
@@ -14,7 +16,12 @@ from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
 
 from estadisticas.infrastructure import container
 from estadisticas.infrastructure.security.introspeccion import Introspeccion, IntrospeccionNoDisponible
-from estadisticas.infrastructure.security.token_de_servicio import Servicio, TokenNoValido, ValidadorDeServicio
+from estadisticas.infrastructure.security.token_de_servicio import (
+    EnNombreDe,
+    Servicio,
+    TokenNoValido,
+    ValidadorDeServicio,
+)
 
 bearer = HTTPBearer(auto_error=False)
 logger = logging.getLogger(__name__)
@@ -27,29 +34,41 @@ def servicio_con(scope: str) -> Callable[..., Servicio]:
         credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
         validador: Annotated[ValidadorDeServicio, Depends(container.validador_de_servicio)],
     ) -> Servicio:
-        if credenciales is None:
-            raise HTTPException(
-                status.HTTP_401_UNAUTHORIZED, "Falta el token de servicio", {"WWW-Authenticate": "Bearer"}
-            )
-        try:
-            servicio = validador.validar(credenciales.credentials)
-        except TokenNoValido as e:
-            logger.info("Token de servicio rechazado: %s", e.motivo)
-            cabecera = {"WWW-Authenticate": 'Bearer error="invalid_token"'}
-            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "El token de servicio no vale", cabecera) from e
-        except jwt.PyJWKClientConnectionError as e:
-            raise HTTPException(
-                status.HTTP_503_SERVICE_UNAVAILABLE, "No se pueden comprobar las credenciales ahora"
-            ) from e
-        if scope not in servicio.scopes:
-            logger.info("%s sin el scope %s", servicio.client_id, scope)
-            cabecera = {"WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{scope}"'}
-            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Falta el scope {scope}", cabecera)
+        servicio = quien_llama(credenciales, validador)
+        if isinstance(servicio, EnNombreDe):
+            logger.info("%s en nombre de %s en un endpoint de servicio", servicio.cadena, servicio.persona)
+            raise HTTPException(status.HTTP_403_FORBIDDEN, "Aquí solo vale un servicio en su propio nombre")
+        exigir_scope(servicio.client_id, servicio.scopes, scope)
         return servicio
 
     return servicio_actual
 
 
+def quien_llama(credenciales: HTTPAuthorizationCredentials | None, validador: ValidadorDeServicio):
+    """El servicio (o el servicio en nombre de alguien) del token, o el 401/503 que toca."""
+    if credenciales is None:
+        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta el token de servicio", {"WWW-Authenticate": "Bearer"})
+    try:
+        return validador.validar(credenciales.credentials)
+    except TokenNoValido as e:
+        logger.info("Token de servicio rechazado: %s", e.motivo)
+        raise token_no_vale() from e
+    except jwt.PyJWKClientConnectionError as e:
+        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No se pueden comprobar las credenciales ahora") from e
+
+
+def token_no_vale() -> HTTPException:
+    cabecera = {"WWW-Authenticate": 'Bearer error="invalid_token"'}
+    return HTTPException(status.HTTP_401_UNAUTHORIZED, "El token de servicio no vale", cabecera)
+
+
+def exigir_scope(quien: str, scopes: frozenset[str], scope: str) -> None:
+    if scope not in scopes:
+        logger.info("%s sin el scope %s", quien, scope)
+        cabecera = {"WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{scope}"'}
+        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Falta el scope {scope}", cabecera)
+
+
 def servicio_con_introspeccion(scope: str) -> Callable[..., Servicio]:
     """Ejercicio 1 del 119: para una operación de alto riesgo, además de comprobar el JWT en local, se pregunta al
     authorization server si sigue vivo (RFC 7662). Un token revocado hace un minuto vale en local; aquí, no. Si el
```

### 7.4 `acceso_al_resumen`: quién puede leer el resumen, y con qué regla

```python
# estadisticas/infrastructure/api/dependencies/acceso_al_resumen.py — quién puede leer el resumen del informe de un
# hogar, con cuál de sus dos identidades (módulos 119 y 123)
#
#   Servicio (client credentials)   gastos-backend en su propio nombre, sin persona detrás (el informe del día 1). Es
#                                   el trusted subsystem del 119: estadísticas se fía de que solo pide los hogares
#                                   que debe. Scope estadisticas:informes.
#   EnNombreDe (token exchange)     gastos-backend en nombre de la persona que espera la vista previa. Estadísticas no
#                                   se fía de Django: aplica la regla de siempre (la persona es miembro del hogar, si no
#                                   404, como hogar_permitido) y la sesión de la que salió no se ha cerrado. Scope
#                                   gastos:leer (el de leer sus datos), y el actor, de los permitidos.
#
# El control de acceso mira el actor ACTUAL (el `act` de fuera) y la persona; los `act` de dentro (quién actuó antes)
# solo van a la auditoría. RFC 8693 §4.1: los actores anteriores son informativos, no cuentan para decidir.
import logging
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from starlette.concurrency import run_in_threadpool

from estadisticas.ajustes import Ajustes, ajustes
from estadisticas.domain.repositories.i_membresia_query_service import IMembresiaQueryService
from estadisticas.domain.repositories.i_sesion_cerrada_query_service import ISesionCerradaQueryService
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.servicio_actual import (
    bearer,
    exigir_scope,
    quien_llama,
    token_no_vale,
)
from estadisticas.infrastructure.security.token_de_servicio import EnNombreDe, ValidadorDeServicio

logger = logging.getLogger(__name__)
SCOPE_DE_SERVICIO = "estadisticas:informes"
SCOPE_EN_NOMBRE_DE = "gastos:leer"


@dataclass(frozen=True, slots=True)
class Acceso:
    """Quién lee, para la auditoría: «gastos-backend» o «gastos-backend por el usuario 7 (act …)»."""

    descripcion: str
    jti: str
    client_id: str
    persona: int | None = None


Membresias = Annotated[AbstractAsyncContextManager[IMembresiaQueryService], Depends(container.membresia_query_service)]


async def acceso_al_resumen(
    hogar_id: int,
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    validador: Annotated[ValidadorDeServicio, Depends(container.validador_de_servicio)],
    a: Annotated[Ajustes, Depends(ajustes)],
    membresias: Annotated[
        AbstractAsyncContextManager[IMembresiaQueryService], Depends(container.membresia_query_service)
    ],
    sesiones: Annotated[
        AbstractAsyncContextManager[ISesionCerradaQueryService], Depends(container.sesion_cerrada_query_service)
    ],
) -> Acceso:
    # En el threadpool: validar puede descargar el JWKS del authorization server (urllib, síncrono)
    llamante = await run_in_threadpool(quien_llama, credenciales, validador)
    if not isinstance(llamante, EnNombreDe):
        exigir_scope(llamante.client_id, llamante.scopes, SCOPE_DE_SERVICIO)
        return Acceso(llamante.client_id, llamante.jti, llamante.client_id)
    # En nombre de una persona: el actor de ahora, y solo él
    if llamante.actor not in a.delegacion_actores:
        logger.warning("Actor %s no permitido (cadena %s)", llamante.actor, llamante.cadena)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ese servicio no puede pedir esto en nombre de nadie")
    exigir_scope(llamante.cadena, llamante.scopes, SCOPE_EN_NOMBRE_DE)
    if llamante.sid:  # 92b: una sesión cerrada en Gastos, llega por gastos.sesiones
        async with sesiones as s:
            cerrada = await s.cerrada(llamante.sid)
        if cerrada:
            logger.info("Token de %s en nombre de %s: su sesión se ha cerrado", llamante.actor, llamante.persona)
            raise token_no_vale()
    async with membresias as m:
        es_miembro = await m.es_miembro(hogar_id, llamante.persona)
    if not es_miembro:  # 404 y no 403: no revelar que el hogar existe
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontrado")
    descripcion = f"{llamante.actor} por el usuario {llamante.persona} (act {llamante.cadena})"
    return Acceso(descripcion, llamante.jti, llamante.client_id, llamante.persona)
```

En nombre de una persona, cuatro comprobaciones, en este orden y cada una con su respuesta:

| Comprobación | Si falla | Por qué así |
|---|---|---|
| El actor actual (`act` de fuera) está en `delegacion_actores` | 403 | El servicio no puede leer en nombre de nadie. Solo el de fuera: los anteriores no cuentan (RFC 8693 §4.1) |
| El *scope* es `gastos:leer` | 403 `insufficient_scope` | El de leer los datos de una persona. `estadisticas:informes` con `act` no vale: ese *scope* es del *trusted subsystem* |
| La sesión del `sid` no está cerrada | 401 `invalid_token` | El *token* no vale: el cliente sabe que no debe repetirlo con el mismo |
| La persona es miembro del hogar | **404** | Como `hogar_permitido` (85): un 403 diría que el hogar existe |

Y la auditoría, en el *router*: con un delegado, "gastos-backend por el usuario 5 (act gastos-backend)", y la cadena entera si hay `act` anidado. El `jti` es el mismo que el AS apuntó en `IntercambioDeToken`: con él se cruzan las dos auditorías.

### 7.5 El *router*

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py b/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
index 8cf0fc5..6ccd82d 100644
--- a/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
+++ b/estadisticas/estadisticas/infrastructure/api/v1/routers/interno_router.py
@@ -1,10 +1,13 @@
 # estadisticas/infrastructure/api/v1/routers/interno_router.py — GET /interno/hogares/{hogar_id}/resumen-informe
-# (módulo 119)
+# (módulos 119 y 123)
 #
-# Para OTRO servicio (Django, al generar el informe del día 1), no para una persona: no hay usuario del que comprobar
-# que es miembro del hogar. Es un *trusted subsystem*: estadísticas se fía de que gastos-backend solo pide los hogares
-# que debe (por eso el scope es solo para él, y cada llamada queda en el log con quién la hizo). El riesgo, dicho: un
-# fallo en Django daría acceso a cualquier hogar (confused deputy); con una persona delante, el 123 usa token exchange.
+# Para OTRO servicio, con dos identidades (acceso_al_resumen.py):
+# - Django en su propio nombre, al generar el informe del día 1: no hay usuario del que comprobar que es miembro del
+#   hogar. Es un *trusted subsystem*: estadísticas se fía de que gastos-backend solo pide los hogares que debe (por eso
+#   el scope es solo para él, y cada llamada queda en el log con quién la hizo). El riesgo, dicho: un fallo en Django
+#   daría acceso a cualquier hogar (confused deputy).
+# - Módulo 123: Django en nombre de la persona que espera la vista previa (token exchange). Aquí no hay confused deputy:
+#   estadísticas comprueba que ESA persona es miembro del hogar, y el log dice quién actuó por quién.
 import logging
 from typing import Annotated
 
@@ -23,7 +26,8 @@ from estadisticas.application.obtener_resumen_informe_use_case.i_obtener_resumen
     IObtenerResumenInformeUseCase,
 )
 from estadisticas.infrastructure import container
-from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con, servicio_con_introspeccion
+from estadisticas.infrastructure.api.dependencies.acceso_al_resumen import Acceso, acceso_al_resumen
+from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con_introspeccion
 from estadisticas.infrastructure.api.v1.schemas.proyeccion_borrada_schema import ProyeccionBorrada
 from estadisticas.infrastructure.api.v1.schemas.resumen_informe_schema import ResumenInforme
 from estadisticas.infrastructure.security.token_de_servicio import Servicio
@@ -36,19 +40,19 @@ logger = logging.getLogger("estadisticas.auditoria")
 async def resumen_informe(
     hogar_id: int,
     mes: str,
-    servicio: Annotated[Servicio, Depends(servicio_con("estadisticas:informes"))],
+    acceso: Annotated[Acceso, Depends(acceso_al_resumen)],
     caso: Annotated[IObtenerResumenInformeUseCase, Depends(container.obtener_resumen_informe)],
 ) -> ResumenInforme:
     """Lo que el informe mensual de un hogar lleva de estadísticas: la tendencia de 6 meses y el día de más gasto."""
-    # La auditoría: quién (el client_id del token, nunca el token), qué hogar y qué mes, y el jti para cruzarlo con
-    # los logs del authorization server
+    # La auditoría: quién (el client_id del token y, en nombre de alguien, la persona y la cadena de `act`; nunca el
+    # token), qué hogar y qué mes, y el jti para cruzarlo con la auditoría del authorization server
     logger.info(
         "resumen-informe hogar=%s mes=%s por %s (jti %s)",
         hogar_id,
         mes,
-        servicio.client_id,
-        servicio.jti,
-        extra={"client_id": servicio.client_id, "hogar_id": hogar_id},
+        acceso.descripcion,
+        acceso.jti,
+        extra={"client_id": acceso.client_id, "hogar_id": hogar_id, "usuario_id": acceso.persona},
     )
     dto = await caso.ejecutar(ObtenerResumenInformeInputDTO(hogar_id=hogar_id, mes=mes))
     return ResumenInforme.model_validate(dto, from_attributes=True)
```

## 8. Django: el mismo *adapter*, otra identidad

### 8.1 La credencial de la persona y el *port*

El *token* con el que la persona ha llamado, con su tipo. Es un *value object* de `core` (los tipos, §3.1, también): lo usan los informes y la identidad, y ninguno de los dos tiene que saber de DRF ni de simplejwt. `repr=False` en el *token*: un `CredencialDePersona` en un *log* o en una traza no lo enseña.

```python
# core/domain/vo/credencial_de_persona.py — el token con el que una PERSONA ha llamado a Django (módulo 123)
from dataclasses import dataclass, field

from core.domain.enums.tipo_de_token import TipoDeToken


@dataclass(frozen=True, slots=True)
class CredencialDePersona:
    """El access token de la petición (el JWT de la SPA o un gst_at_ de una aplicación) y su tipo: lo que Django
    presenta como `subject_token` para conseguir un token EN NOMBRE de esa persona para otro servicio.

    Vive lo que dura la petición: nunca se guarda ni viaja en un mensaje de cola (caducaría antes de procesarse y
    quedaría guardado en el broker). En lo asíncrono, la identidad viaja como datos del encargo (el hogar y quién lo
    pidió), con la confianza que da el broker autenticado."""

    token: str = field(repr=False)  # ni en un log ni en una traza: repr() no lo enseña
    tipo: TipoDeToken
```

```python
# core/application/ports/i_token_delegado.py — un token para OTRO servicio en nombre de una persona (módulo 123)
from abc import ABC, abstractmethod

from core.domain.vo.credencial_de_persona import CredencialDePersona


class ITokenDelegado(ABC):
    """Token exchange (RFC 8693): Django (gastos-backend) cambia el token con el que la persona le ha llamado por uno
    para `audiencia`, con `sub` = la persona y `act` = gastos-backend. El servicio de destino decide con la persona
    (es miembro del hogar o no), no con Django.

    Lanza TokenDeServicioNoDisponibleException si ahora no se puede conseguir (red, 5xx) y
    TokenDeServicioRechazadoException si el servidor de autorización dice que no (la sesión se ha cerrado, el token
    ha caducado, la política no lo permite)."""

    @abstractmethod
    def en_nombre_de(self, persona: CredencialDePersona, audiencia: str, scopes: frozenset[str]) -> str:
        """Un token para `audiencia` con `scopes` (iguales o menos que los de la persona)."""
```

### 8.2 `TokensDeServicioOAuth` aprende `en_nombre_de`, sin caché

El mismo cliente del 119 (`gastos-backend`, su clave, su aserción, su `_post` al *token endpoint*): implementa los dos *ports*. Lo nuevo es una petición con otro `grant_type`, **que no se guarda** (el comentario de arriba del archivo dice por qué, como el §0):

```diff
diff --git a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
--- a/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
+++ b/backend/core/infrastructure/identidad/tokens_de_servicio_oauth.py
@@ -1,5 +1,6 @@
 # core/infrastructure/identidad/tokens_de_servicio_oauth.py — ITokenDeServicio con client credentials y
-# private_key_jwt contra el authorization server de Gastos (módulo 119)
+# private_key_jwt contra el authorization server de Gastos (módulo 119); desde el 123, también ITokenDelegado (token
+# exchange: en nombre de una persona)
 #
 # Django es aquí un CLIENTE de su propio authorization server (el del módulo 90), como lo sería cualquier otro servicio:
 # pide el token por HTTP al token endpoint. Lo que añade a una petición de token sin más:
@@ -9,6 +10,14 @@
 #   la vez no lo piden todos en el mismo segundo);
 # - single flight: diez peticiones a la vez que se encuentran sin token piden UNO (las demás esperan a ese);
 # - si el servidor de autorización no contesta y el token que se tiene aún no ha caducado, se sigue usando.
+#
+# Los tokens en nombre de una persona (en_nombre_de), en cambio, NO se guardan: uno por petición. Una caché por
+# (persona, audiencia, scope) tendría que saber de qué token de partida salió cada uno (de qué sesión: cerrada, el
+# suyo tiene que dejar de usarse; con qué scopes: el de un gst_at_ de solo lectura no puede servir a la SPA ni al
+# revés), así que la clave sería ese token (un secreto usado como clave), y solo serviría mientras viva: las vistas
+# previas repetidas con el mismo access en sus 10 minutos. Y lo que se ahorra es poco: la
+# vista previa es de una persona esperando (como mucho 30 por hora, su throttle) y el intercambio, una petición por
+# la red interna (unos milisegundos). Sin caché, el token delegado no sobrevive a la petición que lo pidió.
 import os
 import random
 import ssl
@@ -21,11 +30,14 @@ import httpx
 import jwt
 
 from core.application.ports.i_token_de_servicio import ITokenDeServicio
+from core.application.ports.i_token_delegado import ITokenDelegado
 from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
 from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
+from core.domain.vo.credencial_de_persona import CredencialDePersona
 from core.infrastructure.identidad.claves_de_servicio import jwk_publica
 
 TIPO_ASERCION = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
+TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"  # RFC 8693
 VIDA_ASERCION = 60  # segundos: el máximo que acepta el servidor (oauth/infrastructure/server/asercion_de_cliente.py)
 RENOVAR = 0.8  # al 80 % de la vida del token
 
@@ -37,7 +49,7 @@ class _Guardado:
     caduca: float  # time.monotonic(): cuándo deja de valer
 
 
-class TokensDeServicioOAuth(ITokenDeServicio):
+class TokensDeServicioOAuth(ITokenDeServicio, ITokenDelegado):
     def __init__(
         self,
         *,
@@ -83,6 +95,21 @@ class TokensDeServicioOAuth(ITokenDeServicio):
             if guardado is not None and guardado.token == token:  # si otro ya lo ha renovado, el nuevo se queda
                 del self._guardados[clave]
 
+    def en_nombre_de(self, persona: CredencialDePersona, audiencia: str, scopes: frozenset[str]) -> str:
+        """Módulo 123: token exchange. El actor es gastos-backend (su aserción, como en client credentials); el
+        sujeto, la persona (su token, tal cual llegó). Sin caché (arriba, el porqué)."""
+        datos = {
+            "grant_type": TOKEN_EXCHANGE,
+            "subject_token": persona.token,
+            "subject_token_type": persona.tipo.value,
+            "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
+            "resource": audiencia,
+            "scope": " ".join(sorted(scopes)),
+            "client_assertion_type": TIPO_ASERCION,
+            "client_assertion": self._asercion(),
+        }
+        return self._post(datos)["access_token"]
+
     # ── Lo de dentro ──
     def _vigente(self, clave) -> _Guardado | None:
         self._por_proceso()
@@ -122,6 +149,13 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         }
         if audiencia:  # RFC 8707: el servicio al que se va a llamar (el `aud` del token)
             datos["resource"] = audiencia
+        cuerpo = self._post(datos)
+        vida = float(cuerpo["expires_in"])
+        ahora = self._reloj()
+        # Al 80 %, menos hasta un 10 % al azar (jitter): con 300 s, entre los 210 y los 240
+        return _Guardado(cuerpo["access_token"], ahora + vida * RENOVAR - self._azar(0, vida * 0.1), ahora + vida)
+
+    def _post(self, datos: dict) -> dict:
         try:
             with httpx.Client(transport=self._transporte, timeout=self.timeout, verify=self._verify) as http:
                 respuesta = http.post(self.token_url, data=datos)
@@ -132,11 +166,7 @@ class TokensDeServicioOAuth(ITokenDeServicio):
         if respuesta.status_code != 200:
             error = _campo(respuesta, "error")
             raise TokenDeServicioRechazadoException(f"Token endpoint: {respuesta.status_code} {error}")
-        cuerpo = respuesta.json()
-        vida = float(cuerpo["expires_in"])
-        ahora = self._reloj()
-        # Al 80 %, menos hasta un 10 % al azar (jitter): con 300 s, entre los 210 y los 240
-        return _Guardado(cuerpo["access_token"], ahora + vida * RENOVAR - self._azar(0, vida * 0.1), ahora + vida)
+        return respuesta.json()
 
 
 def _campo(respuesta: httpx.Response, nombre: str) -> str:
```

```diff
diff --git a/backend/core/infrastructure/identidad/fabrica.py b/backend/core/infrastructure/identidad/fabrica.py
index f74f74d..df2a6c3 100644
--- a/backend/core/infrastructure/identidad/fabrica.py
+++ b/backend/core/infrastructure/identidad/fabrica.py
@@ -1,4 +1,4 @@
-# core/infrastructure/identidad/fabrica.py — la identidad de gastos-backend, una por proceso (módulos 119 y 120)
+# core/infrastructure/identidad/fabrica.py — la identidad de gastos-backend, una por proceso (módulos 119, 120 y 123)
 #
 # Uno por proceso y no uno por adapter: la caché de tokens vive en él, y el maquetador y estadísticas comparten cliente
 # (gastos-backend) aunque cada uno tenga su audiencia. Lo mismo su certificado de mTLS (el contexto TLS, ya cargado).
@@ -10,6 +10,7 @@ from django.conf import settings
 from django.core.exceptions import ImproperlyConfigured
 
 from core.application.ports.i_token_de_servicio import ITokenDeServicio
+from core.application.ports.i_token_delegado import ITokenDelegado
 from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from core.infrastructure.identidad.tokens_de_servicio_oauth import TokensDeServicioOAuth
 
@@ -45,6 +46,12 @@ def tokens_de_servicio() -> ITokenDeServicio:
     return _tokens
 
 
+def tokens_delegados() -> ITokenDelegado:
+    """Módulo 123: el mismo cliente (gastos-backend, su clave, su aserción), para el token exchange. Sin caché: un
+    token por petición (tokens_de_servicio_oauth.py, el porqué)."""
+    return tokens_de_servicio()
+
+
 def tls_de_servicio() -> TlsDeServicio:
     """El certificado de cliente de gastos-backend y las CA de confianza (GASTOS_BACKEND_TLS_DIR). Sin ellos,
     ImproperlyConfigured: no hay llamada a otro servicio sin TLS."""
```

Los dos fallos del *port* del 119 valen aquí: `TokenDeServicioNoDisponibleException` (el AS no contesta) y `TokenDeServicioRechazadoException` (el AS dice que no: la sesión se ha cerrado, la política no lo deja). El *adapter* de estadísticas los convierte en "estadísticas no disponibles", y la vista previa sale con la nota (§8.6).

### 8.3 `AuthDelegada`: el *token* delegado en cada petición de httpx

Como `AuthDeServicio` (119), un `httpx.Auth` que pone el `Authorization` en cada petición. Sin el reintento del 401: no hay caché que limpiar, y un *token* que estadísticas rechaza nada más emitirse es de una persona cuya sesión se acaba de cerrar o que ya no puede, así que pedir otro con el mismo *subject* daría lo mismo.

```python
# core/infrastructure/identidad/auth_delegada.py — el token EN NOMBRE de una persona en cada petición de httpx
# (módulo 123)
#
# Como AuthDeServicio, pero el token sale de un token exchange con el de la persona (ITokenDelegado): sub = la
# persona, act = gastos-backend. Sin el reintento del 401: el token es nuevo en cada petición (no hay caché que
# limpiar), y uno que el servicio rechaza nada más emitirse es de una persona cuya sesión acaba de cerrarse o que ya
# no puede: pedir otro con el mismo token de partida daría lo mismo.
import httpx

from core.application.ports.i_token_delegado import ITokenDelegado
from core.domain.vo.credencial_de_persona import CredencialDePersona


class AuthDelegada(httpx.Auth):
    def __init__(self, tokens: ITokenDelegado, persona: CredencialDePersona, audiencia: str, scopes: frozenset[str]):
        self.tokens, self.persona, self.audiencia, self.scopes = tokens, persona, audiencia, frozenset(scopes)

    def auth_flow(self, request: httpx.Request):
        token = self.tokens.en_nombre_de(self.persona, self.audiencia, self.scopes)
        request.headers["Authorization"] = f"Bearer {token}"
        yield request
```

### 8.4 `EstadisticasPorHttp` recibe el `httpx.Auth`

El *adapter* del 119 recibe el `httpx.Auth` ya montado (en el *diff*, `auth` en lugar de `tokens` y `audiencia`): **no sabe en nombre de quién llama**. Todo lo demás (mTLS, *timeout*, reintentos solo de lo transitorio, *circuit breaker* por destino, el contrato) es lo mismo para las dos identidades:

```diff
diff --git a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
index 3f468a9..44be66f 100644
--- a/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
+++ b/backend/informes/infrastructure/estadisticas/estadisticas_por_http.py
@@ -1,14 +1,19 @@
-# informes/infrastructure/estadisticas/estadisticas_por_http.py — IEstadisticasDelInforme por REST, con el token de
-# servicio de Django (módulo 119)
+# informes/infrastructure/estadisticas/estadisticas_por_http.py — IEstadisticasDelInforme por REST (módulos 119 y 123)
 #
-# REST SÍNCRONO entre dos servicios propios: Django (gastos-backend) en su propio nombre (client credentials), sin
-# persona detrás (el informe del día 1). El contrato es el endpoint interno de estadísticas
+# REST SÍNCRONO entre dos servicios propios, con una de las dos identidades de Django (el httpx.Auth que le da el
+# container):
+# - en su propio nombre (client credentials, AuthDeServicio), sin persona detrás: el informe del día 1. Estadísticas
+#   se fía de gastos-backend (trusted subsystem);
+# - en nombre de la persona que espera (token exchange, AuthDelegada, módulo 123): la vista previa. Estadísticas
+#   comprueba que ESA persona es miembro del hogar.
+# El adapter no sabe cuál lleva: la misma llamada, el mismo contrato. Es el endpoint interno de estadísticas
 # GET /estadisticas/v1/interno/hogares/{id}/resumen-informe?mes=AAAA-MM, y lo fija Pact (tests/contratos/).
 #
 # Lo que añade una llamada por la red:
 # - mTLS (módulo 120): el certificado de cliente de gastos-backend, y el de estadísticas comprobado con nuestras CA (y
 #   su nombre); el endpoint interno solo se sirve así, en su propio puerto;
-# - el token, en cada petición, con AuthDeServicio (httpx.Auth, de core): un 401 invalid_token lo tira y repite UNA vez;
+# - el token, en cada petición, con el httpx.Auth (de core): el de servicio, ante un 401 invalid_token, lo tira y
+#   repite UNA vez;
 # - un timeout corto (2 s): es una sección del informe, no el informe;
 # - reintentos SOLO de lo transitorio (no se pudo conectar, se agotó el tiempo, 502/503/504), con backoff exponencial y
 #   jitter (full jitter: un tiempo al azar entre 0 y el máximo de ese intento). Un 4xx no se reintenta: repetirlo da lo
@@ -24,13 +29,11 @@ from decimal import Decimal
 
 import httpx
 
-from core.application.ports.i_token_de_servicio import ITokenDeServicio
 from core.domain.exceptions.token_de_servicio_no_disponible_exception import TokenDeServicioNoDisponibleException
 from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
-from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
 from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
@@ -41,7 +44,10 @@ from informes.domain.read_models.datos_del_informe import (
 )
 
 logger = logging.getLogger(__name__)
-SCOPES = frozenset({"estadisticas:informes"})
+# Los scopes de cada identidad ante el endpoint interno: el de servicio (trusted subsystem) y, en nombre de una
+# persona (módulo 123), leer sus datos, como el resto de su API
+SCOPES_DE_SERVICIO = frozenset({"estadisticas:informes"})
+SCOPES_EN_NOMBRE_DE = frozenset({"gastos:leer"})
 TRANSITORIOS = {502, 503, 504}
 RUTA = "/estadisticas/v1/interno/hogares/{hogar_id}/resumen-informe"
 
@@ -55,8 +61,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
         self,
         url: str,
         *,
-        tokens: ITokenDeServicio,
-        audiencia: str,
+        auth: httpx.Auth,  # quién llama: AuthDeServicio (en su nombre) o AuthDelegada (en el de una persona)
         circuito: CircuitBreaker,
         tls: TlsDeServicio | None = None,  # None: sin certificado de cliente (solo los tests con un transporte propio)
         timeout: float = 2.0,
@@ -67,7 +72,7 @@ class EstadisticasPorHttp(IEstadisticasDelInforme):
         azar=random.uniform,
     ):
         self.url, self.circuito, self.timeout, self.intentos, self.espera = url, circuito, timeout, intentos, espera
-        self.auth = AuthDeServicio(tokens, audiencia, SCOPES)
+        self.auth = auth
         self._verify = tls.contexto_ssl if tls else True
         self._transporte, self._dormir, self._azar = transporte, dormir, azar
 
```

### 8.5 Sacar la credencial de la petición

La API acepta dos *tokens* de persona: el JWT de la SPA (`JWTConSesion`, 92b) y el `gst_at_` (`AutenticacionOAuth`, 90). En el cuerpo del módulo, la vista previa solo llega con el JWT de la SPA: `InformeViewSet` no acepta *tokens* de aplicación (un `gst_at_` contra ella es un 401). La rama del `gst_at_` queda preparada, y el ejercicio 3 la abre (`AceptaOAuth` con `gastos:leer`). Qué tipo es lo dice **quién lo autenticó** (`request.successful_authenticator`), no la forma del *token*. Sin *token* de persona (una sesión de Django, o un *token* de servicio), `None`:

```python
# oauth/infrastructure/api/authentication/credencial_de_persona.py — el token con el que una persona ha llamado a la
# API, para cambiarlo por otro en su nombre (token exchange, módulo 123)
from rest_framework.authentication import get_authorization_header
from rest_framework_simplejwt.tokens import Token

from core.domain.enums.tipo_de_token import TipoDeToken
from core.domain.vo.credencial_de_persona import CredencialDePersona
from oauth.infrastructure.api.authentication.autenticacion_oauth import AutenticacionOAuth


def credencial_de_persona(request) -> CredencialDePersona | None:
    """El Bearer de la petición, con su tipo según quién lo autenticó: el JWT de la SPA (JWTConSesion) o un gst_at_
    (AutenticacionOAuth). None si no hay persona con token: una sesión de Django, o un token de servicio."""
    partes = get_authorization_header(request).split()
    if len(partes) != 2 or partes[0].lower() != b"bearer" or not request.user.is_authenticated:
        return None
    token = partes[1].decode()
    if isinstance(request.successful_authenticator, AutenticacionOAuth):
        return CredencialDePersona(token, TipoDeToken.ACCESS_TOKEN)
    if isinstance(request.auth, Token):
        return CredencialDePersona(token, TipoDeToken.JWT)
    return None
```

### 8.6 El *composition root* elige la identidad

Aquí se decide todo: sin persona, `AuthDeServicio` con `estadisticas:informes`; con persona, `AuthDelegada` con `gastos:leer`. El *adapter* y el circuito (uno por destino) son los mismos. Y la vista previa **sin *token* de persona no lleva la sección**: nunca en nombre propio con una persona delante.

```diff
diff --git a/backend/informes/infrastructure/container.py b/backend/informes/infrastructure/container.py
index 2506966..455bf4e 100644
--- a/backend/informes/infrastructure/container.py
+++ b/backend/informes/infrastructure/container.py
@@ -1,10 +1,13 @@
-# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119, 120 y 122)
+# informes/infrastructure/container.py — composition root de los informes (módulos 88, 118, 119, 120, 122 y 123)
 from django.conf import settings
 
+from core.domain.vo.credencial_de_persona import CredencialDePersona
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
 from core.infrastructure.clock.reloj_django import RelojDjango
 from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
-from core.infrastructure.identidad.fabrica import tls_de_servicio, tokens_de_servicio
+from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
+from core.infrastructure.identidad.auth_delegada import AuthDelegada
+from core.infrastructure.identidad.fabrica import tls_de_servicio, tokens_de_servicio, tokens_delegados
 from eventos.infrastructure import container as eventos
 from informes.application.barrer_encargos_use_case.barrer_encargos_use_case import BarrerEncargosUseCase
 from informes.application.barrer_encargos_use_case.i_barrer_encargos_use_case import IBarrerEncargosUseCase
@@ -39,7 +42,12 @@ from informes.domain.exceptions.maquetador_no_disponible_exception import Maquet
 from informes.infrastructure.cola.encargos_por_outbox import EncargosPorOutbox
 from informes.infrastructure.database.repositories.informe_command_repository_orm import InformeCommandRepositoryORM
 from informes.infrastructure.database.repositories.informe_query_service_orm import InformeQueryServiceORM
-from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
+from informes.infrastructure.estadisticas.estadisticas_por_http import (
+    SCOPES_DE_SERVICIO,
+    SCOPES_EN_NOMBRE_DE,
+    EstadisticasPorHttp,
+    Transitorio,
+)
 from informes.infrastructure.finanzas.datos_del_informe_en_finanzas import DatosDelInformeEnFinanzas
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
 from informes.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
@@ -84,15 +92,23 @@ def _grpc(timeout: float | None) -> MaquetadorGrpc:
 
 
 # ── La sección de estadísticas (módulo 119): INFORMES_ESTADISTICAS_URL ──
-def estadisticas() -> IEstadisticasDelInforme | None:
-    """El servicio de estadísticas por REST, o None si no está configurado (el informe sale sin la sección)."""
+def estadisticas(en_nombre_de: CredencialDePersona | None = None) -> IEstadisticasDelInforme | None:
+    """El servicio de estadísticas por REST, o None si no está configurado (el informe sale sin la sección).
+
+    Sin persona (el informe del día 1, una tarea): gastos-backend en su propio nombre, con client credentials.
+    Módulo 123, con persona (la vista previa): en su nombre, con un token exchange de su token; estadísticas
+    comprueba que es miembro del hogar. La identidad la elige el composition root; el adapter es el mismo."""
     url = settings.INFORMES_ESTADISTICAS_URL
     if not url:
         return None
+    audiencia = settings.ESTADISTICAS_AUDIENCIA
+    if en_nombre_de is None:
+        auth = AuthDeServicio(tokens_de_servicio(), audiencia, SCOPES_DE_SERVICIO)
+    else:
+        auth = AuthDelegada(tokens_delegados(), en_nombre_de, audiencia, SCOPES_EN_NOMBRE_DE)
     return EstadisticasPorHttp(
         url,
-        tokens=tokens_de_servicio(),
-        audiencia=settings.ESTADISTICAS_AUDIENCIA,
+        auth=auth,
         tls=tls_de_servicio(),  # módulo 120: el endpoint interno solo se sirve con mTLS
         # Uno por destino: 5 fallos seguidos → 30 s sin llamarlo (los informes salen sin la sección, sin esperar)
         circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
@@ -112,7 +128,7 @@ def generar_informe() -> IGenerarInformeUseCase:
         eventos=PublicadorEventosDjango(),
         uow=UnidadDeTrabajoDjango(),
         reloj=RelojDjango(),
-        estadisticas=estadisticas(),  # módulo 119; la vista previa no la lleva (con una persona delante: el 123)
+        estadisticas=estadisticas(),  # módulo 119: en su propio nombre (no hay persona: lo pide una tarea)
     )
 
 
@@ -182,11 +198,15 @@ def barrer_encargos() -> IBarrerEncargosUseCase:
     )
 
 
-def ver_vista_previa() -> IVerVistaPreviaUseCase:
+def ver_vista_previa(persona: CredencialDePersona | None = None) -> IVerVistaPreviaUseCase:
+    """`persona`: el token con el que ha llamado (la view lo saca de la petición). Sin él (una sesión de Django, sin
+    token que cambiar), la vista previa no lleva la sección de estadísticas: nunca en nombre propio con una persona
+    delante (gastos-backend podría pedir cualquier hogar; así, estadísticas decide con la persona)."""
     return VerVistaPreviaUseCase(
         datos=DatosDelInformeEnFinanzas(),
         maquetador=maquetador(timeout=settings.MAQUETADOR_GRPC_TIMEOUT_VISTA_PREVIA, sombra=False),
         reloj=RelojDjango(),
+        estadisticas=estadisticas(en_nombre_de=persona) if persona is not None else None,  # módulo 123
     )
 
 
```

La *view* saca la credencial y se la pasa al *container*; el *token* se queda en esta petición:

```diff
diff --git a/backend/informes/infrastructure/api/v1/views/informe_viewset.py b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
index 538dced..a9d1419 100644
--- a/backend/informes/infrastructure/api/v1/views/informe_viewset.py
+++ b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
@@ -1,4 +1,4 @@
-# informes/infrastructure/api/v1/views/informe_viewset.py — adapter de entrada HTTP (módulos 78, 88 y 118)
+# informes/infrastructure/api/v1/views/informe_viewset.py — adapter de entrada HTTP (módulos 78, 88, 118 y 123)
 import io
 
 from django.core.files.storage import default_storage
@@ -20,6 +20,7 @@ from informes.infrastructure.api.v1.serializers.generar_informe_serializer impor
 from informes.infrastructure.api.v1.serializers.informe_encolado_serializer import InformeEncoladoSerializer
 from informes.infrastructure.api.v1.serializers.informe_serializer import InformeSerializer
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
+from oauth.infrastructure.api.authentication.credencial_de_persona import credencial_de_persona
 
 
 class InformeViewSet(DelHogarViewSet):
@@ -102,8 +103,12 @@ class InformeViewSet(DelHogarViewSet):
         """El PDF del mes al momento, para verlo en el navegador: no se guarda ni se envía. Si ahora no se puede
         generar, 503 con Retry-After; pedir el informe (POST a la lista) sigue funcionando y avisa cuando está."""
         # Módulo 118: síncrono de punta a punta (con INFORMES_MAQUETADOR=grpc, un deadline de 6 s). El 503 lo pone
-        # MaquetadorNoDisponibleException en el exception handler, como cualquier error de dominio
-        pdf = container.ver_vista_previa().ejecutar(VerVistaPreviaInputDTO(self.hogar.pk, self.actor, self._mes()))
+        # MaquetadorNoDisponibleException en el exception handler, como cualquier error de dominio.
+        # Módulo 123: con la sección de estadísticas, pedida EN NOMBRE de la persona (su token, cambiado por uno para
+        # estadísticas). El token se queda en esta petición: nunca va a una tarea ni a una cola
+        persona = credencial_de_persona(request)
+        caso = container.ver_vista_previa(persona)
+        pdf = caso.ejecutar(VerVistaPreviaInputDTO(self.hogar.pk, self.actor, self._mes()))
         respuesta = FileResponse(  # inline: el navegador lo abre en vez de descargarlo; filename, bien escapado
             io.BytesIO(pdf),
             filename=f"gastos-{self.hogar.nombre}-{self.kwargs['mes']}.pdf",
```

El *use case* gana el *port* de estadísticas y usa `datos_del_mes` (122), el mismo que el informe del día 1 y los encargos de la cola, con **la misma degradación**: si no llega la sección (estadísticas no contesta, la sesión se cierra a media petición, la política no lo deja, estadísticas dice 404), el PDF sale igual, con la nota. El *use case* no sabe que hay *tokens*, ni en nombre de quién se llama:

```diff
diff --git a/backend/informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py b/backend/informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py
index 177ffe3..81b36a3 100644
--- a/backend/informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py
+++ b/backend/informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py
@@ -1,8 +1,10 @@
-# informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py (módulo 118)
+# informes/application/ver_vista_previa_use_case/ver_vista_previa_use_case.py (módulos 118 y 123)
 from core.application.ports.i_reloj import IReloj
 from core.domain.enums.rol import Rol
 from informes.application.ports.i_datos_del_informe import IDatosDelInforme
+from informes.application.ports.i_estadisticas_del_informe import IEstadisticasDelInforme
 from informes.application.ports.i_maquetador import IMaquetador
+from informes.application.shared.con_estadisticas import datos_del_mes
 from informes.application.ver_vista_previa_use_case.dtos.ver_vista_previa_input_dto import VerVistaPreviaInputDTO
 from informes.application.ver_vista_previa_use_case.i_ver_vista_previa_use_case import IVerVistaPreviaUseCase
 from informes.domain.services.meses import comprobar_mes
@@ -13,14 +15,26 @@ class VerVistaPreviaUseCase(IVerVistaPreviaUseCase):
     envía. Lo que ve es lo que ya puede ver en el dashboard, así que basta con leer el hogar.
 
     Síncrono de punta a punta: si el maquetador no puede ahora, MaquetadorNoDisponibleException (un 503). El camino
-    asíncrono (PedirInformeUseCase: un 202 y la notificación) sigue disponible para eso."""
+    asíncrono (PedirInformeUseCase: un 202 y la notificación) sigue disponible para eso.
+
+    Módulo 123: con la sección de estadísticas, como el informe del día 1 y con su misma degradación. El adapter
+    llama en nombre de la persona que espera (token exchange), así que estadísticas decide con ella; el use case no
+    lo sabe."""
 
     rol_minimo = Rol.LECTOR
 
-    def __init__(self, *, datos: IDatosDelInforme, maquetador: IMaquetador, reloj: IReloj):
-        self.datos, self.maquetador, self.reloj = datos, maquetador, reloj
+    def __init__(
+        self,
+        *,
+        datos: IDatosDelInforme,
+        maquetador: IMaquetador,
+        reloj: IReloj,
+        estadisticas: IEstadisticasDelInforme | None = None,
+    ):
+        self.datos, self.maquetador, self.reloj, self.estadisticas = datos, maquetador, reloj, estadisticas
 
     def ejecutar(self, entrada: VerVistaPreviaInputDTO) -> bytes:
         entrada.actor.exigir(self.rol_minimo)
         mes = comprobar_mes(entrada.mes, self.reloj.hoy())
-        return self.maquetador.pdf(self.datos.del_mes(entrada.hogar_id, mes), entrada.idioma)
+        datos = datos_del_mes(self.datos, self.estadisticas, entrada.hogar_id, mes)
+        return self.maquetador.pdf(datos, entrada.idioma)
```

```diff
diff --git a/backend/informes/application/ports/i_estadisticas_del_informe.py b/backend/informes/application/ports/i_estadisticas_del_informe.py
index ee65275..aa8b1f4 100644
--- a/backend/informes/application/ports/i_estadisticas_del_informe.py
+++ b/backend/informes/application/ports/i_estadisticas_del_informe.py
@@ -1,5 +1,5 @@
 # informes/application/ports/i_estadisticas_del_informe.py — lo que el informe lleva del servicio de estadísticas
-# (módulo 119)
+# (módulos 119 y 123)
 from abc import ABC, abstractmethod
 
 from core.domain.vo.mes import Mes
@@ -8,7 +8,8 @@ from informes.domain.read_models.datos_del_informe import EstadisticasDelInforme
 
 class IEstadisticasDelInforme(ABC):
     """Otro servicio, en las palabras de los informes. El adapter (infrastructure/estadisticas/) lo pide por HTTP con
-    el token de servicio de Django; el use case no sabe que hay red, token ni JSON."""
+    el token de Django en su nombre (el informe del día 1) o en el de la persona que espera (la vista previa, módulo
+    123); el use case no sabe que hay red, token ni JSON, ni en nombre de quién se llama."""
 
     @abstractmethod
     def del_mes(self, hogar_id: int, mes: Mes) -> EstadisticasDelInforme:
```

```diff
diff --git a/backend/informes/application/shared/con_estadisticas.py b/backend/informes/application/shared/con_estadisticas.py
index d038076..33d721b 100644
--- a/backend/informes/application/shared/con_estadisticas.py
+++ b/backend/informes/application/shared/con_estadisticas.py
@@ -1,4 +1,5 @@
-# informes/application/shared/con_estadisticas.py — los datos del informe con su sección de estadísticas (módulos 119 y 122)
+# informes/application/shared/con_estadisticas.py — los datos del informe con su sección de estadísticas (módulos 119, 122
+# y 123)
 import logging
 from dataclasses import replace
 
@@ -16,7 +17,8 @@ def datos_del_mes(
 ) -> DatosDelInforme:
     """Lo que lleva el PDF (de finanzas y hogares) y, si hay servicio de estadísticas, su sección. Degradación: si
     estadísticas no contesta, el informe sale igual, sin la sección y con una nota. Una sección secundaria no tumba lo
-    principal (el PDF del mes). Lo usan el informe síncrono y el encargo por la cola: el mismo informe."""
+    principal (el PDF del mes). Lo usan el informe síncrono y el encargo por la cola (el mismo informe) y, desde el
+    123, la vista previa: con su adapter en nombre de la persona, la misma degradación."""
     del_mes = datos.del_mes(hogar_id, mes)
     if estadisticas is None:
         return del_mes
```

### 8.7 La regla de las colas, escrita donde se encola

`generar_informe` (Celery) es la tarea que pide un informe por alguien: lleva `usuario_id` (quién lo pidió) como dato, nunca su *token*. El comentario lo deja escrito en el sitio donde la tentación aparecería:

```diff
diff --git a/backend/informes/infrastructure/tasks/generar_informe_task.py b/backend/informes/infrastructure/tasks/generar_informe_task.py
index c751632..353b05f 100644
--- a/backend/informes/infrastructure/tasks/generar_informe_task.py
+++ b/backend/informes/infrastructure/tasks/generar_informe_task.py
@@ -1,4 +1,5 @@
-# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78, 88, 118 y 122)
+# informes/infrastructure/tasks/generar_informe_task.py — adapter de entrada de Celery (módulos 26, 78, 88, 118, 122
+# y 123)
 from datetime import date
 
 from celery import shared_task
@@ -22,6 +23,11 @@ from informes.infrastructure.messaging.publicador_eventos_django import GENERAR
     max_retries=3,
 )
 def generar_informe(hogar_id: int, mes: str, usuario_id: int | None = None, enviar: bool = True) -> int:
+    # Módulo 123, la regla de las colas: quién lo pidió viaja como DATOS del encargo (`usuario_id`), nunca como su
+    # token. Un bearer token de persona en un mensaje caducaría antes de procesarse (10 minutos; una cola con retraso
+    # o un reintento a la hora) y quedaría guardado en el broker, legible para quien lo lea. Aquí la confianza la da
+    # el broker (quién puede encolar), y por eso la sección de estadísticas se pide en nombre de gastos-backend (y
+    # el encargo al maquetador, del 122, tampoco lleva token de nadie)
     mes_ = Mes.de(date.fromisoformat(mes))
     if settings.INFORMES_MAQUETADOR == "cola":
         # Módulo 122: el PDF lo hace el maquetador cuando le llegue el encargo; esta tarea solo lo encarga (y termina)
```
## 9. El *runbook*: el paso de cada entorno

El código llega con el despliegue; la política, no. `gastos-backend` está registrado desde el 119 **sin** política (denegado por defecto), así que hay un paso a mano, una vez por entorno:

````diff
diff --git a/docs/runbook.md b/docs/runbook.md
--- a/docs/runbook.md
+++ b/docs/runbook.md
@@ -117,6 +117,19 @@ Django llama al maquetador y a estadísticas como el cliente `gastos-backend`, c
 
 Los tokens ya emitidos no cambian: los firma el servidor (con la clave de OIDC), no el cliente. **Si la privada se filtró**, añade la nueva y retira la vieja en el acto (paso 3 justo después del 1, y despliega): mientras, quien la tenga podría pedir tokens de servicio (de 5 minutos).
 
+## La vista previa en nombre de la persona: token exchange (módulo 123)
+
+La vista previa del informe pide la sección de estadísticas **en nombre de la persona que la mira**: Django cambia su token (el JWT de la SPA; el `gst_at_` de una aplicación, con el ejercicio 3: sin él, la vista previa no acepta tokens de aplicación) por uno para estadísticas (RFC 8693). El *authorization server* solo lo hace para los clientes con política, y `gastos-backend` se registró en el 119 sin ella (denegado por defecto). Una vez por entorno, después de desplegar:
+
+```bash
+docker compose exec web python manage.py intercambios_de_cliente gastos-backend \
+  --poner https://estadisticas.gastos.internal=gastos:leer
+```
+
+Sin ese paso, la vista previa sale igual, sin la sección y con la nota («no estaban disponibles»), y la auditoría lo dice: `docker compose exec web python manage.py shell -c "from oauth.models import IntercambioDeToken as I; print(list(I.objects.order_by('-id').values('creado', 'actor', 'usuario_id', 'resultado', 'motivo')[:20]))"` (resultado `unauthorized_client`). En los logs de `web`, cada decisión sale en `oauth.auditoria` (`token-exchange gastos-backend por usuario=7 → …: concedido`), y en los de `estadisticas-interno`, cada lectura con la cadena de `act`. Para cortarlo (un fallo en la vista previa, un incidente): `--quitar https://estadisticas.gastos.internal`; el informe del día 1 no cambia (sigue con *client credentials*).
+
+**Nunca** un token de persona en una cola (Celery, RabbitMQ, Kafka): caducaría antes de procesarse y quedaría guardado en el *broker*. Lo que se encola lleva la identidad como datos (el hogar, quién lo pidió), y el trabajo se hace en nombre del servicio.
+
 ## Los certificados de mTLS (módulo 120)
 
 Cada servicio tiene su certificado de la CA interna del entorno (`gastos-backend`, `maquetador`, `estadisticas-interno`), de 90 días. La clave de la CA está cifrada con SOPS en `infra/secretos/ca-<entorno>.key` (solo con tu clave de age) y su certificado, público, en `infra/ca/<entorno>.crt`. La EC2 nunca tiene la clave de la CA.
````

- **Sin el paso, nada se rompe**: la vista previa sale con la nota y la auditoría dice `unauthorized_client`. Es el comportamiento seguro por defecto, y el que se quiere si algún día hay que cortarlo (`--quitar`).
- **Producción da solo `gastos:leer`** para estadísticas. La vista previa no necesita más, y una política más ancha solo sería superficie.

## 10. Los tests: una regla, un ataque

Cada regla del *grant* y de estadísticas tiene al menos un test que intenta saltársela. Los del AS van contra el *token endpoint* de verdad (el cliente de pruebas de Django, la base de datos y las aserciones `private_key_jwt` de `gastos-backend`, como en el 119); los de estadísticas, contra su *app* interna con `TestClient`.

### 10.1 Las ayudas

`registrar_backend` registra `gastos-backend` como en producción, ya con su política; `intercambiar` hace la petición del *token exchange* (con `None` se quita un parámetro; con una lista, se repite):

```diff
diff --git a/backend/oauth/tests/infrastructure/servicio.py b/backend/oauth/tests/infrastructure/servicio.py
index 55be6c7..78c9d77 100644
--- a/backend/oauth/tests/infrastructure/servicio.py
+++ b/backend/oauth/tests/infrastructure/servicio.py
@@ -1,4 +1,5 @@
-"""Un cliente de servicio con claves (private_key_jwt) y sus aserciones, para los tests (módulo 119)."""
+"""Un cliente de servicio con claves (private_key_jwt) y sus aserciones, para los tests (módulo 119); y el token
+exchange en su nombre (módulo 123)."""
 
 import json
 import time
@@ -18,10 +19,15 @@ TOKEN = "/api/oauth/token/"
 MAQUETADOR = "https://maquetador.gastos.internal"
 ESTADISTICAS = "https://estadisticas.gastos.internal"
 TIPO = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
+EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
+JWT = "urn:ietf:params:oauth:token-type:jwt"
+ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"
+POLITICA = {ESTADISTICAS: frozenset({"gastos:leer"})}  # la de producción: la vista previa, en nombre de la persona
 
 
-def registrar_backend(*claves: str, client_id="gastos-backend"):
-    """gastos-backend como en producción: dos audiencias, cada una con su scope, y sus claves públicas."""
+def registrar_backend(*claves: str, client_id="gastos-backend", intercambios=POLITICA):
+    """gastos-backend como en producción: dos audiencias, cada una con su scope, sus claves públicas y (módulo 123)
+    su política de token exchange."""
     claves = claves or (settings.CLIENTE_DE_SERVICIO["clave"],)
     return registrar(
         client_id,
@@ -30,6 +36,7 @@ def registrar_backend(*claves: str, client_id="gastos-backend"):
         redirect_uris=(),
         audiencias={MAQUETADOR: frozenset({"maquetador:maquetar"}), ESTADISTICAS: frozenset({"estadisticas:informes"})},
         jwks={"keys": [jwk_publica(c) for c in claves]},
+        intercambios=intercambios,
     )
 
 
@@ -55,5 +62,21 @@ def pedir(asercion_: str | None = None, *, resource=MAQUETADOR, scope="maquetado
     return Client().post(TOKEN, datos)
 
 
+def intercambiar(subject_token, tipo=JWT, *, resource=ESTADISTICAS, scope="gastos:leer", asercion_=None, **extra):
+    """Módulo 123: el token exchange de gastos-backend con el token de una persona. `extra` con valor None quita ese
+    parámetro; una lista, lo repite."""
+    datos = {
+        "grant_type": EXCHANGE,
+        "client_assertion_type": TIPO,
+        "client_assertion": asercion_ if asercion_ is not None else asercion(),
+        "subject_token": subject_token,
+        "subject_token_type": tipo,
+        "resource": resource,
+        "scope": scope,
+    }
+    datos = {k: v for k, v in (datos | extra).items() if v is not None}
+    return Client().post(TOKEN, datos)
+
+
 def jwks_del_servidor() -> dict:
     return json.loads(Client().get("/api/oauth/.well-known/jwks.json").content)
```

```diff
diff --git a/backend/oauth/tests/infrastructure/flujo.py b/backend/oauth/tests/infrastructure/flujo.py
index 803f69e..b28ed55 100644
--- a/backend/oauth/tests/infrastructure/flujo.py
+++ b/backend/oauth/tests/infrastructure/flujo.py
@@ -29,9 +29,17 @@ def registrar(
     nombre=None,
     audiencias=None,  # módulo 119: los de servicio (servicio.py)
     jwks=None,
+    intercambios=None,  # módulo 123: la política de token exchange
 ):
     cmd = RegistrarClienteInputDTO(
-        nombre or client_id, tipo, frozenset(scopes.split()), tuple(redirect_uris), client_id, audiencias or {}, jwks
+        nombre or client_id,
+        tipo,
+        frozenset(scopes.split()),
+        tuple(redirect_uris),
+        client_id,
+        audiencias or {},
+        jwks,
+        intercambios or {},
     )
     return container.registrar_cliente().ejecutar(cmd)
 
```

El *fake* del repositorio gana los dos métodos, con el mismo `ClienteNoEncontradoException` y `replace` de `dataclasses` (los dos `import`, si hiciste el ejercicio 2 del 119, ya los tienes):

```diff
diff --git a/backend/oauth/tests/fakes/cliente_command_repository_fake.py b/backend/oauth/tests/fakes/cliente_command_repository_fake.py
--- a/backend/oauth/tests/fakes/cliente_command_repository_fake.py
+++ b/backend/oauth/tests/fakes/cliente_command_repository_fake.py
@@ -1,6 +1,8 @@
-# oauth/tests/fakes/cliente_command_repository_fake.py — IClienteCommandRepository en memoria (módulos 90 y 119)
+# oauth/tests/fakes/cliente_command_repository_fake.py — IClienteCommandRepository en memoria (módulos 90, 119 y 123)
 import secrets
+from dataclasses import replace
 
+from oauth.domain.exceptions.cliente_no_encontrado_exception import ClienteNoEncontradoException
 from oauth.domain.exceptions.cliente_ya_existe_exception import ClienteYaExisteException
 from oauth.domain.repositories.i_cliente_command_repository import IClienteCommandRepository
 from oauth.domain.vo.credenciales import Credenciales
@@ -27,3 +29,12 @@ class ClienteCommandRepositoryFake(IClienteCommandRepository):
 
     def guardar_jwks(self, client_id, jwks):
         self.clientes[client_id] = replace(self.clientes[client_id], jwks=jwks)
+
+    def intercambios(self, client_id):
+        if client_id not in self.clientes:
+            raise ClienteNoEncontradoException()
+        cliente = self.clientes[client_id]
+        return cliente.tipo, dict(cliente.intercambios)
+
+    def guardar_intercambios(self, client_id, intercambios):
+        self.clientes[client_id] = replace(self.clientes[client_id], intercambios=intercambios)
```

### 10.2 La política, sin Django

Denegada por defecto, los *scopes* del sujeto (con implicados), iguales o menos, solo *scopes* de la API y audiencias válidas, y solo clientes de servicio. El paquete `oauth/tests/domain/services/` es nuevo (con su `__init__.py` vacío):

```python
# backend/oauth/tests/domain/services/test_intercambio.py
"""La política de token exchange (módulo 123), sin Django: denegado por defecto, una audiencia de la tabla, y nunca
más scopes que los de la persona."""

import pytest

from oauth.domain.bo.cliente_nuevo import ClienteNuevo
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.domain.exceptions.intercambio_denegado_exception import IntercambioDenegadoException
from oauth.domain.exceptions.intercambio_no_valido_exception import IntercambioNoValidoException
from oauth.domain.exceptions.scopes_no_validos_exception import ScopesNoValidosException
from oauth.domain.services.intercambio import exigir_audiencia, scopes_concedidos, scopes_del_sujeto, validar_politica

E = "https://estadisticas.gastos.internal"
POLITICA = {E: frozenset({"gastos:leer"})}


def error(funcion, *args) -> str:
    with pytest.raises(IntercambioDenegadoException) as e:
        funcion(*args)
    return e.value.error


def test_denegado_por_defecto():
    assert error(exigir_audiencia, {}, E) == "unauthorized_client"
    assert error(exigir_audiencia, POLITICA, "https://maquetador.gastos.internal") == "invalid_target"
    exigir_audiencia(POLITICA, E)


def test_los_scopes_del_sujeto():
    assert scopes_del_sujeto(None) == {"gastos:leer", "gastos:escribir"}  # la SPA: la propia persona
    assert scopes_del_sujeto(frozenset({"openid", "gastos:escribir"})) == {"gastos:leer", "gastos:escribir"}
    assert scopes_del_sujeto(frozenset({"openid", "email"})) == frozenset()


def test_iguales_o_menos_nunca_mas():
    leer = frozenset({"gastos:leer"})
    assert scopes_concedidos(POLITICA, E, leer, scopes_del_sujeto(None)) == leer
    assert error(scopes_concedidos, POLITICA, E, frozenset(), scopes_del_sujeto(None)) == "invalid_scope"
    assert error(scopes_concedidos, POLITICA, E, frozenset({"gastos:escribir"}), scopes_del_sujeto(None)) == (
        "invalid_scope"
    )
    assert error(scopes_concedidos, POLITICA, E, leer, frozenset()) == "invalid_scope"


def test_la_politica_solo_con_scopes_de_la_api_y_audiencias_validas():
    assert validar_politica({"HTTPS://Estadisticas.gastos.internal/": ["gastos:leer"]}) == POLITICA
    for mala in (
        {E: ["estadisticas:informes"]},  # un scope de servicio: en nombre de alguien no
        {E: []},
        {"urn:gastos:estadisticas": ["gastos:leer"]},
        {E: ["gastos:leer"], E + "/": ["gastos:leer"]},
    ):
        with pytest.raises(IntercambioNoValidoException):
            validar_politica(mala)


def test_solo_un_cliente_de_servicio_tiene_politica():
    servicio = ClienteNuevo(
        "Backend", TipoCliente.SERVICIO, frozenset({"estadisticas:informes"}), intercambios=POLITICA
    )
    assert servicio.intercambios == POLITICA
    with pytest.raises(ScopesNoValidosException):
        ClienteNuevo(
            "CLI", TipoCliente.NATIVA, frozenset({"openid"}), ("http://127.0.0.1/callback",), intercambios=POLITICA
        )
```

### 10.3 El AS: el *token endpoint* de verdad

```python
# backend/oauth/tests/infrastructure/web/test_intercambio_de_tokens.py
"""El token exchange (RFC 8693, módulo 123): gastos-backend cambia el token de una persona por uno para estadísticas,
en su nombre (`sub` = la persona, `act` = gastos-backend). Lo que se emite y, sobre todo, un test de ataque por cada
regla del grant: subject_token de otra audiencia, caducado, revocado, de una sesión cerrada, alg=none, un ID token,
cliente sin permiso, audiencia no permitida, scope ampliado, requested_token_type no admitido…"""

import base64
import hashlib
import hmac
import json
import time
from datetime import timedelta

import jwt
import pytest
from django.conf import settings
from django.test import Client
from oauth2_provider.models import AccessToken
from rest_framework.test import APIClient

from conftest import UsuarioFactory
from oauth.domain.enums.tipo_cliente import TipoCliente
from oauth.infrastructure.database.models.intercambio_de_token_model import IntercambioDeToken
from oauth.tests.infrastructure.flujo import registrar, tokens
from oauth.tests.infrastructure.servicio import (
    ACCESS_TOKEN,
    EMISOR,
    ESTADISTICAS,
    JWT,
    MAQUETADOR,
    asercion,
    intercambiar,
    jwks_del_servidor,
    pedir,
    registrar_backend,
)
from usuarios.application.cambiar_contrasena_use_case.dtos.cambiar_contrasena_input_dto import (
    CambiarContrasenaInputDTO,
)
from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container as cuentas

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def backend():
    return registrar_backend()


@pytest.fixture
def ana():
    return UsuarioFactory(email="ana@example.com", is_active=True)


def de_la_spa(usuario) -> str:
    """El access token de una sesión de la SPA de verdad (simplejwt, con su sid)."""
    return cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.CONTRASENA)).tokens.access


def del_cli(usuario, scope="openid gastos:leer") -> dict:
    """Los tokens de gastos-cli (authorization code + PKCE): un gst_at_ y, con openid, su ID token."""
    registrar()
    return tokens(usuario, scope=scope)


def leer(token, audiencia=ESTADISTICAS) -> dict:
    """Como lo comprueba estadísticas (RFC 9068 §4): typ, firma con el JWKS del servidor, iss, aud."""
    assert jwt.get_unverified_header(token)["typ"] == "at+jwt"
    clave = jwt.PyJWK(jwks_del_servidor()["keys"][0]).key
    return jwt.decode(token, clave, algorithms=["RS256"], audience=audiencia, issuer=EMISOR)


def sin_verificar(token) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def firmado_como_la_spa(claims: dict, **cabecera) -> str:
    return jwt.encode(claims, settings.SIMPLE_JWT["SIGNING_KEY"], algorithm="RS256", headers=cabecera or None)


def rechazo(r, error="invalid_request"):
    assert r.status_code in (400, 401), r.content
    assert r.json()["error"] == error, r.content
    assert r["Content-Type"] == "application/json"
    assert "access_token" not in r.json()
    return r.json()


def ultimo() -> IntercambioDeToken:
    return IntercambioDeToken.objects.order_by("-id").first()


# ── Lo que se emite ──
def test_el_jwt_de_la_spa_se_cambia_por_uno_para_estadisticas_en_nombre_de_la_persona(ana):
    subject = de_la_spa(ana)
    r = intercambiar(subject)

    assert r.status_code == 200, r.content
    cuerpo = r.json()
    assert cuerpo["issued_token_type"] == ACCESS_TOKEN and cuerpo["token_type"] == "Bearer"
    assert cuerpo["scope"] == "gastos:leer" and 0 < cuerpo["expires_in"] <= 300 and "refresh_token" not in cuerpo
    claims = leer(cuerpo["access_token"])
    assert claims["sub"] == str(ana.pk) and claims["act"] == {"sub": "gastos-backend"}
    assert claims["client_id"] == "gastos-backend" and claims["scope"] == "gastos:leer"
    assert claims["sid"] == sin_verificar(subject)["sid"]  # para que estadísticas lo corte al cerrarse la sesión
    assert claims["exp"] <= sin_verificar(subject)["exp"] and claims["exp"] - claims["iat"] == cuerpo["expires_in"]
    assert len(claims["jti"]) == 32
    # Guardado como cualquier token (su hash): a nombre de la persona, del cliente que actúa y para esa audiencia
    fila = AccessToken.objects.get(user=ana)
    assert fila.application.client_id == "gastos-backend" and fila.resource == [ESTADISTICAS]
    assert fila.scope == "gastos:leer" and fila.token != cuerpo["access_token"]
    # Y auditado (sin el token)
    auditado = ultimo()
    assert (auditado.resultado, auditado.actor, auditado.usuario_id) == ("concedido", "gastos-backend", ana.pk)
    assert auditado.jti == claims["jti"] and auditado.token == fila and auditado.tipo_de_sujeto == JWT
    assert subject not in str(auditado.__dict__) and cuerpo["access_token"] not in str(auditado.__dict__)


def test_no_vive_mas_que_el_token_de_partida(ana, time_machine):
    subject = de_la_spa(ana)  # 10 minutos
    time_machine.move_to(timedelta(minutes=8), tick=False)
    cuerpo = intercambiar(subject).json()
    assert 110 <= cuerpo["expires_in"] <= 120  # le quedaban 2 minutos: no 5
    assert leer(cuerpo["access_token"])["exp"] <= sin_verificar(subject)["exp"]


def test_un_gst_at_de_una_aplicacion_tambien(ana):
    cli = del_cli(ana)
    r = intercambiar(cli["access_token"], ACCESS_TOKEN)
    assert r.status_code == 200, r.content
    claims = leer(r.json()["access_token"])
    assert claims["sub"] == str(ana.pk) and claims["act"] == {"sub": "gastos-backend"} and "sid" not in claims
    assert ultimo().tipo_de_sujeto == ACCESS_TOKEN


def test_el_destino_como_audience(ana):
    r = intercambiar(de_la_spa(ana), resource=None, audience=ESTADISTICAS)
    assert r.status_code == 200, r.content
    assert leer(r.json()["access_token"])["aud"] == ESTADISTICAS


def test_requested_token_type_access_token_vale(ana):
    assert intercambiar(de_la_spa(ana), requested_token_type=ACCESS_TOKEN).status_code == 200


# ── El token de la persona (invalid_request, sin decir por qué; el porqué, en la auditoría) ──
def test_un_subject_token_de_otra_audiencia(ana):
    claims = sin_verificar(de_la_spa(ana)) | {"aud": ["gastos-estadisticas"]}  # firmado de verdad, pero no para Django
    cuerpo = rechazo(intercambiar(firmado_como_la_spa(claims)))
    assert cuerpo["error_description"] == "El subject_token no vale."
    assert ultimo().motivo.startswith("JWT para otra audiencia") and ultimo().usuario_id is None


def test_un_subject_token_caducado(ana, time_machine):
    subject = de_la_spa(ana)
    time_machine.move_to(timedelta(minutes=11), tick=False)
    rechazo(intercambiar(subject))
    assert "expired" in ultimo().motivo


def test_una_sesion_cerrada_corta_el_intercambio(ana):
    subject = de_la_spa(ana)
    cuentas.cerrar_sesion().ejecutar(CerrarSesionInputDTO(ana.pk, sin_verificar(subject)["sid"]))
    rechazo(intercambiar(subject))
    assert "sesion_cerrada" in ultimo().motivo


def test_cerrar_la_sesion_revoca_lo_ya_intercambiado(ana):
    subject = de_la_spa(ana)
    emitido = intercambiar(subject).json()["access_token"]
    assert AccessToken.objects.filter(user=ana).exists()

    cuentas.cerrar_sesion().ejecutar(CerrarSesionInputDTO(ana.pk, sin_verificar(subject)["sid"]))

    assert not AccessToken.objects.filter(user=ana).exists()  # la introspección ya dice active=false
    assert leer(emitido)  # el JWT sigue firmado: vale hasta su exp donde no se mire el sid (estadísticas sí lo mira)


def test_con_la_contrasena_cambiada_el_jwt_de_la_spa_ya_no_vale(ana):
    subject = de_la_spa(ana)
    cuentas.cambiar_contrasena().ejecutar(
        CambiarContrasenaInputDTO(ana.pk, "clave-segura-123", "otra-clave-segura-456")
    )
    rechazo(intercambiar(subject))


def test_un_gst_at_revocado(ana):
    cli = del_cli(ana)
    revocado = Client().post("/api/oauth/revoke_token/", {"token": cli["access_token"], "client_id": "gastos-cli"})
    assert revocado.status_code == 200
    rechazo(intercambiar(cli["access_token"], ACCESS_TOKEN))
    assert ultimo().motivo == "gst_at_ desconocido o revocado"


def test_un_gst_at_caducado(ana, time_machine):
    cli = del_cli(ana)
    time_machine.move_to(timedelta(minutes=11), tick=False)
    rechazo(intercambiar(cli["access_token"], ACCESS_TOKEN))
    assert ultimo().motivo == "gst_at_ caducado"


def test_alg_none(ana):
    claims = sin_verificar(de_la_spa(ana))
    rechazo(intercambiar(jwt.encode(claims, None, algorithm="none")))


def test_hs256_con_la_clave_publica_de_la_spa(ana):
    """La confusión de algoritmos: HS256 con la pública (la del JWKS de la SPA) como secreto, a mano (PyJWT se niega a
    usar un PEM como secreto, que es justo lo que haría una biblioteca descuidada)."""
    claims = sin_verificar(de_la_spa(ana))

    def b64(datos: bytes) -> str:
        return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()

    firmado = f"{b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}).encode())}.{b64(json.dumps(claims).encode())}"
    secreto = settings.SIMPLE_JWT["VERIFYING_KEY"].encode()
    falso = f"{firmado}.{b64(hmac.new(secreto, firmado.encode(), hashlib.sha256).digest())}"
    rechazo(intercambiar(falso))


@pytest.mark.parametrize("tipo", [JWT, ACCESS_TOKEN])
def test_un_id_token_no_es_un_subject_token(ana, tipo):
    id_token = del_cli(ana, scope="openid email gastos:leer")["id_token"]
    rechazo(intercambiar(id_token, tipo))


def test_el_refresh_de_la_spa_tampoco(ana):
    abierta = cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(ana.pk, Factor.CONTRASENA))
    rechazo(intercambiar(abierta.tokens.refresh))


def test_un_token_de_servicio_no_tiene_persona():
    servicio = pedir(resource=ESTADISTICAS, scope="estadisticas:informes").json()["access_token"]
    rechazo(intercambiar(servicio))
    rechazo(intercambiar(servicio, ACCESS_TOKEN))


def test_un_token_ya_intercambiado_no_se_vuelve_a_cambiar(ana):
    delegado = intercambiar(de_la_spa(ana)).json()["access_token"]
    rechazo(intercambiar(delegado))
    rechazo(intercambiar(delegado, ACCESS_TOKEN))


def test_cada_token_con_su_tipo(ana):
    cli = del_cli(ana)
    rechazo(intercambiar(cli["access_token"], JWT))
    rechazo(intercambiar(de_la_spa(ana), ACCESS_TOKEN))


def test_una_cuenta_desactivada(ana):
    subject = de_la_spa(ana)
    ana.is_active = False
    ana.save(update_fields=["is_active"])
    rechazo(intercambiar(subject))


# ── El cliente y la política ──
def test_un_cliente_sin_politica_no_cambia_tokens(ana):
    registrar_backend(client_id="otro-servicio", intercambios={})
    r = intercambiar(de_la_spa(ana), asercion_=asercion(iss="otro-servicio", sub="otro-servicio"))
    rechazo(r, "unauthorized_client")
    auditado = ultimo()
    assert auditado.actor == "otro-servicio" and auditado.usuario_id is None  # ni se miró el token de la persona


def test_un_cliente_con_secreto_y_sin_politica(ana):
    monitor = registrar("monitor", tipo=TipoCliente.SERVICIO, scopes="operaciones:leer", redirect_uris=())
    datos = {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": de_la_spa(ana)}
    datos |= {"subject_token_type": JWT, "resource": ESTADISTICAS, "scope": "gastos:leer"}
    r = Client().post("/api/oauth/token/", datos | {"client_id": "monitor", "client_secret": monitor.client_secret})
    rechazo(r, "unauthorized_client")


def test_sin_autenticar_el_cliente_ni_se_audita(ana):
    r = intercambiar(de_la_spa(ana), asercion_=asercion(exp=int(time.time()) - 10))
    rechazo(r, "invalid_client")
    assert not IntercambioDeToken.objects.exists()


@pytest.mark.parametrize(
    "destino",
    [
        {"resource": MAQUETADOR},  # una audiencia del cliente, pero no para esto
        {"resource": "https://otro.gastos.internal"},
        {"resource": "urn:gastos:estadisticas"},  # DOT: sin host no es un resource
        {"resource": [ESTADISTICAS, MAQUETADOR]},  # dos: un token por audiencia
        {"resource": ESTADISTICAS, "audience": MAQUETADOR},
        {"resource": None},  # ninguna
    ],
)
def test_audiencia_no_permitida(ana, destino):
    rechazo(intercambiar(de_la_spa(ana), **destino), "invalid_target")


def test_el_mismo_destino_en_resource_y_audience_es_uno(ana):
    assert intercambiar(de_la_spa(ana), audience="HTTPS://Estadisticas.gastos.internal/").status_code == 200


@pytest.mark.parametrize("scope", ["gastos:escribir", "gastos:leer gastos:escribir", "estadisticas:informes", None])
def test_scope_ampliado_o_ajeno(ana, scope):
    rechazo(intercambiar(de_la_spa(ana), scope=scope), "invalid_scope")


def test_no_mas_scopes_que_los_del_gst_at(ana):
    cli = del_cli(ana, scope="openid email")  # sin gastos:leer: la persona no dio acceso a sus datos
    rechazo(intercambiar(cli["access_token"], ACCESS_TOKEN), "invalid_scope")
    assert ultimo().motivo == "Más scopes que los del token de la persona."


def test_un_gst_at_con_gastos_escribir_incluye_gastos_leer(ana):
    cli = del_cli(ana, scope="openid gastos:escribir")
    assert intercambiar(cli["access_token"], ACCESS_TOKEN).status_code == 200


# ── La forma de la petición ──
@pytest.mark.parametrize(
    "pedido",
    [
        "urn:ietf:params:oauth:token-type:id_token",
        "urn:ietf:params:oauth:token-type:refresh_token",
        "urn:ietf:params:oauth:token-type:jwt",
    ],
)
def test_requested_token_type_no_admitido(ana, pedido):
    cuerpo = rechazo(intercambiar(de_la_spa(ana), requested_token_type=pedido))
    assert "requested_token_type" in cuerpo["error_description"]


def test_sin_actor_token(ana):
    subject = de_la_spa(ana)
    rechazo(intercambiar(subject, actor_token=subject, actor_token_type=JWT))
    rechazo(intercambiar(subject, actor_token_type=JWT))


@pytest.mark.parametrize(
    ("con_token", "tipo"),
    [(False, JWT), (True, None), (True, "urn:ietf:params:oauth:token-type:saml2"), (True, "jwt")],
)
def test_peticion_incompleta_o_de_otro_tipo(ana, con_token, tipo):
    rechazo(intercambiar(de_la_spa(ana) if con_token else None, tipo))


def test_un_subject_token_repetido(ana):
    datos = {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": [de_la_spa(ana), "x"]}
    r = Client().post("/api/oauth/token/", datos | {"subject_token_type": JWT, "client_assertion": asercion()})
    rechazo(r)


# ── El token emitido, donde no toca ──
def test_el_delegado_no_vale_en_la_api_de_django(ana):
    delegado = intercambiar(de_la_spa(ana)).json()["access_token"]
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {delegado}")
    assert api.get("/api/v1/hogares/").status_code == 401


def test_el_delegado_no_vale_para_otra_audiencia(ana):
    delegado = intercambiar(de_la_spa(ana)).json()["access_token"]
    with pytest.raises(jwt.InvalidAudienceError):
        leer(delegado, audiencia=MAQUETADOR)


def test_el_discovery_lo_anuncia():
    datos = Client().get("/api/oauth/.well-known/openid-configuration").json()
    assert "urn:ietf:params:oauth:grant-type:token-exchange" in datos["grant_types_supported"]
```

Lo que prueba cada grupo:

| Regla | El ataque | Respuesta |
|---|---|---|
| 1. El actor se autentica | Sin aserción válida | 401 `invalid_client`, **sin auditar** |
| 2. La forma | Con `actor_token` (o solo su tipo); sin `subject_token` o sin su tipo; un tipo no admitido (`…:saml2`, o `jwt` a secas); `requested_token_type` de ID token, de *refresh* o de `jwt`; dos `subject_token` | `invalid_request` (los repetidos, 400 del *token endpoint*) |
| 3. La política (sin abrir el *subject*) | Un cliente sin política, con aserción o con secreto | `unauthorized_client` |
| | El maquetador, otro servicio, un `urn:`, dos destinos, `resource` ≠ `audience`, ninguno | `invalid_target` |
| 4. El *subject* | JWT de otra audiencia (solo estadísticas), caducado, de una sesión cerrada, de antes de cambiar la contraseña; `alg=none`; HS256 con la clave pública; un ID token (como `jwt` y como `access_token`); el *refresh* de la SPA; un `gst_at_` revocado o caducado; un *token* de servicio; uno ya intercambiado; cada *token* con el tipo del otro; una cuenta desactivada | `invalid_request` "El subject_token no vale." (el motivo, en la auditoría) |
| 5. Los *scopes* | `gastos:escribir`, los dos, `estadisticas:informes`, ninguno; más que los del `gst_at_` | `invalid_scope` |
| 6. La vida | Un *subject* al que le quedan 2 minutos | `expires_in` ≈ 120 |
| Después | Cerrar la sesión | La fila de DOT de lo emitido, borrada |
| El *token* emitido | Usarlo contra la API de Django; validarlo con la audiencia del maquetador | 401; `InvalidAudienceError` |

Y lo que se concede: el JWT de la SPA y un `gst_at_`, con sus *claims* (`sub`, `act`, `client_id`, `aud`, `scope`, `sid` solo con la SPA, `jti`, `exp` ≤ el del *subject*), la respuesta de RFC 8693, la fila de DOT (persona, cliente, `resource`), la auditoría sin *tokens*, `audience` en vez de `resource`, y el *discovery*.

### 10.4 Las órdenes

Registrar `gastos-backend` con `--intercambio`; un intercambio mal escrito o con un *scope* de servicio; dar y quitar la política a uno ya registrado:

```diff
diff --git a/backend/oauth/tests/management/commands/test_comandos.py b/backend/oauth/tests/management/commands/test_comandos.py
index 9967190..bfb8291 100644
--- a/backend/oauth/tests/management/commands/test_comandos.py
+++ b/backend/oauth/tests/management/commands/test_comandos.py
@@ -77,6 +77,7 @@ def test_generar_la_clave_y_registrar_gastos_backend(tmp_path):
         "--scopes", "maquetador:maquetar estadisticas:informes",
         "--audiencia", "https://maquetador.gastos.internal=maquetador:maquetar",
         "--audiencia", "https://estadisticas.gastos.internal=estadisticas:informes",
+        "--intercambio", "https://estadisticas.gastos.internal=gastos:leer",  # módulo 123: la vista previa
         "--jwks", str(publica), stdout=salida,
     )  # fmt: skip
     assert salida.getvalue() == "client_id: gastos-backend\n"  # con claves, ni secreto que enseñar
@@ -86,9 +87,39 @@ def test_generar_la_clave_y_registrar_gastos_backend(tmp_path):
         "https://estadisticas.gastos.internal": ["estadisticas:informes"],
     }
     assert cliente.jwks == {"keys": [clave]}
+    assert cliente.intercambios == {"https://estadisticas.gastos.internal": ["gastos:leer"]}
 
 
 def test_una_audiencia_mal_escrita():
     with pytest.raises(CommandError, match="URL=scope"):
         call_command("crear_cliente_oauth", "X", "--tipo", "servicio", "--scopes", "maquetador:maquetar",
                      "--audiencia", "https://maquetador.gastos.internal")  # fmt: skip
+
+
+def test_un_intercambio_mal_escrito_o_con_un_scope_de_servicio():
+    with pytest.raises(CommandError, match="--intercambio"):
+        call_command("crear_cliente_oauth", "X", "--tipo", "servicio", "--scopes", "estadisticas:informes",
+                     "--intercambio", "https://estadisticas.gastos.internal")  # fmt: skip
+    with pytest.raises(CommandError, match="solo scopes de la API"):
+        call_command("crear_cliente_oauth", "X", "--tipo", "servicio", "--scopes", "estadisticas:informes",
+                     "--intercambio", "https://estadisticas.gastos.internal=estadisticas:informes")  # fmt: skip
+
+
+def test_dar_y_quitar_la_politica_a_un_cliente_ya_registrado():
+    from oauth.tests.infrastructure.servicio import registrar_backend
+
+    registrar_backend(intercambios={})  # como quedó registrado en el 119: sin política
+    salida = StringIO()
+    call_command("intercambios_de_cliente", "gastos-backend", stdout=salida)
+    assert salida.getvalue() == ""
+    salida = StringIO()
+    call_command(
+        "intercambios_de_cliente", "gastos-backend", "--poner",
+        "HTTPS://estadisticas.gastos.internal/=gastos:leer", stdout=salida,
+    )  # fmt: skip
+    assert salida.getvalue() == "https://estadisticas.gastos.internal=gastos:leer\n"
+    assert ClienteOAuth.objects.get().intercambios == {"https://estadisticas.gastos.internal": ["gastos:leer"]}
+    call_command("intercambios_de_cliente", "gastos-backend", "--quitar", "https://estadisticas.gastos.internal")
+    assert ClienteOAuth.objects.get().intercambios == {}
+    with pytest.raises(CommandError):
+        call_command("intercambios_de_cliente", "no-existe")
```

### 10.5 Django: el cliente, la vista previa y el *container*

El cliente, contra el AS de verdad por un transporte de httpx: un *token* por llamada (dos llamadas, dos *tokens*), la sesión cerrada (`TokenDeServicioRechazadoException`), el `repr` sin *token* y `AuthDelegada` sin reintento:

```python
# backend/core/tests/infrastructure/identidad/test_token_delegado.py
"""Django pidiendo un token EN NOMBRE de una persona (módulo 123): el token exchange contra el authorization server de
verdad (sin red), sin caché, y su httpx.Auth sin reintentos."""

import httpx
import jwt
import pytest

from conftest import UsuarioFactory
from core.domain.enums.tipo_de_token import TipoDeToken
from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
from core.domain.vo.credencial_de_persona import CredencialDePersona
from core.infrastructure.identidad import fabrica
from core.infrastructure.identidad.auth_delegada import AuthDelegada
from usuarios.application.cerrar_todas_las_sesiones_use_case.dtos.cerrar_todas_las_sesiones_input_dto import (
    CerrarTodasLasSesionesInputDTO,
)
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container as cuentas

pytestmark = pytest.mark.django_db
ESTADISTICAS = "https://estadisticas.gastos.internal"
LEER = frozenset({"gastos:leer"})


@pytest.fixture
def ana(gastos_backend):
    usuario = UsuarioFactory(email="ana@example.com")
    acceso = cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(usuario.pk, Factor.CONTRASENA)).tokens.access
    return usuario, CredencialDePersona(acceso, TipoDeToken.JWT)


def test_un_token_en_nombre_de_la_persona_y_sin_cache(ana):
    usuario, persona = ana
    tokens = fabrica.tokens_delegados()
    uno, otro = tokens.en_nombre_de(persona, ESTADISTICAS, LEER), tokens.en_nombre_de(persona, ESTADISTICAS, LEER)
    assert uno != otro  # uno por petición: ninguno sobrevive a la suya
    claims = jwt.decode(uno, options={"verify_signature": False})
    assert claims["sub"] == str(usuario.pk) and claims["act"] == {"sub": "gastos-backend"}
    assert claims["aud"] == ESTADISTICAS and claims["scope"] == "gastos:leer"


def test_con_la_sesion_cerrada_el_servidor_dice_que_no(ana):
    usuario, persona = ana
    cuentas.cerrar_todas_las_sesiones().ejecutar(CerrarTodasLasSesionesInputDTO(usuario.pk))
    with pytest.raises(TokenDeServicioRechazadoException, match="invalid_request"):
        fabrica.tokens_delegados().en_nombre_de(persona, ESTADISTICAS, LEER)


def test_el_token_de_la_persona_no_se_ve_en_un_repr(ana):
    _, persona = ana
    assert persona.token not in repr(persona) and "JWT" in repr(persona)


class Delegados:
    def __init__(self):
        self.n = 0

    def en_nombre_de(self, persona, audiencia, scopes):
        self.n += 1
        return f"delegado-{self.n}"


def test_auth_delegada_pone_el_token_y_no_repite_un_401():
    delegados, vistas = Delegados(), []

    def servicio(peticion):
        vistas.append(peticion.headers["Authorization"])
        return httpx.Response(401, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})

    auth = AuthDelegada(delegados, CredencialDePersona("eyJ…", TipoDeToken.JWT), ESTADISTICAS, LEER)
    with httpx.Client(transport=httpx.MockTransport(servicio), auth=auth) as http:
        assert http.get("https://estadisticas.test/x").status_code == 401
    assert vistas == ["Bearer delegado-1"] and delegados.n == 1  # el mismo token de partida daría lo mismo
```

La vista previa de punta a punta: la sección pedida en nombre de la persona (el *token* que llega a estadísticas, abierto: `sub`, `act`, `aud`), sin *token* de persona (ni sección ni nota, y nada pedido en nombre propio), un 404 de estadísticas, la política quitada y la sesión cerrada **a media petición** (la nota):

```python
# backend/informes/tests/infrastructure/api/v1/test_vista_previa_con_estadisticas.py
"""La vista previa con la sección de estadísticas (módulo 123): con una persona delante, Django pide la sección EN SU
NOMBRE (token exchange de su token: el authorization server de verdad, sin red) y estadísticas decide con ella. Si no
se puede (sesión cerrada, la política no lo deja, estadísticas dice que no), la vista previa sale igual, con la nota."""

import functools

import httpx
import jwt
import pytest
from django.core.cache import cache

from informes.infrastructure import container
from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import texto_pdf
from oauth.models import ClienteOAuth, IntercambioDeToken
from usuarios.application.cerrar_todas_las_sesiones_use_case.dtos.cerrar_todas_las_sesiones_input_dto import (
    CerrarTodasLasSesionesInputDTO,
)
from usuarios.infrastructure import container as cuentas

pytestmark = pytest.mark.django_db
SECCION = "Los últimos seis meses"
NOTA = "Las estadísticas no estaban disponibles al generar este informe."
RESUMEN = {
    "hogar_id": 1,
    "mes": "2026-10",
    "ultimo_evento": None,
    "tendencia": [
        {"mes": m, "gastos": "10.00", "ingresos": "0", "ahorro": "-10.00"}
        for m in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10")
    ],
    "dia_de_mas_gasto": {"dia": 5, "gasto_medio": "18.00"},
}


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el circuito y los throttles


@pytest.fixture
def estadisticas(settings, monkeypatch, gastos_backend):
    """Estadísticas detrás de un transporte de httpx: apunta lo que recibe y contesta lo que diga el test."""
    settings.INFORMES_ESTADISTICAS_URL = "https://estadisticas-interno:8443"
    servicio = type("Estadisticas", (), {"autorizaciones": [], "estado": 200})()

    def contestar(peticion: httpx.Request) -> httpx.Response:
        servicio.autorizaciones.append(peticion.headers["Authorization"].removeprefix("Bearer "))
        return httpx.Response(servicio.estado, json=RESUMEN if servicio.estado == 200 else {"detail": "no"})

    transporte = httpx.MockTransport(contestar)
    monkeypatch.setattr(
        container, "EstadisticasPorHttp", functools.partial(container.EstadisticasPorHttp, transporte=transporte)
    )
    return servicio


def url(hogar, mes="2026-10"):
    return f"/api/v1/hogares/{hogar.pk}/informes/{mes}/vista-previa/"


def pdf(respuesta) -> str:
    assert respuesta.status_code == 200, respuesta.content[:300]
    return texto_pdf(b"".join(respuesta.streaming_content))


def test_la_seccion_se_pide_en_nombre_de_la_persona(hogar_con_datos, sesion, estadisticas):
    hogar, roles = hogar_con_datos
    lector = roles["lector"]

    texto = pdf(sesion(lector).get(url(hogar)))

    assert SECCION in texto and NOTA not in texto
    (token,) = estadisticas.autorizaciones
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == str(lector.pk) and claims["act"] == {"sub": "gastos-backend"}
    assert (claims["aud"], claims["scope"]) == ("https://estadisticas.gastos.internal", "gastos:leer")
    assert claims["sid"]  # la sesión de la SPA: estadísticas lo corta si se cierra
    assert IntercambioDeToken.objects.get().resultado == "concedido"


def test_sin_token_de_persona_no_hay_seccion_ni_se_pide_en_nombre_propio(hogar_con_datos, cliente, estadisticas):
    hogar, roles = hogar_con_datos
    texto = pdf(cliente(roles["lector"]).get(url(hogar)))  # force_authenticate: sin Bearer que cambiar
    assert SECCION not in texto and NOTA not in texto and estadisticas.autorizaciones == []


def test_si_estadisticas_dice_que_no_sale_con_la_nota(hogar_con_datos, sesion, estadisticas):
    hogar, roles = hogar_con_datos
    estadisticas.estado = 404  # p. ej., la persona no es miembro en su proyección (aún no le ha llegado el evento)
    texto = pdf(sesion(roles["lector"]).get(url(hogar)))
    assert NOTA in texto and SECCION not in texto


def test_si_el_servidor_no_cambia_el_token_tambien(hogar_con_datos, sesion, estadisticas):
    hogar, roles = hogar_con_datos
    ClienteOAuth.objects.filter(aplicacion__client_id="gastos-backend").update(intercambios={})
    texto = pdf(sesion(roles["lector"]).get(url(hogar)))
    assert NOTA in texto and estadisticas.autorizaciones == []  # sin token, ni se llama
    assert IntercambioDeToken.objects.get().resultado == "unauthorized_client"


def test_con_la_sesion_cerrada_a_media_peticion(hogar_con_datos, sesion, estadisticas, monkeypatch):
    """La sesión se cierra entre que la API autentica la petición y Django pide el token: el servidor ya no lo da."""
    hogar, roles = hogar_con_datos
    lector = roles["lector"]
    original = container.ver_vista_previa

    def cerrando(persona):
        cuentas.cerrar_todas_las_sesiones().ejecutar(CerrarTodasLasSesionesInputDTO(lector.pk))
        return original(persona)

    monkeypatch.setattr(container, "ver_vista_previa", cerrando)
    texto = pdf(sesion(lector).get(url(hogar)))
    assert NOTA in texto and estadisticas.autorizaciones == []
    assert IntercambioDeToken.objects.get().resultado == "invalid_request"
```

El *container* (el día 1 con `AuthDeServicio`, la vista previa con `AuthDelegada`, el mismo circuito) y los tests del *adapter* y de Pact, que montan su `AuthDeServicio`:

```diff
diff --git a/backend/informes/tests/infrastructure/test_container.py b/backend/informes/tests/infrastructure/test_container.py
index 7fa4e3a..a4de56a 100644
--- a/backend/informes/tests/infrastructure/test_container.py
+++ b/backend/informes/tests/infrastructure/test_container.py
@@ -2,6 +2,10 @@
 
 import pytest
 
+from core.domain.enums.tipo_de_token import TipoDeToken
+from core.domain.vo.credencial_de_persona import CredencialDePersona
+from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
+from core.infrastructure.identidad.auth_delegada import AuthDelegada
 from informes.domain.exceptions.maquetador_no_disponible_exception import MaquetadorNoDisponibleException
 from informes.infrastructure import container
 from informes.infrastructure.grpc.maquetador_grpc import MaquetadorGrpc
@@ -66,6 +70,10 @@ def test_con_url_las_pide_por_http_con_su_audiencia_su_timeout_y_su_circuito(set
     assert isinstance(e, EstadisticasPorHttp) and e.timeout == 2.0
     assert e.auth.audiencia == "https://estadisticas.gastos.internal"
     assert e.circuito.clave_abierto == "cb:estadisticas:http://estadisticas-api:8000:abierto"
-    assert container.ver_vista_previa().maquetador is not None and not hasattr(
-        container.ver_vista_previa(), "estadisticas"
-    )
+    assert isinstance(e.auth, AuthDeServicio)  # el día 1: en su propio nombre
+    # Módulo 123: la vista previa, solo en nombre de una persona (con su token); sin él, sin la sección
+    assert container.ver_vista_previa().estadisticas is None
+    delegada = container.ver_vista_previa(CredencialDePersona("eyJ…", TipoDeToken.JWT)).estadisticas
+    assert isinstance(delegada.auth, AuthDelegada) and delegada.auth.scopes == {"gastos:leer"}
+    assert delegada.auth.audiencia == "https://estadisticas.gastos.internal"
+    assert delegada.circuito.clave_abierto == e.circuito.clave_abierto  # el mismo destino, el mismo circuito
```

```diff
diff --git a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_http.py b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_http.py
index a2a5c68..1e8ffac 100644
--- a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_http.py
+++ b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_http.py
@@ -12,8 +12,10 @@ from django.core.cache import cache
 from core.domain.exceptions.token_de_servicio_rechazado_exception import TokenDeServicioRechazadoException
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
 from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
 from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
+from informes.infrastructure.estadisticas.estadisticas_por_http import SCOPES_DE_SERVICIO as SCOPES
 from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
 
 OCT = Mes(2026, 10)
@@ -55,8 +57,7 @@ def adapter(servidor, *, tokens=None, umbral=5, esperas=None):
     circuito = CircuitBreaker(f"estadisticas:{URL}", umbral=umbral, enfriamiento=30, cuentan=(Transitorio,))
     return EstadisticasPorHttp(
         URL,
-        tokens=tokens or TokensDeServicioFake(),
-        audiencia="https://estadisticas.gastos.internal",
+        auth=AuthDeServicio(tokens or TokensDeServicioFake(), "https://estadisticas.gastos.internal", SCOPES),
         circuito=circuito,
         transporte=httpx.MockTransport(servidor),
         dormir=(esperas.append if esperas is not None else lambda s: None),
```

```diff
diff --git a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
index 3e71cf9..0b4adae 100644
--- a/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
+++ b/backend/informes/tests/infrastructure/estadisticas/test_estadisticas_por_https.py
@@ -14,10 +14,12 @@ from django.core.cache import cache
 
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
 from core.infrastructure.identidad.tls_de_servicio import TlsDeServicio
 from core.tests import pki
 from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
 from informes.domain.exceptions.estadisticas_no_disponibles_exception import EstadisticasNoDisponiblesException
+from informes.infrastructure.estadisticas.estadisticas_por_http import SCOPES_DE_SERVICIO as SCOPES
 from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
 from informes.tests.infrastructure.estadisticas.test_estadisticas_por_http import RESUMEN
 
@@ -78,8 +80,7 @@ def interno(tmp_path):
 def adapter(url: str, tls: TlsDeServicio | None = None) -> EstadisticasPorHttp:
     return EstadisticasPorHttp(
         url,
-        tokens=TokensDeServicioFake(),
-        audiencia="https://estadisticas.gastos.internal",
+        auth=AuthDeServicio(TokensDeServicioFake(), "https://estadisticas.gastos.internal", SCOPES),
         circuito=CircuitBreaker(f"estadisticas:{url}", umbral=5, enfriamiento=30, cuentan=(Transitorio,)),
         tls=tls or TlsDeServicio(pki.directorio() / "backend"),
         dormir=lambda s: None,
```

```diff
diff --git a/backend/informes/tests/contratos/test_pact_estadisticas.py b/backend/informes/tests/contratos/test_pact_estadisticas.py
index 12892d1..35684e6 100644
--- a/backend/informes/tests/contratos/test_pact_estadisticas.py
+++ b/backend/informes/tests/contratos/test_pact_estadisticas.py
@@ -16,7 +16,9 @@ from pact import Pact, match
 
 from core.domain.vo.mes import Mes
 from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from core.infrastructure.identidad.auth_de_servicio import AuthDeServicio
 from core.tests.fakes.tokens_de_servicio_fake import TokensDeServicioFake
+from informes.infrastructure.estadisticas.estadisticas_por_http import SCOPES_DE_SERVICIO as SCOPES
 from informes.infrastructure.estadisticas.estadisticas_por_http import EstadisticasPorHttp, Transitorio
 
 PACTS = Path(__file__).parents[4] / "contratos" / "pacts"  # la raíz del repo: backend/../contratos/pacts
@@ -30,9 +32,8 @@ def importe(ejemplo: str):
 
 def adapter(url: str) -> EstadisticasPorHttp:
     circuito = CircuitBreaker("estadisticas:pact", cuentan=(Transitorio,))
-    return EstadisticasPorHttp(
-        url, tokens=TokensDeServicioFake(), audiencia="https://estadisticas.gastos.internal", circuito=circuito
-    )
+    auth = AuthDeServicio(TokensDeServicioFake(), "https://estadisticas.gastos.internal", SCOPES)
+    return EstadisticasPorHttp(url, auth=auth, circuito=circuito)
 
 
 def interaccion(pact, descripcion, estado, hogar_id, cuerpo):
```

### 10.6 Estadísticas

La persona del hogar (200 y la línea de auditoría), otra persona (404), el de servicio que sigue sin mirar la membresía, el *scope* de servicio con `act` (403), `gastos:leer` sin `act` (403), otro actor (403), **`act` anidado** (el de fuera permitido: 200 con la cadena; solo el de dentro permitido: 403), la sesión cerrada (401), ocho delegados que no valen, un `sub` que no es una persona, y un delegado contra un *endpoint* de servicio (una ruta de usar y tirar del propio test, con `servicio_con`: 403, y el *token* de servicio sí entra) y contra la API pública (401):

```python
# estadisticas/tests/infrastructure/api/v1/test_interno_en_nombre_de.py
"""El resumen del informe EN NOMBRE de una persona (módulo 123): un token de token exchange (RFC 8693) con `sub` = la
persona y `act` = el servicio que actúa por ella. Estadísticas aplica la regla de siempre (es miembro del hogar), mira
solo el actor de fuera y registra la cadena de `act` en la auditoría. Y los ataques: otro hogar, otro actor, el scope
de servicio, una sesión cerrada, un token para otro servicio, un `act` mal formado…"""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.cliente_con_certificado import cliente_con_certificado
from estadisticas.infrastructure.api.dependencies.servicio_actual import servicio_con
from estadisticas.infrastructure.database.models.sesion_cerrada_model import SesionCerradaModel
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
from estadisticas.infrastructure.security.token_de_servicio import Servicio
from estadisticas.interno import app
from tests.fakes.reloj_fake import RelojFake
from tests.infrastructure.api.v1.test_api import miembro, movimiento

cliente = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _ciclo_de_vida():
    """`with cliente`: arranca el lifespan (el motor asíncrono) y usa UN event loop para todas las peticiones."""
    with cliente:
        yield


URL = "/estadisticas/v1/interno/hogares/{hogar}/resumen-informe"
ANA, LUIS = 5, 6


@pytest.fixture(autouse=True)
def conectado_con_el_certificado_de_gastos_backend():
    app.dependency_overrides[cliente_con_certificado] = lambda: "gastos-backend"
    app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 11, 1))
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def en_nombre_de(token_de_servicio):
    """en_nombre_de(persona) → el JWT de un token exchange, como lo emite el authorization server de Django."""

    def _token(persona=ANA, *, act=None, scope="gastos:leer", **cambios):
        act = {"sub": "gastos-backend"} if act is None else act
        return token_de_servicio(sub=str(persona), act=act, scope=scope, **cambios)

    return _token


def get(tk, hogar=1):
    return cliente.get(URL.format(hogar=hogar), params={"mes": "2026-10"}, headers={"Authorization": f"Bearer {tk}"})


def test_una_persona_del_hogar_lo_lee_a_traves_de_gastos_backend(en_nombre_de, caplog):
    miembro(ANA)
    movimiento(1, "2026-10-02", "-90.00")
    with caplog.at_level(logging.INFO, logger="estadisticas.auditoria"):
        r = get(en_nombre_de(ANA))
    assert r.status_code == 200, r.text
    assert r.json()["tendencia"][5]["gastos"] == "90.00"
    linea = "resumen-informe hogar=1 mes=2026-10 por gastos-backend por el usuario 5 (act gastos-backend) (jti j-1)"
    assert linea in caplog.text


def test_una_persona_de_otro_hogar_no(en_nombre_de):
    miembro(ANA, hogar_id=1)
    miembro(LUIS, hogar_id=2)
    assert get(en_nombre_de(LUIS), hogar=1).status_code == 404  # como hogar_permitido: ni se sabe si existe
    assert get(en_nombre_de(LUIS), hogar=2).status_code == 200


def test_el_token_de_servicio_sigue_sin_mirar_la_membresia(token_de_servicio):
    assert get(token_de_servicio(), hogar=99).status_code == 200  # el día 1: trusted subsystem


def test_en_nombre_de_alguien_no_vale_el_scope_de_servicio(en_nombre_de):
    miembro(ANA)
    r = get(en_nombre_de(ANA, scope="estadisticas:informes"))
    assert r.status_code == 403
    assert r.headers["WWW-Authenticate"] == 'Bearer error="insufficient_scope", scope="gastos:leer"'


def test_y_el_de_la_persona_no_vale_sin_act(token_de_servicio):
    """Sin `act`, el token es de gastos-backend en su propio nombre: con gastos:leer no tiene el scope de servicio."""
    assert get(token_de_servicio(scope="gastos:leer")).status_code == 403


def test_un_actor_que_no_es_de_los_permitidos(en_nombre_de):
    miembro(ANA)
    assert get(en_nombre_de(ANA, act={"sub": "maquetador"})).status_code == 403


def test_act_anidado_solo_cuenta_el_de_fuera(en_nombre_de, caplog):
    """RFC 8693 §4.1: el `act` de fuera es quien actúa AHORA; los de dentro, quién actuó antes (solo informativos)."""
    miembro(ANA)
    # gastos-backend actúa por el maquetador, que actuaba por Ana: decide gastos-backend (permitido)
    with caplog.at_level(logging.INFO, logger="estadisticas.auditoria"):
        r = get(en_nombre_de(ANA, act={"sub": "gastos-backend", "act": {"sub": "maquetador"}}))
    assert r.status_code == 200
    assert "(act gastos-backend ← maquetador)" in caplog.text
    # y al revés: el maquetador actúa por gastos-backend, que actuaba por Ana. Que gastos-backend esté dentro no basta
    assert get(en_nombre_de(ANA, act={"sub": "maquetador", "act": {"sub": "gastos-backend"}})).status_code == 403


def test_una_sesion_cerrada_corta_tambien_lo_intercambiado(en_nombre_de):
    miembro(ANA)
    assert get(en_nombre_de(ANA, sid="sesion-1")).status_code == 200
    with sesion() as s, s.begin():  # lo que guarda el consumidor al leer gastos.sesiones (con la Session síncrona)
        s.add(SesionCerradaModel(sid="sesion-1", hasta=datetime.now(UTC) + timedelta(minutes=10)))
    r = get(en_nombre_de(ANA, sid="sesion-1"))
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
    assert get(en_nombre_de(ANA, sid="sesion-2")).status_code == 200  # las demás sesiones, igual


@pytest.mark.parametrize(
    "cambios",
    [
        {"aud": "https://maquetador.gastos.internal"},  # un token delegado para otro servicio
        {"act": "gastos-backend"},  # act tiene que ser un objeto
        {"act": {"sub": ""}},
        {"act": {"client_id": "gastos-backend"}},
        {"act": {"sub": "gastos-backend", "act": "maquetador"}},
        {"vida": -60},
        {"alg": "none"},
        {"typ": "JWT"},
    ],
)
def test_401_tokens_delegados_que_no_valen(en_nombre_de, cambios):
    miembro(ANA)
    assert get(en_nombre_de(ANA, **cambios)).status_code == 401


def test_sin_persona_en_sub(en_nombre_de):
    assert get(en_nombre_de("gastos-backend")).status_code == 401


def test_un_token_delegado_no_abre_los_endpoints_de_servicio(en_nombre_de, token_de_servicio):
    """servicio_con: un endpoint de un servicio en su propio nombre (como el de purgar una proyección, el ejercicio 1
    del 119). Aquí, uno de usar y tirar: la regla no depende de qué endpoints internos tengas."""
    de_servicio = FastAPI()

    @de_servicio.get("/de-servicio")
    def solo_servicios(servicio: Annotated[Servicio, Depends(servicio_con("estadisticas:informes"))]):
        return {"client_id": servicio.client_id}

    def con(token):
        return TestClient(de_servicio).get("/de-servicio", headers={"Authorization": f"Bearer {token}"})

    assert con(token_de_servicio()).json() == {"client_id": "gastos-backend"}
    r = con(en_nombre_de(ANA, scope="estadisticas:informes"))  # el mismo scope, pero en nombre de Ana
    assert r.status_code == 403 and r.json()["detail"] == "Aquí solo vale un servicio en su propio nombre"


def test_ni_los_de_las_personas(en_nombre_de):
    from estadisticas.api import app as publica

    miembro(ANA)
    r = TestClient(publica).get(
        "/estadisticas/v1/hogares/1/tendencia", headers={"Authorization": f"Bearer {en_nombre_de(ANA)}"}
    )
    assert r.status_code == 401  # otro emisor, otra clave, otra audiencia: no es el JWT de la SPA
```

```text
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_una_persona_del_hogar_lo_lee_a_traves_de_gastos_backend
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_una_persona_de_otro_hogar_no
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_el_token_de_servicio_sigue_sin_mirar_la_membresia
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_en_nombre_de_alguien_no_vale_el_scope_de_servicio
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_y_el_de_la_persona_no_vale_sin_act
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_un_actor_que_no_es_de_los_permitidos
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_act_anidado_solo_cuenta_el_de_fuera
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_una_sesion_cerrada_corta_tambien_lo_intercambiado
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios0]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios1]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios2]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios3]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios4]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios5]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios6]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_401_tokens_delegados_que_no_valen[cambios7]
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_sin_persona_en_sub
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_un_token_delegado_no_abre_los_endpoints_de_servicio
PASSED tests/infrastructure/api/v1/test_interno_en_nombre_de.py::test_ni_los_de_las_personas
19 passed, 1 warning in 2.83s
```

### 10.7 El maquetador

Un *token* delegado para estadísticas, presentado al maquetador: `UNAUTHENTICATED` (otra audiencia). Una línea más en la lista de ataques del 119:

```diff
diff --git a/maquetador/tests/infrastructure/grpc/test_servidor.py b/maquetador/tests/infrastructure/grpc/test_servidor.py
index b8fc87d..1dd3b69 100644
--- a/maquetador/tests/infrastructure/grpc/test_servidor.py
+++ b/maquetador/tests/infrastructure/grpc/test_servidor.py
@@ -161,6 +161,8 @@ def hs256_con_la_publica() -> str:
         (("authorization", f"Bearer {hs256_con_la_publica()}"),),
         autorizado(typ="JWT"),  # un ID token: firmado con la misma clave, pero no es un access token
         autorizado(aud="https://estadisticas.gastos.internal"),  # un token para otro servicio
+        # Módulo 123: uno de token exchange (en nombre de una persona) para estadísticas, usado contra el maquetador
+        autorizado(aud="https://estadisticas.gastos.internal", sub="7", act={"sub": "gastos-backend"}),
         autorizado(iss="https://otro.example.com/oauth"),
         autorizado(vida=-60),  # caducado (más allá del margen)
         autorizado(clave=nueva_clave()),  # firmado con otra clave, con el kid de la buena
@@ -175,6 +177,7 @@ def hs256_con_la_publica() -> str:
         "hs256-con-la-publica",
         "id-token-typ",
         "otra-audiencia",
+        "delegado-para-estadisticas",
         "otro-emisor",
         "caducado",
         "otra-clave",
```

## 11. Arrancarlo

En `dev`, con las migraciones aplicadas (§5.4). Primero, una vez, desde `backend/`, la política de `gastos-backend`:

```bash
uv run python manage.py intercambios_de_cliente gastos-backend --poner https://estadisticas.gastos.internal=gastos:leer
```

Después, cada proceso en su terminal, como en el §13.1 del 120: el maquetador, `estadisticas.interno` y `runserver` con `INFORMES_ESTADISTICAS_URL=https://localhost:8443`. Y además, como en el 85, el *relay* de Django (`uv run python manage.py publicar_eventos`, desde `backend/`) y el consumidor de estadísticas (`uv run python -m estadisticas.consumidor`, desde `estadisticas/`), con Kafka arrancado: con una persona, estadísticas mira si es miembro del hogar **en su proyección**, y la proyección se llena con esos dos procesos.

Con eso, la vista previa desde la SPA lleva la sección. Si sale con la nota ("estadísticas no disponibles"), mira la última fila de `IntercambioDeToken` (la misma línea sale en la terminal de `runserver`, en `oauth.auditoria`):

| `resultado` | Qué pasa | Dónde mirar |
|---|---|---|
| `unauthorized_client` | `gastos-backend` no tiene política | La orden de arriba, en este entorno |
| `invalid_request` | El *token* de la persona no vale (la sesión cerrada, la contraseña cambiada…) | El `motivo` de la fila |
| `concedido` | El AS lo dio; lo rechazó estadísticas | La terminal de `estadisticas.interno`: 404, la proyección no tiene a esa persona en el hogar (el consumidor); 401, la sesión se ha cerrado; 403, el actor o el *scope* |

Para ver el *token endpoint* responder a cada caso sin levantar nada, un *script* que usa las ayudas de los tests (crea y borra su propia base de datos de pruebas). Guárdalo como `~/cursos/labs/123-token-exchange/intercambio.py` y ejecútalo desde `backend/`, con las variables de los tests:

```python
"""El token endpoint de verdad con el token exchange (módulo 123): lo que responde a cada petición y la auditoría.

Desde backend/, con las mismas variables que los tests (crea y borra su propia base de datos de pruebas):
    DJANGO_SETTINGS_MODULE=config.settings.test uv run python ~/cursos/labs/123-token-exchange/intercambio.py
"""

import os
import sys

sys.path.insert(0, os.getcwd())
import django  # noqa: E402

django.setup()
from django.db import connection  # noqa: E402
from django.test.utils import setup_test_environment  # noqa: E402

setup_test_environment()
import logging  # noqa: E402
import warnings  # noqa: E402

logging.getLogger("django.tasks").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", message="No directory at")
nombre = connection.creation.create_test_db(verbosity=0, autoclobber=True)
try:
    import jwt
    from django.test import Client

    from conftest import UsuarioFactory
    from oauth.models import IntercambioDeToken
    from oauth.tests.infrastructure.flujo import registrar, tokens
    from oauth.tests.infrastructure.servicio import (
        ACCESS_TOKEN,
        MAQUETADOR,
        asercion,
        intercambiar,
        registrar_backend,
    )
    from usuarios.application.cerrar_sesion_use_case.dtos.cerrar_sesion_input_dto import CerrarSesionInputDTO
    from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
    from usuarios.domain.enums.factor import Factor
    from usuarios.infrastructure import container as cuentas

    registrar_backend()
    registrar_backend(client_id="otro-servicio", intercambios={})
    registrar()
    ana = UsuarioFactory(email="ana@example.com")
    spa = cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(ana.pk, Factor.CONTRASENA)).tokens.access
    cli = tokens(ana, scope="openid gastos:leer")

    def ver(nombre, r):
        cuerpo = dict(r.json())
        if "access_token" in cuerpo:
            cuerpo["access_token"] = cuerpo["access_token"][:22] + "…"
        print(f"{nombre:34} {r.status_code} {cuerpo}")
        return r

    bueno = ver("JWT de la SPA", intercambiar(spa))
    claims = jwt.decode(bueno.json()["access_token"], options={"verify_signature": False})
    ver("gst_at_ de gastos-cli", intercambiar(cli["access_token"], ACCESS_TOKEN))
    ver("otro-servicio (sin política)", intercambiar(spa, asercion_=asercion(iss="otro-servicio", sub="otro-servicio")))
    ver("para el maquetador", intercambiar(spa, resource=MAQUETADOR))
    ver("scope ampliado", intercambiar(spa, scope="gastos:leer gastos:escribir"))
    ver("requested_token_type id_token", intercambiar(spa, requested_token_type="urn:ietf:params:oauth:token-type:id_token"))
    ver("con actor_token", intercambiar(spa, actor_token=spa, actor_token_type="urn:ietf:params:oauth:token-type:jwt"))
    ver("ID token como subject", intercambiar(cli["id_token"]))
    ver("alg=none", intercambiar(jwt.encode(jwt.decode(spa, options={"verify_signature": False}), None, algorithm="none")))
    cuentas.cerrar_sesion().ejecutar(CerrarSesionInputDTO(ana.pk, claims["sid"]))
    ver("sesión cerrada", intercambiar(spa))
    ver("sin autenticar al cliente", intercambiar(spa, asercion_="no-es-una-asercion"))
    print()
    print("claims del token emitido:", {k: claims[k] for k in ("sub", "client_id", "act", "aud", "scope")},
          "exp-iat =", claims["exp"] - claims["iat"], "sid:", "sí" if claims.get("sid") else "no")
    print()
    print("auditoría (oauth_intercambiodetoken):")
    for fila in IntercambioDeToken.objects.order_by("id"):
        print(f"  {fila.actor:14} usuario={fila.usuario_id!s:4} {fila.resultado:20} {fila.motivo}")
    disc = Client().get("/api/oauth/.well-known/openid-configuration").json()
    print()
    print("discovery grant_types_supported:", disc["grant_types_supported"])
finally:
    connection.creation.destroy_test_db(nombre, verbosity=0)
```

Entre caso y caso verás además las líneas de *log* (`oauth.auditoria`, y un `Bad Request` de `django.request` por cada 400, `Unauthorized` en el 401). Aquí van quitadas, con dos de `oauth.auditoria` al final como muestra:

```text
JWT de la SPA                      200 {'access_token': 'eyJhbGciOiJSUzI1NiIsIm…', 'issued_token_type': 'urn:ietf:params:oauth:token-type:access_token', 'token_type': 'Bearer', 'expires_in': 300, 'scope': 'gastos:leer'}
gst_at_ de gastos-cli              200 {'access_token': 'eyJhbGciOiJSUzI1NiIsIm…', 'issued_token_type': 'urn:ietf:params:oauth:token-type:access_token', 'token_type': 'Bearer', 'expires_in': 300, 'scope': 'gastos:leer'}
otro-servicio (sin política)       400 {'error': 'unauthorized_client', 'error_description': 'Este cliente no puede actuar en nombre de nadie.'}
para el maquetador                 400 {'error': 'invalid_target', 'error_description': 'Este cliente no puede pedir tokens para ese servicio.'}
scope ampliado                     400 {'error': 'invalid_scope', 'error_description': 'Un scope que la política no da para ese servicio.'}
requested_token_type id_token      400 {'error': 'invalid_request', 'error_description': 'requested_token_type no admitido: solo access_token.'}
con actor_token                    400 {'error': 'invalid_request', 'error_description': 'Sin actor_token: el actor es el cliente autenticado.'}
ID token como subject              400 {'error': 'invalid_request', 'error_description': 'El subject_token no vale.'}
alg=none                           400 {'error': 'invalid_request', 'error_description': 'El subject_token no vale.'}
sesión cerrada                     400 {'error': 'invalid_request', 'error_description': 'El subject_token no vale.'}
sin autenticar al cliente          401 {'error': 'invalid_client'}

claims del token emitido: {'sub': '1', 'client_id': 'gastos-backend', 'act': {'sub': 'gastos-backend'}, 'aud': 'https://estadisticas.gastos.internal', 'scope': 'gastos:leer'} exp-iat = 300 sid: sí

auditoría (oauth_intercambiodetoken):
  gastos-backend usuario=1    concedido
  gastos-backend usuario=1    concedido
  otro-servicio  usuario=None unauthorized_client  Este cliente no puede actuar en nombre de nadie.
  gastos-backend usuario=None invalid_target       Este cliente no puede pedir tokens para ese servicio.
  gastos-backend usuario=1    invalid_scope        Un scope que la política no da para ese servicio.
  gastos-backend usuario=None invalid_request      requested_token_type no admitido: solo access_token.
  gastos-backend usuario=None invalid_request      Sin actor_token: el actor es el cliente autenticado.
  gastos-backend usuario=None invalid_request      JWT: Token is invalid
  gastos-backend usuario=None invalid_request      JWT: Token is invalid
  gastos-backend usuario=None invalid_request      JWT: sesion_cerrada

discovery grant_types_supported: ['authorization_code', 'refresh_token', 'client_credentials', 'urn:ietf:params:oauth:grant-type:device_code', 'urn:ietf:params:oauth:grant-type:token-exchange']

en el log (oauth.auditoria):
  2026-11-26 15:10:44,761 INFO oauth.auditoria [87efa606c06e4bf082cb978ba8258532] [-] token-exchange gastos-backend por usuario=1 → https://estadisticas.gastos.internal [gastos:leer]: concedido (jti cf8158d3c1c14b3584fa853784a283ea)
  2026-11-26 15:10:45,036 INFO oauth.auditoria [59c3fc95887a4bd9b83ef0568d8cca52] [-] token-exchange otro-servicio por usuario=? → https://estadisticas.gastos.internal [gastos:leer]: unauthorized_client (Este cliente no puede actuar en nombre de nadie.)
```

- **Los dos tipos de *subject*** dan un JWT de 300 s con `gastos:leer`. El de la SPA lleva `sid`; el de `gastos-cli`, no.
- **Cada regla, su error**, y al cliente sin detalles: el ID token, `alg=none` y la sesión cerrada dicen lo mismo ("El subject_token no vale."); la auditoría, el motivo.
- **`invalid_client` no deja fila**: no se sabe quién es. `otro-servicio` sí: se autenticó, y que pida lo que no puede es justo lo que hay que ver.
- **La fila de `invalid_scope` tiene persona** (el *subject* ya se abrió: los *scopes* se comprueban después); las de `invalid_target` y `unauthorized_client`, no.

## 12. Lo que se comprobó

| Suite | En el *commit* `123` | En `123 ejercicios` |
|---|---|---|
| Backend (`pytest -n 4 --cov`, PostgreSQL y Redis locales, Kafka y RabbitMQ de desarrollo, `KAFKA_EXIGIR=1` y `RABBITMQ_EXIGIR=1`) | **2558 passed**, 3 skipped | **2568 passed**, 3 skipped |
| Backend `ruff` / `lint-imports` / `makemigrations --check` | limpio / 30 contratos / sin cambios | igual |
| Backend `spectacular --validate --fail-on-warn` | sin diferencias | `schema.yml` con la vista previa por OAuth (`gastos:leer`, +2 líneas, en el *commit*) |
| Backend `check --deploy` (variables del CI) | | sin avisos (2 silenciados) |
| Pact del consumidor + `git diff contratos/` | sin diferencias (el contrato no cambia) | igual |
| `buf lint`, `format` y `breaking` | | en verde |
| Estadísticas `pytest` (con Kafka y el proveedor de Pact) / `ruff` / `lint-imports` | | **182 passed** / limpio / 4 contratos |
| Maquetador `pytest` (con RabbitMQ) / `ruff` / `lint-imports` | | **154 passed** / limpio / 5 contratos |

Los 3 *skipped* del *backend* son los de los *cassettes* del asistente sin grabar. El del panel de RabbitMQ (`test_el_monitor_del_panel_ve_pero_no_lee_ni_publica`) necesita el panel de desarrollo en su puerto (`RABBITMQ_PANEL_PUERTO`, por defecto el 15671): si ahí contesta otra cosa, se salta y salen 4.

🔎 **Comprobado al construirlo**, y por qué el código es como es:

- **Ni django-oauth-toolkit 3.4.1 ni oauthlib 4.0 traen RFC 8693**, y un *grant* de oauthlib en `ServidorGastos.grant_types` basta: el `TokenView` no cambia (§2).
- **`OAUTH2_GRANT_TYPES_SUPPORTED` solo se anuncia**: no decide qué acepta el *token endpoint* (§2.1).
- **El *discovery* de OpenID Connect de DOT no publica `grant_types_supported`** (§2.4).
- **Una FK al `AccessToken` de DOT pide `OAUTH2_PROVIDER_ACCESS_TOKEN_MODEL`** para `makemigrations` (§2.1).
- **RFC 8693 no tiene código para un `requested_token_type` no admitido**, y deja usar otros: `invalid_request` (§0).
- **Reutilizar `JWTConSesion`** da las reglas del 92b (sesión cerrada, contraseña cambiada) y la lista blanca de algoritmos sin escribirlas otra vez (§3).
- **"Revocado en el servidor" no es "rechazado en local"**: solo quien mira el `sid` corta el JWT, en cuanto le llega el evento (§0, §6).
- **El test de `anonimizar` obliga a clasificar `IntercambioDeToken`** (§5.6).

**Sin comprobar aquí:**

- **Los procesos de verdad de punta a punta**: `runserver`, `estadisticas.interno` con mTLS y la vista previa desde el navegador o desde `gastos-cli` contra un servidor arrancado. Los tests usan el AS de verdad sin red (el cliente de Django y un transporte de httpx) y estadísticas con su `TestClient`.
- **`esquema.ts`**: `openapi-typescript` no emite los *security schemes*, así que el cambio de `schema.yml` del ejercicio 3 no lo toca (como en el 119).
- **El CI en GitHub y nada contra AWS.** El paso del *runbook* hay que darlo en *staging* y en producción.

## 13. Qué cambiaría en una empresa

La tabla del §0 lo resume. En concreto:

- **El *grant* de un *identity provider* de mercado** (Keycloak, Okta, Auth0; en Microsoft Entra, el flujo *On-Behalf-Of*), con la política configurada por cliente y audiencia. Escribirlo a mano tiene sentido para aprenderlo, o cuando el AS es propio, como aquí.
- **Una política más rica**: además de cliente, audiencia y *scopes*, condiciones (la hora, el tipo de sesión, si la persona pasó el MFA (*multi-factor authentication*) del 92 hace poco), en un motor de políticas aparte.
- **Cadenas largas de servicios**: o cada salto hace su propio intercambio (con su `act` anidado), o se emite en la entrada un *token* de transacción para toda la petición (*Transaction Tokens*, un borrador del IETF) que los servicios internos se pasan sin volver al AS.
- **Revocación por eventos**: además del `sid` por Kafka, los eventos de seguridad compartidos (OpenID *Shared Signals*: CAEP) para que un IdP avise a todos los servicios de que una sesión ya no vale.
- **El navegador sin *tokens***: un BFF delante de la SPA (el 124).

---

## ✅ Resultado del módulo

La vista previa del informe lleva la sección de estadísticas pedida **en nombre de la persona que la mira**: ***token exchange*** (RFC 8693), el patrón que en las entrevistas se llama ***on-behalf-of*** (OBO). Django cambia el *token* con el que la persona le ha llamado (el JWT de la SPA y, con el ejercicio 3, el `gst_at_` de `gastos-cli`) por un JWT de RFC 9068 **solo para estadísticas**, con `sub` = la persona, `act` = `gastos-backend` (delegación, no suplantación), `scope` `gastos:leer`, el `sid` de la sesión y un `exp` de 5 minutos como mucho que no pasa del de partida. El *authorization server* del 90 gana el *grant* (un `GrantTypeBase` de oauthlib que `ServidorGastos` registra; ni DOT ni oauthlib lo traen), con sus reglas en orden y un error de RFC para cada una: el actor es el cliente autenticado con `private_key_jwt` (sin `actor_token`), una audiencia, la **política** antes de abrir el *token* de la persona, el `subject_token` validado con la misma `JWTConSesion` de la API (o el `gst_at_` por su *hash*), *scopes* **iguales o menos** y la vida acotada; los parámetros repetidos se rechazan y el *discovery* publica `grant_types_supported`. La política vive en el dominio de `oauth` (`ClienteOAuth.intercambios`), **denegada por defecto**, solo para clientes de servicio y solo con *scopes* de la API, con `crear_cliente_oauth --intercambio` e `intercambios_de_cliente` para darla o quitarla; cada decisión queda **auditada** en `IntercambioDeToken` y en `oauth.auditoria`, sin *tokens*. Cerrar la sesión (92b) corta lo intercambiado: el AS borra sus filas (la introspección dice `active: false`) y estadísticas lo rechaza por el `sid` en cuanto le llega el evento de `gastos.sesiones`; el límite honesto de un JWT ya entregado está dicho y acotado. Estadísticas acepta las dos identidades de Django en el mismo *endpoint*: el *trusted subsystem* del 119 y la persona con su actor, con `delegacion_actores`, `gastos:leer`, la sesión y la pertenencia al hogar (404), **solo el actor de fuera** para decidir y la cadena de `act` en la auditoría; un delegado no abre los *endpoints* de servicio. En Django, el *composition root* elige la identidad (`AuthDeServicio` o `AuthDelegada`) para el mismo `EstadisticasPorHttp`, el *token* delegado no se cachea y no sale de la petición, la vista previa sin *token* de persona no lleva la sección, y **nunca hay un *token* de persona en una cola**. **2558 tests** del *backend*, **179** de estadísticas y **154** del maquetador en verde, con un ataque por regla.

## ❌ Errores típicos

- **Usar la identidad del servicio con una persona delante** (*trusted subsystem* para todo): un fallo en el servicio de arriba da acceso a los datos de cualquiera (*confused deputy*).
- **Reenviar el *token* de la persona a otro servicio**: el destino no sabe que hay un intermediario, el *token* suele valer en más de una API, y uno opaco no se puede reenviar.
- **Un *token* con varias audiencias "para no hacer intercambios"**: se reutiliza contra cualquiera de ellas. Uno por destino.
- **Dejar que cualquier cliente cambie *tokens*** (sin política, o con una que permite por defecto): el AS se convierte en un fabricante de suplantaciones.
- **Abrir el *subject* antes de comprobar la política**: el *token endpoint* sirve para sondear qué *tokens* valen.
- **Validar el `subject_token` con reglas propias** en vez de con las de la API: una sesión cerrada o una contraseña cambiada siguen dando *tokens*.
- **Aceptar cualquier tipo de *subject*** (un ID token, un *refresh*, un *token* de otra audiencia): cada uno es una puerta.
- **Dejar que el *token* emitido tenga más *scopes* que el de partida**: RFC 8693 no lo prohíbe por ti; lo prohíbe tu política.
- **Que el *token* emitido viva más que el de partida**, o que tenga *refresh*: sobrevive a lo que lo originó.
- **Emitir sin `act`** (suplantación) "porque es más sencillo": el destino ya no puede separar lo que hizo la persona de lo que hizo el servicio, ni exigir que el actor esté permitido.
- **Mirar toda la cadena de `act` para decidir**: un actor no permitido hereda el permiso de quien actuó antes (el Pruébalo). Solo el de fuera.
- **Que el destino no tenga su propia lista de actores**: toda la seguridad depende de que el AS no se equivoque nunca.
- **Poner el hogar en el *token* delegado**: vuelve a decidir el servicio de arriba. El destino resuelve la pertenencia con la persona.
- **403 en vez de 404 para un hogar ajeno**: confirma que existe.
- **Creer que revocar en el AS corta un JWT ya entregado**: para quien solo comprueba la firma, vale hasta su `exp`. Vida corta, audiencia estrecha y un canal de revocación (el `sid`, o introspección).
- **Cachear el *token* delegado por persona**: una petición recibe un *token* de otra sesión (quizá cerrada) o con otros *scopes*.
- **Reintentar el 401 de un delegado con el mismo *subject***: da lo mismo; no hay caché que limpiar.
- **Auditar con el *token* dentro** (en la tabla o en el *log*): la auditoría se convierte en un almacén de credenciales. El `jti`.
- **Explicar al cliente por qué no vale el *subject*** ("sesión cerrada", "cuenta desactivada"): es información sobre la cuenta de otra persona. A la auditoría, sí.
- **Meter el *token* de la persona en un mensaje de cola** (Celery, RabbitMQ, Kafka): caduca antes de procesarse y queda guardado en el *broker*. La identidad viaja como datos.
- **Que un *token* delegado valga en los *endpoints* de servicio**: "el servicio en nombre de Ana" no es "el servicio".
- **Olvidar el paso de la política en cada entorno**, o darla más ancha de lo necesario.

## 🏋️ Ejercicio

Tres ejercicios, uno por cada decisión del *grant* que conviene ver desde el otro lado: **¿qué pierde el destino sin `act`?**, **¿cómo se pide menos de lo que se tiene?** y **¿qué pasa cuando el *subject* es un `gst_at_`?**

1. **Delegación frente a suplantación.** Añade un ajuste, `OAUTH_INTERCAMBIO_SUPLANTACION` (vacío por defecto), con los clientes cuyo *token exchange* sea **suplantación**: el *token* sale sin `act`, como si lo hubiera pedido la persona. Pruébalo con `gastos-backend` dentro y fuera. ¿Qué *claims* cambian y cuáles no? ¿Qué hace estadísticas con un *token* así en el resumen, y por qué? ¿Qué diría su auditoría si lo aceptara? ¿Quién sigue sabiendo la verdad?
2. **Reducir el *scope* al cambiar** (*down-scoping*). Con una política de `gastos-backend` más ancha que la de producción (`gastos:leer` y `gastos:escribir` para estadísticas), demuestra con tests que un `gst_at_` con `gastos:escribir` puede dar uno con solo `gastos:leer`, que uno con `gastos:leer` no da `gastos:escribir` aunque la política lo permita, y que la SPA puede pedir lo mínimo. ¿Hace falta código nuevo?
3. **`gastos-cli vista-previa` con un `gst_at_`.** Añade al CLI del 90 una orden `vista-previa HOGAR MES [-o archivo.pdf]` y haz que la API la acepte con un *token* de aplicación con `gastos:leer` (el resto de los informes, no). ¿Qué tipo de *subject* presenta Django al AS? ¿Sale el *token* del CLI de Django? ¿Lleva `sid` el delegado? Prueba también que sin `gastos:leer` no hay ni vista previa ni intercambio, y que una persona de otro hogar recibe 404 sin que estadísticas reciba nada.

<details>
<summary>Solución</summary>

### 1. Delegación frente a suplantación

El ajuste, vacío (y así se queda: es para ver la diferencia):

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -438,6 +438,9 @@ GASTOS_BACKEND_TLS_DIR = env(
 # Módulo 119: lo que vive un token de servicio (un JWT: el resource server no pregunta, así que no se entera de una
 # revocación; con 5 minutos, uno robado sirve poco). Los demás, ACCESS_TOKEN_EXPIRE_SECONDS
 OAUTH_TOKEN_DE_SERVICIO_SEGUNDOS = 300
+# Ejercicio 1 del 123: los clientes cuyo token exchange es SUPLANTACIÓN (impersonation) y no delegación: el token sale
+# sin `act`, como si lo hubiera pedido la persona. Vacío: ninguno (y así se queda; es para ver la diferencia)
+OAUTH_INTERCAMBIO_SUPLANTACION = frozenset(env.list("OAUTH_INTERCAMBIO_SUPLANTACION", default=[]))
 # Ejercicio 1 del 120 (RFC 8705 + 9440): el secreto con el que el proxy interno que termina el mTLS del token endpoint
 # demuestra que la cabecera Client-Cert es suya (X-Proxy-Interno). Por la IP no se puede: con FORWARDED_ALLOW_IPS="*"
 # (86), REMOTE_ADDR sale de X-Forwarded-For. Vacío: de nadie (los tokens no se ligan a un certificado)
```

El *grant* lo pasa al firmar, y la firma quita `act`:

```diff
diff --git a/backend/oauth/infrastructure/server/intercambio_de_tokens.py b/backend/oauth/infrastructure/server/intercambio_de_tokens.py
index 40d60f5..f1c0b3f 100644
--- a/backend/oauth/infrastructure/server/intercambio_de_tokens.py
+++ b/backend/oauth/infrastructure/server/intercambio_de_tokens.py
@@ -128,6 +128,8 @@ class IntercambioDeTokens(GrantTypeBase):
             scopes=request.scopes,
             vida=vida,
             sid=sujeto.sid,
+            # Ejercicio 1: suplantación en vez de delegación, solo para los clientes de este ajuste (ninguno)
+            con_act=request.client.client_id not in settings.OAUTH_INTERCAMBIO_SUPLANTACION,
         )
         return vida, jti, token
 
```

```diff
diff --git a/backend/oauth/infrastructure/server/tokens_de_servicio.py b/backend/oauth/infrastructure/server/tokens_de_servicio.py
index 635a223..bd25fd7 100644
--- a/backend/oauth/infrastructure/server/tokens_de_servicio.py
+++ b/backend/oauth/infrastructure/server/tokens_de_servicio.py
@@ -49,7 +49,7 @@ def firmar(request) -> str:
 
 
 def firmar_en_nombre_de(
-    *, actor: str, persona: int, audiencia: str, scopes: list[str], vida: int, sid: str | None
+    *, actor: str, persona: int, audiencia: str, scopes: list[str], vida: int, sid: str | None, con_act: bool = True
 ) -> tuple[str, str]:
     """Módulo 123: el JWT de un token exchange (RFC 8693 §4.1) y su jti. El mismo formato que los de servicio (RFC
     9068: typ, iss, aud, exp, jti, client_id), pero el sujeto es la PERSONA y `act` dice quién actúa por ella:
@@ -74,4 +74,9 @@ def firmar_en_nombre_de(
     }
     if sid:
         claims["sid"] = sid
+    if not con_act:
+        # Ejercicio 1 (suplantación, RFC 8693 §1.1): sin `act`, quien lo recibe no puede saber que actúa otro. El
+        # client_id sigue diciéndolo (RFC 9068 lo exige), pero un resource server que mire `sub` y `scope` vería a la
+        # persona misma: ni su auditoría separaría lo que hizo ella de lo que hizo gastos-backend
+        del claims["act"]
     return jwt.encode(claims, pem, algorithm="RS256", headers={"typ": TYP, "kid": _kid(pem)}), jti
```

```python
# backend/oauth/tests/infrastructure/web/test_ejercicio_123_suplantacion.py
"""Ejercicio 1 del 123: delegación frente a suplantación (impersonation, RFC 8693 §1.1). Con la suplantación, el
token emitido es indistinguible del de la persona para quien mira `sub` y `act`: no hay `act`."""

import jwt
import pytest

from conftest import UsuarioFactory
from oauth.models import IntercambioDeToken
from oauth.tests.infrastructure.servicio import intercambiar, registrar_backend
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container as cuentas

pytestmark = pytest.mark.django_db


@pytest.fixture
def subject():
    registrar_backend()
    ana = UsuarioFactory(email="ana@example.com")
    return ana, cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(ana.pk, Factor.CONTRASENA)).tokens.access


def claims(r) -> dict:
    assert r.status_code == 200, r.content
    return jwt.decode(r.json()["access_token"], options={"verify_signature": False})


def test_delegacion_por_defecto(subject):
    ana, token = subject
    c = claims(intercambiar(token))
    assert c["sub"] == str(ana.pk) and c["act"] == {"sub": "gastos-backend"}


def test_suplantacion_sin_act(subject, settings):
    ana, token = subject
    settings.OAUTH_INTERCAMBIO_SUPLANTACION = frozenset({"gastos-backend"})
    c = claims(intercambiar(token))
    # Lo que cambia: sin `act`, para estadísticas no es «gastos-backend por Ana» (EnNombreDe) sino un token de
    # servicio en su propio nombre con sub = "7" y scope gastos:leer, que el resumen rechaza (403, sin
    # estadisticas:informes). Si se aceptara como el de la persona, su auditoría diría «Ana» sin más
    assert c["sub"] == str(ana.pk) and "act" not in c and c["client_id"] == "gastos-backend"
    assert IntercambioDeToken.objects.get().resultado == "concedido"  # el servidor sí lo sabe: su auditoría
```

Las respuestas:

- **Lo que cambia**: solo `act` desaparece. `sub` sigue siendo la persona, y `client_id` sigue diciendo `gastos-backend` (RFC 9068 lo exige), pero un *resource server* que decida con `sub`, `scope` y `act` no tiene forma de saber que actúa otro.
- **Estadísticas lo rechaza** en el resumen, y por una razón que conviene entender: sin `act`, su validador lo trata como un **servicio en su propio nombre** (`Servicio`), con `sub` de persona y `gastos:leer`, y el *trusted subsystem* pide `estadisticas:informes`: 403 (el test `test_y_el_de_la_persona_no_vale_sin_act` de §10.6). Es decir, la separación entre las dos identidades hace que una suplantación **no encaje en ninguna**.
- **Si se aceptara** como el *token* de la persona, la auditoría de estadísticas diría "el usuario 7" sin más: no se podría separar lo que hizo Ana de lo que hizo `gastos-backend` por ella, ni exigir que el actor esté en `delegacion_actores`.
- **Quien sigue sabiendo la verdad es el AS**: su auditoría tiene la fila con `actor = gastos-backend`, `concedido`. Por eso, si alguna vez se necesitara suplantación (un soporte técnico que ve la app "como" un cliente, con su permiso), se haría con un cliente propio, una política explícita y la auditoría del AS como única fuente.

### 2. Reducir el *scope* al cambiar

No hace falta código: la regla ya está en `scopes_concedidos` (§5.1). Los pedidos tienen que caber en la política **y** en lo que tenía el *subject*, y el *token* emitido lleva **los pedidos**, no todo lo posible:

```python
# backend/oauth/tests/infrastructure/web/test_ejercicio_123_reducir_scope.py
"""Ejercicio 2 del 123: reducir el scope al cambiar (down-scoping). Se puede pedir menos que el token de partida, y el
emitido lleva solo lo pedido; pedir más que el de partida es invalid_scope, aunque la política lo permitiera."""

import jwt
import pytest

from conftest import UsuarioFactory
from oauth.tests.infrastructure.flujo import registrar, tokens
from oauth.tests.infrastructure.servicio import ACCESS_TOKEN, ESTADISTICAS, JWT, intercambiar, registrar_backend
from usuarios.application.iniciar_sesion_use_case.dtos.iniciar_sesion_input_dto import IniciarSesionInputDTO
from usuarios.domain.enums.factor import Factor
from usuarios.infrastructure import container as cuentas

pytestmark = pytest.mark.django_db
AMBOS = frozenset({"gastos:leer", "gastos:escribir"})


@pytest.fixture
def ana():
    registrar_backend(intercambios={ESTADISTICAS: AMBOS})  # una política más ancha que la de producción
    registrar()
    return UsuarioFactory(email="ana@example.com")


def scope(r) -> str:
    assert r.status_code == 200, r.content
    return jwt.decode(r.json()["access_token"], options={"verify_signature": False})["scope"]


def test_menos_que_el_de_partida(ana):
    escribir = tokens(ana, scope="openid gastos:escribir")["access_token"]
    assert scope(intercambiar(escribir, ACCESS_TOKEN, scope="gastos:leer")) == "gastos:leer"
    assert scope(intercambiar(escribir, ACCESS_TOKEN, scope="gastos:leer gastos:escribir")) == (
        "gastos:escribir gastos:leer"  # el de partida ya los tenía (escribir incluye leer)
    )


def test_mas_que_el_de_partida_no(ana):
    leer = tokens(ana, scope="openid gastos:leer")["access_token"]
    r = intercambiar(leer, ACCESS_TOKEN, scope="gastos:escribir")
    assert r.status_code == 400 and r.json()["error"] == "invalid_scope"
    assert intercambiar(leer, ACCESS_TOKEN, scope="gastos:leer gastos:escribir").json()["error"] == "invalid_scope"


def test_la_spa_puede_pedir_lo_minimo(ana):
    spa = cuentas.iniciar_sesion().ejecutar(IniciarSesionInputDTO(ana.pk, Factor.CONTRASENA)).tokens.access
    assert scope(intercambiar(spa, JWT, scope="gastos:leer")) == "gastos:leer"
```

- **Menos que el de partida**: un `gst_at_` con `gastos:escribir` pide `gastos:leer` y el emitido lleva solo `gastos:leer`. Si pide los dos, salen los dos: `gastos:escribir` incluye `gastos:leer` (`con_implicados`, del 90).
- **Más que el de partida, no**, aunque la política lo permita: `invalid_scope`. La política dice lo máximo que **el cliente** puede pedir; el *subject*, lo máximo que **la persona** dio.
- **La SPA** no lleva *scopes* (es la persona misma): puede pedir cualquiera de la política, y lo correcto es pedir lo mínimo. Es lo que hace Django con `SCOPES_EN_NOMBRE_DE`.

### 3. `gastos-cli vista-previa` con un `gst_at_`

La API: `InformeViewSet` acepta *tokens* de aplicación con el *mixin* `AceptaOAuth` del 90, y solo para la vista previa (`scopes_por_accion`): una acción sin *scope* en esa tabla no se delega (403):

```diff
diff --git a/backend/informes/infrastructure/api/v1/views/informe_viewset.py b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
index a9d1419..d7b7074 100644
--- a/backend/informes/infrastructure/api/v1/views/informe_viewset.py
+++ b/backend/informes/infrastructure/api/v1/views/informe_viewset.py
@@ -20,10 +20,12 @@ from informes.infrastructure.api.v1.serializers.generar_informe_serializer impor
 from informes.infrastructure.api.v1.serializers.informe_encolado_serializer import InformeEncoladoSerializer
 from informes.infrastructure.api.v1.serializers.informe_serializer import InformeSerializer
 from informes.infrastructure.database.models.informe_mensual_model import InformeMensual as InformeMensualModel
+from oauth.domain.enums.scope import Scope
 from oauth.infrastructure.api.authentication.credencial_de_persona import credencial_de_persona
+from oauth.infrastructure.api.views.acepta_oauth import AceptaOAuth
 
 
-class InformeViewSet(DelHogarViewSet):
+class InformeViewSet(AceptaOAuth, DelHogarViewSet):
     """Informes mensuales en PDF: /informes/ · /informes/2026-10/ · /informes/2026-10/pdf/"""
 
     modelo = InformeMensualModel
@@ -32,6 +34,9 @@ class InformeViewSet(DelHogarViewSet):
     pagination_class = None
     lookup_field = "mes"
     lookup_value_regex = r"\d{4}-\d{2}"
+    # Ejercicio 3 del 123: una aplicación (gastos-cli, con su gst_at_) puede ver la vista previa; su token se cambia
+    # por uno para estadísticas en nombre de la persona (subject_token_type access_token). Lo demás, no se delega
+    scopes_por_accion = {"vista_previa": Scope.GASTOS_LEER}
 
     def get_serializer_class(self):
         return GenerarInformeSerializer if self.action == "create" else InformeSerializer
```

```diff
diff --git a/backend/schema.yml b/backend/schema.yml
index b1feda6..131ab9d 100644
--- a/backend/schema.yml
+++ b/backend/schema.yml
@@ -3426,6 +3426,8 @@ paths:
       tags:
       - hogares
       security:
+      - oauth2:
+        - gastos:leer
       - jwtAuth: []
       - cookieAuth: []
       responses:
```

El CLI, una orden más, con el `llamar` que usan las demás:

```diff
diff --git a/cli/gastos_cli.py b/cli/gastos_cli.py
index 4965d6f..d7cc6c6 100644
--- a/cli/gastos_cli.py
+++ b/cli/gastos_cli.py
@@ -15,6 +15,8 @@ Es una app NATIVA (RFC 8252): un public client, sin secreto (cualquiera puede le
 Uso:  uv run cli/gastos_cli.py login | hogares | movimientos 3 | gasto 3 --cuenta 5 --importe -12.50 --concepto Pan
       | quien | logout          (GASTOS_EMISOR=https://gastos.tudominio.com/api/oauth para producción)
       login --dispositivo       sin navegador en esta máquina (por SSH): device authorization grant (ejercicio 3)
+      vista-previa 3 2026-10 [-o informe.pdf]   el PDF del mes al momento (ejercicio 3 del 123: el servidor cambia
+                                el token del CLI por uno para estadísticas en tu nombre; el CLI no se entera)
 """
 
 import argparse
@@ -386,6 +388,14 @@ def llamar(http: httpx.Client, almacen, metodo: str, ruta: str, *, emisor: str =
     return r.raise_for_status()
 
 
+def vista_previa(http: httpx.Client, almacen, hogar: int, mes: str, *, emisor: str = EMISOR) -> bytes:
+    """Ejercicio 3 del 123: la vista previa con el gst_at_ del CLI. La sección de estadísticas la pide Django EN NOMBRE
+    de la persona (token exchange con este mismo token, subject_token_type access_token): el token del CLI no sale de
+    Django ni llega a estadísticas, y estadísticas comprueba que la persona es del hogar."""
+    r = llamar(http, almacen, "GET", f"/hogares/{hogar}/informes/{mes}/vista-previa/", emisor=emisor)
+    return r.content
+
+
 def main(argv=None) -> int:
     p = argparse.ArgumentParser(prog="gastos-cli", description="Gastos desde la terminal (OAuth 2.1 + OIDC)")
     sub = p.add_subparsers(dest="orden", required=True)
@@ -403,6 +413,10 @@ def main(argv=None) -> int:
     g.add_argument("--importe", required=True, help="negativo para un gasto: -12.50")
     g.add_argument("--concepto", required=True)
     g.add_argument("--fecha", default=None, help="AAAA-MM-DD (hoy, si no)")
+    v = sub.add_parser("vista-previa")  # ejercicio 3 del 123
+    v.add_argument("hogar", type=int)
+    v.add_argument("mes", help="AAAA-MM")
+    v.add_argument("-o", "--salida", default=None, help="dónde guardar el PDF (gastos-<hogar>-<mes>.pdf, si no)")
     args = p.parse_args(argv)
 
     almacen = almacen_por_defecto()
@@ -440,6 +454,10 @@ def main(argv=None) -> int:
                     }
                     mov = llamar(http, almacen, "POST", f"/hogares/{args.hogar}/movimientos/", json=datos).json()
                     print(f"Apuntado: {mov['fecha']} {mov['importe']} {mov['concepto']} (id {mov['id']})")
+                case "vista-previa":
+                    destino = Path(args.salida or f"gastos-{args.hogar}-{args.mes}.pdf")
+                    destino.write_bytes(vista_previa(http, almacen, args.hogar, args.mes))
+                    print(f"Guardado en {destino}")
         except ErrorOAuth as e:
             print(f"Error: {e}", file=sys.stderr)
             return 1
```

Los tests: las *fixtures* de la vista previa pasan a un `conftest.py` para compartirlas, y los del ejercicio, con el CLI de verdad contra la API por un transporte de httpx:

```python
# backend/informes/tests/infrastructure/api/v1/conftest.py
"""Lo que comparten los tests de la API de informes (módulo 123): estadísticas detrás de un transporte de httpx."""

import functools

import httpx
import pytest

from informes.infrastructure import container

RESUMEN = {
    "hogar_id": 1,
    "mes": "2026-10",
    "ultimo_evento": None,
    "tendencia": [
        {"mes": m, "gastos": "10.00", "ingresos": "0", "ahorro": "-10.00"}
        for m in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10")
    ],
    "dia_de_mas_gasto": {"dia": 5, "gasto_medio": "18.00"},
}


@pytest.fixture
def estadisticas(settings, monkeypatch, gastos_backend):
    """Estadísticas detrás de un transporte de httpx: apunta lo que recibe y contesta lo que diga el test."""
    settings.INFORMES_ESTADISTICAS_URL = "https://estadisticas-interno:8443"
    servicio = type("Estadisticas", (), {"autorizaciones": [], "estado": 200})()

    def contestar(peticion: httpx.Request) -> httpx.Response:
        servicio.autorizaciones.append(peticion.headers["Authorization"].removeprefix("Bearer "))
        return httpx.Response(servicio.estado, json=RESUMEN if servicio.estado == 200 else {"detail": "no"})

    transporte = httpx.MockTransport(contestar)
    monkeypatch.setattr(
        container, "EstadisticasPorHttp", functools.partial(container.EstadisticasPorHttp, transporte=transporte)
    )
    return servicio
```

```diff
diff --git a/backend/informes/tests/infrastructure/api/v1/test_vista_previa_con_estadisticas.py b/backend/informes/tests/infrastructure/api/v1/test_vista_previa_con_estadisticas.py
index c6a115b..23a8c71 100644
--- a/backend/informes/tests/infrastructure/api/v1/test_vista_previa_con_estadisticas.py
+++ b/backend/informes/tests/infrastructure/api/v1/test_vista_previa_con_estadisticas.py
@@ -2,9 +2,6 @@
 NOMBRE (token exchange de su token: el authorization server de verdad, sin red) y estadísticas decide con ella. Si no
 se puede (sesión cerrada, la política no lo deja, estadísticas dice que no), la vista previa sale igual, con la nota."""
 
-import functools
-
-import httpx
 import jwt
 import pytest
 from django.core.cache import cache
@@ -20,16 +17,6 @@ from usuarios.infrastructure import container as cuentas
 pytestmark = pytest.mark.django_db
 SECCION = "Los últimos seis meses"
 NOTA = "Las estadísticas no estaban disponibles al generar este informe."
-RESUMEN = {
-    "hogar_id": 1,
-    "mes": "2026-10",
-    "ultimo_evento": None,
-    "tendencia": [
-        {"mes": m, "gastos": "10.00", "ingresos": "0", "ahorro": "-10.00"}
-        for m in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10")
-    ],
-    "dia_de_mas_gasto": {"dia": 5, "gasto_medio": "18.00"},
-}
 
 
 @pytest.fixture(autouse=True)
@@ -37,23 +24,6 @@ def cache_vacia():
     cache.clear()  # el circuito y los throttles
 
 
-@pytest.fixture
-def estadisticas(settings, monkeypatch, gastos_backend):
-    """Estadísticas detrás de un transporte de httpx: apunta lo que recibe y contesta lo que diga el test."""
-    settings.INFORMES_ESTADISTICAS_URL = "https://estadisticas-interno:8443"
-    servicio = type("Estadisticas", (), {"autorizaciones": [], "estado": 200})()
-
-    def contestar(peticion: httpx.Request) -> httpx.Response:
-        servicio.autorizaciones.append(peticion.headers["Authorization"].removeprefix("Bearer "))
-        return httpx.Response(servicio.estado, json=RESUMEN if servicio.estado == 200 else {"detail": "no"})
-
-    transporte = httpx.MockTransport(contestar)
-    monkeypatch.setattr(
-        container, "EstadisticasPorHttp", functools.partial(container.EstadisticasPorHttp, transporte=transporte)
-    )
-    return servicio
-
-
 def url(hogar, mes="2026-10"):
     return f"/api/v1/hogares/{hogar.pk}/informes/{mes}/vista-previa/"
 
```

```python
# backend/informes/tests/infrastructure/api/v1/test_ejercicio_123_cli_vista_previa.py
"""Ejercicio 3 del 123: gastos-cli (con su gst_at_) pide una vista previa. Django cambia ESE token por uno para
estadísticas en nombre de la persona (subject_token_type access_token); el del CLI no sale de Django."""

import importlib.util
from pathlib import Path

import httpx
import jwt
import pytest
from django.conf import settings as ajustes
from django.core.cache import cache
from django.test import Client
from rest_framework.test import APIClient

from informes.tests.infrastructure.api.v1.test_vista_previa_con_estadisticas import SECCION, pdf, url
from informes.tests.infrastructure.pdf.test_maquetador_weasyprint import texto_pdf
from oauth.models import IntercambioDeToken
from oauth.tests.infrastructure.flujo import registrar, tokens

pytestmark = pytest.mark.django_db
ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"

_ruta = Path(ajustes.BASE_DIR).parent / "cli" / "gastos_cli.py"
_spec = importlib.util.spec_from_file_location("gastos_cli", _ruta)
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)


@pytest.fixture(autouse=True)
def cache_vacia():
    cache.clear()  # el circuito y los throttles


def con_token(token) -> APIClient:
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return api


@pytest.fixture
def del_cli():
    registrar()
    return lambda usuario, scope="openid gastos:leer": tokens(usuario, scope=scope)["access_token"]


def test_la_vista_previa_con_el_gst_at_del_cli(hogar_con_datos, estadisticas, del_cli):
    hogar, roles = hogar_con_datos
    lector = roles["lector"]

    assert SECCION in pdf(con_token(del_cli(lector)).get(url(hogar)))

    (delegado,) = estadisticas.autorizaciones
    claims = jwt.decode(delegado, options={"verify_signature": False})
    assert claims["sub"] == str(lector.pk) and claims["act"] == {"sub": "gastos-backend"} and "sid" not in claims
    assert IntercambioDeToken.objects.get().tipo_de_sujeto == ACCESS_TOKEN


def test_sin_gastos_leer_ni_vista_previa_ni_intercambio(hogar_con_datos, estadisticas, del_cli):
    hogar, roles = hogar_con_datos
    assert con_token(del_cli(roles["lector"], "openid email")).get(url(hogar)).status_code == 403
    assert estadisticas.autorizaciones == [] and not IntercambioDeToken.objects.exists()


def test_lo_demas_de_los_informes_no_se_delega(hogar_con_datos, estadisticas, del_cli):
    hogar, roles = hogar_con_datos
    api = con_token(del_cli(roles["admin"]))
    assert api.get(f"/api/v1/hogares/{hogar.pk}/informes/").status_code == 403
    assert api.post(f"/api/v1/hogares/{hogar.pk}/informes/", {"mes": "2026-10"}).status_code == 403


def test_de_otro_hogar_tampoco(hogar_con_datos, estadisticas, del_cli):
    hogar, roles = hogar_con_datos
    assert con_token(del_cli(roles["ajeno"])).get(url(hogar)).status_code == 404
    assert estadisticas.autorizaciones == []


def test_la_orden_del_cli(hogar_con_datos, estadisticas, del_cli, monkeypatch):
    """vista_previa() del CLI de verdad, con su `llamar`, contra la API servida por el Client de pruebas."""
    hogar, roles = hogar_con_datos
    token = del_cli(roles["lector"])
    monkeypatch.setattr(cli, "access_token", lambda http, almacen, emisor: token)  # como si ya hubiera entrado

    def a_django(peticion: httpx.Request) -> httpx.Response:
        r = Client().generic(
            peticion.method, peticion.url.raw_path.decode(), HTTP_AUTHORIZATION=peticion.headers["Authorization"]
        )
        cuerpo = b"".join(r.streaming_content) if r.streaming else r.content
        return httpx.Response(r.status_code, headers=dict(r.items()), content=cuerpo)

    with httpx.Client(transport=httpx.MockTransport(a_django)) as http:
        contenido = cli.vista_previa(http, None, hogar.pk, "2026-10", emisor="http://testserver/api/oauth")

    assert SECCION in texto_pdf(contenido)
```

Las respuestas:

- **El *subject* es el `gst_at_` del CLI**, con `subject_token_type` `…:access_token`: `credencial_de_persona` mira quién autenticó la petición (`AutenticacionOAuth`), no la forma del *token* (§8.5). La auditoría lo apunta (`tipo_de_sujeto`).
- **El *token* del CLI no sale de Django**: estadísticas recibe solo el delegado (el test lo abre: `sub` = la persona, `act` = `gastos-backend`).
- **Sin `sid`**: un `gst_at_` no es de una sesión de la SPA. Su corte es la revocación (90), y lo ya emitido vive sus 5 minutos.
- **Sin `gastos:leer`, 403** antes de mirar el hogar (`ScopeRequerido` va primero), y el AS ni se entera. **De otro hogar, 404** en Django, y estadísticas tampoco recibe nada: el rol se sigue comprobando igual.

Con los tres ejercicios, el *backend* queda en **2568 passed**.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"Service A calls service B on behalf of a user. How do you propagate the user's identity?" (Un servicio llama a otro en nombre de un usuario: ¿cómo propagas la identidad?)</summary>

**In English:** There are three options. Forwarding the user's token is simple, but B can't tell that A is in the middle, the token usually works against more than one API, and it only works if B can validate that token format. The trusted subsystem pattern has A call B with its own service identity and pass the user or tenant as a parameter; B trusts A, which is fine for background jobs with no user, but turns any bug in A into access to everyone's data. Token exchange, RFC 8693, is what I use when there is a user: A presents the user's token to the authorization server, authenticated as itself, and gets a new short-lived token only for B, with the user as subject and A as the actor in the act claim. B authorizes with the user, can also require that the actor is allowed, and audits who acted for whom. In my project the monthly job uses the trusted subsystem and the user-facing preview uses token exchange.

**En castellano:** las tres opciones con su riesgo, y cuándo cada una; el ejemplo de Gastos (el día 1 frente a la vista previa).
</details>

<details>
<summary>"What is the on-behalf-of flow, or token exchange?" (¿Qué es el flujo <i>on-behalf-of</i> o <i>token exchange</i>?)</summary>

**In English:** It's a token endpoint grant, defined in RFC 8693, where a client exchanges one token for another. The request carries the subject token, the token of the party on whose behalf the request is made, with its type; the target as resource or audience; the scope, which should be the same or narrower; and optionally the requested token type. The client authenticates itself, and that's the actor. The response has the new access token, issued token type, expiry and scope, usually without a refresh token. Microsoft calls the same idea the on-behalf-of flow. The authorization server applies a policy: which clients may exchange tokens, for which audiences and scopes, and how the subject token is validated.

**En castellano:** los parámetros (`subject_token` y su tipo, `resource`/`audience`, `scope`, `requested_token_type`), la respuesta (`issued_token_type`) y que la política es del AS.
</details>

<details>
<summary>"Trusted subsystem or token exchange: when would you use each?" (¿<i>Trusted subsystem</i> o <i>token exchange</i>?)</summary>

**In English:** It depends on whether there's a user behind the call. A scheduled job that generates a monthly report for every household has no user to act for, so the service calls with its own identity and a narrow scope only it has, on internal endpoints, and every call is audited: that's a trusted subsystem, and the risk, a confused deputy, is mitigated but accepted. When a user is waiting, like a report preview, the downstream service should decide with that user, so I exchange the user's token for one with the user as subject and the service as actor. Using the service identity when there is a user is the mistake.

**En castellano:** "¿hay una persona detrás?" decide, y el riesgo aceptado del *trusted subsystem* dicho con su nombre.
</details>

<details>
<summary>"What's a confused deputy?" (¿Qué es un <i>confused deputy</i>?)</summary>

**In English:** A program with some authority that gets tricked into using it on behalf of someone who doesn't have it. The classic example is a compiler with write access to a billing file that accepted the output file name from its users. In microservices, it's a service calling another with its own powerful identity on behalf of a user: if a bug in the first service lets a user ask for another tenant's data, the downstream service has no way to notice, because the token says nothing about the user. The fix is to have the service that owns the data authorize with the user's identity, which token exchange gives you, plus returning 404 for resources the user can't see.

**En castellano:** la definición, el compilador de 1988 y el ejemplo de Gastos (Luis y el hogar 9).
</details>

<details>
<summary>"What's the difference between act and may_act?" (¿Qué diferencia hay entre <code>act</code> y <code>may_act</code>?)</summary>

**In English:** Both are JWT claims from RFC 8693. The act claim goes in the issued token and says who is acting now on behalf of the subject; it can be nested to record prior actors in a chain, but only the outermost one, the current actor, counts for access control, while nested ones are informational. The may_act claim goes in the subject's token and says who is allowed to become the actor; the authorization server reads it when deciding the exchange. In my project I don't use may_act: the user's tokens don't carry it and some are opaque, so the policy lives on the authorization server as a per-client table, denied by default.

**En castellano:** `act` en el emitido (quién actúa; anidado, quién actuó) frente a `may_act` en el de partida (quién puede actuar), y por qué Gastos usa una tabla en el AS.
</details>

<details>
<summary>"Delegation versus impersonation?" (Delegación frente a suplantación)</summary>

**In English:** With impersonation, A gets a token that is indistinguishable from B's: same subject, no actor, so downstream services see B and can't tell anyone else was involved. With delegation, the token says A acting for B: the subject is B and the act claim names A, so downstream services can authorize on both, require that the actor is allowed, and audit them separately. I default to delegation. Impersonation is sometimes needed, like a support agent viewing the app as a customer with their consent, and then I'd use a dedicated client, an explicit policy and the authorization server's audit log as the source of truth.

**En castellano:** "el destino ve a B" frente a "el destino ve A por B", y el ejercicio 1.
</details>

<details>
<summary>"In a nested act claim, who do you authorize?" (Con un <code>act</code> anidado, ¿a quién autorizas?)</summary>

**In English:** The top-level claims, like subject, audience and scope, and the current actor, which is the outermost act. RFC 8693 says prior actors in nested act claims are informational only and must not be used for access control decisions. If you accepted any allowed actor anywhere in the chain, any service a token passed through would inherit the permissions of an earlier, more trusted actor. I log the whole chain for auditing, and I limit the nesting depth when parsing.

**En castellano:** solo el de fuera; la cadena, a la auditoría; y el límite de profundidad.
</details>

<details>
<summary>"Why not just forward the user's access token to the downstream service?" (¿Por qué no reenviar el <i>token</i> del usuario?)</summary>

**In English:** Several reasons. The downstream service can't tell that an intermediary is involved, so it can't audit or restrict which services act for users. To be forwardable, the token has to be valid for several audiences, so a token stolen from one API works against the others. Opaque tokens, like the ones my CLI uses, can't be validated by other services at all. And the downstream gets the user's full scope instead of just what that call needs. With token exchange each hop gets a token for one audience, with equal or narrower scope, a short lifetime and the actor recorded.

**En castellano:** el intermediario invisible, las audiencias múltiples, los *tokens* opacos y el *scope* de más.
</details>

<details>
<summary>"Why shouldn't a user's token go into a message queue?" (¿Por qué no un <i>token</i> de usuario en una cola?)</summary>

**In English:** A bearer token is usable by anyone who holds it, and a message is stored in places you don't control well: the broker, dead letter queues, an outbox table, debug logs. It will also likely expire before the message is processed, since access tokens live minutes and queues can be delayed by retries or outages. So the identity travels as data, like the tenant and the requesting user's ID, the broker's authentication and permissions establish who could enqueue the message, and the worker acts under its own service identity. If a job truly needs to act as the user much later, that requires an explicit long-lived grant the user consented to.

**En castellano:** "se guarda y caduca"; la identidad como datos; la confianza del *broker* (121, 122).
</details>

<details>
<summary>"How do you revoke a JWT that's already been issued?" (¿Cómo revocas un JWT ya emitido?)</summary>

**In English:** You can't un-sign it: anyone who only checks the signature will accept it until it expires. So you bound the damage and add revocation where it matters. Short lifetimes, five minutes for service tokens and never longer than the token they came from. Narrow audiences, so the token only works where revocation is checked. And a revocation channel: in my project the token carries the session ID, and when a session is closed the event is published to Kafka, so the downstream service keeps a projection of closed sessions and rejects those tokens immediately; the authorization server also deletes its record, so introspection returns inactive. For high-risk operations, introspect on every call instead of validating locally.

**En castellano:** vida corta, audiencia estrecha y un canal (el `sid` por `gastos.sesiones`, o introspección), y "revocado en el servidor" no es "rechazado en local".
</details>

<details>
<summary>"Where do you store tokens in a single-page application?" (¿Dónde guardas los <i>tokens</i> en una SPA?)</summary>

**In English:** Never in localStorage, where any XSS can read them. The common compromise is a short-lived access token in memory and the refresh token in an HttpOnly, Secure, SameSite cookie scoped to the refresh path: an XSS could make requests while the page is open, but can't steal a long-lived credential. The stricter option, which the browser-based apps best current practice, RFC 10017, recommends for sensitive data, is a backend for frontend: the browser only has a session cookie and the BFF holds the tokens and calls the APIs. It costs server-side sessions and CSRF protection on every call. And tokens obtained by exchange never reach the browser at all.

**En castellano:** memoria + *cookie* `HttpOnly` (35) como compromiso válido, el BFF como lo más estricto (el 124), y que el intercambiado se queda en el servidor.
</details>

<details>
<summary>"How do you make sure the exchanged token can't do more than the original?" (¿Cómo evitas que el <i>token</i> intercambiado pueda más que el original?)</summary>

**In English:** RFC 8693 leaves that to policy, so the authorization server enforces it. The requested scopes must fit both the client's exchange policy for that audience and what the subject token had, with implied scopes taken into account; anything else is invalid_scope. The issued token gets exactly the requested scopes, so clients should ask for the minimum. The lifetime is the shorter of the service token lifetime and what's left on the subject token, there's no refresh token, and the audience is a single downstream service. The downstream still applies its own authorization with the user, like household membership.

**En castellano:** iguales o menos (política **y** *subject*), la vida, sin *refresh*, una audiencia, y el destino decide igual.
</details>

<details>
<summary>"How would you design the policy for who can exchange tokens?" (¿Cómo diseñas la política de quién puede intercambiar <i>tokens</i>?)</summary>

**In English:** Deny by default, per client: which audiences each service may request on behalf of a user and with which scopes, only for service clients and only user-level scopes. It's checked before the subject token is even parsed, so an unauthorized client can't probe tokens. Every decision, granted or denied, is audited with actor, user, audience, scopes, result and reason, never the token itself, and the client gets a generic error for a bad subject token. The downstream service keeps its own allow-list of actors, so both sides must agree. Granting the policy is an explicit, per-environment operational step.

**En castellano:** denegada por defecto, antes de abrir el *subject*, auditada sin *tokens*, y la otra mitad en el destino.
</details>
