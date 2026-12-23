# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
idf_component_register(SRCS "interfaz.c" "letra.c" INCLUDE_DIRS "include"
                       REQUIRES esp_driver_i2c PRIV_REQUIRES esp_lcd esp_driver_gpio esp_hw_support esp_timer)
