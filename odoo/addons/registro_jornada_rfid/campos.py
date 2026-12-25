# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

"""Campos y utilidades comunes de los modelos."""

from datetime import UTC, datetime

from odoo import fields


class EnteroLargo(fields.Integer):
    """Entero de 64 bits, para las secuencias del protocolo."""

    _column_type = ('int8', 'int8')
    aggregator = None


def a_fecha(hora):
    """Convierte segundos UTC en la fecha sin zona que guarda Odoo."""
    return datetime.fromtimestamp(hora, UTC).replace(tzinfo=None)


def a_segundos(fecha):
    """Convierte la fecha sin zona de Odoo en segundos UTC."""
    return int(fecha.replace(tzinfo=UTC).timestamp())
