/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "red.h"

#include <string.h>

#include "esp_event.h"
#include "esp_netif.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "sdkconfig.h"

#define CON_DIRECCION BIT0
#define SIN_RED BIT1
#define ENCENDIDA BIT2
#define AUSENTE BIT3

static EventGroupHandle_t sucesos;

static void con_direccion(void *contexto, esp_event_base_t base, int32_t suceso, void *datos)
{
    xEventGroupSetBits(sucesos, CON_DIRECCION);
}

static esp_err_t prepara(void)
{
    sucesos = xEventGroupCreate();
    if (sucesos == NULL) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t resultado = esp_netif_init();
    return resultado == ESP_OK ? esp_event_loop_create_default() : resultado;
}

static esp_err_t espera(int espera_ms)
{
    EventBits_t bits = xEventGroupWaitBits(
        sucesos, CON_DIRECCION | SIN_RED, pdFALSE, pdFALSE, pdMS_TO_TICKS(espera_ms));
    return bits & CON_DIRECCION ? ESP_OK : ESP_ERR_NOT_FOUND;
}

#if CONFIG_RED_EMULADA

#include "esp_eth.h"
#include "esp_eth_mac_openeth.h"

esp_err_t red_inicia(void)
{
    const esp_netif_config_t configuracion = ESP_NETIF_DEFAULT_ETH();
    const eth_mac_config_t mac = ETH_MAC_DEFAULT_CONFIG();
    esp_eth_handle_t tarjeta;
    eth_phy_config_t fisica = ETH_PHY_DEFAULT_CONFIG();
    esp_err_t resultado = prepara();
    if (resultado != ESP_OK) {
        return resultado;
    }
    fisica.autonego_timeout_ms = 100;
    const esp_eth_config_t ethernet = ETH_DEFAULT_CONFIG(
        esp_eth_mac_new_openeth(&mac), esp_eth_phy_new_generic(&fisica));
    esp_netif_t *interfaz = esp_netif_new(&configuracion);
    resultado = esp_eth_driver_install(&ethernet, &tarjeta);
    if (resultado == ESP_OK) {
        resultado = esp_netif_attach(interfaz, esp_eth_new_netif_glue(tarjeta));
    }
    if (resultado == ESP_OK) {
        resultado = esp_event_handler_register(IP_EVENT, IP_EVENT_ETH_GOT_IP, con_direccion, NULL);
    }
    return resultado == ESP_OK ? esp_eth_start(tarjeta) : resultado;
}

esp_err_t red_conecta(const char *nombre, const char *clave, int espera_ms)
{
    return espera(espera_ms);
}

/** El controlador emulado no admite parar y volver a arrancar. */
void red_desconecta(void)
{
}

#else

#include "esp_wifi.h"

#define INTENTOS 3
/* Las balizas salen cada 102,4 ms, así que en cada canal caben dos. */
#define ESCUCHA_MS 240
#define PUNTOS_MAXIMO 10

static void encendida(void *contexto, esp_event_base_t base, int32_t suceso, void *datos)
{
    xEventGroupSetBits(sucesos, ENCENDIDA);
}

static void sin_red(void *contexto, esp_event_base_t base, int32_t suceso, void *datos)
{
    const wifi_event_sta_disconnected_t *corte = datos;
    xEventGroupSetBits(sucesos, corte->reason == WIFI_REASON_NO_AP_FOUND ? SIN_RED | AUSENTE : SIN_RED);
}

esp_err_t red_inicia(void)
{
    const wifi_init_config_t configuracion = WIFI_INIT_CONFIG_DEFAULT();
    esp_err_t resultado = prepara();
    if (resultado != ESP_OK) {
        return resultado;
    }
    esp_netif_create_default_wifi_sta();
    resultado = esp_wifi_init(&configuracion);
    if (resultado == ESP_OK) {
        resultado = esp_wifi_set_storage(WIFI_STORAGE_RAM);
    }
    if (resultado == ESP_OK) {
        resultado = esp_wifi_set_mode(WIFI_MODE_STA);
    }
    if (resultado == ESP_OK) {
        resultado = esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, con_direccion, NULL);
    }
    if (resultado == ESP_OK) {
        resultado = esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_START, encendida, NULL);
    }
    return resultado == ESP_OK
        ? esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, sin_red, NULL) : resultado;
}

/**
 * Escucha las balizas de todos los canales y elige el punto de acceso con más señal.
 *
 * La búsqueda es pasiva para no difundir el nombre de la red ni la MAC fuera de la empresa. A
 * cambio, no encuentra una red con el nombre oculto.
 */
static esp_err_t busca(const char *nombre, wifi_sta_config_t *destino)
{
    static wifi_ap_record_t puntos[PUNTOS_MAXIMO];
    const wifi_scan_config_t escucha = {
        .ssid = (uint8_t *)nombre, .scan_type = WIFI_SCAN_TYPE_PASSIVE, .scan_time.passive = ESCUCHA_MS};
    uint16_t numero = PUNTOS_MAXIMO;
    esp_err_t resultado = esp_wifi_scan_start(&escucha, true);
    if (resultado == ESP_OK) {
        resultado = esp_wifi_scan_get_ap_records(&numero, puntos);
    }
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (numero == 0) {
        return ESP_ERR_NOT_FOUND;
    }
    const wifi_ap_record_t *mejor = puntos;
    for (int i = 1; i < numero; i++) {
        mejor = puntos[i].rssi > mejor->rssi ? &puntos[i] : mejor;
    }
    destino->channel = mejor->primary;
    destino->bssid_set = true;
    memcpy(destino->bssid, mejor->bssid, sizeof destino->bssid);
    return ESP_OK;
}

esp_err_t red_conecta(const char *nombre, const char *clave, int espera_ms)
{
    wifi_config_t configuracion = {.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK};
    strlcpy((char *)configuracion.sta.ssid, nombre, sizeof configuracion.sta.ssid);
    strlcpy((char *)configuracion.sta.password, clave, sizeof configuracion.sta.password);
    xEventGroupClearBits(sucesos, ENCENDIDA | CON_DIRECCION);
    esp_err_t resultado = esp_wifi_start();
    if (resultado != ESP_OK) {
        return resultado;
    }
    xEventGroupWaitBits(sucesos, ENCENDIDA, pdFALSE, pdFALSE, pdMS_TO_TICKS(espera_ms));
    resultado = busca(nombre, &configuracion.sta);
    if (resultado == ESP_OK) {
        resultado = esp_wifi_set_config(WIFI_IF_STA, &configuracion);
    }
    if (resultado != ESP_OK) {
        return resultado;
    }
    for (int i = 0; i < INTENTOS; i++) {
        xEventGroupClearBits(sucesos, SIN_RED | AUSENTE);
        resultado = esp_wifi_connect();
        if (resultado == ESP_OK) {
            resultado = espera(espera_ms);
        }
        if (resultado == ESP_OK || xEventGroupGetBits(sucesos) & AUSENTE) {
            return resultado;
        }
    }
    return ESP_ERR_TIMEOUT;
}

void red_desconecta(void)
{
    esp_wifi_disconnect();
    esp_wifi_stop();
}

#endif
