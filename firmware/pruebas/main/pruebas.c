/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "pruebas.h"

#include "configuracion.h"
#include "esp_system.h"

void setUp(void)
{
}

void tearDown(void)
{
}

/** Ejecuta todas las pruebas y reinicia, que en QEMU equivale a salir. */
void app_main(void)
{
    ESP_ERROR_CHECK(configuracion_inicia());
    ESP_ERROR_CHECK(cripto_inicia());
    UNITY_BEGIN();
    pruebas_protocolo();
    pruebas_almacen();
    pruebas_reloj();
    pruebas_ntp();
    pruebas_desfire();
    UNITY_END();
    fflush(stdout);
    esp_restart();
}
