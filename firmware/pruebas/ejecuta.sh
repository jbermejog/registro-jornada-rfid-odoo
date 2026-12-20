#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Compila las pruebas y las ejecuta en QEMU. Requiere el entorno de ESP-IDF.
set -euo pipefail
cd "$(dirname "$0")"

idf.py build
cd build
esptool --chip esp32s3 merge-bin --pad-to-size 4MB -o flash.bin @flash_args
timeout 120 qemu-system-xtensa -M esp32s3 -nographic -no-reboot \
    -drive file=flash.bin,if=mtd,format=raw | tee salida.txt
grep -q " 0 Failures" salida.txt
