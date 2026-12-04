# Global Unidad 4

## Unidad 4. Publicación de aplicaciones web

### Reporte de práctica

| Dato | Información |
|---|---|
| Proyecto | **Finanza** — aplicación web de administración de finanzas personales |
| Alumno | [Tu nombre] |
| Docente | [Nombre de la profesora] |
| Materia | [Nombre de la materia] |
| Fecha | 4 de diciembre de 2026 |
| Repositorio | <https://github.com/rottyca/finanza> |
| Aplicación publicada | <https://finanza-tz78.onrender.com> |
| Stack | Django 5.2 · PostgreSQL (Neon) · Render · GitHub |

---

## 1. Listado de herramientas y entorno

### 1.1 Entorno de desarrollo

| Herramienta | Versión / detalle | Uso |
|---|---|---|
| Windows 11 | — | Sistema operativo de desarrollo |
| Python | 3.13 | Lenguaje de la aplicación |
| Django | 5.2.20 | Framework web |
| PostgreSQL | 17 (Neon) | Base de datos en la nube |
| psycopg | 3.2 | Driver de PostgreSQL para Python |
| Git | — | Control de versiones |
| GitHub | — | Repositorio remoto |
| PowerShell | — | Terminal y automatización |
| curl | — | Pruebas HTTP |
| Navegador web | Edge / Chromium | Verificación de la aplicación |
| VS Code / OpenCode | — | Edición de código |

### 1.2 Entorno de producción

| Herramienta | Versión / detalle | Uso |
|---|---|---|
| Render | Plan free, región **Ohio** | Hosting de la aplicación |
| Gunicorn | 23.x, 2 workers | Servidor WSGI |
| WhiteNoise | 6.8 | Servicio de archivos estáticos |
| dj-database-url | 2.3 | Lectura de `DATABASE_URL` |
| Neon | Plan free, AWS **us-east-2** | PostgreSQL administrado |
| Brevo | SMTP en puerto **2525** | Envío de correos de verificación |
| Let's Encrypt (gestionado por Render) | TLS automático | HTTPS |

### 1.3 Dependencias del proyecto (`requirements.txt`)

```text
Django>=5.2,<6.0
psycopg[binary]>=3.2,<4.0
python-dotenv>=1.0,<2.0
dj-database-url>=2.3,<3.0
gunicorn>=23.0,<24.0
whitenoise>=6.8,<7.0
```

### 1.4 Estructura del proyecto

```text
Finanza_Django/
├── config/          # settings, urls y WSGI
├── core/            # modelos, vistas, formularios, tests
├── templates/       # plantillas HTML
├── static/          # CSS, JS e imágenes de origen
├── staticfiles/     # estáticos recolectados por collectstatic
├── scripts/         # exportación e importación de datos
├── fixtures/        # datos exportados (no versionados)
├── render.yaml      # blueprint de Render
├── requirements.txt
├── manage.py
└── .env             # variables locales (no versionado)
```

---

## 2. Secuencia de configuración

### 2.1 Preparación del entorno local

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py test
```

Se creó el archivo `.env` con las variables locales y se agregó a `.gitignore` para no publicar credenciales.

### 2.2 Configuración de Django para producción

En `config/settings.py` se configuró:

1. **Base de datos mediante una sola variable**:

   ```python
   DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
   if DATABASE_URL:
       DATABASES = {
           "default": dj_database_url.parse(
               DATABASE_URL,
               conn_max_age=60,
               conn_health_checks=True,
               ssl_require=True,
           )
       }
   ```

2. **Hosts y CSRF automáticos** con `RENDER_EXTERNAL_HOSTNAME`:

   ```python
   if RENDER_EXTERNAL_HOSTNAME:
       ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
       CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")
   ```

3. **Archivos estáticos con WhiteNoise**:

   ```python
   STATIC_ROOT = BASE_DIR / "staticfiles"
   STORAGES = {
       "staticfiles": {
           "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
       },
   }
   ```

4. **Seguridad en producción**: redirección HTTPS, HSTS, cookies seguras y cabecera `X-Forwarded-Proto`.

5. **Correo SMTP** configurable por variables de entorno (`EMAIL_HOST`, `EMAIL_PORT`, etc.).

### 2.3 Configuración de la base de datos en Neon

1. Se creó el proyecto **finanza** en Neon (plan free, región AWS `us-east-2`).
2. Rama `production`, base de datos `neondb`, rol `neondb_owner`.
3. Se usó la **conexión directa** (sin `-pooler`) porque la aplicación mantiene conexiones persistentes (`CONN_MAX_AGE=60`).
4. Cadena de conexión (con la contraseña protegida):

   ```text
   postgresql://neondb_owner:********@ep-raspy-credit-bdm2khjy.c-8.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```

5. Se aplicaron las migraciones:

   ```powershell
   $env:DATABASE_URL="postgresql://..."
   python manage.py migrate
   ```

### 2.4 Migración de los datos existentes

Los datos originales estaban en un PostgreSQL de Render. Para conservar usuarios y contraseñas se usaron fixtures JSON en dos fases:

| Fase | Contenido | Motivo |
|---|---|---|
| 1 | Usuarios | Evitar que el signal de categorías se ejecute dos veces |
| 2 | Categorías, movimientos, presupuestos, deudas, etc. | Conservar los datos financieros |

```powershell
python scripts/exportar_datos.py
python scripts/migrar_a_neon.py
```

El script de importación también **reinicia las secuencias** de PostgreSQL para que los nuevos registros no choquen con los IDs migrados.

**Datos migrados inicialmente:** 6 usuarios, 80 categorías, 65 movimientos, 10 presupuestos, 10 deudas, 10 ahorros, 10 recurrencias, 15 pagos y 10 alertas.

### 2.5 Configuración del repositorio en GitHub

```powershell
git init
git add .
git commit -m "Preparar despliegue en Render con Neon y WhiteNoise"
git remote add origin https://github.com/rottyca/finanza.git
git push -u origin main
```

`.gitignore` excluye `.env`, `fixtures/`, `backups/`, `.venv/`, `staticfiles/` y las bases SQLite locales.

### 2.6 Configuración del servicio en Render

Se creó el archivo `render.yaml` (Blueprint):

```yaml
services:
  - type: web
    name: finanza
    runtime: python
    plan: free
    region: ohio
    autoDeploy: true
    buildCommand: >-
      pip install -r requirements.txt &&
      python manage.py collectstatic --noinput &&
      python manage.py migrate
    startCommand: >-
      gunicorn config.wsgi:application
      --bind 0.0.0.0:$PORT
      --workers 2
      --timeout 60
      --access-logfile -
```

Variables de entorno configuradas en Render:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | Cadena de conexión de Neon |
| `DJANGO_SECRET_KEY` | Generada por Render |
| `DJANGO_DEBUG` | `False` |
| `EMAIL_BACKEND` | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST` | `smtp-relay.brevo.com` |
| `EMAIL_PORT` | `2525` |
| `EMAIL_HOST_USER` | Correo de la cuenta Brevo |
| `EMAIL_HOST_PASSWORD` | Clave SMTP de Brevo (secreto) |
| `DEFAULT_FROM_EMAIL` | Remitente verificado |

### 2.7 Configuración del correo

Render free **bloquea los puertos SMTP 25, 465 y 587**. Por eso se configuró Brevo en el puerto **2525** (STARTTLS), que sí está permitido. La aplicación envía un enlace firmado para confirmar el correo de cada usuario.

---

## 3. Secuencia de publicación

1. **Commit y push** de los cambios a la rama `main`:

   ```powershell
   git add .
   git commit -m "Descripción del cambio"
   git push origin main
   ```

2. **Detección automática**: Render detecta el nuevo commit (`autoDeploy: true`) e inicia el despliegue.

3. **Build**:

   ```text
   pip install -r requirements.txt
   python manage.py collectstatic --noinput
   python manage.py migrate
   ```

4. **Arranque**:

   ```text
   gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2
   ```

5. **Publicación**: Render asigna la URL pública y emite el certificado TLS.

6. **Verificación**: se comprueba que el servicio quede en estado **Live**.

### 3.1 Incidente durante la publicación

El primer despliegue falló con el error:

```text
password authentication failed for user 'neondb_owner'
```

**Causa:** en Render, la variable `DATABASE_URL` se guardó con la contraseña enmascarada (`***`) porque se copió el texto oculto del panel de Neon.

**Solución:** se volvió a escribir la cadena completa, se verificó que tuviera 142 caracteres y se relanzó el despliegue.

**Resultado:** despliegue exitoso en **55.9 segundos**, estado **Live**.

---

## 4. Pruebas del funcionamiento

### 4.1 Pruebas automatizadas

```powershell
python manage.py test
```

| Resultado | Detalle |
|---|---|
| Tests ejecutados | **27** |
| Resultado | **OK** |
| Tiempo aproximado | 98 s |

Las pruebas cubren registro y verificación de correo, login, permisos, movimientos, presupuestos, alertas, deudas, ahorro, recurrencias y el nuevo reporte de gastos recurrentes.

### 4.2 Pruebas de configuración

| Prueba | Comando | Resultado |
|---|---|---|
| Revisión de Django | `python manage.py check` | Sin errores |
| Revisión de despliegue | `python manage.py check --deploy` | Solo advertencia por `SECRET_KEY` local |
| Recolección de estáticos | `python manage.py collectstatic --noinput` | **513 archivos** |
| Migraciones | `python manage.py migrate` | Aplicadas en Neon |

### 4.3 Pruebas HTTP en producción

| Prueba | Resultado |
|---|---|
| `GET /login/` | **HTTP 200** |
| `GET /static/css/finanza.*.css` | **HTTP 200** (11,355 bytes) |
| `POST /login/` con credenciales válidas | **HTTP 302** → `/` |
| `GET /` con sesión iniciada | **HTTP 200** |
| `GET /recurrencias/nueva/` | **HTTP 200**, categorías visibles |
| `GET /reportes/` | **HTTP 200**, totales correctos |

### 4.4 Pruebas de la base de datos

| Tabla | Registros |
|---|---|
| Usuarios | 8 |
| Categorías | 100 |
| Movimientos | 66 |
| Presupuestos | 11 |
| Deudas | 10 |
| Ahorros | 10 |
| Recurrencias | 11 |
| Ocurrencias | 11 |
| Alertas | 10 |

### 4.5 Pruebas funcionales del reporte

Se creó el gasto recurrente **"Comida diaria"** de $200 con periodicidad diaria y categoría *Alimentación*. El reporte calculó correctamente:

```text
Equivalente mensual = $200 × 30 = $6,000.00
```

---

## 5. Publicación de la aplicación web

### 5.1 Datos de la publicación

| Elemento | Valor |
|---|---|
| URL pública | <https://finanza-tz78.onrender.com> |
| Repositorio | <https://github.com/rottyca/finanza> |
| Servicio Render | `finanza` (`srv-dc9eq2u1egvs738s0lvg`) |
| Región | Ohio (`ohio`) |
| Plan | Free |
| Estado | **Live** |
| Certificado | HTTPS automático |

### 5.2 Cuenta de revisión

| Usuario | Contraseña |
|---|---|
| `profesora` | `Finanza2026` |

> La cuenta contiene datos de ejemplo para que la aplicación pueda revisarse con información realista.

### 5.3 Consideraciones del plan gratuito

- La instancia de Render **se suspende tras 15 minutos de inactividad**.
- La primera petición después de la suspensión puede tardar **hasta ~50 segundos**.
- Neon conserva los datos aunque la aplicación esté suspendida.

### 5.4 Evidencias

- Panel de Render: despliegue en estado **Deploy succeeded / Live**.
- Navegador: pantalla de inicio de sesión con estilos correctos.
- Panel de Neon: tablas `core_usuario`, `core_categoria`, `core_movimiento`, etc. con registros.
- Reporte de gastos recurrentes mostrando el total mensual estimado.

---

## 6. Identificación de protocolos y herramientas de transferencia de archivos

### 6.1 Protocolos utilizados

| Protocolo | Puerto | Función en el proyecto |
|---|---|---|
| **HTTPS / TLS** | 443 | Acceso de usuarios a la app y comunicación con GitHub |
| **Git (Smart HTTP)** | 443 | Transferencia del código fuente al repositorio |
| **PostgreSQL wire protocol sobre TLS** | 5432 | Conexión de Django con Neon |
| **SMTP sobre TLS** | 2525 | Envío de correos de verificación con Brevo |
| **DNS** | 53 | Resolución de dominios de Render, Neon y GitHub |
| **TLS / Let's Encrypt** | 443 | Certificado del dominio de Render |

> **Nota:** Render free bloquea los puertos SMTP `25`, `465` y `587`; por eso se usa el puerto `2525`, que sí permite el tráfico saliente.

### 6.2 Protocolos NO utilizados y por qué

| Protocolo | ¿Se usó? | Motivo |
|---|---|---|
| FTP | No | Es inseguro y no se usa en plataformas PaaS |
| FTPS | No | Render no expone un servidor FTP |
| SFTP / SCP | No | El despliegue se hace desde Git, no subiendo archivos por SSH |
| SSH | No (directo) | Render administra el acceso; no se requiere copiar archivos |

La plataforma **PaaS** (Render) construye la aplicación directamente desde el repositorio, por lo que **no es necesario transferir archivos manualmente** por FTP/SFTP.

### 6.3 Herramientas de transferencia y publicación

| Herramienta | Tipo | Uso |
|---|---|---|
| **Git** | Cliente de control de versiones | Empaqueta y transfiere commits |
| **GitHub** | Repositorio remoto | Almacena el código y dispara el despliegue |
| **Render** | Plataforma PaaS | Construye y publica la aplicación |
| **pip** | Gestor de paquetes | Descarga dependencias durante el build |
| **collectstatic + WhiteNoise** | Gestión de estáticos | Copia y sirve CSS/JS |
| **curl** | Cliente HTTP | Pruebas de endpoints |
| **psql / pg_dump** | Cliente PostgreSQL | Consultas y respaldos |
| **Django fixtures (JSON)** | Serialización | Migración de datos entre bases |
| **Brevo SMTP** | Relay de correo | Entrega de correos transaccionales |

---

## 7. Proceso de publicación y transferencia de archivos

### 7.1 Diagrama del flujo

```mermaid
flowchart LR
    A[Desarrollador<br/>Windows + VS Code] -->|git commit / push<br/>HTTPS 443| B[GitHub<br/>repositorio remoto]
    B -->|webhook / autoDeploy| C[Render<br/>build + deploy]
    C -->|pip install| D[Dependencias Python]
    C -->|collectstatic| E[staticfiles + WhiteNoise]
    C -->|gunicorn| F[Aplicación web<br/>HTTPS 443]
    F -->|psycopg / TLS 5432| G[(Neon PostgreSQL)]
    F -->|SMTP TLS 2525| H[Brevo<br/>correos]
    A -->|scripts de migración<br/>TLS 5432| G
```

### 7.2 Transferencia del código fuente

1. El desarrollador guarda los cambios localmente.
2. `git add` y `git commit` crean una instantánea versionada.
3. `git push` transfiere los objetos Git a GitHub mediante **HTTPS (443)**.
4. GitHub notifica a Render mediante un webhook.
5. Render clona el repositorio y ejecuta el build.

### 7.3 Transferencia de dependencias

Durante el build, Render ejecuta:

```text
pip install -r requirements.txt
```

`pip` descarga los paquetes desde **PyPI** por HTTPS y los instala en el entorno del servicio.

### 7.4 Transferencia de archivos estáticos

1. `collectstatic` copia los archivos de `static/` a `staticfiles/`.
2. WhiteNoise genera nombres con *hash* para el caché.
3. Gunicorn sirve los estáticos desde el mismo proceso.
4. El navegador los descarga por **HTTPS (443)**.

No se usa un CDN ni un servidor de archivos externo.

### 7.5 Transferencia de la base de datos

1. Se exportaron los datos originales a JSON con un script de Django.
2. Los fixtures se importaron a Neon mediante `loaddata` y un script de ajuste de secuencias.
3. Toda la conexión viaja cifrada con **TLS** en el puerto **5432**.

```powershell
python scripts/exportar_datos.py
python scripts/migrar_a_neon.py
```

### 7.6 Transferencia de correos

1. La aplicación genera un enlace firmado con `django.core.signing`.
2. Django se conecta a `smtp-relay.brevo.com` en el puerto **2525** con STARTTLS.
3. Brevo entrega el correo al destinatario.
4. El usuario abre el enlace y la cuenta queda verificada.

### 7.7 Publicación final

1. Render ejecuta el build y el arranque de Gunicorn.
2. El servicio queda **Live** en <https://finanza-tz78.onrender.com>.
3. Render emite y renueva el certificado TLS automáticamente.
4. Cada `push` a `main` genera un nuevo despliegue automático.

---

## 8. Conclusiones

- Se publicó una aplicación Django completa en un entorno de producción real usando **GitHub + Render + Neon**.
- La migración de datos conservó usuarios, contraseñas y registros financieros.
- El uso de `DATABASE_URL` simplificó la configuración de la base de datos.
- WhiteNoise y Gunicorn permitieron servir la aplicación sin servidores adicionales.
- Se identificaron las limitaciones del plan gratuito de Render (suspensión por inactividad y bloqueo de puertos SMTP) y se resolvieron con Brevo en el puerto 2525.
- El flujo **Git → GitHub → Render** reemplaza la transferencia manual de archivos por FTP/SFTP, reduciendo errores y mejorando la trazabilidad.

---

## Anexo A. Comandos principales

```powershell
# Entorno local
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Base de datos
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py test

# Git
git add .
git commit -m "Mensaje"
git push origin main
```

## Anexo B. Historial de commits

| Commit | Descripción |
|---|---|
| `5063204` | Preparar despliegue en Render con Neon y WhiteNoise |
| `1f94c70` | Automatizar migración de datos a Neon y fijar región |
| `8273523` | Configurar correo con Brevo en puerto 2525 para Render free |
| `93a9a13` | Permitir categorías variables en periodicidad y agregar reporte de gastos recurrentes |

## Anexo C. Buenas prácticas de seguridad aplicadas

- `.env`, `fixtures/` y `backups/` fuera del repositorio.
- Contraseñas y claves solo en variables de entorno.
- HTTPS obligatorio, HSTS y cookies seguras en producción.
- Contraseñas de usuarios con el hash de Django.
- Enlaces de verificación firmados y con caducidad.
- Separación de datos por usuario en todas las consultas.
