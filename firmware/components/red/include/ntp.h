/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdint.h>

#include "esp_err.h"

#define NTP_BYTES 48
#define NTP_MARCA_BYTES 8

/**
 * Pide la hora a un servidor NTP, una sola vez y con la red ya conectada.
 *
 * Devuelve los milisegundos UTC en el momento de volver. NTP viaja sin autenticar, así que quien
 * llama debe contrastar el resultado con la hora firmada por Odoo.
 */
esp_err_t ntp_hora(const char *servidor, int espera_ms, int64_t *hora_ms);

/**
 * Interpreta una respuesta y compensa el retardo de ida y vuelta (RFC 5905, apartado 8).
 *
 * `origen` es la marca aleatoria que se envió y `transcurrido_us`, lo que tardó la respuesta.
 */
esp_err_t ntp_interpreta(const uint8_t respuesta[NTP_BYTES], const uint8_t origen[NTP_MARCA_BYTES],
                         int64_t transcurrido_us, int64_t *hora_ms);
