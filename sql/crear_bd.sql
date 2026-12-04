-- Ejecutar como administrador de PostgreSQL, por ejemplo en psql.
-- Reemplazar la contraseña por una propia y usar la MISMA en el archivo .env.
CREATE USER finanza_user WITH PASSWORD 'CAMBIAR_ESTA_CONTRASENA';
CREATE DATABASE finanza OWNER finanza_user ENCODING 'UTF8';
-- No es necesario crear manualmente las tablas: las crea Django con migrate.
