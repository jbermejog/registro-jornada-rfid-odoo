/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "interfaz.h"

#include <string.h>

#include "driver/gpio.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_ssd1306.h"
#include "esp_lcd_panel_vendor.h"
#include "esp_lcd_panel_io.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "letra.h"
#include "sdkconfig.h"

#define ANCHO 128
#if CONFIG_INTERFAZ_PANTALLA_BAJA
#define ALTO 32
#define PAGINA_PRIMERA 0
#define PAGINA_SEGUNDA 2
#else
#define ALTO 64
#define PAGINA_PRIMERA 0
#define PAGINA_SEGUNDA 3
#define PAGINA_TERCERA 6
#endif
#define ESCALA 2
#define REBOTE_US 50000

static esp_lcd_panel_handle_t pantalla;
static uint8_t puntos[ANCHO * ALTO / 8];
static SemaphoreHandle_t pulsacion;

/** Alterna el nivel que se espera, porque el reposo solo admite interrupciones por nivel. */
static void cambia_boton(void *contexto)
{
    static int64_t anterior;
    int64_t ahora = esp_timer_get_time();
    bool pulsado = gpio_get_level(CONFIG_INTERFAZ_BOTON) == 0;
    gpio_set_intr_type(CONFIG_INTERFAZ_BOTON, pulsado ? GPIO_INTR_HIGH_LEVEL : GPIO_INTR_LOW_LEVEL);
    if (pulsado && ahora - anterior > REBOTE_US) {
        xSemaphoreGiveFromISR(pulsacion, NULL);
    }
    anterior = ahora;
}

static esp_err_t inicia_boton(void)
{
    const gpio_config_t boton = {
        .pin_bit_mask = 1ULL << CONFIG_INTERFAZ_BOTON,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .intr_type = GPIO_INTR_LOW_LEVEL,
    };
    pulsacion = xSemaphoreCreateBinary();
    if (pulsacion == NULL) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t resultado = gpio_config(&boton);
    if (resultado == ESP_OK) {
        resultado = gpio_wakeup_enable(CONFIG_INTERFAZ_BOTON, GPIO_INTR_LOW_LEVEL);
    }
    if (resultado == ESP_OK) {
        resultado = esp_sleep_enable_gpio_wakeup();
    }
    if (resultado == ESP_OK) {
        resultado = gpio_install_isr_service(0);
    }
    return resultado == ESP_OK ? gpio_isr_handler_add(CONFIG_INTERFAZ_BOTON, cambia_boton, NULL) : resultado;
}

static esp_err_t inicia_pantalla(i2c_master_bus_handle_t bus)
{
    esp_lcd_panel_io_handle_t enlace;
    const esp_lcd_panel_io_i2c_config_t conexion = {
        .dev_addr = CONFIG_INTERFAZ_PANTALLA,
        .scl_speed_hz = 400000,
        .control_phase_bytes = 1,
        .dc_bit_offset = 6,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
    };
    esp_lcd_panel_ssd1306_config_t propia = {.height = ALTO};
    const esp_lcd_panel_dev_config_t configuracion = {
        .bits_per_pixel = 1, .reset_gpio_num = -1, .vendor_config = &propia};
    esp_lcd_panel_handle_t nueva;
    esp_err_t resultado = i2c_master_probe(bus, CONFIG_INTERFAZ_PANTALLA, 100);
    if (resultado == ESP_OK) {
        resultado = esp_lcd_new_panel_io_i2c(bus, &conexion, &enlace);
    }
    if (resultado == ESP_OK) {
        resultado = esp_lcd_new_panel_ssd1306(enlace, &configuracion, &nueva);
    }
    if (resultado == ESP_OK) {
        resultado = esp_lcd_panel_init(nueva);
    }
    if (resultado == ESP_OK) {
        pantalla = nueva;
    }
    return resultado;
}

esp_err_t interfaz_inicia(i2c_master_bus_handle_t *bus)
{
    const i2c_master_bus_config_t configuracion = {
        .i2c_port = -1,
        .sda_io_num = CONFIG_INTERFAZ_SDA,
        .scl_io_num = CONFIG_INTERFAZ_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    esp_err_t resultado = i2c_new_master_bus(&configuracion, bus);
    if (resultado == ESP_OK) {
        resultado = inicia_boton();
    }
    return resultado == ESP_OK ? inicia_pantalla(*bus) : resultado;
}

static void dibuja(const char *texto, int pagina)
{
    int columna = 0;
    for (; *texto != '\0' && columna + LETRA_ANCHO * ESCALA <= ANCHO; texto++) {
        const uint8_t *columnas = letra(*texto);
        for (int i = 0; i < LETRA_ANCHO * ESCALA; i++, columna++) {
            for (int bit = 0; bit < 8 * ESCALA; bit++) {
                if (columnas[i / ESCALA] >> (bit / ESCALA) & 1) {
                    puntos[(pagina + bit / 8) * ANCHO + columna] |= 1 << bit % 8;
                }
            }
        }
        columna += ESCALA;
    }
}

void interfaz_muestra(const char *primera, const char *segunda, const char *tercera)
{
    if (pantalla == NULL) {
        return;
    }
    memset(puntos, 0, sizeof puntos);
    dibuja(primera, PAGINA_PRIMERA);
    dibuja(segunda, PAGINA_SEGUNDA);
#ifdef PAGINA_TERCERA
    if (tercera != NULL) {
        dibuja(tercera, PAGINA_TERCERA);
    }
#endif
    esp_lcd_panel_draw_bitmap(pantalla, 0, 0, ANCHO, ALTO, puntos);
    esp_lcd_panel_disp_on_off(pantalla, true);
}

void interfaz_apaga(void)
{
    if (pantalla != NULL) {
        esp_lcd_panel_disp_on_off(pantalla, false);
    }
}

bool interfaz_pulsado(int espera_ms)
{
    return xSemaphoreTake(pulsacion, pdMS_TO_TICKS(espera_ms)) == pdTRUE;
}
