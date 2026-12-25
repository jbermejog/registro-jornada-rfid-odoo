# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import os
import time
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec

from odoo.tests import TransactionCase

from .. import claves, protocolo

UID = bytes.fromhex('04a1b2c3d4e5f6')
CLAVE_SEUDONIMO = bytes(range(32))


def altera(datos, posicion):
    """Cambia un bit del byte indicado."""
    return datos[:posicion] + bytes([datos[posicion] ^ 1]) + datos[posicion + 1:]


class DispositivoSimulado:
    """Forma registros y lotes como el firmware."""

    def __init__(self):
        self.identificador = os.urandom(16)
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.publica = protocolo.bytes_clave_publica(self.privada.public_key())
        self.tarjeta = protocolo.seudonimo(CLAVE_SEUDONIMO, UID)
        self.secuencia, self.hash = 0, protocolo.hash_inicial(self.identificador, self.publica)
        self.anterior, self.pendientes = self.hash, []
        self.acuse = None

    def ficha(self, hora, tipo=1, clase=1, tarjeta=None, version=1):
        """Encadena un registro."""
        if tarjeta is None:
            tarjeta = self.tarjeta if clase == 1 else protocolo.CEROS
        self.secuencia += 1
        datos = protocolo.REGISTRO.pack(
            version, clase, self.identificador, self.secuencia, hora, tarjeta, tipo)
        self.hash = protocolo.sha256(b'REG1', self.hash, datos)
        self.pendientes.append(datos)
        return datos

    def lote(self, reto, hora, registros=None, **cambios):
        """Forma la petición de /lote con todo lo pendiente."""
        registros = self.encadena() if registros is None else registros
        previo = self.acuse and protocolo.Acuse(*protocolo.ACUSE.unpack(self.acuse[:123]))
        base = previo.ultima if previo else 0
        cierre = protocolo.Cierre(
            b'LOTE', 1, 1, self.identificador, base + 1, self.secuencia, self.secuencia - base,
            previo.hash_final if previo else protocolo.hash_inicial(self.identificador, self.publica),
            self.hash, hora, 0, base,
            protocolo.sha256(self.acuse[:123]) if previo else protocolo.CEROS, reto)
        datos = protocolo.CIERRE.pack(*cierre._replace(**cambios))
        return (datos + protocolo.firma(self.privada, datos) + b''.join(registros)
                + (b'\x01' + self.acuse[:-1] if previo else b'\x00'))

    def encadena(self):
        """Añade a cada registro pendiente su hash."""
        valor = self.anterior
        elementos = []
        for datos in self.pendientes:
            valor = protocolo.sha256(b'REG1', valor, datos)
            elementos.append(datos + valor)
        return elementos

    def guarda(self, acuse):
        """Guarda el acuse y borra lo que cubre."""
        self.acuse = acuse
        self.anterior, self.pendientes = self.hash, []


class Caso(TransactionCase):
    """Datos comunes: un dispositivo dado de alta y una tarjeta asignada."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.clave_servidor = ec.generate_private_key(ec.SECP256R1())
        for nombre, valor in (
                ('clave_firma', cls.clave_servidor), ('clave_seudonimizacion', CLAVE_SEUDONIMO)):
            parche = patch.object(claves, nombre, return_value=valor)
            parche.start()
            cls.addClassCleanup(parche.stop)
        regla = cls.env.ref('hr_work_entry.hr_time_rule_employee_schedule', raise_if_not_found=False)
        if regla:
            regla.active = False
        cls.ahora = int(time.time())
        cls.empleado = cls.env['hr.employee'].create({'name': 'Persona de ensayo'})
        cls.tarjeta = cls.env['registro.jornada.tarjeta'].create({
            'uid': UID.hex(), 'employee_id': cls.empleado.id, 'inicio': '2026-01-01'})
        cls.Lote = cls.env['registro.jornada.lote']
        cls.Registro = cls.env['registro.jornada.registro']
        cls.Incidencia = cls.env['registro.jornada.incidencia']

    def setUp(self):
        super().setUp()
        self.simulado, self.dispositivo = self.alta()

    def alta(self):
        """Da de alta un dispositivo simulado."""
        simulado = DispositivoSimulado()
        return simulado, self.env['registro.jornada.dispositivo'].create({
            'name': 'Ensayo', 'identificador': simulado.identificador.hex(),
            'clave_publica': simulado.publica.hex()})

    def reto(self, dispositivo=None):
        """Pide un reto."""
        return self.env['registro.jornada.reto']._emite(dispositivo or self.dispositivo, self.ahora)

    def envia(self, guarda=True, **cambios):
        """Sincroniza lo pendiente. La demora es lo que tarda en llegar el lote."""
        demora = cambios.pop('demora', 0)
        codigo, cuerpo = self.Lote._recibe(
            self.simulado.lote(self.reto(), cambios.pop('hora', self.ahora), **cambios),
            self.ahora + demora)
        if codigo == 200 and guarda:
            self.simulado.guarda(cuerpo)
        return codigo, cuerpo

    def estado(self, cuerpo):
        """Verifica la firma del acuse y devuelve su estado."""
        lector = protocolo.Lector(cuerpo)
        datos = lector.lee(protocolo.ACUSE.size)
        self.assertTrue(protocolo.verifica(
            protocolo.bytes_clave_publica(self.clave_servidor.public_key()), lector.lee_firmas(1), datos))
        self.assertEqual(lector.lee(1), b'\x00')
        lector.termina()
        return protocolo.Acuse(*protocolo.ACUSE.unpack(datos)).estado

    def motivos(self):
        """Devuelve los motivos de las incidencias del dispositivo."""
        return self.Incidencia.search(
            [('dispositivo_id', '=', self.dispositivo.id)], order='id').mapped('motivo')

    def asistencias(self):
        """Devuelve las asistencias de la persona de ensayo."""
        return self.env['hr.attendance'].search([('employee_id', '=', self.empleado.id)], order='check_in')
