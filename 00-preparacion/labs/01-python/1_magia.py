# magia.py
import functools

consultas = 0

class ForeignKey:                      # un descriptor, como libro.autor en Django
    def __set_name__(self, owner, name):
        self.cache = f"_{name}_cache"

    def __get__(self, obj, objtype=None):
        global consultas
        if not hasattr(obj, self.cache):           # primera lectura: "SELECT … FROM autor"
            consultas += 1
            setattr(obj, self.cache, f"Autor #{obj.autor_id}")
        return getattr(obj, self.cache)            # siguientes: de la cache

class Libro:
    autor = ForeignKey()
    def __init__(self, autor_id):
        self.autor_id = autor_id

def login_required(vista):             # un decorator: envuelve la view
    @functools.wraps(vista)
    def envoltura(request):
        if request["user"] is None:
            return "302 → /login/"
        return vista(request)
    return envoltura

@login_required
def detalle(request):
    libro = Libro(autor_id=7)
    return f"200 {libro.autor}, {libro.autor}"

print("anónimo:", detalle({"user": None}))
print("david:  ", detalle({"user": "david"}), f"(consultas: {consultas})")

class View:                            # mixins + MRO, como en una CBV
    def dispatch(self, request):
        return "200 lista de libros"

class LoginRequiredMixin:
    def dispatch(self, request):
        if request["user"] is None:
            return "302 → /login/"
        return super().dispatch(request)   # la SIGUIENTE clase del MRO

class Bien(LoginRequiredMixin, View): pass
class Mal(View, LoginRequiredMixin): pass

print("Bien:", Bien().dispatch({"user": None}))
print("Mal: ", Mal().dispatch({"user": None}), [c.__name__ for c in Mal.__mro__])
