/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "cripto.h"

/** Envía una APDU a la tarjeta y recibe la respuesta. */
typedef esp_err_t (*desfire_envia_t)(void *contexto, const uint8_t *apdu, size_t longitud,
                                     uint8_t *respuesta, size_t *recibidos);

typedef struct {
    desfire_envia_t envia;
    void *contexto;
    uint8_t sesion[16];
} desfire_t;

/** Selecciona la aplicación, con su identificador en el orden en que viaja. */
esp_err_t desfire_selecciona(desfire_t *tarjeta, const uint8_t aplicacion[3]);

/**
 * Autentica con AES (orden 0xAA, clave 0) y deriva la clave de sesión.
 *
 * Devuelve ESP_ERR_INVALID_RESPONSE si la tarjeta no conoce la clave.
 */
esp_err_t desfire_autentica(desfire_t *tarjeta, psa_key_id_t clave, const uint8_t aleatorio[16]);

/** Lee el UID real con GetCardUID (0x51), cifrado con la clave de sesión. */
esp_err_t desfire_lee_uid(desfire_t *tarjeta, uint8_t uid[UID_BYTES]);

/**
 * Prepara una tarjeta de fábrica: crea la aplicación, con una sola clave AES, y pone la clave.
 *
 * Si la aplicación ya existe con la clave de fábrica, por un corte anterior, solo cambia la clave.
 * Devuelve ESP_ERR_INVALID_ARG, sin tocar la tarjeta, si la aplicación es 000000 o si la clave
 * nueva no es la guardada en el dispositivo.
 */
esp_err_t desfire_prepara(desfire_t *tarjeta, const uint8_t aplicacion[3], psa_key_id_t guardada,
                          const uint8_t nueva[16], const uint8_t aleatorio[16]);
