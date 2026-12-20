# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Convierte los vectores del protocolo en una cabecera de C.

Añade la respuesta de GetCardUID, calculada con ``cryptography`` y ``zlib`` para
no comprobar el firmware con su propio código. La clave de sesión es la de la
traza pública de autenticación AES: https://stackoverflow.com/questions/38283998
"""

import json
import sys
import zlib
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.cmac import CMAC

SESION = bytes.fromhex("73AE5D301F4519271F2A698CEF697604")


def recorre(valor, nombre):
    """Devuelve pares de nombre y bytes de todos los campos hexadecimales."""
    if isinstance(valor, dict):
        for clave, contenido in valor.items():
            yield from recorre(contenido, f"{nombre}_{clave}")
    elif isinstance(valor, list):
        for indice, contenido in enumerate(valor):
            yield from recorre(contenido, f"{nombre}_{indice}")
    else:
        yield nombre, bytes.fromhex(valor)


def respuesta_uid(uid):
    """Cifra el UID como lo haría la tarjeta."""
    aes = algorithms.AES(SESION)
    cmac = CMAC(aes)
    cmac.update(b"\x51")
    crc = zlib.crc32(uid + b"\x00") ^ 0xFFFFFFFF
    cifrador = Cipher(aes, modes.CBC(cmac.finalize())).encryptor()
    return cifrador.update((uid + crc.to_bytes(4, "little")).ljust(16, b"\x00"))


datos = json.loads(Path(sys.argv[1]).read_text())
campos = [par for nombre in ("dispositivo", "servidor", "tarjeta", "registros", "cadena", "lotes")
          for par in recorre(datos[nombre], nombre)]
campos.append(("respuesta_uid", respuesta_uid(bytes.fromhex(datos["tarjeta"]["uid"]))))
Path(sys.argv[2]).write_text("#pragma once\n#include <stdint.h>\n" + "".join(
    f"__attribute__((unused)) static const uint8_t {nombre}[] = {{{','.join(map(str, valor))}}};\n"
    for nombre, valor in campos))
