/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

/** Convierte los siete registros de fecha del DS3231 en segundos UTC. */
esp_err_t ds3231_a_hora(const uint8_t registros[7], int64_t *hora);

/** Convierte segundos UTC en los siete registros de fecha, en formato de 24 horas. */
void ds3231_desde_hora(int64_t hora, uint8_t registros[7]);

/** Añade el DS3231 al bus. */
esp_err_t ds3231_inicia(i2c_master_bus_handle_t bus);

/** Lee la hora y el indicador de parada del oscilador. */
esp_err_t ds3231_lee(int64_t *hora, bool *parado);

/** Escribe la hora. */
esp_err_t ds3231_escribe(int64_t hora);

/** Borra el indicador de parada del oscilador. */
esp_err_t ds3231_borra_parada(void);
