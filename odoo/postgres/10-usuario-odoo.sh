#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Crea el usuario con el que se conecta Odoo, sin privilegios, y su base de datos.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
     -v bd="$ODOO_DB" -v clave="$(< /run/secrets/postgres_odoo)" <<'SQL'
CREATE ROLE odoo LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'clave';
CREATE DATABASE :"bd" OWNER odoo ENCODING 'UTF8' TEMPLATE template0;
REVOKE CONNECT ON DATABASE :"bd" FROM PUBLIC;
SQL
