# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
set(vectores ${CMAKE_CURRENT_BINARY_DIR}/vectores.h)
set(origen ${CMAKE_CURRENT_LIST_DIR}/../../../banco-pruebas/vectores/v1.json)
idf_component_register(SRCS "pruebas.c" "prueba_protocolo.c" "prueba_almacen.c" "prueba_reloj.c" "prueba_ntp.c"
                            "prueba_desfire.c"
                       PRIV_REQUIRES unity almacen configuracion lector red registro reloj sincroniza esp_partition
                       PRIV_INCLUDE_DIRS ${CMAKE_CURRENT_BINARY_DIR})
idf_build_get_property(python PYTHON)
add_custom_command(OUTPUT ${vectores}
                   COMMAND ${python} ${CMAKE_CURRENT_LIST_DIR}/vectores.py ${origen} ${vectores}
                   DEPENDS ${origen} vectores.py)
add_custom_target(genera_vectores DEPENDS ${vectores})
add_dependencies(${COMPONENT_LIB} genera_vectores)
