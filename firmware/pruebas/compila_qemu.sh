#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Compila el firmware para QEMU en build/qemu, o en build/cifrado con el argumento «cifrado».
# Requiere el entorno de ESP-IDF.
set -euo pipefail
cd "$(dirname "$0")/.."

carpeta=build/qemu
opciones="sdkconfig.defaults;sdkconfig.qemu"
if [ "${1:-}" = cifrado ]; then
    carpeta=build/cifrado
    opciones="$opciones;sdkconfig.cifrado"
fi
idf.py -B "$carpeta" -D SDKCONFIG="$carpeta/sdkconfig" -D SDKCONFIG_DEFAULTS="$opciones" build
cd "$carpeta"
esptool --chip esp32s3 merge-bin --pad-to-size 16MB -o flash.bin @flash_args
