# decoradores.py
import functools

# ── 1. Una closure: la función de dentro recuerda las variables de fuera ──
def crear_saludo(saludo):
    def saludar(nombre):
        return f"{saludo}, {nombre}"             # `saludo` sigue vivo aquí dentro
    return saludar                               # devuelve la función, SIN llamarla

hola = crear_saludo("Hola")
print("1.", hola("Ana"), "|", crear_saludo("Buenas")("Luis"))

# ── 2. Un decorator que envuelve: hace algo antes y después ──
def log(func):
    print(f"   [decorando {func.__name__}]")    # se ejecuta UNA vez, al definir
    @functools.wraps(func)
    def envoltura(*args, **kwargs):
        print(f"   → {func.__name__}{args}")
        resultado = func(*args, **kwargs)
        print(f"   ← {resultado}")
        return resultado
    return envoltura

print("2.")
@log
def sumar(a, b):
    return a + b

print("   llamando…")
sumar(2, 3)

# ── 3. Un decorator que corta: no llama a la original ──
def login_required(vista):
    @functools.wraps(vista)
    def envoltura(request):
        if request["user"] is None:
            return "302 → /login/"               # la vista ni se ejecuta
        return vista(request)
    return envoltura

@login_required
def perfil(request):
    return f"200 perfil de {request['user']}"

print("3.", perfil({"user": None}), "|", perfil({"user": "ana"}))

# ── 4. Sin functools.wraps la función pierde su identidad ──
def sin_wraps(func):
    def envoltura(*args, **kwargs):
        return func(*args, **kwargs)
    return envoltura

@sin_wraps
def borrar_libro(request):
    """Borra un libro."""

print("4.", perfil.__name__, "|", borrar_libro.__name__, borrar_libro.__doc__)

# ── 5. Un decorator que registra: devuelve la MISMA función ──
RUTAS = {}

def ruta(url):                                   # con argumentos: 3 niveles
    def decorador(vista):
        RUTAS[url] = vista
        return vista                             # no envuelve nada
    return decorador

@ruta("/libros/")
def lista_libros(request):
    return "200 lista"

print("5.", {url: f.__name__ for url, f in RUTAS.items()})

# ── 6. Con argumentos: requiere_rol("x") DEVUELVE el decorator ──
def requiere_rol(rol):
    def decorador(vista):
        @functools.wraps(vista)
        def envoltura(request):
            if request["rol"] != rol:
                return "403 prohibido"
            return vista(request)
        return envoltura
    return decorador

@requiere_rol("bibliotecario")
def panel(request):
    return "200 panel"

print("6.", panel({"rol": "socio"}), "|", panel({"rol": "bibliotecario"}))

# ── 7. Apilados: se aplican de abajo arriba, se ejecutan de arriba abajo ──
def etiqueta(nombre):
    def decorador(func):
        @functools.wraps(func)
        def envoltura():
            return f"{nombre}({func()})"
        return envoltura
    return decorador

@etiqueta("A")
@etiqueta("B")
def nucleo():
    return "vista"

print("7.", nucleo())
