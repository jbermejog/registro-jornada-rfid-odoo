# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Pruebas de extremo a extremo contra un Odoo desechable, con su propia base de datos."""

import json
import os
import ssl
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.serialization import load_pem_private_key

from simulador import Device, ProtocolError, ServidorRemoto, SimulatedInterruption
from modelo_protocolo import card_pseudonym, public_key_bytes

ODOO = Path(__file__).parents[2] / "odoo"
SECRETOS = ODOO / "secretos"
PUERTO = 8444
BASE = "registro_jornada"
ENTORNO = {
    **os.environ, "COMPOSE_PROJECT_NAME": "registro-jornada-ensayo", "ODOO_DB": BASE,
    "ESCUCHA_IP": "127.0.0.1", "ESCUCHA_PUERTO": str(PUERTO),
}
NOMBRES = ("jornada", "cortes", "alterado", "truncado", "sin_alta")
ALTA = """
import json
env.ref('hr_work_entry.hr_time_rule_employee_schedule').active = False
for nombre, identificador, clave, uid in json.loads('''%s'''):
    env['registro.jornada.dispositivo'].create(
        {'name': nombre, 'identificador': identificador, 'clave_publica': clave})
    empleado = env['hr.employee'].create({'name': nombre})
    env['registro.jornada.tarjeta'].create(
        {'uid': uid, 'employee_id': empleado.id, 'inicio': '2026-01-01'})
env.cr.commit()
"""
RECUENTO = """
import json
print('RECUENTO' + json.dumps({d.name: {
    'registros': [r.datos.content.hex() for r in env['registro.jornada.registro'].search(
        [('dispositivo_id', '=', d.id)], order='secuencia')],
    'asistencias': [bool(a.check_out) for a in env['hr.attendance'].search(
        [('employee_id.name', '=', d.name)])],
    'incidencias': env['registro.jornada.incidencia'].search(
        [('dispositivo_id', '=', d.id)]).mapped(lambda i: [i.motivo, i.secuencia]),
} for d in env['registro.jornada.dispositivo'].search([])}))
"""


def compose(*orden, entrada=None):
    """Ejecuta Docker Compose en el proyecto desechable."""
    return subprocess.run(
        ["docker", "compose", *orden], cwd=ODOO, env=ENTORNO, input=entrada,
        capture_output=True, text=True, check=True).stdout


def consola(codigo):
    """Ejecuta código en la consola de Odoo."""
    return compose("run", "--rm", "-T", "odoo", "odoo", "shell", "-d", BASE, "--no-http", entrada=codigo)


def remoto(ca=SECRETOS / "ca.crt"):
    """Crea un cliente con la clave pública del servidor, como en el alta."""
    clave = load_pem_private_key((SECRETOS / "firma_servidor.pem").read_bytes(), password=None)
    return ServidorRemoto("127.0.0.1", PUERTO, ca, clave.public_key())


class TestSimulador(unittest.TestCase):
    """Cada caso usa su propio dispositivo y su propia tarjeta."""

    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(compose, "down", "-v", "-t", "1")
        compose("run", "--rm", "odoo", "odoo", "-d", BASE, "-i", "registro_jornada_rfid", "--stop-after-init")
        clave = bytes.fromhex((SECRETOS / "seudonimizacion").read_text())
        cls.dispositivos, altas = {}, []
        for indice, nombre in enumerate(NOMBRES):
            servidor = remoto()
            dispositivo = Device(servidor)
            uid = bytes([4, 0, 0, 0, 0, 0, indice])
            cls.dispositivos[nombre] = dispositivo, servidor, card_pseudonym(clave, uid)
            if nombre != "sin_alta":
                altas.append((
                    nombre, dispositivo.device_id.hex(),
                    public_key_bytes(dispositivo._private_key.public_key()).hex(), uid.hex()))
        consola(ALTA % json.dumps(altas))
        compose("up", "-d", "--wait")

    def prepara(self, nombre):
        """Ficha una entrada hace una hora y una salida hace un minuto."""
        self.ahora = int(time.time())
        dispositivo, servidor, tarjeta = self.dispositivos[nombre]
        registros = [
            dispositivo.record_event(self.ahora - 3600, 1, card=tarjeta),
            dispositivo.record_event(self.ahora - 60, 2, card=tarjeta)]
        return dispositivo, servidor, [r.hex() for r in registros]

    def corta(self, dispositivo, servidor, punto):
        """Sincroniza con un corte y comprueba que no se borra nada."""
        with self.assertRaises(SimulatedInterruption):
            dispositivo.synchronize(servidor, self.ahora, punto)
        self.assertEqual(len(dispositivo.records), 2)

    def recuento(self, nombre):
        """Lee de Odoo lo que ha quedado del dispositivo."""
        salida = consola(RECUENTO)
        return json.loads(salida.split("RECUENTO", 1)[1].splitlines()[0])[nombre]

    def test_rf05_tres_envios_del_mismo_lote(self):
        dispositivo, servidor, registros = self.prepara("jornada")
        self.corta(dispositivo, servidor, "acuse_sin_guardar")
        self.corta(dispositivo, servidor, "acuse_sin_guardar")
        self.assertEqual(dispositivo.synchronize(servidor, self.ahora), "ok")
        self.assertFalse(dispositivo.records)
        self.assertEqual(
            self.recuento("jornada"), {"registros": registros, "asistencias": [True], "incidencias": []})

    def test_rnf01_cortes_de_red(self):
        dispositivo, servidor, registros = self.prepara("cortes")
        self.corta(dispositivo, servidor, "antes_commit")
        self.corta(dispositivo, servidor, "tras_commit")
        self.assertEqual(dispositivo.synchronize(servidor, self.ahora), "ok")
        self.assertFalse(dispositivo.records)
        self.assertEqual(
            self.recuento("cortes"), {"registros": registros, "asistencias": [True], "incidencias": []})

    def test_rnf02_lote_alterado(self):
        dispositivo, servidor, registros = self.prepara("alterado")

        def altera(cierre, firma, pendientes):
            primero = bytearray(pendientes[0])
            primero[30] ^= 1
            return cierre, firma, [bytes(primero), *pendientes[1:]]

        self.assertEqual(dispositivo.synchronize(servidor, self.ahora, mutation=altera), "http_422")
        self.assertEqual(len(dispositivo.records), 2)
        self.assertEqual(dispositivo.synchronize(servidor, self.ahora), "ok")
        self.assertEqual(
            self.recuento("alterado"),
            {"registros": registros, "asistencias": [True], "incidencias": [["cadena", 1]]})

    def test_rf04_lote_truncado(self):
        dispositivo, servidor, registros = self.prepara("truncado")
        self.assertEqual(dispositivo.synchronize(
            servidor, self.ahora, mutation=lambda c, f, r: (c, f, r[:1])), "http_422")
        self.assertEqual(dispositivo.synchronize(servidor, self.ahora), "ok")
        self.assertEqual(
            self.recuento("truncado"),
            {"registros": registros, "asistencias": [True], "incidencias": [["incompleta", 2]]})

    def test_rnf11_limite_de_peticiones(self):
        time.sleep(60)
        servidor = remoto()

        def pide(ruta, veces):
            codigos = []
            for _ in range(veces):
                conexion = servidor._conecta()
                conexion.request("POST", ruta, b"SESI\x01" + bytes(16))
                codigos.append(conexion.getresponse().status)
                conexion.close()
            return codigos

        codigos = pide("/sesion", 15)
        self.assertGreaterEqual(codigos.count(429), 4)
        self.assertEqual(set(codigos), {403, 429})
        for ruta in ("/sesion/", "/en/sesion", "/en/sesion/", "//sesion", "/en//sesion", "/en/%73esion", "/en/lote"):
            with self.subTest(ruta=ruta):
                self.assertIn(429, pide(ruta, 3))

    def test_rnf10_dispositivo_sin_alta(self):
        dispositivo, servidor, _registros = self.prepara("sin_alta")
        with self.assertRaisesRegex(ProtocolError, "403"):
            dispositivo.synchronize(servidor, self.ahora)
        self.assertEqual(len(dispositivo.records), 2)

    def test_rnf06_otra_ca(self):
        with tempfile.TemporaryDirectory() as carpeta:
            otra = Path(carpeta) / "ca.crt"
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                 "-nodes", "-keyout", "/dev/null", "-out", otra, "-subj", "/CN=Otra CA", "-days", "1"],
                capture_output=True, check=True)
            with self.assertRaises(ssl.SSLCertVerificationError):
                remoto(otra).create_session(bytes(16))


if __name__ == "__main__":
    unittest.main()
