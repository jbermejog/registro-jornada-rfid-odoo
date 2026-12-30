/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <stdatomic.h>
#include <stdio.h>

#include "alimentacion.h"
#include "almacen.h"
#include "alta.h"
#include "configuracion.h"
#include "esp_pm.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "interfaz.h"
#include "lector.h"
#include "red.h"
#include "reloj.h"
#include "sdkconfig.h"
#include "sincroniza.h"

#define ESPERA_TARJETA_MS 10000
#define AVISO_MS 3000
#define REPOSO_MS (60 * 60 * 1000)
#define NO_COINCIDE_MAXIMO 3
#define INTERVALO_S (CONFIG_SINCRONIZA_INTERVALO_MIN * 60)
#define REPETICION_S 30
#define LLENO_PORCENTAJE 80

static atomic_bool hay_error;
static TaskHandle_t tarea;

static void avisa(const char *primera, const char *segunda)
{
    interfaz_muestra(primera, segunda, NULL);
    vTaskDelay(pdMS_TO_TICKS(AVISO_MS));
    interfaz_apaga();
}

static void muestra_espera(tipo_t tipo)
{
    char pendientes[32];
    snprintf(pendientes, sizeof pendientes, "PEND %zu", almacen_fichajes_pendientes());
    interfaz_muestra(tipo == TIPO_ENTRADA ? "ENTRADA" : "SALIDA", "TARJETA", hay_error ? "ERROR SINC" : pendientes);
}

static esp_err_t espera_tarjeta(tipo_t *tipo, uint8_t uid[UID_BYTES])
{
    int64_t limite = esp_timer_get_time() + ESPERA_TARJETA_MS * 1000LL;
    *tipo = TIPO_ENTRADA;
    muestra_espera(*tipo);
    esp_err_t resultado = lector_enciende();
    if (resultado != ESP_OK) {
        return resultado;
    }
    resultado = ESP_ERR_NOT_FOUND;
    while (resultado == ESP_ERR_NOT_FOUND && esp_timer_get_time() < limite) {
        if (interfaz_pulsado(100)) {
            *tipo = *tipo == TIPO_ENTRADA ? TIPO_SALIDA : TIPO_ENTRADA;
            muestra_espera(*tipo);
        }
        resultado = lector_lee(configuracion()->aplicacion, uid);
    }
    lector_apaga();
    return resultado;
}

static void ficha(void)
{
    uint8_t uid[UID_BYTES], seudonimo[HASH_BYTES];
    char pendientes[32];
    int64_t hora;
    tipo_t tipo;
    if (reloj_lee(&hora) != ESP_OK) {
        avisa("ERROR", "RELOJ");
        return;
    }
    esp_err_t resultado = espera_tarjeta(&tipo, uid);
    if (resultado == ESP_ERR_NOT_FOUND) {
        interfaz_apaga();
        return;
    }
    if (resultado == ESP_OK) {
        resultado = cripto_seudonimo(uid, seudonimo);
    }
    if (resultado != ESP_OK) {
        avisa("ERROR", "TARJETA");
        return;
    }
    if (reloj_lee(&hora) != ESP_OK) {
        avisa("ERROR", "RELOJ");
        return;
    }
    resultado = almacen_anade(CLASE_FICHAJE, hora, seudonimo, tipo);
    if (resultado != ESP_OK) {
        avisa("ERROR", resultado == ESP_ERR_NO_MEM ? "LLENO" : "MEMORIA");
        return;
    }
    bool lleno = almacen_pendientes() * 100 >= almacen_capacidad() * LLENO_PORCENTAJE;
    snprintf(pendientes, sizeof pendientes, "%s%zu", lleno ? "LLENO " : "PEND ",
             almacen_fichajes_pendientes());
    /* PRUEBA DE CORTE, punto 2 de la Tabla 7. */
    interfaz_muestra("CORTA", "AHORA", NULL);
    vTaskDelay(pdMS_TO_TICKS(8000));

    avisa("CORRECTO", hay_error ? "ERROR SINC" : pendientes);
}

static void tarea_sincroniza(void *contexto)
{
    int no_coincide = 0;
    bool repite = false;
    while (true) {
        bool detenida = false, incompleta = false;
        if (configuracion_completa()) {
            sincronizacion_t resultado = sincroniza();
            no_coincide = resultado == SINC_NO_COINCIDE ? no_coincide + 1 : 0;
            detenida = resultado == SINC_RECHAZADO || no_coincide >= NO_COINCIDE_MAXIMO;
            incompleta = resultado == SINC_SIN_SERVIDOR;
            if (resultado != SINC_NADA && resultado != SINC_SIN_RED && !incompleta) {
                hay_error = resultado == SINC_CUARENTENA || resultado > SINC_SIN_SERVIDOR;
            }
        }
        /* Si la red aparece y la entrega falla, se repite una sola vez antes de volver al intervalo. */
        repite = incompleta && !repite;
        ulTaskNotifyTake(pdTRUE, detenida ? portMAX_DELAY
                                          : pdMS_TO_TICKS((repite ? REPETICION_S : INTERVALO_S) * 1000));
    }
}

static void pide_sincronizar(void)
{
    if (tarea != NULL) {
        xTaskNotifyGive(tarea);
    }
}

/** Al enchufar el cargador se busca la red sin esperar. Si no aparece, no se emite nada. */
static void pide_sincronizar_enchufado(void)
{
    BaseType_t cede = pdFALSE;
    if (tarea != NULL) {
        vTaskNotifyGiveFromISR(tarea, &cede);
        portYIELD_FROM_ISR(cede);
    }
}

static esp_err_t permite_reposo(void)
{
#if CONFIG_PM_ENABLE
    const esp_pm_config_t energia = {
        .max_freq_mhz = CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
        .min_freq_mhz = CONFIG_XTAL_FREQ,
        .light_sleep_enable = true,
    };
    return esp_pm_configure(&energia);
#else
    return ESP_OK;
#endif
}

static esp_err_t recupera(void)
{
    uint8_t publica[CLAVE_PUBLICA_BYTES];
    int64_t hora;
    if (!cripto_hay_clave(CLAVE_DISPOSITIVO)) {
        return ESP_OK;
    }
    esp_err_t resultado = cripto_clave_publica(CLAVE_DISPOSITIVO, publica);
    if (resultado == ESP_OK) {
        resultado = almacen_inicia(configuracion()->dispositivo, publica);
    }
    if (resultado != ESP_OK || reloj_lee(&hora) != ESP_OK) {
        return resultado;
    }
    resultado = reloj_recupera();
    if (resultado == ESP_OK) {
        resultado = almacen_anade(CLASE_INCIDENCIA, hora, NULL, INCIDENCIA_REINICIO);
    }
    return resultado == ESP_ERR_NO_MEM ? ESP_OK : resultado;
}

void app_main(void)
{
    i2c_master_bus_handle_t bus = NULL;
    ESP_ERROR_CHECK(configuracion_inicia());
    ESP_ERROR_CHECK(cripto_inicia());
    bool pantalla = interfaz_inicia(&bus) == ESP_OK;
    bool reloj = bus != NULL && reloj_inicia(bus) == ESP_OK;
    bool lector = lector_inicia() == ESP_OK;
    esp_err_t memoria = recupera();
    ESP_ERROR_CHECK(red_inicia());
    ESP_ERROR_CHECK(alta_inicia(pide_sincronizar));
    ESP_ERROR_CHECK(alimentacion_inicia(pide_sincronizar_enchufado));
    ESP_ERROR_CHECK(permite_reposo());
    printf("pantalla %d reloj %d lector %d memoria %s\n", pantalla, reloj, lector, esp_err_to_name(memoria));
    if (memoria == ESP_OK) {
        xTaskCreate(tarea_sincroniza, "sincroniza", 12288, NULL, 4, &tarea);
    }
    if (memoria != ESP_OK || !reloj || !lector) {
        interfaz_muestra("ERROR", memoria != ESP_OK ? "MEMORIA" : !reloj ? "RELOJ" : "LECTOR", NULL);
        return;
    }
    while (true) {
        if (interfaz_pulsado(REPOSO_MS)) {
            if (configuracion_completa()) {
                ficha();
            } else {
                avisa("ERROR", "SIN ALTA");
            }
        }
    }
}
