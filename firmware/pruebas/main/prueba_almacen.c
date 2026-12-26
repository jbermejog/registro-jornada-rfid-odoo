/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <string.h>

#include "almacen.h"
#include "esp_partition.h"
#include "pruebas.h"
#include "vectores.h"

#define SECTOR 4096
#define CABECERA 64
#define HUECO 112

static esp_err_t arranca(void)
{
    return almacen_inicia(dispositivo_identificador, dispositivo_clave_publica);
}

static void vacia(void)
{
    TEST_ASSERT_EQUAL(ESP_OK, almacen_borra());
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    TEST_ASSERT_EQUAL(0, almacen_pendientes());
}

static void anade(int numero)
{
    for (int i = 0; i < numero; i++) {
        TEST_ASSERT_EQUAL(ESP_OK, almacen_anade(CLASE_FICHAJE, HORA_MINIMA + i, tarjeta_seudonimo, TIPO_ENTRADA));
    }
}

static const esp_partition_t *particion(int subtipo)
{
    return esp_partition_find_first(ESP_PARTITION_TYPE_DATA, subtipo, NULL);
}

static void forma_acuse(uint64_t ultima, uint8_t firmado[ACUSE_FIRMADO_BYTES])
{
    uint8_t registro[REGISTRO_BYTES];
    memset(firmado, 0, ACUSE_FIRMADO_BYTES);
    memcpy(firmado, lotes_0_acuse, ACUSE_BYTES);
    registro_escribe_entero(firmado + 30, ultima, 8);
    TEST_ASSERT_EQUAL(ESP_OK, almacen_lee(ultima, registro, firmado + 42));
}

static void acusa(uint64_t ultima)
{
    uint8_t firmado[ACUSE_FIRMADO_BYTES];
    forma_acuse(ultima, firmado);
    TEST_ASSERT_EQUAL(ESP_OK, almacen_guarda_acuse(firmado));
}

static void comprueba_cadena(int numero)
{
    uint8_t registro[REGISTRO_BYTES], hash[HASH_BYTES], calculado[HASH_BYTES];
    posicion_t base = almacen_base();
    memcpy(calculado, base.hash, HASH_BYTES);
    TEST_ASSERT_EQUAL(numero, almacen_pendientes());
    for (int i = 1; i <= numero; i++) {
        TEST_ASSERT_EQUAL(ESP_OK, almacen_lee(base.secuencia + i, registro, hash));
        TEST_ASSERT_EQUAL(ESP_OK, registro_encadena(calculado, registro, calculado));
        TEST_ASSERT_EQUAL_MEMORY(calculado, hash, HASH_BYTES);
    }
}

static void test_rf02_conserva_tras_apagar(void)
{
    uint8_t registro[REGISTRO_BYTES], hash[HASH_BYTES];
    vacia();
    TEST_ASSERT_EQUAL(ESP_OK, almacen_anade(CLASE_FICHAJE, 0x6955B93C, tarjeta_seudonimo, TIPO_ENTRADA));
    TEST_ASSERT_EQUAL(ESP_OK, almacen_anade(CLASE_INCIDENCIA, 0x6955B978, NULL, INCIDENCIA_REINICIO));
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    TEST_ASSERT_EQUAL(ESP_OK, almacen_anade(CLASE_FICHAJE, 0x6955B9F0, tarjeta_seudonimo, TIPO_SALIDA));
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    TEST_ASSERT_EQUAL(ESP_OK, almacen_lee(3, registro, hash));
    TEST_ASSERT_EQUAL_MEMORY(registros_2, registro, REGISTRO_BYTES);
    TEST_ASSERT_EQUAL_MEMORY(cadena_3, hash, HASH_BYTES);
}

static void test_rf02_registro_a_medio_escribir(void)
{
    const esp_partition_t *fichajes = particion(0x40);
    uint8_t hueco[HUECO];
    int huecos = 0;
    vacia();
    anade(2);
    TEST_ASSERT_EQUAL(ESP_OK, esp_partition_read(fichajes, CABECERA + HUECO, hueco, HUECO));
    registro_escribe_entero(hueco + 18, 3, 8);
    for (int bytes = 1; bytes < REGISTRO_BYTES + HASH_BYTES + 4; bytes += 9) {
        size_t posicion = CABECERA + (2 + 2 * huecos++) * HUECO;
        TEST_ASSERT_EQUAL(ESP_OK, esp_partition_write(fichajes, posicion, hueco, bytes));
        TEST_ASSERT_EQUAL(ESP_OK, arranca());
        anade(1);
        TEST_ASSERT_EQUAL(ESP_OK, arranca());
        comprueba_cadena(2 + huecos);
    }
}

static void test_rf02_sector_a_medio_abrir(void)
{
    const esp_partition_t *fichajes = particion(0x40);
    const uint8_t parte[] = {'F', 'I', 'C', 'H', 2, 0};
    int huecos = (SECTOR - CABECERA) / HUECO;
    vacia();
    anade(huecos);
    TEST_ASSERT_EQUAL(ESP_OK, esp_partition_write(fichajes, SECTOR, parte, sizeof parte));
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    anade(1);
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    comprueba_cadena(huecos + 1);
}

static void test_rnf04_detecta_registro_perdido(void)
{
    const uint8_t ceros[16] = {0};
    vacia();
    anade(5);
    TEST_ASSERT_EQUAL(ESP_OK, esp_partition_write(particion(0x40), CABECERA + 2 * HUECO, ceros, sizeof ceros));
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_CRC, arranca());
}

static void test_rf05_borra_solo_lo_acusado(void)
{
    uint8_t firmado[ACUSE_FIRMADO_BYTES], registro[REGISTRO_BYTES], hash[HASH_BYTES];
    vacia();
    anade(40);
    forma_acuse(38, firmado);
    TEST_ASSERT_EQUAL(ESP_OK, almacen_guarda_acuse(firmado));
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_ARG, almacen_guarda_acuse(firmado));
    TEST_ASSERT_EQUAL(ESP_ERR_NOT_FOUND, almacen_lee(38, registro, hash));
    comprueba_cadena(2);
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    comprueba_cadena(2);
    TEST_ASSERT_EQUAL_MEMORY(firmado, almacen_ultimo_acuse(), sizeof firmado);
    acusa(40);
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    TEST_ASSERT_EQUAL(0, almacen_pendientes());
    anade(1);
    comprueba_cadena(1);
    TEST_ASSERT_EQUAL_UINT32(40, almacen_base().secuencia);
}

static void comprueba_pendientes(int registros, int fichajes)
{
    TEST_ASSERT_EQUAL(registros, almacen_pendientes());
    TEST_ASSERT_EQUAL(fichajes, almacen_fichajes_pendientes());
}

static void test_rf10_cuenta_solo_fichajes(void)
{
    vacia();
    comprueba_pendientes(0, 0);
    anade(3);
    TEST_ASSERT_EQUAL(ESP_OK, almacen_anade(CLASE_INCIDENCIA, HORA_MINIMA + 3, NULL, INCIDENCIA_REINICIO));
    comprueba_pendientes(4, 3);
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    comprueba_pendientes(4, 3);
    acusa(2);
    comprueba_pendientes(2, 1);
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    comprueba_pendientes(2, 1);
    acusa(4);
    comprueba_pendientes(0, 0);
}

static void test_rf05_acuse_a_medio_escribir(void)
{
    const esp_partition_t *acuses = particion(0x41);
    uint8_t firmado[ACUSE_FIRMADO_BYTES];
    vacia();
    anade(3);
    acusa(1);
    acusa(2);
    memcpy(firmado, almacen_ultimo_acuse(), sizeof firmado);
    TEST_ASSERT_EQUAL(ESP_OK, esp_partition_erase_range(acuses, 0, SECTOR));
    TEST_ASSERT_EQUAL(ESP_OK, esp_partition_write(acuses, 0, "\x03\0\0\0ACUS", 8));
    TEST_ASSERT_EQUAL(ESP_OK, arranca());
    TEST_ASSERT_EQUAL_MEMORY(firmado, almacen_ultimo_acuse(), sizeof firmado);
    comprueba_cadena(1);
}

static void test_rf02_llena_y_da_la_vuelta(void)
{
    vacia();
    for (int vuelta = 0; vuelta < 2; vuelta++) {
        size_t capacidad = almacen_capacidad();
        while (almacen_anade(CLASE_FICHAJE, HORA_MINIMA, tarjeta_seudonimo, TIPO_ENTRADA) == ESP_OK) {
        }
        TEST_ASSERT_EQUAL(capacidad, almacen_pendientes());
        TEST_ASSERT_EQUAL(ESP_ERR_NO_MEM, almacen_anade(CLASE_FICHAJE, HORA_MINIMA, tarjeta_seudonimo, TIPO_ENTRADA));
        TEST_ASSERT_EQUAL(ESP_OK, arranca());
        comprueba_cadena(capacidad);
        acusa(almacen_base().secuencia + capacidad);
        TEST_ASSERT_EQUAL(ESP_OK, arranca());
    }
    TEST_ASSERT_EQUAL(0, almacen_pendientes());
}

/** Devuelve el único sector con datos. */
static int sector_en_uso(void)
{
    const esp_partition_t *fichajes = particion(0x40);
    int encontrado = -1;
    for (int i = 0; i < fichajes->size / SECTOR; i++) {
        uint8_t marca[4];
        TEST_ASSERT_EQUAL(ESP_OK, esp_partition_read(fichajes, i * SECTOR, marca, sizeof marca));
        if (memcmp(marca, "FICH", sizeof marca) == 0) {
            TEST_ASSERT_EQUAL(-1, encontrado);
            encontrado = i;
        }
    }
    return encontrado;
}

static void test_rnf04_reparte_el_desgaste(void)
{
    int sectores = particion(0x40)->size / SECTOR;
    for (int reinicia = 0; reinicia < 2; reinicia++) {
        int usos[16] = {0};
        TEST_ASSERT_EQUAL(16, sectores);
        vacia();
        for (int i = 1; i <= 2 * sectores; i++) {
            anade(1);
            usos[sector_en_uso()]++;
            acusa(i);
            TEST_ASSERT_EQUAL(-1, sector_en_uso());
            if (reinicia) {
                TEST_ASSERT_EQUAL(ESP_OK, arranca());
            }
        }
        for (int i = 0; i < sectores; i++) {
            TEST_ASSERT_EQUAL(2, usos[i]);
        }
    }
}

void pruebas_almacen(void)
{
    RUN_TEST(test_rf02_conserva_tras_apagar);
    RUN_TEST(test_rf02_registro_a_medio_escribir);
    RUN_TEST(test_rf02_sector_a_medio_abrir);
    RUN_TEST(test_rnf04_detecta_registro_perdido);
    RUN_TEST(test_rf05_borra_solo_lo_acusado);
    RUN_TEST(test_rf10_cuenta_solo_fichajes);
    RUN_TEST(test_rf05_acuse_a_medio_escribir);
    RUN_TEST(test_rf02_llena_y_da_la_vuelta);
    RUN_TEST(test_rnf04_reparte_el_desgaste);
}
