#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Ejecuta las pruebas del módulo y mide su cobertura de líneas (RNF-13).
# Falla si falla una prueba o si la cobertura baja del 80 %. El informe queda en cobertura/.
# Requiere la base de datos con el módulo instalado.
set -euo pipefail
cd "$(dirname "$0")"

# El contenedor escribe con el usuario odoo, que no existe en este equipo.
mkdir -p cobertura
chmod 777 cobertura

docker compose run --rm -T -v "$PWD/cobertura:/cobertura" odoo bash -euo pipefail -c '
    pip install --quiet --target /tmp/coverage coverage==7.18.1
    export PYTHONPATH=/tmp/coverage COVERAGE_FILE=/tmp/datos
    export PGHOST="$HOST" PGUSER="$USER" PGPASSWORD="$(< "$PASSWORD_FILE")"
    modulo=/mnt/extra-addons/registro_jornada_rfid
    python3 -m coverage run --source="$modulo" --omit="*/tests/*,*/__manifest__.py" \
        /usr/bin/odoo -d registro_jornada -u registro_jornada_rfid \
        --test-tags /registro_jornada_rfid --stop-after-init
    python3 -m coverage html --quiet -d /cobertura/html
    python3 -m coverage report --show-missing --fail-under=80 | tee /cobertura/informe.txt
'
