/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <string.h>
#include <time.h>

#include "almacen.h"
#include "configuracion.h"
#include "ds3231.h"
#include "pruebas.h"
#include "reloj.h"
#include "vectores.h"

static int a_bcd(int valor)
{
    return valor / 10 * 16 + valor % 10;
}

static void test_rf09_fechas_del_ds3231(void)
{
    for (int64_t hora = HORA_MINIMA; hora < 4102444800LL; hora += 86400 * 5 + 3661) {
        uint8_t registros[7];
        int64_t leida;
        struct tm fecha;
        time_t instante = hora;
        gmtime_r(&instante, &fecha);
        const uint8_t esperados[] = {
            a_bcd(fecha.tm_sec), a_bcd(fecha.tm_min), a_bcd(fecha.tm_hour), (fecha.tm_wday + 6) % 7 + 1,
            a_bcd(fecha.tm_mday), a_bcd(fecha.tm_mon + 1), a_bcd(fecha.tm_year - 100)};
        ds3231_desde_hora(hora, registros);
        TEST_ASSERT_EQUAL_MEMORY(esperados, registros, sizeof registros);
        TEST_ASSERT_EQUAL(ESP_OK, ds3231_a_hora(registros, &leida));
        TEST_ASSERT_TRUE(leida == hora);
    }
    const uint8_t imposible[] = {0, 0, 0, 1, 0x30, 0x02, 0x26};
    int64_t hora;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, ds3231_a_hora(imposible, &hora));
}

static void test_rf09_limite_de_ajuste(void)
{
    ajuste_t ajustes[AJUSTES_GUARDADOS] = {0};
    int64_t dia = 86400;
    TEST_ASSERT_FALSE(reloj_admite(ajustes, HORA_MINIMA, 121));
    TEST_ASSERT_FALSE(reloj_admite(ajustes, HORA_MINIMA, -121));
    TEST_ASSERT_TRUE(reloj_admite(ajustes, HORA_MINIMA, -70));
    TEST_ASSERT_FALSE(reloj_admite(ajustes, HORA_MINIMA + dia, 51));
    TEST_ASSERT_TRUE(reloj_admite(ajustes, HORA_MINIMA + dia, 50));
    TEST_ASSERT_FALSE(reloj_admite(ajustes, HORA_MINIMA + 2 * dia, 2));
    TEST_ASSERT_TRUE(reloj_admite(ajustes, HORA_MINIMA + 30 * dia, 70));
    TEST_ASSERT_FALSE(reloj_admite(ajustes, HORA_MINIMA + 30 * dia, 2));
}

static void comprueba_ultima(uint8_t incidencia)
{
    uint8_t registro[REGISTRO_BYTES], hash[HASH_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, almacen_lee(almacen_base().secuencia + almacen_pendientes(), registro, hash));
    TEST_ASSERT_EQUAL(CLASE_INCIDENCIA, registro[1]);
    TEST_ASSERT_EQUAL(incidencia, registro[REGISTRO_BYTES - 1]);
    TEST_ASSERT_EACH_EQUAL_UINT8(0, registro + 34, HASH_BYTES);
}

static void test_rf09_anota_parada_y_ajustes(void)
{
    const uint8_t pendiente = INCIDENCIA_AJUSTE;
    int64_t hora;
    TEST_ASSERT_EQUAL(ESP_OK, almacen_borra());
    TEST_ASSERT_EQUAL(ESP_OK, almacen_inicia(dispositivo_identificador, dispositivo_clave_publica));
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_STATE, reloj_lee(&hora));
    TEST_ASSERT_EQUAL(ESP_OK, reloj_pone(HORA_MINIMA + 1000));
    comprueba_ultima(INCIDENCIA_PARADA);
    TEST_ASSERT_EQUAL(ESP_OK, reloj_ajusta(1));
    TEST_ASSERT_EQUAL(1, almacen_pendientes());
    TEST_ASSERT_EQUAL(ESP_OK, reloj_ajusta(100));
    comprueba_ultima(INCIDENCIA_AJUSTE);
    TEST_ASSERT_EQUAL(ESP_ERR_NOT_ALLOWED, reloj_ajusta(30));
    TEST_ASSERT_EQUAL(ESP_OK, reloj_lee(&hora));
    TEST_ASSERT_INT_WITHIN(3, 1100, hora - HORA_MINIMA);
    TEST_ASSERT_EQUAL(2, almacen_pendientes());
    TEST_ASSERT_EQUAL(ESP_OK, configuracion_escribe("anotar", &pendiente, 1));
    TEST_ASSERT_EQUAL(ESP_OK, reloj_recupera());
    TEST_ASSERT_EQUAL(ESP_OK, reloj_recupera());
    TEST_ASSERT_EQUAL(3, almacen_pendientes());
    comprueba_ultima(INCIDENCIA_AJUSTE);
}

void pruebas_reloj(void)
{
    RUN_TEST(test_rf09_fechas_del_ds3231);
    RUN_TEST(test_rf09_limite_de_ajuste);
    RUN_TEST(test_rf09_anota_parada_y_ajustes);
}
