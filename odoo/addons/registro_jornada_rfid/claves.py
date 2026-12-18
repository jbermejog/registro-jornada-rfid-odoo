# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

"""Claves del servidor, leídas de los secretos de Docker."""

from functools import cache
from pathlib import Path

from cryptography.hazmat.primitives.serialization import load_pem_private_key

SECRETOS = Path('/run/secrets')


@cache
def clave_firma():
    """Devuelve la clave privada con la que se firman los acuses."""
    return load_pem_private_key((SECRETOS / 'firma_servidor').read_bytes(), password=None)


@cache
def clave_seudonimizacion():
    """Devuelve la clave de 32 bytes que oculta el UID de las tarjetas."""
    return bytes.fromhex((SECRETOS / 'seudonimizacion').read_text())
