/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "registro.h"

#include <string.h>

void registro_escribe_entero(uint8_t *salida, uint64_t valor, size_t bytes)
{
    while (bytes-- > 0) {
        salida[bytes] = valor & 0xFF;
        valor >>= 8;
    }
}

uint64_t registro_lee_entero(const uint8_t *entrada, size_t bytes)
{
    uint64_t valor = 0;
    for (size_t i = 0; i < bytes; i++) {
        valor = valor << 8 | entrada[i];
    }
    return valor;
}

static uint8_t *pon_entero(uint8_t *salida, uint64_t valor, size_t bytes)
{
    registro_escribe_entero(salida, valor, bytes);
    return salida + bytes;
}

static uint8_t *pon(uint8_t *salida, const void *datos, size_t bytes)
{
    memcpy(salida, datos, bytes);
    return salida + bytes;
}

static uint64_t toma_entero(const uint8_t **entrada, size_t bytes)
{
    uint64_t valor = registro_lee_entero(*entrada, bytes);
    *entrada += bytes;
    return valor;
}

static void toma(const uint8_t **entrada, void *datos, size_t bytes)
{
    memcpy(datos, *entrada, bytes);
    *entrada += bytes;
}

void registro_forma(const registro_t *registro, uint8_t salida[REGISTRO_BYTES])
{
    salida = pon_entero(salida, VERSION_PROTOCOLO, 1);
    salida = pon_entero(salida, registro->clase, 1);
    salida = pon(salida, registro->dispositivo, IDENTIFICADOR_BYTES);
    salida = pon_entero(salida, registro->secuencia, 8);
    salida = pon_entero(salida, registro->hora, 8);
    salida = pon(salida, registro->tarjeta, HASH_BYTES);
    pon_entero(salida, registro->tipo, 1);
}

esp_err_t registro_hash_inicial(const uint8_t dispositivo[IDENTIFICADOR_BYTES],
                                const uint8_t publica[CLAVE_PUBLICA_BYTES], uint8_t hash[HASH_BYTES])
{
    const parte_t partes[] = {
        {"GEN1", 4}, {dispositivo, IDENTIFICADOR_BYTES}, {publica, CLAVE_PUBLICA_BYTES}};
    return cripto_sha256(partes, 3, hash);
}

esp_err_t registro_encadena(const uint8_t previo[HASH_BYTES], const uint8_t registro[REGISTRO_BYTES],
                            uint8_t hash[HASH_BYTES])
{
    const parte_t partes[] = {{"REG1", 4}, {previo, HASH_BYTES}, {registro, REGISTRO_BYTES}};
    return cripto_sha256(partes, 3, hash);
}

void registro_forma_cierre(const cierre_t *cierre, uint8_t salida[CIERRE_BYTES])
{
    salida = pon(salida, "LOTE", 4);
    salida = pon_entero(salida, VERSION_PROTOCOLO, 1);
    salida = pon_entero(salida, CONJUNTO_FIRMAS, 1);
    salida = pon(salida, cierre->dispositivo, IDENTIFICADOR_BYTES);
    salida = pon_entero(salida, cierre->primera, 8);
    salida = pon_entero(salida, cierre->ultima, 8);
    salida = pon_entero(salida, cierre->ultima - cierre->primera + 1, 4);
    salida = pon(salida, cierre->hash_previo, HASH_BYTES);
    salida = pon(salida, cierre->hash_final, HASH_BYTES);
    salida = pon_entero(salida, cierre->hora, 8);
    salida = pon_entero(salida, cierre->arranques, 4);
    salida = pon_entero(salida, cierre->secuencia_acuse, 8);
    salida = pon(salida, cierre->hash_acuse, HASH_BYTES);
    pon(salida, cierre->reto, RETO_BYTES);
}

esp_err_t registro_lee_acuse(const uint8_t entrada[ACUSE_BYTES], acuse_t *acuse)
{
    const uint8_t cabecera[] = {'A', 'C', 'U', 'S', VERSION_PROTOCOLO, CONJUNTO_FIRMAS};
    if (memcmp(entrada, cabecera, sizeof cabecera) != 0) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    entrada += sizeof cabecera;
    toma(&entrada, acuse->dispositivo, IDENTIFICADOR_BYTES);
    acuse->primera = toma_entero(&entrada, 8);
    acuse->ultima = toma_entero(&entrada, 8);
    acuse->numero = toma_entero(&entrada, 4);
    toma(&entrada, acuse->hash_final, HASH_BYTES);
    acuse->estado = toma_entero(&entrada, 1);
    acuse->hora = toma_entero(&entrada, 8);
    acuse->desfase = toma_entero(&entrada, 8);
    toma(&entrada, acuse->reto, RETO_BYTES);
    bool admitido = acuse->estado == ACUSE_ACEPTADO || acuse->estado == ACUSE_CUARENTENA;
    return admitido ? ESP_OK : ESP_ERR_INVALID_RESPONSE;
}
