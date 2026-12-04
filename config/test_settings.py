"""Solo para ejecutar pruebas automáticamente sin servidor PostgreSQL."""
import os
os.environ.setdefault("DJANGO_SECRET_KEY", "clave-pruebas-locales-no-usar-en-produccion-123456789")
from .settings import *  # noqa: F403,F401

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db-test.sqlite3"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
