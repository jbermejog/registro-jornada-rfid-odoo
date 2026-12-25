/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "alimentacion.h"

#include "driver/gpio.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "sdkconfig.h"

#define REBOTE_US 1000000

#if CONFIG_ALIMENTACION_GPIO < 0

esp_err_t alimentacion_inicia(void (*conectada)(void))
{
    return ESP_OK;
}

#else

static void (*avisa)(void);

/** Alterna el nivel que se espera, como el botón, porque el reposo solo admite interrupciones por nivel. */
static void cambia(void *contexto)
{
    static int64_t anterior = -REBOTE_US;
    int64_t ahora = esp_timer_get_time();
    bool hay_tension = gpio_get_level(CONFIG_ALIMENTACION_GPIO) == 1;
    gpio_set_intr_type(CONFIG_ALIMENTACION_GPIO, hay_tension ? GPIO_INTR_LOW_LEVEL : GPIO_INTR_HIGH_LEVEL);
    if (hay_tension && ahora - anterior > REBOTE_US) {
        avisa();
    }
    anterior = ahora;
}

esp_err_t alimentacion_inicia(void (*conectada)(void))
{
    const gpio_config_t entrada = {
        .pin_bit_mask = 1ULL << CONFIG_ALIMENTACION_GPIO,
        .mode = GPIO_MODE_INPUT,
        .intr_type = GPIO_INTR_HIGH_LEVEL,
    };
    avisa = conectada;
    esp_err_t resultado = gpio_config(&entrada);
    if (resultado == ESP_OK) {
        resultado = gpio_wakeup_enable(CONFIG_ALIMENTACION_GPIO, GPIO_INTR_HIGH_LEVEL);
    }
    if (resultado == ESP_OK) {
        resultado = esp_sleep_enable_gpio_wakeup();
    }
    if (resultado == ESP_OK) {
        resultado = gpio_install_isr_service(0);
    }
    if (resultado == ESP_OK || resultado == ESP_ERR_INVALID_STATE) {
        resultado = gpio_isr_handler_add(CONFIG_ALIMENTACION_GPIO, cambia, NULL);
    }
    return resultado;
}

#endif
