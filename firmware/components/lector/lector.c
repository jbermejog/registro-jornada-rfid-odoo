/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "lector.h"

#include <stdlib.h>

#include "desfire.h"
#include "pn532.h"
#include "sdkconfig.h"

#define SAK_ISO_DEP 0x20
#define INTENTOS 2
#define ESPERA_MS 300

static pn532_t *pn532;

esp_err_t lector_inicia(void)
{
#if CONFIG_LECTOR_AUSENTE
    return ESP_ERR_NOT_SUPPORTED;
#endif
    pn532_bus_t *bus = pn532_spi_init(SPI2_HOST, CONFIG_LECTOR_SCK, CONFIG_LECTOR_MISO,
                                      CONFIG_LECTOR_MOSI, CONFIG_LECTOR_SS, 0);
    if (bus == NULL) {
        return ESP_FAIL;
    }
    pn532 = pn532_init(bus, GPIO_NUM_NC, CONFIG_LECTOR_RST);
    if (pn532 == NULL) {
        pn532_bus_destroy(bus);
        return ESP_ERR_NOT_FOUND;
    }
    pn532->timeout_ms = ESPERA_MS;
    return pn532_set_passive_activation_retries(pn532, INTENTOS) ? ESP_OK : ESP_FAIL;
}

static esp_err_t envia(void *contexto, const uint8_t *apdu, size_t longitud, uint8_t *respuesta,
                       size_t *recibidos)
{
    return pn532_14443_4_transceive(contexto, apdu, longitud, respuesta, recibidos)
        ? ESP_OK : ESP_ERR_INVALID_RESPONSE;
}

static esp_err_t autentica(const pn532_uid_t *encontrada, const uint8_t aplicacion[3],
                           uint8_t uid[UID_BYTES])
{
    uint8_t aleatorio[16];
    desfire_t tarjeta = {.envia = envia, .contexto = pn532};
    if ((encontrada->sak & SAK_ISO_DEP) == 0 || !pn532_14443_select_by_uid(pn532, encontrada)) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    if (psa_generate_random(aleatorio, sizeof aleatorio) != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    esp_err_t resultado = desfire_selecciona(&tarjeta, aplicacion);
    if (resultado == ESP_OK) {
        resultado = desfire_autentica(&tarjeta, CLAVE_TARJETA, aleatorio);
    }
    return resultado == ESP_OK ? desfire_lee_uid(&tarjeta, uid) : resultado;
}

esp_err_t lector_lee(const uint8_t aplicacion[3], uint8_t uid[UID_BYTES])
{
    pn532_poll_status_t estado;
    if (pn532 == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    pn532_uids_array_t *tarjetas = pn532_14443_get_all_uids_ex(pn532, &estado);
    if (tarjetas == NULL || tarjetas->uids_count == 0) {
        free(tarjetas);
        if (estado == PN532_POLL_NO_TARGET || estado == PN532_POLL_FOUND) {
            return ESP_ERR_NOT_FOUND;
        }
        return pn532_recover(pn532) ? ESP_ERR_NOT_FOUND : ESP_FAIL;
    }
    esp_err_t resultado = tarjetas->uids_count == 1
        ? autentica(&tarjetas->uids[0], aplicacion, uid) : ESP_ERR_INVALID_RESPONSE;
    free(tarjetas);
    pn532_set_rf_off(pn532);
    return resultado;
}
