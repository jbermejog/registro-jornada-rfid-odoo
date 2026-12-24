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

/** Prepara el PN532 por SPI y lo deja en bajo consumo. */
esp_err_t lector_inicia(void);

/** Despierta el lector y lo reserva para la tarea que llama, hasta lector_apaga. */
esp_err_t lector_enciende(void);

/** Corta el campo, deja el PN532 en bajo consumo y libera el lector. */
void lector_apaga(void);

/**
 * Busca una tarjeta, la autentica y devuelve su UID real.
 *
 * Devuelve ESP_ERR_NOT_FOUND si no hay tarjeta y ESP_ERR_INVALID_RESPONSE si
 * hay una que no se autentica, sea de otro tipo o un clon del UID. Requiere el lector encendido.
 */
esp_err_t lector_lee(const uint8_t aplicacion[3], uint8_t uid[UID_BYTES]);

/**
 * Busca una tarjeta, la deja lista para fichar con la clave guardada y devuelve su UID real.
 *
 * Una tarjeta ya preparada no se modifica. Devuelve lo mismo que lector_lee, y ESP_ERR_INVALID_ARG
 * si la clave no es la guardada. Requiere el lector encendido.
 */
esp_err_t lector_prepara(const uint8_t aplicacion[3], const uint8_t clave[16], uint8_t uid[UID_BYTES]);
