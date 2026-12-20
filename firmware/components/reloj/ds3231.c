/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "ds3231.h"

#define DIRECCION 0x68
#define REGISTRO_ESTADO 0x0F
#define PARADO 0x80
#define ESPERA_MS 100
#define DIA 86400
#define DIAS_HASTA_2000 10957

static i2c_master_dev_handle_t equipo;

static int desde_bcd(uint8_t valor)
{
    return (valor >> 4) * 10 + (valor & 0x0F);
}

static uint8_t a_bcd(int valor)
{
    return valor / 10 << 4 | valor % 10;
}

static int dias_del_mes(int mes, int ano)
{
    static const uint8_t dias[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return dias[mes] + (mes == 1 && ano % 4 == 0);
}

esp_err_t ds3231_a_hora(const uint8_t registros[7], int64_t *hora)
{
    int segundo = desde_bcd(registros[0] & 0x7F), minuto = desde_bcd(registros[1] & 0x7F);
    int horas = desde_bcd(registros[2] & 0x3F), dia = desde_bcd(registros[4] & 0x3F);
    int mes = desde_bcd(registros[5] & 0x1F) - 1, ano = desde_bcd(registros[6]);
    if (registros[2] & 0x40 || segundo > 59 || minuto > 59 || horas > 23 || mes < 0 || mes > 11
        || ano > 99 || dia < 1 || dia > dias_del_mes(mes, ano)) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    int dias = DIAS_HASTA_2000 + ano * 365 + (ano + 3) / 4 + dia - 1;
    for (int i = 0; i < mes; i++) {
        dias += dias_del_mes(i, ano);
    }
    *hora = (int64_t)dias * DIA + horas * 3600 + minuto * 60 + segundo;
    return ESP_OK;
}

void ds3231_desde_hora(int64_t hora, uint8_t registros[7])
{
    int dias = hora / DIA, resto = hora % DIA;
    registros[0] = a_bcd(resto % 60);
    registros[1] = a_bcd(resto / 60 % 60);
    registros[2] = a_bcd(resto / 3600);
    registros[3] = (dias + 3) % 7 + 1;
    dias -= DIAS_HASTA_2000;
    int ano = 0, mes = 0;
    while (dias >= 365 + (ano % 4 == 0)) {
        dias -= 365 + (ano++ % 4 == 0);
    }
    while (dias >= dias_del_mes(mes, ano)) {
        dias -= dias_del_mes(mes++, ano);
    }
    registros[4] = a_bcd(dias + 1);
    registros[5] = a_bcd(mes + 1);
    registros[6] = a_bcd(ano);
}

esp_err_t ds3231_inicia(i2c_master_bus_handle_t bus)
{
    const i2c_device_config_t configuracion = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = DIRECCION, .scl_speed_hz = 400000};
    esp_err_t resultado = i2c_master_probe(bus, DIRECCION, ESPERA_MS);
    return resultado == ESP_OK ? i2c_master_bus_add_device(bus, &configuracion, &equipo) : resultado;
}

static esp_err_t lee(uint8_t registro, uint8_t *datos, size_t longitud)
{
    if (equipo == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    return i2c_master_transmit_receive(equipo, &registro, 1, datos, longitud, ESPERA_MS);
}

esp_err_t ds3231_lee(int64_t *hora, bool *parado)
{
    uint8_t registros[7], estado;
    esp_err_t resultado = lee(REGISTRO_ESTADO, &estado, 1);
    if (resultado == ESP_OK) {
        resultado = lee(0, registros, sizeof registros);
    }
    if (resultado != ESP_OK) {
        return resultado;
    }
    *parado = estado & PARADO || ds3231_a_hora(registros, hora) != ESP_OK;
    return ESP_OK;
}

esp_err_t ds3231_escribe(int64_t hora)
{
    uint8_t mensaje[8] = {0};
    if (equipo == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    ds3231_desde_hora(hora, mensaje + 1);
    return i2c_master_transmit(equipo, mensaje, sizeof mensaje, ESPERA_MS);
}

esp_err_t ds3231_borra_parada(void)
{
    uint8_t estado;
    esp_err_t resultado = lee(REGISTRO_ESTADO, &estado, 1);
    if (resultado != ESP_OK) {
        return resultado;
    }
    const uint8_t mensaje[] = {REGISTRO_ESTADO, estado & ~PARADO};
    return i2c_master_transmit(equipo, mensaje, sizeof mensaje, ESPERA_MS);
}
