"""Carga los fixtures exportados en una base nueva (Neon) y ajusta las secuencias.

Uso (desde la carpeta del proyecto, con DATABASE_URL apuntando a Neon):

    $env:DATABASE_URL="postgresql://usuario:clave@host/neondb?sslmode=require"
    .\\.venv\\Scripts\\python.exe scripts\\migrar_a_neon.py

Los fixtures se generan desde la base actual con:

    python manage.py dumpdata core.Usuario -o fixtures/usuarios.json
    python manage.py dumpdata core --exclude core.Usuario -o fixtures/datos.json

El orden importa: los usuarios se cargan antes que las categorias para que el
signal de categorias iniciales no cree copias duplicadas.
"""

import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

if not os.getenv("DATABASE_URL", "").strip():
    raise SystemExit(
        "Falta DATABASE_URL. Ejemplo:\n"
        '  $env:DATABASE_URL="postgresql://usuario:clave@host/neondb?sslmode=require"'
    )

import django  # noqa: E402

django.setup()

from django.apps import apps  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.core.management.color import no_style  # noqa: E402
from django.db import connection  # noqa: E402

from core.models import (  # noqa: E402
    Ahorro,
    Alerta,
    AsignacionPresupuesto,
    Categoria,
    Deuda,
    Movimiento,
    Ocurrencia,
    PagoDeuda,
    Presupuesto,
    Recurrencia,
    Usuario,
)

FIXTURES = BASE_DIR / "fixtures"
ARCHIVOS = [FIXTURES / "usuarios.json", FIXTURES / "datos.json"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Continua aunque la base ya tenga usuarios o categorias.",
    )
    args = parser.parse_args()

    faltantes = [str(ruta) for ruta in ARCHIVOS if not ruta.exists()]
    if faltantes:
        print("No se encontraron los fixtures:")
        for ruta in faltantes:
            print(f"  - {ruta}")
        return 1

    if not args.force and (Usuario.objects.exists() or Categoria.objects.exists()):
        print(
            "La base ya contiene usuarios o categorias. Se cancelo para no duplicar datos.\n"
            "Usa --force solo si sabes lo que haces."
        )
        return 1

    print("Cargando usuarios...")
    call_command("loaddata", str(ARCHIVOS[0]), verbosity=1)

    print("Cargando categorias, movimientos y demas datos...")
    call_command("loaddata", str(ARCHIVOS[1]), verbosity=1)

    print("Ajustando secuencias de PostgreSQL...")
    sentencias = connection.ops.sequence_reset_sql(no_style(), apps.get_models())
    if sentencias:
        with connection.cursor() as cursor:
            for sentencia in sentencias:
                cursor.execute(sentencia)

    print("\nResumen en la base destino:")
    print(f"  Usuarios:              {Usuario.objects.count()}")
    print(f"  Categorias:            {Categoria.objects.count()}")
    print(f"  Movimientos:           {Movimiento.objects.count()}")
    print(f"  Presupuestos:          {Presupuesto.objects.count()}")
    print(f"  Asignaciones:          {AsignacionPresupuesto.objects.count()}")
    print(f"  Ahorros:               {Ahorro.objects.count()}")
    print(f"  Recurrencias:          {Recurrencia.objects.count()}")
    print(f"  Ocurrencias:           {Ocurrencia.objects.count()}")
    print(f"  Deudas:                {Deuda.objects.count()}")
    print(f"  Pagos de deuda:        {PagoDeuda.objects.count()}")
    print(f"  Alertas:               {Alerta.objects.count()}")
    print("\nListo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
