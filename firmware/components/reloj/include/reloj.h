/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdint.h>

#include "driver/i2c_master.h"
#include "esp_err.h"

#define AJUSTE_MAXIMO 120
#define AJUSTE_MINIMO 2
#define AJUSTES_GUARDADOS 60

typedef struct {
    int64_t hora;
    int64_t segundos;
} ajuste_t;

/** Prepara el reloj. */
esp_err_t reloj_inicia(i2c_master_bus_handle_t bus);

/** Lee la hora. Devuelve ESP_ERR_INVALID_STATE si el reloj se paró o no se ha puesto en hora. */
esp_err_t reloj_lee(int64_t *hora);

/** Pone la hora por el puerto serie, sin límite, y anota la parada o el ajuste. */
esp_err_t reloj_pone(int64_t hora);

/**
 * Corrige la hora con el desfase de un acuse de la sesión en curso y lo anota.
 *
 * Devuelve ESP_ERR_NOT_ALLOWED, sin tocar el reloj, si supera 120 s de una vez
 * o acumulados en 30 días.
 */
esp_err_t reloj_ajusta(int64_t desfase);

/** Anota un ajuste que se interrumpió antes de quedar en la cadena. */
esp_err_t reloj_recupera(void);

/** Descarta los ajustes de hace más de 30 días y comprueba si cabe uno nuevo. */
bool reloj_admite(ajuste_t ajustes[AJUSTES_GUARDADOS], int64_t ahora, int64_t desfase);
