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
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "pn532.h"
#include "sdkconfig.h"

#define SAK_ISO_DEP 0x20
#define INTENTOS 2
#define ESPERA_MS 300
#define ORDEN_REPOSO 0x16
#define DESPIERTA_POR_SPI 0x20

static pn532_t *pn532;
static SemaphoreHandle_t turno;

static bool despierta(void)
{
    return pn532_recover(pn532) && pn532_set_passive_activation_retries(pn532, INTENTOS);
}

/** Corta el campo y pasa el PN532 a bajo consumo (UM0701-02, apartado 7.2.11). */
static bool duerme(void)
{
    const uint8_t fuente = DESPIERTA_POR_SPI;
    uint8_t estado;
    size_t recibidos = sizeof estado;
    return pn532_set_rf_off(pn532)
        && pn532_execute_command(pn532, ORDEN_REPOSO, &fuente, 1, &estado, &recibidos, ESPERA_MS)
        && recibidos == sizeof estado && estado == 0;
}

/** Mantiene el nivel de una salida mientras duerme el ESP32-S3, que por defecto aísla los GPIO. */
static esp_err_t conserva(int pin)
{
    return pin < 0 ? ESP_OK : gpio_sleep_sel_dis(pin);
}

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
    turno = xSemaphoreCreateMutex();
    if (turno == NULL) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t resultado = conserva(CONFIG_LECTOR_SS);
    if (resultado == ESP_OK) {
        resultado = conserva(CONFIG_LECTOR_RST);
    }
    return resultado == ESP_OK && !duerme() ? ESP_FAIL : resultado;
}

esp_err_t lector_enciende(void)
{
    if (pn532 == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    xSemaphoreTake(turno, portMAX_DELAY);
    if (despierta()) {
        return ESP_OK;
    }
    lector_apaga();
    return ESP_FAIL;
}

void lector_apaga(void)
{
    duerme();
    xSemaphoreGive(turno);
}

static esp_err_t envia(void *contexto, const uint8_t *apdu, size_t longitud, uint8_t *respuesta,
                       size_t *recibidos)
{
    return pn532_14443_4_transceive(contexto, apdu, longitud, respuesta, recibidos)
        ? ESP_OK : ESP_ERR_INVALID_RESPONSE;
}

static esp_err_t elige(const pn532_uid_t *encontrada, uint8_t aleatorio[16])
{
    if ((encontrada->sak & SAK_ISO_DEP) == 0 || !pn532_14443_select_by_uid(pn532, encontrada)) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    return psa_generate_random(aleatorio, 16) == PSA_SUCCESS ? ESP_OK : ESP_FAIL;
}

static esp_err_t autentica(const pn532_uid_t *encontrada, const uint8_t aplicacion[3],
                           uint8_t uid[UID_BYTES])
{
    uint8_t aleatorio[16];
    desfire_t tarjeta = {.envia = envia, .contexto = pn532};
    esp_err_t resultado = elige(encontrada, aleatorio);
    if (resultado == ESP_OK) {
        resultado = desfire_selecciona(&tarjeta, aplicacion);
    }
    if (resultado == ESP_OK) {
        resultado = desfire_autentica(&tarjeta, CLAVE_TARJETA, aleatorio);
    }
    return resultado == ESP_OK ? desfire_lee_uid(&tarjeta, uid) : resultado;
}

static esp_err_t busca(pn532_uid_t *encontrada)
{
    pn532_poll_status_t estado;
    pn532_uids_array_t *tarjetas = pn532_14443_get_all_uids_ex(pn532, &estado);
    if (tarjetas == NULL) {
        return estado == PN532_POLL_NO_TARGET || despierta() ? ESP_ERR_NOT_FOUND : ESP_FAIL;
    }
    esp_err_t resultado = tarjetas->uids_count == 1 ? ESP_OK : ESP_ERR_INVALID_RESPONSE;
    *encontrada = tarjetas->uids[0];
    free(tarjetas);
    return resultado;
}

esp_err_t lector_lee(const uint8_t aplicacion[3], uint8_t uid[UID_BYTES])
{
    pn532_uid_t encontrada;
    esp_err_t resultado = busca(&encontrada);
    return resultado == ESP_OK ? autentica(&encontrada, aplicacion, uid) : resultado;
}

esp_err_t lector_prepara(const uint8_t aplicacion[3], const uint8_t clave[16], uint8_t uid[UID_BYTES])
{
    uint8_t aleatorio[16];
    pn532_uid_t encontrada;
    desfire_t tarjeta = {.envia = envia, .contexto = pn532};
    esp_err_t resultado = busca(&encontrada);
    if (resultado != ESP_OK || autentica(&encontrada, aplicacion, uid) == ESP_OK) {
        return resultado;
    }
    resultado = elige(&encontrada, aleatorio);
    if (resultado == ESP_OK) {
        resultado = desfire_prepara(&tarjeta, aplicacion, CLAVE_TARJETA, clave, aleatorio);
    }
    return resultado == ESP_OK ? autentica(&encontrada, aplicacion, uid) : resultado;
}
