/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include "esp_err.h"

/** Llama a `conectada` desde una interrupción cada vez que aparecen los 5 V externos. */
esp_err_t alimentacion_inicia(void (*conectada)(void));
