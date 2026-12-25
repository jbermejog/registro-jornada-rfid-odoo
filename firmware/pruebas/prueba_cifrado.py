# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Comprueba en QEMU el cifrado de la flash y de NVS (RNF-05), con eFuses emulados.

Usa build/cifrado, que se genera con ``compila_qemu.sh cifrado``. No hace falta Odoo.
"""

import tempfile
import time
import unittest
from pathlib import Path

from prueba_sincroniza import Placa

COMPILADO = Path(__file__).parents[1] / "build" / "cifrado"
# Contenido inicial de los eFuses que usa ESP-IDF: un chip de revisión 0.3 sin programar.
EFUSES = bytes(38) + b"\x0c" + bytes(985)
SECRETO = "5a" * 31 + "c3"
RED = "RED-DE-ENSAYO"


class PlacaCifrada(Placa):
    """Placa emulada sin red y con sus eFuses en un fichero."""

    def __init__(self, carpeta):
        self.arranca(carpeta, red=[
            "-nic", "user,model=open_eth",
            "-drive", "file=/flash/efuses.bin,if=none,format=raw,id=efuse",
            "-global", "driver=nvram.esp32s3.efuse,property=drive,value=efuse"])


class TestCifrado(unittest.TestCase):
    """El volcado de la flash no revela nada y los datos sobreviven a un reinicio."""

    def recorre(self, imagen, carpeta):
        """Da de alta el dispositivo, corta la alimentación y devuelve identidad y volcado."""
        flash = Path(carpeta) / "flash.bin"
        flash.write_bytes(imagen.read_bytes())
        (Path(carpeta) / "efuses.bin").write_bytes(EFUSES)
        placa = PlacaCifrada(carpeta)
        self.addCleanup(lambda: placa.apaga() if placa.proceso.poll() is None else None)
        self.assertIn("HECHO", placa.ordena("alta"))
        self.assertIn("HECHO", placa.ordena(f"carga seudonimo {SECRETO}"))
        self.assertIn("HECHO", placa.ordena(f"carga red {RED}"))
        self.assertIn("HECHO", placa.ordena(f"hora {int(time.time())}"))
        identidad = placa.estado()
        placa.apaga()
        return identidad, flash.read_bytes()

    def visibles(self, identidad, volcado):
        """Indica qué datos se leen en claro."""
        datos = {
            "registro": b"\x01\x02" + bytes.fromhex(identidad["identificador"]),
            "seudonimo": bytes.fromhex(SECRETO), "red": RED.encode(), "programa": b"jornada>"}
        return {nombre for nombre, dato in datos.items() if dato in volcado}

    def test_rnf05_volcado_sin_cifrar(self):
        """Control: sin cifrado se lee todo, así que la búsqueda es válida."""
        with tempfile.TemporaryDirectory() as carpeta:
            identidad, volcado = self.recorre(COMPILADO.parent / "qemu" / "flash.bin", carpeta)
        self.assertEqual(self.visibles(identidad, volcado), {"registro", "seudonimo", "red", "programa"})

    def test_rnf05_volcado_cifrado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            identidad, volcado = self.recorre(COMPILADO / "flash.bin", carpeta)
            self.assertEqual(self.visibles(identidad, volcado), set())
            self.assertNotEqual((Path(carpeta) / "efuses.bin").read_bytes(), EFUSES)
            placa = PlacaCifrada(carpeta)
            self.addCleanup(placa.apaga)
            estado = placa.estado()
        self.assertEqual(estado["huella"], identidad["huella"])
        self.assertEqual((estado["arranques"], estado["pendientes"]), ("2", "1"))


if __name__ == "__main__":
    unittest.main()
