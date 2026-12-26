/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "registro.h"

/** Posición en la cadena. */
typedef struct {
    uint64_t secuencia;
    uint8_t hash[HASH_BYTES];
} posicion_t;

/**
 * Recupera el estado tras un arranque. Descarta el registro a medio escribir,
 * aplica el último acuse y borra lo que cubre.
 *
 * Devuelve ESP_ERR_INVALID_CRC si falta un registro o la cadena no enlaza.
 */
esp_err_t almacen_inicia(const uint8_t dispositivo[IDENTIFICADOR_BYTES],
                         const uint8_t publica[CLAVE_PUBLICA_BYTES]);

/**
 * Encadena un registro, lo escribe y lo relee. Con ESP_OK ya es duradero.
 *
 * Devuelve ESP_ERR_NO_MEM si no queda espacio.
 */
esp_err_t almacen_anade(clase_t clase, int64_t hora, const uint8_t *tarjeta, uint8_t tipo);

/** Cuenta los registros sin acusar. */
size_t almacen_pendientes(void);

/** Cuenta los fichajes sin acusar, sin las incidencias técnicas. */
size_t almacen_fichajes_pendientes(void);

/** Devuelve el número máximo de registros pendientes. */
size_t almacen_capacidad(void);

/** Devuelve la última posición acusada, o h(0). */
posicion_t almacen_base(void);

/** Lee un registro pendiente y su hash. */
esp_err_t almacen_lee(uint64_t secuencia, uint8_t registro[REGISTRO_BYTES], uint8_t hash[HASH_BYTES]);

/** Guarda un acuse ya verificado, con sus firmas, y borra lo que cubre. */
esp_err_t almacen_guarda_acuse(const uint8_t acuse[ACUSE_FIRMADO_BYTES]);

/** Devuelve el último acuse guardado con sus firmas, o NULL. */
const uint8_t *almacen_ultimo_acuse(void);

/** Borra todo. Solo para repetir el alta. */
esp_err_t almacen_borra(void);
