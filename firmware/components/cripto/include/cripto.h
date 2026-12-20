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

#include "esp_err.h"
#include "psa/crypto.h"

#define HASH_BYTES 32
#define CLAVE_PUBLICA_BYTES 65
#define FIRMA_BYTES 64
#define FIRMAS_BYTES (1 + 1 + 8 + 2 + FIRMA_BYTES)
#define UID_BYTES 7

/** Claves persistentes. PSA las guarda en NVS y no permite exportar las secretas. */
typedef enum {
    CLAVE_DISPOSITIVO = 1,
    CLAVE_SERVIDOR = 2,
    CLAVE_SEUDONIMO = 3,
    CLAVE_TARJETA = 4,
} clave_t;

typedef struct {
    const void *datos;
    size_t longitud;
} parte_t;

/** Prepara PSA Crypto. NVS debe estar iniciado. */
esp_err_t cripto_inicia(void);

/** Calcula SHA-256 sobre la concatenación de las partes. */
esp_err_t cripto_sha256(const parte_t *partes, size_t numero, uint8_t hash[HASH_BYTES]);

/** Genera el par ECDSA P-256 del dispositivo. Falla si ya existe. */
esp_err_t cripto_genera_clave(void);

/** Guarda una clave recibida en el alta y sustituye la anterior. */
esp_err_t cripto_guarda_clave(clave_t clave, const uint8_t *datos, size_t longitud);

/** Indica si la clave está guardada. */
bool cripto_hay_clave(clave_t clave);

/** Borra todas las claves. */
esp_err_t cripto_borra_claves(void);

/** Exporta la parte pública de una clave ECDSA como 0x04 || X || Y. */
esp_err_t cripto_clave_publica(clave_t clave, uint8_t publica[CLAVE_PUBLICA_BYTES]);

/** Firma un mensaje y forma la lista de firmas del conjunto 1. */
esp_err_t cripto_firma(const uint8_t *mensaje, size_t longitud, uint8_t firmas[FIRMAS_BYTES]);

/** Verifica una lista de firmas del conjunto 1 con la clave indicada. */
esp_err_t cripto_verifica(clave_t clave, const uint8_t *mensaje, size_t longitud,
                          const uint8_t firmas[FIRMAS_BYTES]);

/** Calcula el seudónimo de una tarjeta. */
esp_err_t cripto_seudonimo(const uint8_t uid[UID_BYTES], uint8_t seudonimo[HASH_BYTES]);
