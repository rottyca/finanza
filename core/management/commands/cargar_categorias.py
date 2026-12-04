"""python manage.py cargar_categorias  — operación idempotente."""
from django.core.management.base import BaseCommand

from core.models import Categoria


CATEGORIAS_INICIALES = [
    ("Sueldo", "INGRESO", "FIJO"),
    ("Negocio", "INGRESO", "VARIABLE"),
    ("Ingresos extra", "INGRESO", "IMPREVISTO"),
    ("Renta", "GASTO", "FIJO"),
    ("Servicios", "GASTO", "FIJO"),
    ("Transporte", "GASTO", "VARIABLE"),
    ("Alimentación", "GASTO", "VARIABLE"),
    ("Entretenimiento", "GASTO", "VARIABLE"),
    ("Salud inesperada", "GASTO", "IMPREVISTO"),
    ("Reparaciones", "GASTO", "IMPREVISTO"),
]


class Command(BaseCommand):
    help = "Crea categorías predeterminadas globales; las nuevas cuentas reciben copias privadas."

    def handle(self, *args, **options):
        creadas = 0
        for nombre, tipo, clasificacion in CATEGORIAS_INICIALES:
            _, nueva = Categoria.objects.get_or_create(
                usuario=None, nombre=nombre, tipo=tipo,
                defaults={"clasificacion": clasificacion, "activa": True},
            )
            creadas += int(nueva)
        self.stdout.write(self.style.SUCCESS(f"Listo: {creadas} categorías nuevas; precarga idempotente."))
