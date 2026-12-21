/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include "esp_err.h"

/** Abre la consola del puerto serie. La orden sincroniza llama a la función indicada. */
esp_err_t alta_inicia(void (*pide_sincronizar)(void));
