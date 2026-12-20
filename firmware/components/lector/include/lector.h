/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdint.h>

#include "cripto.h"

/** Prepara el PN532 por SPI. */
esp_err_t lector_inicia(void);

/**
 * Busca una tarjeta, la autentica y devuelve su UID real.
 *
 * Devuelve ESP_ERR_NOT_FOUND si no hay tarjeta y ESP_ERR_INVALID_RESPONSE si
 * hay una que no se autentica, sea de otro tipo o un clon del UID.
 */
esp_err_t lector_lee(const uint8_t aplicacion[3], uint8_t uid[UID_BYTES]);
