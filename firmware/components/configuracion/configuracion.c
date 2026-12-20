/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "configuracion.h"

#include "nvs.h"
#include "nvs_flash.h"

static nvs_handle_t almacen_nvs;
static configuracion_t actual;
static uint32_t arranques;

esp_err_t configuracion_escribe(const char *nombre, const void *datos, size_t longitud)
{
    esp_err_t resultado = nvs_set_blob(almacen_nvs, nombre, datos, longitud);
    return resultado == ESP_OK ? nvs_commit(almacen_nvs) : resultado;
}

esp_err_t configuracion_lee(const char *nombre, void *datos, size_t longitud)
{
    size_t leidos = longitud;
    esp_err_t resultado = nvs_get_blob(almacen_nvs, nombre, datos, &leidos);
    if (resultado == ESP_ERR_NVS_NOT_FOUND) {
        return ESP_ERR_NOT_FOUND;
    }
    return resultado == ESP_OK && leidos != longitud ? ESP_ERR_INVALID_SIZE : resultado;
}

esp_err_t configuracion_inicia(void)
{
    esp_err_t resultado = nvs_flash_init();
    if (resultado == ESP_OK) {
        resultado = nvs_open("jornada", NVS_READWRITE, &almacen_nvs);
    }
    if (resultado != ESP_OK) {
        return resultado;
    }
    resultado = configuracion_lee("alta", &actual, sizeof actual);
    if (resultado != ESP_OK && resultado != ESP_ERR_NOT_FOUND) {
        return resultado;
    }
    resultado = configuracion_lee("arranques", &arranques, sizeof arranques);
    if (resultado != ESP_OK && resultado != ESP_ERR_NOT_FOUND) {
        return resultado;
    }
    arranques++;
    return configuracion_escribe("arranques", &arranques, sizeof arranques);
}

const configuracion_t *configuracion(void)
{
    return &actual;
}

esp_err_t configuracion_guarda(const configuracion_t *nueva)
{
    esp_err_t resultado = configuracion_escribe("alta", nueva, sizeof *nueva);
    if (resultado == ESP_OK) {
        actual = *nueva;
    }
    return resultado;
}

bool configuracion_completa(void)
{
    return cripto_hay_clave(CLAVE_DISPOSITIVO) && cripto_hay_clave(CLAVE_SERVIDOR)
        && cripto_hay_clave(CLAVE_SEUDONIMO) && cripto_hay_clave(CLAVE_TARJETA)
        && actual.ca_bytes > 0 && actual.url[0] != '\0' && actual.red[0] != '\0';
}

uint32_t configuracion_arranques(void)
{
    return arranques;
}
