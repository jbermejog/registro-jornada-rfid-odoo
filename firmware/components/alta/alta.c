/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "alta.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "almacen.h"
#include "bootloader_random.h"
#include "configuracion.h"
#include "esp_console.h"
#include "esp_pm.h"
#include "esp_timer.h"
#include "lector.h"
#include "reloj.h"
#include "sincroniza.h"

#define LINEA_MAXIMA (2 * CA_MAXIMO + 64)
#define ESPERA_TARJETA_US (10 * 1000000LL)
#define VENTANA_US (5 * 60 * 1000000LL)

static void (*pide_sincronizar)(void);
static esp_pm_lock_handle_t despierto;
static esp_timer_handle_t ventana;

static void cierra_ventana(void *contexto)
{
    esp_pm_lock_release(despierto);
}

/** Impide el reposo, en el que el puerto serie pierde lo que recibe, hasta que venza la ventana. */
static void abre_ventana(void)
{
    if (esp_timer_stop(ventana) != ESP_OK) {
        esp_pm_lock_acquire(despierto);
    }
    esp_timer_start_once(ventana, VENTANA_US);
}

static void escribe_hex(const char *nombre, const uint8_t *datos, size_t longitud)
{
    printf("%s ", nombre);
    for (size_t i = 0; i < longitud; i++) {
        printf("%02x", datos[i]);
    }
    printf("\n");
}

static int cifra(char caracter)
{
    if (caracter >= '0' && caracter <= '9') {
        return caracter - '0';
    }
    if (caracter >= 'a' && caracter <= 'f') {
        return caracter - 'a' + 10;
    }
    return -1;
}

static int lee_hex(const char *texto, uint8_t *datos, size_t maximo)
{
    size_t longitud = strlen(texto);
    if (longitud % 2 != 0 || longitud / 2 > maximo) {
        return -1;
    }
    for (size_t i = 0; i < longitud / 2; i++) {
        int alta = cifra(texto[2 * i]), baja = cifra(texto[2 * i + 1]);
        if (alta < 0 || baja < 0) {
            return -1;
        }
        datos[i] = alta << 4 | baja;
    }
    return longitud / 2;
}

static int responde(esp_err_t resultado)
{
    abre_ventana();
    printf("%s\n", resultado == ESP_OK ? "HECHO" : esp_err_to_name(resultado));
    return resultado == ESP_OK ? 0 : 1;
}

static esp_err_t identidad(uint8_t publica[CLAVE_PUBLICA_BYTES])
{
    uint8_t huella[HASH_BYTES];
    esp_err_t resultado = cripto_clave_publica(CLAVE_DISPOSITIVO, publica);
    if (resultado == ESP_OK) {
        resultado = cripto_sha256(&(parte_t){publica, CLAVE_PUBLICA_BYTES}, 1, huella);
    }
    if (resultado == ESP_OK) {
        escribe_hex("identificador", configuracion()->dispositivo, IDENTIFICADOR_BYTES);
        escribe_hex("clave_publica", publica, CLAVE_PUBLICA_BYTES);
        escribe_hex("huella", huella, HASH_BYTES);
    }
    return resultado;
}

static esp_err_t crea_identidad(void)
{
    uint8_t publica[CLAVE_PUBLICA_BYTES];
    configuracion_t nueva = {0};
    if (cripto_hay_clave(CLAVE_DISPOSITIVO)) {
        return ESP_ERR_INVALID_STATE;
    }
    if (psa_generate_random(nueva.dispositivo, IDENTIFICADOR_BYTES) != PSA_SUCCESS) {
        return ESP_FAIL;
    }
    esp_err_t resultado = almacen_borra();
    if (resultado == ESP_OK) {
        resultado = configuracion_guarda(&nueva);
    }
    if (resultado == ESP_OK) {
        resultado = cripto_genera_clave();
    }
    if (resultado == ESP_OK) {
        resultado = identidad(publica);
    }
    return resultado == ESP_OK ? almacen_inicia(nueva.dispositivo, publica) : resultado;
}

/** Sin la radio, el generador del chip solo es aleatorio con la fuente de entropía interna encendida. */
static int orden_alta(int numero, char **valores)
{
    bootloader_random_enable();
    esp_err_t resultado = crea_identidad();
    bootloader_random_disable();
    return responde(resultado);
}

/** Tras el primer acuse verificado, lo que protege la entrega solo cambia con una baja. */
static bool bloqueado(const char *campo)
{
    return almacen_base().secuencia > 0 && strcmp(campo, "red") != 0 && strcmp(campo, "clave_red") != 0;
}

static esp_err_t carga(const char *campo, const char *valor)
{
    configuracion_t nueva = *configuracion();
    uint8_t clave[CLAVE_PUBLICA_BYTES];
    if (bloqueado(campo)) {
        return ESP_ERR_NOT_ALLOWED;
    }
    if (strcmp(campo, "servidor") == 0 || strcmp(campo, "seudonimo") == 0 || strcmp(campo, "tarjeta") == 0) {
        clave_t destino = campo[0] == 't' ? CLAVE_TARJETA : campo[2] == 'r' ? CLAVE_SERVIDOR : CLAVE_SEUDONIMO;
        int longitud = lee_hex(valor, clave, sizeof clave);
        return longitud < 0 ? ESP_ERR_INVALID_ARG : cripto_guarda_clave(destino, clave, longitud);
    }
    if (strcmp(campo, "ca") == 0) {
        int longitud = lee_hex(valor, nueva.ca, sizeof nueva.ca);
        if (longitud <= 0) {
            return ESP_ERR_INVALID_ARG;
        }
        nueva.ca_bytes = longitud;
    } else if (strcmp(campo, "aplicacion") == 0) {
        if (lee_hex(valor, nueva.aplicacion, sizeof nueva.aplicacion) != sizeof nueva.aplicacion) {
            return ESP_ERR_INVALID_ARG;
        }
    } else {
        char *destino = strcmp(campo, "url") == 0 ? nueva.url
            : strcmp(campo, "red") == 0 ? nueva.red
            : strcmp(campo, "clave_red") == 0 ? nueva.clave_red : NULL;
        size_t maximo = destino == nueva.url ? sizeof nueva.url
            : destino == nueva.red ? sizeof nueva.red : sizeof nueva.clave_red;
        if (destino == NULL || strlcpy(destino, valor, maximo) >= maximo) {
            return ESP_ERR_INVALID_ARG;
        }
    }
    return configuracion_guarda(&nueva);
}

static int orden_carga(int numero, char **valores)
{
    return responde(numero == 3 ? carga(valores[1], valores[2]) : ESP_ERR_INVALID_ARG);
}

static esp_err_t prepara(const char *valor)
{
    uint8_t clave[16], uid[UID_BYTES];
    if (lee_hex(valor, clave, sizeof clave) != sizeof clave) {
        return ESP_ERR_INVALID_ARG;
    }
    esp_err_t resultado = lector_enciende();
    if (resultado != ESP_OK) {
        return resultado;
    }
    int64_t limite = esp_timer_get_time() + ESPERA_TARJETA_US;
    do {
        resultado = lector_prepara(configuracion()->aplicacion, clave, uid);
    } while (resultado == ESP_ERR_NOT_FOUND && esp_timer_get_time() < limite);
    lector_apaga();
    if (resultado == ESP_OK) {
        escribe_hex("uid", uid, sizeof uid);
    }
    return resultado;
}

static int orden_prepara(int numero, char **valores)
{
    return responde(numero == 2 ? prepara(valores[1]) : ESP_ERR_INVALID_ARG);
}

static int orden_hora(int numero, char **valores)
{
    return responde(numero == 2 ? reloj_pone(strtoll(valores[1], NULL, 10)) : ESP_ERR_INVALID_ARG);
}

static int orden_estado(int numero, char **valores)
{
    uint8_t publica[CLAVE_PUBLICA_BYTES];
    int64_t hora = 0;
    if (cripto_hay_clave(CLAVE_DISPOSITIVO)) {
        identidad(publica);
    }
    esp_err_t reloj = reloj_lee(&hora);
    printf("completa %d\nreloj %s\nhora %lld\npendientes %zu\nfichajes %zu\n"
           "acusada %llu\narranques %lu\nsincronizacion %s\n",
           configuracion_completa(), esp_err_to_name(reloj), hora, almacen_pendientes(),
           almacen_fichajes_pendientes(), almacen_base().secuencia, configuracion_arranques(), sincroniza_ultimo());
    return responde(ESP_OK);
}

static int orden_exporta(int numero, char **valores)
{
    uint64_t base = almacen_base().secuencia;
    size_t pendientes = almacen_pendientes();
    for (size_t i = 1; i <= pendientes; i++) {
        uint8_t registro[REGISTRO_BYTES], hash[HASH_BYTES];
        esp_err_t resultado = almacen_lee(base + i, registro, hash);
        if (resultado != ESP_OK) {
            return responde(resultado);
        }
        escribe_hex("registro", registro, sizeof registro);
        escribe_hex("hash", hash, sizeof hash);
    }
    return responde(ESP_OK);
}

static int orden_baja(int numero, char **valores)
{
    const configuracion_t vacia = {0};
    if (almacen_pendientes() > 0) {
        return responde(ESP_ERR_NOT_ALLOWED);
    }
    esp_err_t resultado = cripto_borra_claves();
    if (resultado == ESP_OK) {
        resultado = configuracion_guarda(&vacia);
    }
    return responde(resultado == ESP_OK ? almacen_borra() : resultado);
}

static int orden_sincroniza(int numero, char **valores)
{
    pide_sincronizar();
    return responde(ESP_OK);
}

esp_err_t alta_inicia(void (*sincronizar)(void))
{
    static const esp_console_cmd_t ordenes[] = {
        {.command = "alta", .help = "Genera la identidad del dispositivo", .func = orden_alta},
        {.command = "carga", .help = "servidor, seudonimo, tarjeta, ca, aplicacion, url, red o clave_red",
         .hint = "<campo> <valor>", .func = orden_carga},
        {.command = "prepara", .help = "Prepara la tarjeta que se acerque en 10 s y muestra su UID",
         .hint = "<clave de tarjeta>", .func = orden_prepara},
        {.command = "hora", .help = "Pone la hora", .hint = "<segundos UTC>", .func = orden_hora},
        {.command = "estado", .help = "Muestra la identidad y lo pendiente", .func = orden_estado},
        {.command = "sincroniza", .help = "Sincroniza ahora, aunque se hubiera detenido",
         .func = orden_sincroniza},
        {.command = "exporta", .help = "Muestra los registros pendientes", .func = orden_exporta},
        {.command = "baja", .help = "Borra la identidad si no queda nada pendiente", .func = orden_baja},
    };
    esp_console_repl_t *consola;
    esp_console_repl_config_t opciones = ESP_CONSOLE_REPL_CONFIG_DEFAULT();
    const esp_console_dev_uart_config_t puerto = ESP_CONSOLE_DEV_UART_CONFIG_DEFAULT();
    pide_sincronizar = sincronizar;
    opciones.prompt = "jornada>";
    opciones.max_cmdline_length = LINEA_MAXIMA;
    opciones.task_stack_size = 12288;
    const esp_timer_create_args_t cierre = {.callback = cierra_ventana, .name = "consola"};
    esp_err_t resultado = esp_timer_create(&cierre, &ventana);
    if (resultado != ESP_OK) {
        return resultado;
    }
#if CONFIG_PM_ENABLE
    resultado = esp_pm_lock_create(ESP_PM_NO_LIGHT_SLEEP, 0, "consola", &despierto);
    if (resultado != ESP_OK) {
        return resultado;
    }
#endif
    abre_ventana();
    resultado = esp_console_new_repl_uart(&puerto, &opciones, &consola);
    for (size_t i = 0; resultado == ESP_OK && i < sizeof ordenes / sizeof *ordenes; i++) {
        resultado = esp_console_cmd_register(&ordenes[i]);
    }
    return resultado == ESP_OK ? esp_console_start_repl(consola) : resultado;
}
