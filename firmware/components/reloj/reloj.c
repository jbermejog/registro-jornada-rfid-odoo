/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "reloj.h"

#include <stdlib.h>
#include <string.h>
#include <sys/time.h>

#include "almacen.h"
#include "configuracion.h"
#include "ds3231.h"
#include "sdkconfig.h"
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define VENTANA (30 * 86400LL)
#define NADA 0

#if CONFIG_RELOJ_SIMULADO

static esp_err_t inicia(i2c_master_bus_handle_t bus)
{
    return ESP_OK;
}

static esp_err_t lee(int64_t *hora, bool *parado)
{
    struct timeval ahora;
    gettimeofday(&ahora, NULL);
    *hora = ahora.tv_sec;
    *parado = false;
    return ESP_OK;
}

static esp_err_t escribe(int64_t hora)
{
    const struct timeval nueva = {.tv_sec = hora};
    return settimeofday(&nueva, NULL) == 0 ? ESP_OK : ESP_FAIL;
}

static esp_err_t borra_parada(void)
{
    return ESP_OK;
}

#else

#define inicia ds3231_inicia
#define lee ds3231_lee
#define escribe ds3231_escribe
#define borra_parada ds3231_borra_parada

#endif

esp_err_t reloj_inicia(i2c_master_bus_handle_t bus)
{
    return inicia(bus);
}

esp_err_t reloj_lee(int64_t *hora)
{
    bool parado;
    esp_err_t resultado = lee(hora, &parado);
    if (resultado == ESP_OK && (parado || *hora < HORA_MINIMA)) {
        resultado = ESP_ERR_INVALID_STATE;
    }
    return resultado;
}

static esp_err_t cambia(int64_t hora, uint8_t incidencia)
{
    const uint8_t nada = NADA;
    esp_err_t resultado = configuracion_escribe("anotar", &incidencia, 1);
    if (resultado == ESP_OK) {
        /* PRUEBA DE CORTE, punto 10 de la Tabla 7: marca puesta, hora antigua. */
        printf("CORTA AHORA (punto 10, hora antigua)\n");
        vTaskDelay(pdMS_TO_TICKS(8000));
        resultado = escribe(hora);
    }
    if (resultado == ESP_OK) {
        resultado = borra_parada();
    }
    if (resultado == ESP_OK) {
        /* PRUEBA DE CORTE, punto 10 de la Tabla 7: hora nueva, sin anotar. */
        printf("CORTA AHORA (punto 10, hora nueva)\n");
        vTaskDelay(pdMS_TO_TICKS(8000));
    }
    if (resultado == ESP_OK) {
        resultado = almacen_anade(CLASE_INCIDENCIA, hora, NULL, incidencia);
    }
    return resultado == ESP_OK ? configuracion_escribe("anotar", &nada, 1) : resultado;
}

esp_err_t reloj_recupera(void)
{
    uint8_t incidencia = NADA;
    const uint8_t nada = NADA;
    int64_t hora;
    esp_err_t resultado = configuracion_lee("anotar", &incidencia, 1);
    if (resultado == ESP_ERR_NOT_FOUND || (resultado == ESP_OK && incidencia == NADA)) {
        return ESP_OK;
    }
    if (resultado == ESP_OK) {
        resultado = reloj_lee(&hora);
    }
    if (resultado == ESP_OK) {
        resultado = almacen_anade(CLASE_INCIDENCIA, hora, NULL, incidencia);
    }
    return resultado == ESP_OK ? configuracion_escribe("anotar", &nada, 1) : resultado;
}

esp_err_t reloj_pone(int64_t hora)
{
    int64_t anterior;
    if (hora < HORA_MINIMA) {
        return ESP_ERR_INVALID_ARG;
    }
    esp_err_t resultado = reloj_lee(&anterior);
    if (resultado != ESP_OK && resultado != ESP_ERR_INVALID_STATE) {
        return resultado;
    }
    return cambia(hora, resultado == ESP_OK ? INCIDENCIA_AJUSTE : INCIDENCIA_PARADA);
}

bool reloj_admite(ajuste_t ajustes[AJUSTES_GUARDADOS], int64_t ahora, int64_t desfase)
{
    int64_t suma = 0;
    int guardados = 0;
    if (desfase > AJUSTE_MAXIMO || desfase < -AJUSTE_MAXIMO) {
        return false;
    }
    for (int i = 0; i < AJUSTES_GUARDADOS; i++) {
        if (ajustes[i].segundos != 0 && ajustes[i].hora > ahora - VENTANA) {
            suma += ajustes[i].segundos;
            ajustes[guardados++] = ajustes[i];
        }
    }
    if (guardados == AJUSTES_GUARDADOS || suma + llabs(desfase) > AJUSTE_MAXIMO) {
        return false;
    }
    ajustes[guardados] = (ajuste_t){.hora = ahora, .segundos = llabs(desfase)};
    memset(ajustes + guardados + 1, 0, (AJUSTES_GUARDADOS - guardados - 1) * sizeof *ajustes);
    return true;
}

esp_err_t reloj_ajusta(int64_t desfase)
{
    static ajuste_t ajustes[AJUSTES_GUARDADOS];
    int64_t ahora;
    if (desfase > -AJUSTE_MINIMO && desfase < AJUSTE_MINIMO) {
        return ESP_OK;
    }
    esp_err_t resultado = reloj_lee(&ahora);
    if (resultado != ESP_OK) {
        return resultado;
    }
    memset(ajustes, 0, sizeof ajustes);
    resultado = configuracion_lee("ajustes", ajustes, sizeof ajustes);
    if (resultado != ESP_OK && resultado != ESP_ERR_NOT_FOUND) {
        return resultado;
    }
    if (!reloj_admite(ajustes, ahora, desfase)) {
        return ESP_ERR_NOT_ALLOWED;
    }
    resultado = configuracion_escribe("ajustes", ajustes, sizeof ajustes);
    return resultado == ESP_OK ? cambia(ahora + desfase, INCIDENCIA_AJUSTE) : resultado;
}
