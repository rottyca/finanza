"""Exporta los datos actuales a fixtures UTF-8 listos para migrar.

Uso (desde la carpeta del proyecto):

    .\\.venv\\Scripts\\python.exe scripts\\exportar_datos.py

Se conecta a la base configurada en .env (o DATABASE_URL) y escribe:
  fixtures/usuarios.json  -> usuarios, con sus hashes de contrasena
  fixtures/datos.json     -> categorias, movimientos y demas datos

Los fixtures contienen datos personales: estan en .gitignore, no los subas.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402

from core.models import Categoria, Movimiento, Usuario  # noqa: E402

FIXTURES = BASE_DIR / "fixtures"


def exportar(nombre: str, *argumentos: str) -> None:
    destino = FIXTURES / nombre
    with destino.open("w", encoding="utf-8") as archivo:
        call_command("dumpdata", *argumentos, stdout=archivo)
    print(f"  {destino.relative_to(BASE_DIR)}")


def main() -> int:
    FIXTURES.mkdir(exist_ok=True)

    print("Exportando usuarios...")
    exportar("usuarios.json", "core.Usuario")

    print("Exportando el resto de los datos...")
    exportar("datos.json", "core", "--exclude", "core.Usuario")

    print("\nResumen exportado:")
    print(f"  Usuarios:    {Usuario.objects.count()}")
    print(f"  Categorias:  {Categoria.objects.count()}")
    print(f"  Movimientos: {Movimiento.objects.count()}")
    print("\nListo. Ahora ejecuta scripts/migrar_a_neon.py con DATABASE_URL de Neon.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
