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

#include "registro.h"

#define CA_MAXIMO 1024
#define TEXTO_MAXIMO 96

/** Datos del alta que no son claves criptográficas. */
typedef struct {
    uint8_t dispositivo[IDENTIFICADOR_BYTES];
    uint8_t ca[CA_MAXIMO];
    size_t ca_bytes;
    char url[TEXTO_MAXIMO];
    char red[33];
    char clave_red[65];
    uint8_t aplicacion[3];
} configuracion_t;

/** Prepara NVS, carga los datos y cuenta el arranque. */
esp_err_t configuracion_inicia(void);

/** Devuelve los datos cargados. */
const configuracion_t *configuracion(void);

/** Sustituye los datos y los guarda. */
esp_err_t configuracion_guarda(const configuracion_t *nueva);

/** Indica si el alta está completa y se puede fichar. */
bool configuracion_completa(void);

/** Devuelve el contador de arranques. */
uint32_t configuracion_arranques(void);

/** Guarda un valor propio de un componente. */
esp_err_t configuracion_escribe(const char *nombre, const void *datos, size_t longitud);

/** Lee un valor propio de un componente. Falla si no existe o cambia de longitud. */
esp_err_t configuracion_lee(const char *nombre, void *datos, size_t longitud);
