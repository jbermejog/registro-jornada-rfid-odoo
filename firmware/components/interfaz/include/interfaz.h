/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdbool.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** Crea el bus I2C y prepara la pantalla y el botón. El bus se crea aunque falle la pantalla. */
esp_err_t interfaz_inicia(i2c_master_bus_handle_t *bus);

/**
 * Muestra hasta tres líneas de diez caracteres (mayúsculas sin tilde, cifras y signos).
 *
 * La tercera puede ser NULL, y no cabe en la pantalla de 128 x 32.
 */
void interfaz_muestra(const char *primera, const char *segunda, const char *tercera);

/** Apaga la pantalla. */
void interfaz_apaga(void);

/** Espera una pulsación, o devuelve la que hubo desde la última llamada. */
bool interfaz_pulsado(int espera_ms);
