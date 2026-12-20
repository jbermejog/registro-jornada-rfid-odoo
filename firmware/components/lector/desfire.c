/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "desfire.h"

#include <string.h>

#include "esp_rom_crc.h"

#define BLOQUE 16
#define RESPUESTA_MAXIMA 34
#define ESTADO_CORRECTO 0x00
#define ESTADO_CONTINUA 0xAF

static esp_err_t ordena(desfire_t *tarjeta, uint8_t orden, const uint8_t *datos, size_t longitud,
                        uint8_t estado, uint8_t *respuesta, size_t esperados)
{
    uint8_t apdu[6 + 2 * BLOQUE] = {0x90, orden}, recibida[RESPUESTA_MAXIMA];
    size_t bytes = 4, recibidos = sizeof recibida;
    if (longitud > 0) {
        apdu[bytes++] = longitud;
        memcpy(apdu + bytes, datos, longitud);
        bytes += longitud;
    }
    apdu[bytes++] = 0;
    esp_err_t resultado = tarjeta->envia(tarjeta->contexto, apdu, bytes, recibida, &recibidos);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (recibidos != esperados + 2 || recibida[esperados] != 0x91 || recibida[esperados + 1] != estado) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    if (esperados > 0) {
        memcpy(respuesta, recibida, esperados);
    }
    return ESP_OK;
}

static psa_status_t cbc(psa_key_id_t clave, bool cifra, uint8_t vector[BLOQUE], const uint8_t *entrada,
                        size_t longitud, uint8_t *salida)
{
    psa_cipher_operation_t operacion = PSA_CIPHER_OPERATION_INIT;
    uint8_t siguiente[BLOQUE];
    size_t escritos = 0, finales = 0;
    if (!cifra) {
        memcpy(siguiente, entrada + longitud - BLOQUE, BLOQUE);
    }
    psa_status_t estado = cifra ? psa_cipher_encrypt_setup(&operacion, clave, PSA_ALG_CBC_NO_PADDING)
                                : psa_cipher_decrypt_setup(&operacion, clave, PSA_ALG_CBC_NO_PADDING);
    if (estado == PSA_SUCCESS) {
        estado = psa_cipher_set_iv(&operacion, vector, BLOQUE);
    }
    if (estado == PSA_SUCCESS) {
        estado = psa_cipher_update(&operacion, entrada, longitud, salida, longitud, &escritos);
    }
    if (estado == PSA_SUCCESS) {
        estado = psa_cipher_finish(&operacion, salida + escritos, longitud - escritos, &finales);
    }
    psa_cipher_abort(&operacion);
    memcpy(vector, cifra ? salida + longitud - BLOQUE : siguiente, BLOQUE);
    return estado;
}

static psa_status_t importa(const uint8_t valor[BLOQUE], psa_algorithm_t algoritmo,
                            psa_key_usage_t uso, psa_key_id_t *clave)
{
    psa_key_attributes_t valores = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&valores, PSA_KEY_TYPE_AES);
    psa_set_key_algorithm(&valores, algoritmo);
    psa_set_key_usage_flags(&valores, uso);
    return psa_import_key(&valores, valor, BLOQUE, clave);
}

static void rota(const uint8_t entrada[BLOQUE], uint8_t salida[BLOQUE])
{
    memcpy(salida, entrada + 1, BLOQUE - 1);
    salida[BLOQUE - 1] = entrada[0];
}

esp_err_t desfire_selecciona(desfire_t *tarjeta, const uint8_t aplicacion[3])
{
    return ordena(tarjeta, 0x5A, aplicacion, 3, ESTADO_CORRECTO, NULL, 0);
}

esp_err_t desfire_autentica(desfire_t *tarjeta, psa_key_id_t clave, const uint8_t aleatorio[16])
{
    uint8_t vector[BLOQUE] = {0}, cifrado[2 * BLOQUE], propio[2 * BLOQUE], ajeno[BLOQUE], rotado[BLOQUE];
    const uint8_t numero = 0;
    esp_err_t resultado = ordena(tarjeta, 0xAA, &numero, 1, ESTADO_CONTINUA, cifrado, BLOQUE);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (cbc(clave, false, vector, cifrado, BLOQUE, ajeno) != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    memcpy(propio, aleatorio, BLOQUE);
    rota(ajeno, propio + BLOQUE);
    if (cbc(clave, true, vector, propio, sizeof propio, cifrado) != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    resultado = ordena(tarjeta, 0xAF, cifrado, sizeof cifrado, ESTADO_CORRECTO, cifrado, BLOQUE);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (cbc(clave, false, vector, cifrado, BLOQUE, propio) != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    rota(aleatorio, rotado);
    if (memcmp(propio, rotado, BLOQUE) != 0) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    memcpy(tarjeta->sesion, aleatorio, 4);
    memcpy(tarjeta->sesion + 4, ajeno, 4);
    memcpy(tarjeta->sesion + 8, aleatorio + 12, 4);
    memcpy(tarjeta->sesion + 12, ajeno + 12, 4);
    return ESP_OK;
}

esp_err_t desfire_lee_uid(desfire_t *tarjeta, uint8_t uid[UID_BYTES])
{
    const uint8_t orden = 0x51, ceros[BLOQUE - UID_BYTES - 4] = {0};
    uint8_t vector[BLOQUE], cifrado[BLOQUE], claro[BLOQUE], comprobado[UID_BYTES + 1] = {0};
    psa_key_id_t clave_cmac = 0, clave_cbc = 0;
    size_t escritos;
    esp_err_t resultado = ordena(tarjeta, orden, NULL, 0, ESTADO_CORRECTO, cifrado, BLOQUE);
    if (resultado != ESP_OK) {
        return resultado;
    }
    psa_status_t estado = importa(tarjeta->sesion, PSA_ALG_CMAC, PSA_KEY_USAGE_SIGN_MESSAGE, &clave_cmac);
    if (estado == PSA_SUCCESS) {
        estado = psa_mac_compute(clave_cmac, PSA_ALG_CMAC, &orden, 1, vector, BLOQUE, &escritos);
    }
    if (estado == PSA_SUCCESS) {
        estado = importa(tarjeta->sesion, PSA_ALG_CBC_NO_PADDING, PSA_KEY_USAGE_DECRYPT, &clave_cbc);
    }
    if (estado == PSA_SUCCESS) {
        estado = cbc(clave_cbc, false, vector, cifrado, BLOQUE, claro);
    }
    psa_destroy_key(clave_cmac);
    psa_destroy_key(clave_cbc);
    if (estado != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    memcpy(comprobado, claro, UID_BYTES);
    uint32_t crc = ~esp_rom_crc32_le(0, comprobado, sizeof comprobado), recibido;
    memcpy(&recibido, claro + UID_BYTES, sizeof recibido);
    if (crc != recibido || memcmp(claro + UID_BYTES + 4, ceros, sizeof ceros) != 0) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    memcpy(uid, claro, UID_BYTES);
    return ESP_OK;
}
