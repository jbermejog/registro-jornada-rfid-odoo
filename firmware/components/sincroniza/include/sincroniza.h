/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include "registro.h"

typedef enum {
    SINC_NADA,
    SINC_EN_CURSO,
    SINC_ACEPTADO,
    SINC_CUARENTENA,
    SINC_RETO_CADUCADO,
    SINC_SIN_RED,
    SINC_SIN_SERVIDOR,
    SINC_RECHAZADO,
    SINC_NO_COINCIDE,
    SINC_ACUSE_NO_VALIDO,
    SINC_RELOJ,
    SINC_FALLO,
} sincronizacion_t;

/**
 * Se conecta a la red, envía todo lo pendiente en un lote, verifica el acuse, lo guarda, borra lo
 * que cubre, contrasta la hora con NTP y ajusta el reloj, en ese orden.
 *
 * SINC_SIN_RED indica que la red no aparece, y SINC_SIN_SERVIDOR que aparece pero no se completa la
 * entrega.
 * SINC_RELOJ indica que el lote se entregó, pero la hora exige ajuste manual.
 */
sincronizacion_t sincroniza(void);

/**
 * Decide el desfase que se corrige.
 *
 * Con las dos horas a menos de 5 s usa la de NTP. Devuelve ESP_ERR_INVALID_RESPONSE, sin decidir
 * nada, si no coinciden.
 */
esp_err_t sincroniza_contrasta(int64_t ntp_ms, int64_t odoo_ms, int64_t reloj, int64_t *desfase);

/** Devuelve el nombre del último resultado, o EN_CURSO. */
const char *sincroniza_ultimo(void);
