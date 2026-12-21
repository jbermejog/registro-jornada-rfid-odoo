/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#pragma once

#include <stdint.h>

#define LETRA_ANCHO 5

/** Devuelve las cinco columnas de un carácter, con el bit 0 arriba. */
const uint8_t *letra(char caracter);
