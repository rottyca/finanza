# Finanza. — Django + PostgreSQL

Aplicación de finanzas personales con CSS puro, navegación lateral blanca y panel administrativo independiente. Python 3.11+ recomendado, Django 5.2 LTS y PostgreSQL 14+.

## Documentación

- [Reporte de práctica — Unidad 4: Publicación de aplicaciones web](docs/Reporte_Practica_Unidad4.md)

## Incluye

- **Usuario:** registro y verificación de correo, inicio/cierre de sesión, perfil, cambio de contraseña, resumen financiero, CRUD de movimientos, categorías propias, presupuestos y asignación de ingresos, ahorro, recurrencias y deudas con pagos parciales.
- **Alertas:** aviso al consumir el 80 % de un presupuesto; aviso al alcanzarlo o excederlo. Se recalculan tras guardar, editar o eliminar movimientos.
- **Administrador:** panel en `/administracion/`, estados de cuenta/correo, fechas de registro, último login y actividad, filtros, activación y categorías globales. La interfaz administrativa no muestra saldos, importes ni movimientos financieros privados.
- **Categorías base:** `usuario=NULL`. Al crear un usuario (registro, superusuario u otra vía), un signal genera copias privadas de las categorías base disponibles. Si luego cambias las categorías globales, las categorías existentes de usuarios anteriores no se modifican.
- **Seguridad:** `AbstractUser`, hash de contraseñas Django, CSRF en formularios POST, permisos `is_staff`, datos privados filtrados por `request.user` y validación de pertenencia de categorías.

## 1. Preparar PostgreSQL

Instala PostgreSQL 14 o superior, inicia el servicio y ejecuta **como administrador de PostgreSQL** el contenido de `sql/crear_bd.sql` en `psql`. Cambia la contraseña de ejemplo antes de ejecutarlo.

Alternativa, desde `psql` (con la contraseña que hayas elegido):

```sql
CREATE USER finanza_user WITH PASSWORD 'TU_CONTRASENA_SEGURA';
CREATE DATABASE finanza OWNER finanza_user ENCODING 'UTF8';
```

> PostgreSQL es diferente de MySQL/phpMyAdmin: usa `psql` o pgAdmin. No necesitas crear las tablas manualmente: Django las crea por migraciones.

## 2. Crear entorno e instalar paquetes

Abre una terminal dentro de `Finanza_Django`:

**Windows (PowerShell):**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Si PowerShell bloquea la activación, puedes ejecutar `.venv\Scripts\python.exe` en los siguientes comandos, sin activar el entorno.

**Linux/macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edita `.env` con tus propios valores y una clave de aplicación larga y aleatoria en `DJANGO_SECRET_KEY`. Para generar la clave con Python:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Para usar PostgreSQL, configura `DB_ENGINE=postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` y `DB_PORT`. SQLite sigue disponible con `DB_ENGINE=sqlite3` y `DB_NAME=db.sqlite3`. Nunca copies credenciales de producción a `.env.example`.

En local, el backend de correo predeterminado es la consola: los mensajes aparecen en la terminal y **no se envían**. Para envío real configura `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` y `DEFAULT_FROM_EMAIL` en `.env`. El token de verificación firmado vence según `EMAIL_VERIFICATION_MAX_AGE_SECONDS` (por defecto, 86400 segundos).

## 3. Crear las tablas y categorías iniciales

**Importante:** el modelo de usuario personalizado está en `core/models.py` y `AUTH_USER_MODEL` en `config/settings.py`. Para una base existente, realiza primero una copia de seguridad comprobable. No ejecutes migraciones de este proyecto sobre una base preexistente que ya usa otro modelo de usuario Django.

```bash
python manage.py migrate
python manage.py cargar_categorias
```

El comando `cargar_categorias` es idempotente y crea 10 categorías globales iniciales. Se recomienda ejecutarlo antes de registrar la primera cuenta. No copia categorías retroactivamente a usuarios que ya existieran. En un checkout nuevo, genera migraciones propias con `makemigrations core` antes de `migrate`; en este proyecto las migraciones versionadas ya existen.

## 4. Crear administrador y abrir la aplicación

```bash
python manage.py createsuperuser
python manage.py runserver
```

`createsuperuser` solicita nombre de usuario, correo y contraseña de forma interactiva. No pongas la contraseña en el código ni en `.env`; usa una contraseña única. El superusuario tiene acceso al panel administrativo personalizado por su rol `is_staff` y puede actualizar su perfil desde el menú.

Abre en tu navegador:

- Inicio de sesión: `http://127.0.0.1:8000/login/`
- Registro: `http://127.0.0.1:8000/registro/`
- Panel de usuario: `http://127.0.0.1:8000/`
- Panel administrativo propio: `http://127.0.0.1:8000/administracion/`
- Administración técnica Django (opcional): `http://127.0.0.1:8000/django-admin/`

El superusuario puede entrar con **el mismo formulario de inicio de sesión** y después seleccionar **Ir al Panel de Administración** en la barra lateral. No hay segundo login.

## 5. Ejecutar pruebas

Las pruebas usan una base SQLite temporal para no requerir un servidor PostgreSQL local:

```bash
python manage.py test --settings=config.test_settings
```

Incluye pruebas de registro/verificación, roles, actividad, privacidad administrativa, aislamiento, saldos, ediciones/eliminaciones, presupuestos, periodicidad, ocurrencias y pagos de deuda.

## 6. Despliegue en Render + Neon (gratis)

La app ya incluye `render.yaml`, WhiteNoise para estáticos, Gunicorn y conexión por `DATABASE_URL`.

**a) Subir el código a GitHub** (desde la carpeta que contiene `manage.py`):

```bash
git init
git add .
git commit -m "Preparar despliegue en Render"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/finanza.git
git push -u origin main
```

El archivo `.env` y los respaldos están en `.gitignore`, así que no se suben.

**b) Crear la base de datos en Neon**

1. Crea un proyecto en <https://neon.tech> (plan gratis).
2. Copia la cadena de conexión `postgresql://usuario:clave@host/neondb?sslmode=require`.

**c) Crear el servicio en Render**

1. En <https://render.com>: **New > Blueprint** y elige el repositorio.
2. Render leerá `render.yaml` y pedirá:
   - `DATABASE_URL`: la cadena de Neon.
   - `EMAIL_HOST_USER`: el correo con el que te registraste en Brevo.
   - `EMAIL_HOST_PASSWORD`: la clave SMTP de Brevo.
   - `DEFAULT_FROM_EMAIL`: el remitente verificado, por ejemplo `Finanza <tu-correo@gmail.com>`.
3. El build instala dependencias, ejecuta `collectstatic` y `migrate` automáticamente.

**d) Configurar el correo con Brevo**

1. Crea una cuenta gratis en <https://brevo.com>.
2. En **Senders & Domains**, agrega y verifica tu correo como remitente.
3. En **SMTP & API > SMTP**, genera una clave SMTP y úsala como `EMAIL_HOST_PASSWORD`.
4. Usa `EMAIL_HOST_USER` = tu correo de Brevo y `EMAIL_PORT=2525` (Render free bloquea los puertos 25, 465 y 587).

**e) Crear el administrador**

En Render, abre **Shell** del servicio y ejecuta:

```bash
python manage.py createsuperuser
```

**f) Migrar los datos actuales a Neon**

Los fixtures contienen correos y hashes de contraseña: no los subas al repositorio (ya están ignorados).

```bash
# 1. Exportar desde la base actual (la configurada en .env):
python scripts/exportar_datos.py

# 2. Cargar en Neon (PowerShell):
$env:DATABASE_URL="postgresql://usuario:clave@host/neondb?sslmode=require"
python scripts/migrar_a_neon.py

# 3. Dejar Neon como base local (opcional, en .env):
# DATABASE_URL=postgresql://usuario:clave@host/neondb?sslmode=require
```

El script carga primero los usuarios para no duplicar categorías, ajusta las secuencias de PostgreSQL y muestra el resumen. No ejecutes `cargar_categorias` sobre una base que ya recibió los fixtures.

**g) Dominio propio (opcional)**

Agrega el dominio en Render y define en el servicio:

```text
DJANGO_ALLOWED_HOSTS=finanza.tudominio.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://finanza.tudominio.com
```

Render emite el certificado HTTPS automáticamente.

> El plan gratis de Render suspende el servicio tras 15 minutos sin uso; el primer acceso puede tardar ~50 segundos. Neon también suspende la base y despierta en menos de un segundo.

## Estructura principal

```text
Finanza_Django/
├── manage.py
├── requirements.txt
├── render.yaml
├── .env.example
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── test_settings.py
│   ├── asgi.py
│   └── wsgi.py
├── core/
│   ├── models.py
│   ├── forms.py
│   ├── views.py
│   ├── urls.py
│   ├── services.py
│   ├── signals.py
│   ├── apps.py
│   ├── admin.py
│   ├── tests.py
│   ├── migrations/       # makemigrations creará 0001_initial.py
│   └── management/commands/cargar_categorias.py
├── templates/
│   ├── base.html
│   ├── auth/            # login y registro
│   ├── core/            # panel de usuario
│   └── admin/           # panel de administrador propio
├── static/css/finanza.css
└── sql/crear_bd.sql
```

## Comportamiento y límites

- Los presupuestos aplican a gastos pagados dentro de las fechas elegidas. Si se selecciona una categoría, el límite aplica solo a esa categoría; si se deja vacía, a todos los gastos. La frecuencia se selecciona entre una vez, diaria, semanal, quincenal, mensual y anual; las fechas delimitan el rango que se evalúa.
- El módulo Ahorro permite aportar a la meta y editar el monto acumulado; los aportes no crean transacciones en `Movimientos` ni representan transferencias bancarias reales.
- Los ingresos recurrentes permanecen previstos y los gastos recurrentes pendientes no afectan el saldo hasta confirmar cada ocurrencia. El pago de una deuda crea un único gasto enlazado y actualiza el saldo pendiente en una transacción.
- La asignación a presupuestos solo permite ingresos efectivamente recibidos, impone el límite del ingreso disponible y no registra un gasto contable.
- La aplicación no se conecta a bancos, no realiza pagos ni administra dinero real. Las cifras reflejan únicamente datos ingresados por cada usuario.
- Para despliegue real, cambia `DJANGO_DEBUG=False`, configura HTTPS, cookies seguras, proxy, `ALLOWED_HOSTS`, política de backups y sirve estáticos con `collectstatic`. El servidor `runserver` es solo para desarrollo.
