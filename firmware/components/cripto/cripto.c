/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "cripto.h"

#include <string.h>

/* Determinista (RFC 6979), para que la firma no dependa de la aleatoriedad del chip. */
#define ALGORITMO_ECDSA PSA_ALG_DETERMINISTIC_ECDSA(PSA_ALG_SHA_256)
#define ALGORITMO_HMAC PSA_ALG_HMAC(PSA_ALG_SHA_256)

static esp_err_t error(psa_status_t estado)
{
    switch (estado) {
    case PSA_SUCCESS:
        return ESP_OK;
    case PSA_ERROR_ALREADY_EXISTS:
        return ESP_ERR_INVALID_STATE;
    case PSA_ERROR_INVALID_HANDLE:
    case PSA_ERROR_DOES_NOT_EXIST:
        return ESP_ERR_NOT_FOUND;
    case PSA_ERROR_INVALID_SIGNATURE:
        return ESP_ERR_INVALID_RESPONSE;
    case PSA_ERROR_INVALID_ARGUMENT:
        return ESP_ERR_INVALID_ARG;
    default:
        return ESP_FAIL;
    }
}

esp_err_t cripto_inicia(void)
{
    return error(psa_crypto_init());
}

esp_err_t cripto_sha256(const parte_t *partes, size_t numero, uint8_t hash[HASH_BYTES])
{
    psa_hash_operation_t operacion = PSA_HASH_OPERATION_INIT;
    size_t escritos;
    psa_status_t estado = psa_hash_setup(&operacion, PSA_ALG_SHA_256);
    for (size_t i = 0; estado == PSA_SUCCESS && i < numero; i++) {
        estado = psa_hash_update(&operacion, partes[i].datos, partes[i].longitud);
    }
    if (estado == PSA_SUCCESS) {
        estado = psa_hash_finish(&operacion, hash, HASH_BYTES, &escritos);
    }
    psa_hash_abort(&operacion);
    return error(estado);
}

static psa_key_attributes_t atributos(clave_t clave)
{
    psa_key_attributes_t valores = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_id(&valores, clave);
    psa_set_key_lifetime(&valores, PSA_KEY_LIFETIME_PERSISTENT);
    switch (clave) {
    case CLAVE_DISPOSITIVO:
        psa_set_key_type(&valores, PSA_KEY_TYPE_ECC_KEY_PAIR(PSA_ECC_FAMILY_SECP_R1));
        psa_set_key_bits(&valores, 256);
        psa_set_key_usage_flags(&valores, PSA_KEY_USAGE_SIGN_MESSAGE | PSA_KEY_USAGE_VERIFY_MESSAGE);
        psa_set_key_algorithm(&valores, ALGORITMO_ECDSA);
        break;
    case CLAVE_SERVIDOR:
        psa_set_key_type(&valores, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
        psa_set_key_usage_flags(&valores, PSA_KEY_USAGE_VERIFY_MESSAGE);
        psa_set_key_algorithm(&valores, ALGORITMO_ECDSA);
        break;
    case CLAVE_SEUDONIMO:
        psa_set_key_type(&valores, PSA_KEY_TYPE_HMAC);
        psa_set_key_usage_flags(&valores, PSA_KEY_USAGE_SIGN_MESSAGE);
        psa_set_key_algorithm(&valores, ALGORITMO_HMAC);
        break;
    case CLAVE_TARJETA:
        psa_set_key_type(&valores, PSA_KEY_TYPE_AES);
        psa_set_key_usage_flags(&valores, PSA_KEY_USAGE_ENCRYPT | PSA_KEY_USAGE_DECRYPT);
        psa_set_key_algorithm(&valores, PSA_ALG_CBC_NO_PADDING);
        break;
    }
    return valores;
}

esp_err_t cripto_genera_clave(void)
{
    psa_key_attributes_t valores = atributos(CLAVE_DISPOSITIVO);
    psa_key_id_t id;
    return error(psa_generate_key(&valores, &id));
}

esp_err_t cripto_guarda_clave(clave_t clave, const uint8_t *datos, size_t longitud)
{
    static const size_t longitudes[] = {
        [CLAVE_SERVIDOR] = CLAVE_PUBLICA_BYTES, [CLAVE_SEUDONIMO] = 32, [CLAVE_TARJETA] = 16};
    if (clave == CLAVE_DISPOSITIVO || longitud != longitudes[clave]) {
        return ESP_ERR_INVALID_ARG;
    }
    psa_key_attributes_t valores = atributos(clave);
    psa_key_id_t id;
    psa_destroy_key(clave);
    return error(psa_import_key(&valores, datos, longitud, &id));
}

bool cripto_hay_clave(clave_t clave)
{
    psa_key_attributes_t valores = PSA_KEY_ATTRIBUTES_INIT;
    bool hay = psa_get_key_attributes(clave, &valores) == PSA_SUCCESS;
    psa_reset_key_attributes(&valores);
    return hay;
}

esp_err_t cripto_borra_claves(void)
{
    for (clave_t clave = CLAVE_DISPOSITIVO; clave <= CLAVE_TARJETA; clave++) {
        psa_status_t estado = cripto_hay_clave(clave) ? psa_destroy_key(clave) : PSA_SUCCESS;
        if (estado != PSA_SUCCESS) {
            return error(estado);
        }
    }
    return ESP_OK;
}

esp_err_t cripto_clave_publica(clave_t clave, uint8_t publica[CLAVE_PUBLICA_BYTES])
{
    size_t escritos;
    return error(psa_export_public_key(clave, publica, CLAVE_PUBLICA_BYTES, &escritos));
}

static esp_err_t cabecera(clave_t clave, uint8_t salida[FIRMAS_BYTES - FIRMA_BYTES])
{
    uint8_t publica[CLAVE_PUBLICA_BYTES], hash[HASH_BYTES];
    esp_err_t resultado = cripto_clave_publica(clave, publica);
    if (resultado == ESP_OK) {
        resultado = cripto_sha256(&(parte_t){publica, sizeof publica}, 1, hash);
    }
    salida[0] = 1;
    salida[1] = 1;
    memcpy(salida + 2, hash, 8);
    salida[10] = 0;
    salida[11] = FIRMA_BYTES;
    return resultado;
}

esp_err_t cripto_firma(const uint8_t *mensaje, size_t longitud, uint8_t firmas[FIRMAS_BYTES])
{
    size_t escritos;
    esp_err_t resultado = cabecera(CLAVE_DISPOSITIVO, firmas);
    if (resultado != ESP_OK) {
        return resultado;
    }
    return error(psa_sign_message(CLAVE_DISPOSITIVO, ALGORITMO_ECDSA, mensaje, longitud,
                                  firmas + FIRMAS_BYTES - FIRMA_BYTES, FIRMA_BYTES, &escritos));
}

esp_err_t cripto_verifica(clave_t clave, const uint8_t *mensaje, size_t longitud,
                          const uint8_t firmas[FIRMAS_BYTES])
{
    uint8_t esperada[FIRMAS_BYTES - FIRMA_BYTES];
    esp_err_t resultado = cabecera(clave, esperada);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (memcmp(esperada, firmas, sizeof esperada) != 0) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    return error(psa_verify_message(clave, ALGORITMO_ECDSA, mensaje, longitud,
                                    firmas + sizeof esperada, FIRMA_BYTES));
}

esp_err_t cripto_seudonimo(const uint8_t uid[UID_BYTES], uint8_t seudonimo[HASH_BYTES])
{
    uint8_t mensaje[5 + UID_BYTES] = "SEUD1";
    size_t escritos;
    memcpy(mensaje + 5, uid, UID_BYTES);
    return error(psa_mac_compute(CLAVE_SEUDONIMO, ALGORITMO_HMAC, mensaje, sizeof mensaje,
                                 seudonimo, HASH_BYTES, &escritos));
}
