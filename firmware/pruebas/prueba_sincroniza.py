# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Pruebas del firmware completo en QEMU contra un Odoo desechable.

La red, el reloj y la flash son emulados. No hay lector, así que los registros
son las incidencias que el propio firmware anota.
"""

import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).parents[2]
sys.path.insert(0, str(RAIZ / "banco-pruebas" / "simulador"))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, load_pem_private_key  # noqa: E402
from prueba_simulador import (  # noqa: E402
    BASE, ENTORNO, ODOO, RECUENTO, SECRETOS, compose, consola, public_key_bytes,
)

IMAGEN = "espressif/idf:v6.1.1"
NTP = """
import socket, struct, time
enchufe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
enchufe.bind(('0.0.0.0', 123))
while True:
    peticion, cliente = enchufe.recvfrom(48)
    ahora = int((time.time() + %d + 2208988800) * 2**32) %% 2**64
    enchufe.sendto(struct.pack('>BBbb12x8s8sQQ', 0x24, 1, 0, -20, bytes(8), peticion[40:], ahora, ahora), cliente)
"""
ALTA = """
env['registro.jornada.dispositivo'].create(
    {'name': '%s', 'identificador': '%s', 'clave_publica': '%s'})
env.cr.commit()
"""
RETIENE = """
BEGIN;
SELECT id FROM registro_jornada_dispositivo WHERE identificador = '%s' FOR NO KEY UPDATE;
SELECT pg_sleep(10);
COMMIT;
"""
LOTES = """
import json
dispositivo = env['registro.jornada.dispositivo'].search([('identificador', '=', '%s')])
print('LOTES' + json.dumps({
    'lotes': [[l.primera, l.ultima] for l in dispositivo.lote_ids.sorted('id')],
    'secuencias': env['registro.jornada.registro'].search(
        [('dispositivo_id', '=', dispositivo.id)], order='secuencia').mapped('secuencia')}))
"""


def direccion_del_servidor():
    """Devuelve la primera IP del certificado, que en la red emulada será la del servidor."""
    certificado = x509.load_pem_x509_certificate((SECRETOS / "servidor.crt").read_bytes())
    nombres = certificado.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return next(str(ip) for ip in nombres.get_values_for_type(x509.IPAddress) if not ip.is_loopback)


def clave_del_servidor():
    """Devuelve la clave pública con la que se verifican los acuses."""
    firma = load_pem_private_key((SECRETOS / "firma_servidor.pem").read_bytes(), password=None)
    return public_key_bytes(firma.public_key()).hex()


class ServidorNtp:
    """Servidor NTP de ensayo con un adelanto fijo, en la misma red que nginx."""

    def __init__(self, adelanto):
        self.nombre = "registro-jornada-ensayo-ntp"
        contenedor = compose("ps", "-q", "nginx").strip()
        subprocess.run(
            ["docker", "run", "--rm", "-d", "--name", self.nombre, "--network", f"container:{contenedor}",
             "--entrypoint", "python3", IMAGEN, "-c", NTP % adelanto], capture_output=True, check=True)
        time.sleep(2)

    def apaga(self):
        subprocess.run(["docker", "kill", self.nombre], capture_output=True)
        time.sleep(1)


class Placa:
    """ESP32-S3 emulado, con su puerto serie."""

    def __init__(self, carpeta, servidor):
        contenedor = compose("ps", "-q", "nginx").strip()
        red = servidor.rsplit(".", 1)[0]
        propia = f"{red}.{'77' if servidor != f'{red}.77' else '78'}"
        self.arranca(carpeta, "--network", f"container:{contenedor}", red=[
            "-nic", f"user,model=open_eth,net={red}.0/24,host={servidor},dhcpstart={propia}"])

    def arranca(self, carpeta, *docker, red):
        """Enciende la placa con la flash de la carpeta y espera a la consola."""
        self.salida = open(Path(carpeta) / "serie.txt", "w+b")
        self.nombre = "registro-jornada-ensayo-qemu"
        self.proceso = subprocess.Popen(
            ["docker", "run", "--rm", "-i", "--name", self.nombre, *docker, "-v",
             f"{carpeta}:/flash", IMAGEN, "qemu-system-xtensa", "-M", "esp32s3", "-nographic",
             "-monitor", "none", "-serial", "stdio", "-drive", "file=/flash/flash.bin,if=mtd,format=raw",
             *red],
            stdin=subprocess.PIPE, stdout=self.salida, stderr=subprocess.STDOUT)
        self.leido = 0
        self.espera("jornada>")

    def espera(self, patron, limite=60):
        """Espera el patrón y devuelve lo recibido desde la última llamada."""
        final = time.monotonic() + limite
        while time.monotonic() < final:
            nuevo = Path(self.salida.name).read_bytes()[self.leido:].decode(errors="replace")
            if re.search(patron, nuevo):
                self.leido += len(nuevo.encode()) if "\ufffd" not in nuevo else len(nuevo)
                return nuevo
            time.sleep(0.1)
        raise TimeoutError(nuevo)

    def ordena(self, orden):
        """Escribe una orden en la consola y devuelve su respuesta."""
        for inicio in range(0, len(orden), 64):
            self.proceso.stdin.write(orden[inicio:inicio + 64].encode())
            self.proceso.stdin.flush()
            time.sleep(0.02)
        self.proceso.stdin.write(b"\n")
        self.proceso.stdin.flush()
        return self.espera(r"(?m)^(HECHO|ESP_ERR\w*|ESP_FAIL)\r?\n")

    def estado(self):
        """Devuelve los campos de la orden estado."""
        lineas = self.ordena("estado").replace("\r", "").splitlines()
        return dict(linea.split(" ", 1) for linea in lineas if " " in linea)

    def sincroniza(self):
        """Sincroniza y espera el resultado."""
        self.ordena("sincroniza")
        time.sleep(1)
        while self.estado()["sincronizacion"] == "EN_CURSO":
            time.sleep(1)
        return self.estado()

    def apaga(self):
        """Corta la alimentación sin avisar al firmware."""
        subprocess.run(["docker", "kill", self.nombre], capture_output=True)
        self.proceso.wait()
        self.proceso.stdin.close()
        self.salida.close()


class TestFirmware(unittest.TestCase):
    """Un único recorrido, porque cada paso parte del estado que deja el anterior."""

    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(compose, "down", "-v", "-t", "1")
        compose("run", "--rm", "odoo", "odoo", "-d", BASE, "-i", "registro_jornada_rfid", "--stop-after-init")
        compose("up", "-d", "--wait")

    def comprueba(self, estado, resultado, pendientes):
        self.assertEqual((estado["sincronizacion"], estado["pendientes"]), (resultado, str(pendientes)))

    def enciende(self, carpeta, servidor):
        """Arranca una placa recién grabada y le carga los datos del alta, salvo la clave del servidor."""
        flash = Path(__file__).parents[1] / "build" / "qemu" / "flash.bin"
        (Path(carpeta) / "flash.bin").write_bytes(flash.read_bytes())
        ca = x509.load_pem_x509_certificate((SECRETOS / "ca.crt").read_bytes()).public_bytes(Encoding.DER)
        placa = Placa(carpeta, servidor)
        self.addCleanup(lambda: placa.apaga() if placa.proceso.poll() is None else None)
        self.assertIn("HECHO", placa.ordena("alta"))
        for campo, valor in {
            "tarjeta": "00" * 16, "aplicacion": "010203",
            "seudonimo": (SECRETOS / "seudonimizacion").read_text(), "ca": ca.hex(),
            "url": f"https://{servidor}", "red": "emulada", "clave_red": "emulada",
        }.items():
            self.assertIn("HECHO", placa.ordena(f"carga {campo} {valor}"), campo)
        return placa, placa.estado()

    def test_rf04_alta_sincronizacion_y_corte(self):
        servidor = direccion_del_servidor()
        with tempfile.TemporaryDirectory() as carpeta:
            placa, identidad = self.enciende(carpeta, servidor)
            self.assertIn("HECHO", placa.ordena(f"carga servidor {identidad['clave_publica']}"))
            self.assertIn("HECHO", placa.ordena(f"hora {int(time.time())}"))
            estado = placa.estado()
            self.assertEqual((estado["completa"], estado["pendientes"], estado["fichajes"]), ("1", "1", "0"))
            self.assertIn("ESP_ERR_INVALID_STATE", placa.ordena(f"prepara {'00' * 16}"))

            self.comprueba(placa.sincroniza(), "RECHAZADO", 1)
            consola(ALTA % ("qemu", identidad["identificador"], identidad["clave_publica"]))
            self.comprueba(placa.sincroniza(), "ACUSE_NO_VALIDO", 1)
            placa.ordena(f"carga servidor {clave_del_servidor()}")
            self.comprueba(placa.sincroniza(), "ACEPTADO", 0)
            for campo in ("servidor", "seudonimo", "tarjeta", "aplicacion", "ca", "url"):
                self.assertIn("ESP_ERR_NOT_ALLOWED", placa.ordena(f"carga {campo} 00"), campo)
            self.assertIn("HECHO", placa.ordena("carga clave_red emulada"))

            placa.ordena(f"hora {int(time.time()) - 60}")
            estado = placa.sincroniza()
            self.comprueba(estado, "ACEPTADO", 1)
            self.assertAlmostEqual(int(estado["hora"]), time.time(), delta=5)
            for adelanto, resultado, error in ((3, "ACEPTADO", 3), (30, "RELOJ", -20)):
                ntp = ServidorNtp(adelanto)
                self.addCleanup(ntp.apaga)
                placa.ordena(f"hora {int(time.time()) - 20}")
                estado = placa.sincroniza()
                ntp.apaga()
                self.assertEqual(estado["sincronizacion"], resultado)
                self.assertAlmostEqual(int(estado["hora"]) - time.time(), error, delta=5)
            placa.ordena(f"hora {int(time.time()) - 300}")
            estado = placa.sincroniza()
            self.comprueba(estado, "RELOJ", 0)
            self.assertAlmostEqual(int(estado["hora"]), time.time() - 300, delta=5)

            placa.ordena(f"hora {int(time.time())}")
            exportado = placa.ordena("exporta")
            placa.apaga()
            placa = Placa(carpeta, servidor)
            self.addCleanup(placa.apaga)
            estado = placa.estado()
            self.assertEqual(estado["huella"], identidad["huella"])
            self.assertIn("ESP_ERR_NOT_ALLOWED", placa.ordena("carga servidor 00"))
            self.assertEqual((estado["arranques"], estado["pendientes"]), ("2", "1"))
            self.assertEqual(placa.ordena("exporta").split("registro ")[1], exportado.split("registro ")[1])
            placa.ordena(f"hora {int(time.time())}")
            time.sleep(20)
            self.comprueba(placa.sincroniza(), "ACEPTADO", 0)
            self.assertEqual(placa.estado()["acusada"], "9")
            self.assertIn("ESP_ERR_INVALID_STATE", placa.ordena("alta"))
            for orden in ("baja", "alta", f"carga servidor {identidad['clave_publica']}"):
                self.assertIn("HECHO", placa.ordena(orden), orden)
            self.assertNotEqual(placa.estado()["huella"], identidad["huella"])
        recuento = consola(RECUENTO).split("RECUENTO", 1)[1]
        self.assertEqual(recuento.count("0102" + identidad["identificador"]), 9)

    def test_rf06_varios_lotes(self):
        """Con lotes de 4 registros, cada orden hora añade uno. La última es exacta y no se corrige."""
        servidor = direccion_del_servidor()

        def genera(numero):
            for _ in range(numero):
                self.assertIn("HECHO", placa.ordena(f"hora {round(time.time())}"))
            time.sleep(60)

        def lotes():
            salida = consola(LOTES % identidad["identificador"])
            return json.loads(salida.split("LOTES", 1)[1].splitlines()[0])

        with tempfile.TemporaryDirectory() as carpeta:
            placa, identidad = self.enciende(carpeta, servidor)
            self.assertIn("HECHO", placa.ordena(f"carga servidor {clave_del_servidor()}"))
            consola(ALTA % ("lotes", identidad["identificador"], identidad["clave_publica"]))
            genera(10)
            self.comprueba(placa.sincroniza(), "ACEPTADO", 0)
            self.assertEqual(lotes()["lotes"], [[1, 4], [5, 8], [9, 10]])
            genera(18)
            self.comprueba(placa.sincroniza(), "ACEPTADO", 2)
            self.assertEqual(lotes()["lotes"][3:], [[11, 14], [15, 18], [19, 22], [23, 26]])
            time.sleep(60)
            self.comprueba(placa.sincroniza(), "ACEPTADO", 0)
            placa.apaga()
        self.assertEqual(lotes()["secuencias"], list(range(1, 29)))

    def test_rf09_odoo_tarda_en_responder(self):
        """Lo que tarda Odoo en procesar el lote no cuenta como diferencia con NTP."""
        servidor = direccion_del_servidor()
        with tempfile.TemporaryDirectory() as carpeta:
            placa, identidad = self.enciende(carpeta, servidor)
            self.assertIn("HECHO", placa.ordena(f"carga servidor {clave_del_servidor()}"))
            consola(ALTA % ("lento", identidad["identificador"], identidad["clave_publica"]))
            ntp = ServidorNtp(0)
            self.addCleanup(ntp.apaga)
            self.assertIn("HECHO", placa.ordena(f"hora {round(time.time())}"))
            bloqueo = subprocess.Popen(
                ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", BASE,
                 "-c", RETIENE % identidad["identificador"]], cwd=ODOO, env=ENTORNO, stdout=subprocess.DEVNULL)
            time.sleep(1)
            inicio = time.monotonic()
            estado = placa.sincroniza()
            self.assertEqual(bloqueo.wait(), 0)
            self.assertGreater(time.monotonic() - inicio, 7)
            self.comprueba(estado, "ACEPTADO", 0)
            placa.apaga()


if __name__ == "__main__":
    unittest.main()
