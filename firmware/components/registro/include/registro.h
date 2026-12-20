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
#include "esp_err.h"

#define VERSION_PROTOCOLO 1
#define CONJUNTO_FIRMAS 1
#define IDENTIFICADOR_BYTES 16
#define RETO_BYTES 32
#define REGISTRO_BYTES 67
#define CIERRE_BYTES 190
#define ACUSE_BYTES 123
#define ACUSE_FIRMADO_BYTES (ACUSE_BYTES + FIRMAS_BYTES)
#define HORA_MINIMA 1767225600LL

typedef enum { CLASE_FICHAJE = 1, CLASE_INCIDENCIA = 2 } clase_t;
typedef enum { TIPO_ENTRADA = 1, TIPO_SALIDA = 2 } tipo_t;
typedef enum { INCIDENCIA_PARADA = 1, INCIDENCIA_AJUSTE = 2, INCIDENCIA_REINICIO = 3 } incidencia_t;
typedef enum { ACUSE_ACEPTADO = 1, ACUSE_CUARENTENA = 2 } estado_acuse_t;

typedef struct {
    uint8_t clase;
    uint8_t dispositivo[IDENTIFICADOR_BYTES];
    uint64_t secuencia;
    int64_t hora;
    uint8_t tarjeta[HASH_BYTES];
    uint8_t tipo;
} registro_t;

typedef struct {
    uint8_t dispositivo[IDENTIFICADOR_BYTES];
    uint64_t primera;
    uint64_t ultima;
    uint8_t hash_previo[HASH_BYTES];
    uint8_t hash_final[HASH_BYTES];
    int64_t hora;
    uint32_t arranques;
    uint64_t secuencia_acuse;
    uint8_t hash_acuse[HASH_BYTES];
    uint8_t reto[RETO_BYTES];
} cierre_t;

typedef struct {
    uint8_t dispositivo[IDENTIFICADOR_BYTES];
    uint64_t primera;
    uint64_t ultima;
    uint32_t numero;
    uint8_t hash_final[HASH_BYTES];
    uint8_t estado;
    int64_t hora;
    int64_t desfase;
    uint8_t reto[RETO_BYTES];
} acuse_t;

/** Escribe un entero con el byte más significativo primero. */
void registro_escribe_entero(uint8_t *salida, uint64_t valor, size_t bytes);

/** Lee un entero con el byte más significativo primero. */
uint64_t registro_lee_entero(const uint8_t *entrada, size_t bytes);

/** Forma los 67 bytes de un registro. */
void registro_forma(const registro_t *registro, uint8_t salida[REGISTRO_BYTES]);

/** Calcula h(0). */
esp_err_t registro_hash_inicial(const uint8_t dispositivo[IDENTIFICADOR_BYTES],
                                const uint8_t publica[CLAVE_PUBLICA_BYTES], uint8_t hash[HASH_BYTES]);

/** Calcula h(i) a partir de h(i-1). */
esp_err_t registro_encadena(const uint8_t previo[HASH_BYTES], const uint8_t registro[REGISTRO_BYTES],
                            uint8_t hash[HASH_BYTES]);

/** Forma los 190 bytes del cierre. */
void registro_forma_cierre(const cierre_t *cierre, uint8_t salida[CIERRE_BYTES]);

/** Lee un acuse y rechaza la marca, la versión, el conjunto o el estado no admitidos. */
esp_err_t registro_lee_acuse(const uint8_t entrada[ACUSE_BYTES], acuse_t *acuse);
