# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import json
from pathlib import Path

from odoo.tests import BaseCase

from .. import protocolo


class TestProtocolo(BaseCase):
    """Comprueba los formatos con los vectores que comparte el firmware."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vectores = json.loads(Path('/mnt/vectores/v1.json').read_text())
        cls.dispositivo = bytes.fromhex(cls.vectores['dispositivo']['clave_publica'])
        cls.servidor = bytes.fromhex(cls.vectores['servidor']['clave_publica'])

    def test_rnf07_seudonimo(self):
        tarjeta = {k: bytes.fromhex(v) for k, v in self.vectores['tarjeta'].items()}
        self.assertEqual(protocolo.seudonimo(tarjeta['clave'], tarjeta['uid']), tarjeta['seudonimo'])

    def test_rf03_vectores(self):
        cadena = [protocolo.hash_inicial(
            bytes.fromhex(self.vectores['dispositivo']['identificador']), self.dispositivo)]
        for lote in self.vectores['lotes']:
            lector = protocolo.Lector(bytes.fromhex(lote['peticion']))
            datos, cierre, firmas = protocolo.lee_cierre(lector)
            self.assertEqual(datos.hex(), lote['cierre'])
            self.assertTrue(protocolo.verifica(self.dispositivo, firmas, datos))
            registros, previo = protocolo.lee_registros(lector)
            self.assertTrue(protocolo.acuse_previo_valido(cierre, previo, self.servidor))
            cadena += protocolo.recorre_cadena(cierre, registros)
            acuse = protocolo.Acuse(*protocolo.ACUSE.unpack(bytes.fromhex(lote['acuse'])))
            emision = cierre.hora + acuse.desfase
            self.assertEqual(
                protocolo.crea_acuse(cierre, acuse.estado, acuse.hora, emision).hex(), lote['acuse'])
        self.assertEqual([h.hex() for h in cadena], self.vectores['cadena'])

    def test_rf03_longitud_exacta(self):
        peticion = bytes.fromhex(self.vectores['lotes'][1]['peticion'])
        for cuerpo in (peticion + b'\x00', peticion[:-1]):
            lector = protocolo.Lector(cuerpo)
            protocolo.lee_cierre(lector)
            with self.assertRaises(protocolo.MensajeNoValido):
                protocolo.lee_registros(lector)

    def test_rf03_clave_fuera_de_la_curva(self):
        with self.assertRaises(protocolo.MensajeNoValido):
            protocolo.carga_clave_publica(self.dispositivo[:-1] + bytes([self.dispositivo[-1] ^ 1]))
