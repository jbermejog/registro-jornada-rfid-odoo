# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Pruebas del verificador con lotes firmados por un dispositivo simulado."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec

from verificador import comprueba, protocolo

HORA = protocolo.HORA_MINIMA + 86400
TARJETA = b"\x07" * 32


class Dispositivo:
    """Firma lotes seguidos y forma la exportación que daría Odoo."""

    def __init__(self):
        self.identificador = bytes(range(16))
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.clave = protocolo.bytes_clave_publica(self.privada.public_key())
        self.secuencia, self.hash = 0, protocolo.hash_inicial(self.identificador, self.clave)
        self.exportacion = {"lotes": [], "registros": []}

    def lote(self, numero, resultado="aceptado", resuelto=False, hora=HORA):
        """Añade un lote de fichajes que termina en una incidencia técnica."""
        previo, primera, elementos, filas = self.hash, self.secuencia + 1, [], []
        for i in range(numero):
            self.secuencia += 1
            clase, tarjeta, tipo = (1, TARJETA, 1 + i % 2) if i < numero - 1 else (2, protocolo.CEROS, 3)
            datos = protocolo.REGISTRO.pack(
                1, clase, self.identificador, self.secuencia, hora + self.secuencia, tarjeta, tipo)
            self.hash = protocolo.sha256(b"REG1", self.hash, datos)
            elementos.append(datos + self.hash)
            filas.append({
                "secuencia": self.secuencia, "datos": datos.hex(), "hash": self.hash.hex(), "clase": clase,
                "tipo": tipo, "hora": hora + self.secuencia, "tarjeta": tarjeta.hex() if clase == 1 else None})
        cierre = protocolo.CIERRE.pack(
            b"LOTE", 1, 1, self.identificador, primera, self.secuencia, numero, previo, self.hash, HORA, 0, 0,
            protocolo.CEROS, bytes(32))
        self.exportacion["lotes"].append({
            "id": len(self.exportacion["lotes"]) + 1, "resultado": resultado, "resuelto": resuelto,
            "mensaje": (cierre + protocolo.firma(self.privada, cierre) + b"".join(elementos) + b"\0").hex()})
        if resultado == "aceptado" or resuelto:
            self.exportacion["registros"] += filas


class TestVerificador(unittest.TestCase):
    """Cada caso manipula la exportación como se haría en PostgreSQL."""

    def setUp(self):
        self.dispositivo = Dispositivo()
        for _ in range(3):
            self.dispositivo.lote(4)
        self.exportacion = copy.deepcopy(self.dispositivo.exportacion)
        self.lotes, self.registros = self.exportacion["lotes"], self.exportacion["registros"]

    def problemas(self, clave=None, acusada=None):
        """Devuelve los problemas de la exportación."""
        return comprueba(clave or self.dispositivo.clave, self.exportacion, acusada)[0]

    def test_rf03_sin_manipular(self):
        self.assertEqual(comprueba(self.dispositivo.clave, self.exportacion, 12), ([], []))

    def test_rf03_hora_cambiada(self):
        self.registros[1]["hora"] += 3600
        self.assertEqual(self.problemas(), ["secuencia 2: distinto en hora"])

    def test_rf03_tipo_cambiado_tambien_en_datos(self):
        self.registros[1]["tipo"] = 1
        self.registros[1]["datos"] = self.registros[1]["datos"][:-2] + "01"
        self.assertEqual(self.problemas(), ["secuencia 2: distinto en datos, tipo"])

    def test_rf03_otros_campos_cambiados(self):
        for campo, valor in (
                ("hash", "00" * 32), ("clase", 2), ("tarjeta", "08" * 32), ("tarjeta", None), ("hora", None)):
            with self.subTest(campo=campo, valor=valor):
                self.exportacion = copy.deepcopy(self.dispositivo.exportacion)
                self.exportacion["registros"][0][campo] = valor
                self.assertEqual(self.problemas(), [f"secuencia 1: distinto en {campo}"])

    def test_rf03_registro_borrado(self):
        del self.registros[5]
        self.assertEqual(self.problemas(), ["secuencia 6: falta en la tabla de registros"])

    def test_rf03_registro_inventado(self):
        self.registros.append({**self.registros[0], "secuencia": 13})
        self.assertEqual(self.problemas(), ["secuencia 13: sobra, no está en ningún lote firmado"])

    def test_rf03_mensaje_alterado(self):
        original = bytes.fromhex(self.lotes[1]["mensaje"])
        for posicion in (30, 200, 300, len(original) - 40):
            with self.subTest(posicion=posicion):
                alterado = bytearray(original)
                alterado[posicion] ^= 1
                self.lotes[1]["mensaje"] = alterado.hex()
                self.assertIn("lote 2: no válido", self.problemas()[0])

    def test_rf03_lote_intermedio_borrado(self):
        del self.lotes[1], self.registros[4:8]
        self.assertEqual(self.problemas(), ["lote 3: hueco antes de la secuencia 9"])

    def test_rf08_ultimo_lote_borrado(self):
        """Solo lo revela la secuencia que conserva el dispositivo (AM-14)."""
        del self.lotes[2], self.registros[8:]
        self.assertEqual(self.problemas(), [])
        self.assertEqual(
            self.problemas(acusada=12), ["faltan los lotes de 9 a 12, que el dispositivo tiene acusados"])

    def test_rf03_clave_de_otro_dispositivo(self):
        problemas = self.problemas(Dispositivo().clave)
        self.assertEqual(sum("la firma no es de la clave del acta" in p for p in problemas), 3)

    def test_rnf14_primeros_lotes_borrados_por_plazo(self):
        del self.lotes[0], self.registros[:4]
        problemas, avisos = comprueba(self.dispositivo.clave, self.exportacion, 12)
        self.assertEqual((problemas, len(avisos)), ([], 1))

    def test_rf08_cuarentena(self):
        self.dispositivo.lote(4, "cuarentena")
        self.exportacion = copy.deepcopy(self.dispositivo.exportacion)
        self.assertEqual(self.problemas(), [])
        self.exportacion["registros"].append({**self.registros[0], "secuencia": 13})
        self.assertEqual(self.problemas(), ["secuencia 13: sobra, su lote sigue en cuarentena"])

    def test_rf08_cuarentena_resuelta_con_hora_no_valida(self):
        self.dispositivo.lote(4, "cuarentena", resuelto=True, hora=HORA + 10**8)
        self.exportacion = self.dispositivo.exportacion
        for registro in self.exportacion["registros"][12:]:
            registro["hora"] = None
        self.assertEqual(self.problemas(), [])

    def test_rf05_solape_y_rechazado(self):
        self.lotes.insert(1, {**self.lotes[0], "id": 9})
        self.lotes.insert(0, {"id": 8, "resultado": "rechazado", "resuelto": False, "mensaje": "00"})
        self.assertEqual(self.problemas(), [])

    def test_rf03_codigo_de_salida(self):
        with tempfile.TemporaryDirectory() as carpeta:
            fichero = Path(carpeta) / "exportacion.json"
            for esperado in (0, 1):
                fichero.write_text(json.dumps(self.exportacion))
                orden = [sys.executable, "verificador.py", fichero, self.dispositivo.clave.hex(), "--acusada", "12"]
                resultado = subprocess.run(orden, cwd=Path(__file__).parent, capture_output=True, text=True)
                self.assertEqual(resultado.returncode, esperado, resultado.stderr)
                self.assertIn(f"Problemas: {esperado}", resultado.stdout)
                del self.registros[0]


if __name__ == "__main__":
    unittest.main()
