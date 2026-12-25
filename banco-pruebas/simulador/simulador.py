# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Dispositivo simulado que sincroniza con Odoo por HTTPS.

``Device`` es el del modelo, sin cambios. ``ServidorRemoto`` ofrece la misma
interfaz que el servidor del modelo y la traduce a las dos peticiones reales.
"""

import http.client
import ssl
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "modelo"))

from genera_vectores import firmas  # noqa: E402
from modelo_protocolo import (  # noqa: E402
    ACK, NONCE_SIZE, STATUS_OK, VERSION, Acknowledgement, Device, ProtocolError,
    SimulatedInterruption, load_public_key,
)

ESPERA_LIMITE = 6
CABECERAS = {"Content-Type": "application/octet-stream"}


class ServidorRemoto:
    """Cliente de ``/sesion`` y ``/lote`` que solo confía en la CA indicada."""

    def __init__(self, equipo, puerto, ca, clave_publica):
        self.equipo, self.puerto = equipo, puerto
        self.public_key = clave_publica
        self.contexto = ssl.create_default_context(cafile=ca)
        self.contexto.minimum_version = ssl.TLSVersion.TLSv1_3
        self.clave_dispositivo = None

    def register_device(self, device_id, public_key):
        """El alta se hace en Odoo. Aquí solo se anota la clave para formar los mensajes."""
        self.clave_dispositivo = load_public_key(public_key)

    def _conecta(self):
        return http.client.HTTPSConnection(
            self.equipo, self.puerto, context=self.contexto, timeout=30)

    def _pide(self, ruta, cuerpo):
        """Envía una petición y espera si nginx responde que se superó el límite."""
        while True:
            conexion = self._conecta()
            try:
                conexion.request("POST", ruta, cuerpo, CABECERAS)
                respuesta = conexion.getresponse()
                codigo, datos = respuesta.status, respuesta.read()
            finally:
                conexion.close()
            if codigo != 429:
                return codigo, datos
            time.sleep(ESPERA_LIMITE)

    def _corta(self, ruta, cuerpo, enviado):
        """Anuncia el mensaje completo, envía solo una parte y cierra sin leer la respuesta."""
        conexion = self._conecta()
        try:
            conexion.putrequest("POST", ruta)
            conexion.putheader("Content-Type", CABECERAS["Content-Type"])
            conexion.putheader("Content-Length", str(len(cuerpo)))
            conexion.endheaders()
            conexion.send(cuerpo[:enviado])
        finally:
            conexion.close()

    def create_session(self, device_id, server_time=None):
        """Pide un reto. La hora la pone Odoo."""
        codigo, datos = self._pide("/sesion", b"SESI" + bytes([VERSION]) + device_id)
        if codigo != 200:
            raise ProtocolError(f"Sesión rechazada con {codigo}")
        if len(datos) != 5 + NONCE_SIZE or datos[:5] != b"RETO" + bytes([VERSION]):
            raise ProtocolError("Reto mal formado")
        return datos[5:]

    def submit_batch(self, raw_batch, signature, records, previous_ack, server_time, interruption=None):
        """Envía el lote. Puede cortar a mitad de envío o sin esperar el acuse."""
        previo = b"\x00"
        if previous_ack:
            previo = b"\x01" + previous_ack.raw + firmas(self.public_key, previous_ack.signature)
        cuerpo = (raw_batch + firmas(self.clave_dispositivo, signature)
                  + b"".join(records) + previo)
        if interruption in ("antes_commit", "tras_commit"):
            self._corta("/lote", cuerpo, len(cuerpo) // (2 if interruption == "antes_commit" else 1))
            raise SimulatedInterruption("Conexión cortada")
        codigo, datos = self._pide("/lote", cuerpo)
        if codigo != 200:
            return f"http_{codigo}", None
        acuse = Acknowledgement(datos[:ACK.size], datos[-65:-1])
        if datos != acuse.raw + firmas(self.public_key, acuse.signature) + b"\x00":
            raise ProtocolError("Respuesta mal formada")
        return ("ok" if acuse.fields[8] == STATUS_OK else "cuarentena"), acuse
