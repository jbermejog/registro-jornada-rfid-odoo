/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include "esp_err.h"

/** Prepara la interfaz, sin conectarla. No abre ningún puerto a la escucha. */
esp_err_t red_inicia(void);

/**
 * Busca la red de la empresa sin emitir nada, se conecta si la oye y espera a tener dirección.
 *
 * Devuelve ESP_ERR_NOT_FOUND si la red no aparece y ESP_ERR_TIMEOUT si aparece y la conexión falla.
 */
esp_err_t red_conecta(const char *nombre, const char *clave, int espera_ms);

/** Se desconecta y apaga la radio. */
void red_desconecta(void);
