#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Compila el firmware para QEMU en build/qemu. Requiere el entorno de ESP-IDF.
set -euo pipefail
cd "$(dirname "$0")/.."

idf.py -B build/qemu -D SDKCONFIG=build/qemu/sdkconfig \
    -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.qemu" build
cd build/qemu
esptool --chip esp32s3 merge-bin --pad-to-size 16MB -o flash.bin @flash_args
