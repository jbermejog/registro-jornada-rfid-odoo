/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "almacen.h"

#include <string.h>

#include "esp_partition.h"
#include "esp_rom_crc.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#define SECTOR 4096
#define CABECERA 64
#define HUECO 112
#define HUECOS ((SECTOR - CABECERA) / HUECO)
#define SECTORES_MAXIMO 256

typedef struct __attribute__((packed)) {
    uint8_t marca[4];
    uint32_t orden;
    uint32_t crc;
    uint8_t relleno[CABECERA - 12];
} cabecera_t;

typedef struct __attribute__((packed)) {
    uint8_t registro[REGISTRO_BYTES];
    uint8_t hash[HASH_BYTES];
    uint32_t crc;
    uint8_t relleno[HUECO - REGISTRO_BYTES - HASH_BYTES - 4];
} hueco_t;

typedef struct __attribute__((packed)) {
    uint32_t orden;
    uint8_t acuse[ACUSE_FIRMADO_BYTES];
    uint32_t crc;
    uint8_t relleno[224 - ACUSE_FIRMADO_BYTES - 8];
} copia_t;

typedef struct {
    uint32_t orden;
    uint64_t maxima;
    uint8_t usados;
} sector_t;

_Static_assert(sizeof(cabecera_t) == CABECERA, "cabecera");
_Static_assert(sizeof(hueco_t) == HUECO, "hueco");
_Static_assert(sizeof(copia_t) % 16 == 0, "alineación de la copia");

static const esp_partition_t *fichajes, *acuses;
static SemaphoreHandle_t cerrojo;
static sector_t sectores[SECTORES_MAXIMO];
static int numero_sectores, sector_actual;
static uint32_t orden_actual;
static uint8_t identificador[IDENTIFICADOR_BYTES];
static posicion_t base, ultima;
static copia_t copia;
static int copia_actual;
static size_t fichajes_pendientes;

static uint32_t crc(const void *datos, size_t longitud)
{
    return esp_rom_crc32_le(0, datos, longitud);
}

static bool borrado(const void *datos, size_t longitud)
{
    const uint8_t *bytes = datos;
    for (size_t i = 0; i < longitud; i++) {
        if (bytes[i] != 0xFF) {
            return false;
        }
    }
    return true;
}

static size_t posicion_hueco(int sector, int hueco)
{
    return sector * SECTOR + CABECERA + hueco * HUECO;
}

static esp_err_t escribe(const esp_partition_t *particion, size_t posicion, const void *datos, size_t longitud)
{
    uint8_t releido[sizeof(copia_t)];
    esp_err_t resultado = esp_partition_write(particion, posicion, datos, longitud);
    if (resultado == ESP_OK) {
        resultado = esp_partition_read(particion, posicion, releido, longitud);
    }
    if (resultado == ESP_OK && memcmp(datos, releido, longitud) != 0) {
        resultado = ESP_ERR_INVALID_CRC;
    }
    return resultado;
}

static esp_err_t borra_sector(int indice)
{
    esp_err_t resultado = esp_partition_erase_range(fichajes, indice * SECTOR, SECTOR);
    if (resultado == ESP_OK) {
        sectores[indice] = (sector_t){0};
    }
    return resultado;
}

static esp_err_t borra_acusados(void)
{
    for (int i = 0; i < numero_sectores; i++) {
        if (sectores[i].usados > 0 && sectores[i].maxima <= base.secuencia) {
            esp_err_t resultado = borra_sector(i);
            if (resultado != ESP_OK) {
                return resultado;
            }
        }
    }
    return ESP_OK;
}

static esp_err_t recorre_sector(int indice)
{
    cabecera_t cabecera;
    uint8_t crudo[HUECO];
    hueco_t hueco;
    esp_err_t resultado = esp_partition_read(fichajes, indice * SECTOR, &cabecera, sizeof cabecera);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (memcmp(cabecera.marca, "FICH", 4) != 0 || cabecera.crc != crc(&cabecera, 8)) {
        for (size_t i = 0; i < SECTOR; i += CABECERA) {
            resultado = esp_partition_read_raw(fichajes, indice * SECTOR + i, crudo, CABECERA);
            if (resultado != ESP_OK) {
                return resultado;
            }
            if (!borrado(crudo, CABECERA)) {
                return borra_sector(indice);
            }
        }
        return ESP_OK;
    }
    sector_t *sector = &sectores[indice];
    sector->orden = cabecera.orden;
    for (int i = 0; i < HUECOS; i++) {
        size_t posicion = posicion_hueco(indice, i);
        resultado = esp_partition_read_raw(fichajes, posicion, crudo, HUECO);
        if (resultado == ESP_OK) {
            resultado = esp_partition_read(fichajes, posicion, &hueco, HUECO);
        }
        if (resultado != ESP_OK) {
            return resultado;
        }
        if (borrado(crudo, HUECO)) {
            continue;
        }
        sector->usados = i + 1;
        if (hueco.crc == crc(&hueco, REGISTRO_BYTES + HASH_BYTES)) {
            sector->maxima = registro_lee_entero(hueco.registro + 18, 8);
        }
    }
    if (sector->orden > orden_actual) {
        orden_actual = sector->orden;
        sector_actual = indice;
    }
    return ESP_OK;
}

static esp_err_t carga_acuse(const uint8_t publica[CLAVE_PUBLICA_BYTES])
{
    copia_actual = 1;
    copia = (copia_t){0};
    for (int i = 0; i < 2; i++) {
        copia_t leida;
        esp_err_t resultado = esp_partition_read(acuses, i * SECTOR, &leida, sizeof leida);
        if (resultado != ESP_OK) {
            return resultado;
        }
        if (leida.crc == crc(&leida, offsetof(copia_t, crc)) && leida.orden > copia.orden) {
            copia = leida;
            copia_actual = i;
        }
    }
    base.secuencia = 0;
    if (copia.orden == 0) {
        return registro_hash_inicial(identificador, publica, base.hash);
    }
    acuse_t acuse;
    esp_err_t resultado = registro_lee_acuse(copia.acuse, &acuse);
    if (resultado == ESP_OK) {
        base.secuencia = acuse.ultima;
        memcpy(base.hash, acuse.hash_final, HASH_BYTES);
    }
    return resultado;
}

static esp_err_t busca(uint64_t secuencia, hueco_t *hueco)
{
    for (int i = 0; i < numero_sectores; i++) {
        if (secuencia > sectores[i].maxima || sectores[i].maxima - secuencia >= sectores[i].usados) {
            continue;
        }
        for (int j = sectores[i].usados - 1 - (sectores[i].maxima - secuencia); j >= 0; j--) {
            esp_err_t resultado = esp_partition_read(fichajes, posicion_hueco(i, j), hueco, HUECO);
            if (resultado != ESP_OK) {
                return resultado;
            }
            if (hueco->crc == crc(hueco, REGISTRO_BYTES + HASH_BYTES)
                && registro_lee_entero(hueco->registro + 18, 8) == secuencia) {
                return ESP_OK;
            }
        }
    }
    return ESP_ERR_NOT_FOUND;
}

static bool es_fichaje(const hueco_t *hueco)
{
    return hueco->registro[1] == CLASE_FICHAJE;
}

static esp_err_t recupera_cadena(void)
{
    uint64_t maxima = base.secuencia;
    for (int i = 0; i < numero_sectores; i++) {
        maxima = sectores[i].maxima > maxima ? sectores[i].maxima : maxima;
    }
    ultima = base;
    fichajes_pendientes = 0;
    while (ultima.secuencia < maxima) {
        hueco_t hueco;
        uint8_t hash[HASH_BYTES];
        if (busca(ultima.secuencia + 1, &hueco) != ESP_OK) {
            return ESP_ERR_INVALID_CRC;
        }
        esp_err_t resultado = registro_encadena(ultima.hash, hueco.registro, hash);
        if (resultado != ESP_OK) {
            return resultado;
        }
        if (memcmp(hash, hueco.hash, HASH_BYTES) != 0) {
            return ESP_ERR_INVALID_CRC;
        }
        ultima.secuencia++;
        memcpy(ultima.hash, hash, HASH_BYTES);
        fichajes_pendientes += es_fichaje(&hueco);
    }
    return ESP_OK;
}

/** Con la flash vacía, el número de acuses decide el siguiente sector, para repartir el desgaste. */
static esp_err_t recupera(const uint8_t publica[CLAVE_PUBLICA_BYTES])
{
    memset(sectores, 0, sizeof sectores);
    orden_actual = 0;
    esp_err_t resultado = carga_acuse(publica);
    sector_actual = (copia.orden + numero_sectores - 1) % numero_sectores;
    for (int i = 0; resultado == ESP_OK && i < numero_sectores; i++) {
        resultado = recorre_sector(i);
    }
    if (resultado == ESP_OK) {
        resultado = borra_acusados();
    }
    return resultado == ESP_OK ? recupera_cadena() : resultado;
}

esp_err_t almacen_inicia(const uint8_t dispositivo[IDENTIFICADOR_BYTES],
                         const uint8_t publica[CLAVE_PUBLICA_BYTES])
{
    if (cerrojo == NULL) {
        cerrojo = xSemaphoreCreateMutex();
        fichajes = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x40, "fichajes");
        acuses = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x41, "acuses");
    }
    if (cerrojo == NULL || fichajes == NULL || acuses == NULL) {
        return ESP_ERR_NOT_FOUND;
    }
    xSemaphoreTake(cerrojo, portMAX_DELAY);
    numero_sectores = fichajes->size / SECTOR;
    numero_sectores = numero_sectores > SECTORES_MAXIMO ? SECTORES_MAXIMO : numero_sectores;
    memcpy(identificador, dispositivo, IDENTIFICADOR_BYTES);
    esp_err_t resultado = recupera(publica);
    xSemaphoreGive(cerrojo);
    return resultado;
}

static esp_err_t prepara_hueco(void)
{
    if (sectores[sector_actual].orden != 0 && sectores[sector_actual].usados < HUECOS) {
        return ESP_OK;
    }
    int siguiente = (sector_actual + 1) % numero_sectores;
    if (sectores[siguiente].orden != 0) {
        return ESP_ERR_NO_MEM;
    }
    cabecera_t cabecera = {.marca = {'F', 'I', 'C', 'H'}, .orden = orden_actual + 1};
    memset(cabecera.relleno, 0xFF, sizeof cabecera.relleno);
    cabecera.crc = crc(&cabecera, 8);
    esp_err_t resultado = esp_partition_erase_range(fichajes, siguiente * SECTOR, SECTOR);
    if (resultado == ESP_OK) {
        resultado = escribe(fichajes, siguiente * SECTOR, &cabecera, sizeof cabecera);
    }
    if (resultado == ESP_OK) {
        sector_actual = siguiente;
        sectores[siguiente] = (sector_t){.orden = ++orden_actual};
    }
    return resultado;
}

static esp_err_t anade(clase_t clase, int64_t hora, const uint8_t *tarjeta, uint8_t tipo)
{
    esp_err_t resultado = prepara_hueco();
    if (resultado != ESP_OK) {
        return resultado;
    }
    registro_t registro = {
        .clase = clase, .secuencia = ultima.secuencia + 1, .hora = hora, .tipo = tipo};
    memcpy(registro.dispositivo, identificador, IDENTIFICADOR_BYTES);
    if (tarjeta != NULL) {
        memcpy(registro.tarjeta, tarjeta, HASH_BYTES);
    }
    hueco_t hueco;
    memset(&hueco, 0xFF, sizeof hueco);
    registro_forma(&registro, hueco.registro);
    resultado = registro_encadena(ultima.hash, hueco.registro, hueco.hash);
    if (resultado != ESP_OK) {
        return resultado;
    }
    hueco.crc = crc(&hueco, REGISTRO_BYTES + HASH_BYTES);
    sector_t *sector = &sectores[sector_actual];
    int indice = sector->usados++;
    /*resultado = escribe(fichajes, posicion_hueco(sector_actual, indice), &hueco, sizeof hueco);*/
    size_t pos = posicion_hueco(sector_actual, indice);
    /* PRUEBA DE CORTE, punto 1 de la Tabla 7: escribe el hueco sin el CRC,
       avisa y espera; si no se corta, lo completa. */
    esp_partition_write(fichajes, pos, &hueco, offsetof(hueco_t, crc));
    printf("CORTA AHORA (punto 1)\n");
    vTaskDelay(pdMS_TO_TICKS(8000));
    resultado = escribe(fichajes, pos, &hueco, sizeof hueco);


    if (resultado == ESP_OK) {
        sector->maxima = ++ultima.secuencia;
        memcpy(ultima.hash, hueco.hash, HASH_BYTES);
        fichajes_pendientes += clase == CLASE_FICHAJE;
    }
    return resultado;
}

esp_err_t almacen_anade(clase_t clase, int64_t hora, const uint8_t *tarjeta, uint8_t tipo)
{
    if (cerrojo == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    xSemaphoreTake(cerrojo, portMAX_DELAY);
    esp_err_t resultado = anade(clase, hora, tarjeta, tipo);
    xSemaphoreGive(cerrojo);
    return resultado;
}

size_t almacen_pendientes(void)
{
    return ultima.secuencia - base.secuencia;
}

size_t almacen_fichajes_pendientes(void)
{
    return fichajes_pendientes;
}

size_t almacen_capacidad(void)
{
    return numero_sectores * HUECOS;
}

posicion_t almacen_base(void)
{
    return base;
}

esp_err_t almacen_lee(uint64_t secuencia, uint8_t registro[REGISTRO_BYTES], uint8_t hash[HASH_BYTES])
{
    hueco_t hueco;
    xSemaphoreTake(cerrojo, portMAX_DELAY);
    esp_err_t resultado = secuencia > base.secuencia ? busca(secuencia, &hueco) : ESP_ERR_NOT_FOUND;
    xSemaphoreGive(cerrojo);
    if (resultado == ESP_OK) {
        memcpy(registro, hueco.registro, REGISTRO_BYTES);
        memcpy(hash, hueco.hash, HASH_BYTES);
    }
    return resultado;
}

/** Un acuse puede cubrir solo una parte de lo pendiente. */
static esp_err_t cuenta_fichajes(void)
{
    size_t numero = 0;
    for (uint64_t secuencia = base.secuencia + 1; secuencia <= ultima.secuencia; secuencia++) {
        hueco_t hueco;
        esp_err_t resultado = busca(secuencia, &hueco);
        if (resultado != ESP_OK) {
            return resultado;
        }
        numero += es_fichaje(&hueco);
    }
    fichajes_pendientes = numero;
    return ESP_OK;
}

static esp_err_t guarda_acuse(const uint8_t firmado[ACUSE_FIRMADO_BYTES])
{
    acuse_t acuse;
    esp_err_t resultado = registro_lee_acuse(firmado, &acuse);
    if (resultado != ESP_OK) {
        return resultado;
    }
    if (acuse.ultima <= base.secuencia || acuse.ultima > ultima.secuencia) {
        return ESP_ERR_INVALID_ARG;
    }
    copia_t nueva = {.orden = copia.orden + 1};
    memcpy(nueva.acuse, firmado, ACUSE_FIRMADO_BYTES);
    memset(nueva.relleno, 0xFF, sizeof nueva.relleno);
    nueva.crc = crc(&nueva, offsetof(copia_t, crc));
    int destino = 1 - copia_actual;
    resultado = esp_partition_erase_range(acuses, destino * SECTOR, SECTOR);
    if (resultado == ESP_OK) {
        resultado = escribe(acuses, destino * SECTOR, &nueva, sizeof nueva);
    }
    if (resultado != ESP_OK) {
        return resultado;
    }
    copia = nueva;
    copia_actual = destino;
    base.secuencia = acuse.ultima;
    memcpy(base.hash, acuse.hash_final, HASH_BYTES);
    resultado = cuenta_fichajes();
    return resultado == ESP_OK ? borra_acusados() : resultado;
}

esp_err_t almacen_guarda_acuse(const uint8_t acuse[ACUSE_FIRMADO_BYTES])
{
    xSemaphoreTake(cerrojo, portMAX_DELAY);
    esp_err_t resultado = guarda_acuse(acuse);
    xSemaphoreGive(cerrojo);
    return resultado;
}

const uint8_t *almacen_ultimo_acuse(void)
{
    return copia.orden != 0 ? copia.acuse : NULL;
}

esp_err_t almacen_borra(void)
{
    const esp_partition_t *una = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x40, "fichajes");
    const esp_partition_t *otra = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x41, "acuses");
    if (una == NULL || otra == NULL) {
        return ESP_ERR_NOT_FOUND;
    }
    esp_err_t resultado = esp_partition_erase_range(una, 0, una->size);
    return resultado == ESP_OK ? esp_partition_erase_range(otra, 0, otra->size) : resultado;
}
