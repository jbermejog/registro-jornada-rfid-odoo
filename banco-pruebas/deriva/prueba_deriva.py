# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Pruebas del ensayo de deriva con una consola, un reloj y un tiempo simulados."""

import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import deriva

UTC = 1_800_000_000.0
DIA = 86400


class Tiempo:
    """Sustituye al módulo time: el tiempo solo avanza al consultarlo o al esperar."""

    def __init__(self):
        self.ahora = 1000.0

    def perf_counter(self):
        self.ahora += 0.0005
        return self.ahora

    def sleep(self, segundos):
        self.ahora += segundos


class Placa:
    """Responde por el puerto serie como la consola del firmware y conserva un DS3231."""

    is_open = True
    dtr = False

    def __init__(self, tiempo):
        self.tiempo, self.salida = tiempo, b""
        self.desfase, self.con_hora, self.dormida, self.alta = 0.0, False, False, False
        self._rts = False

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, valor):
        if self._rts and not valor:
            self.dormida = False
            self.salida += b"pantalla 1 reloj 1 lector 1 memoria ESP_OK\r\njornada> "
        self._rts = valor

    @property
    def in_waiting(self):
        return len(self.salida)

    def read(self, numero):
        self.tiempo.ahora += 0.005
        leido, self.salida = self.salida[:numero], self.salida[numero:]
        return leido

    def reset_input_buffer(self):
        self.salida = b""

    def close(self):
        self.salida = b""

    def write(self, datos):
        if self.dormida:
            return
        linea = datos.decode().strip()
        utc = self.tiempo.ahora + UTC
        respuesta = linea + "\r\n"
        if linea.startswith("hora "):
            self.desfase, self.con_hora = int(linea.split()[1]) - utc, True
            respuesta += "HECHO\r\n"
        elif linea == "estado":
            reloj = "ESP_OK" if self.con_hora else "ESP_ERR_INVALID_STATE"
            identidad = "identificador 00\r\n" if self.alta else ""
            respuesta += (f"{identidad}completa 0\r\nreloj {reloj}\r\nhora {int(utc + self.desfase)}\r\n"
                          "pendientes 1\r\nfichajes 0\r\nacusada 0\r\narranques 1\r\nsincronizacion nunca\r\nHECHO\r\n")
        self.salida += respuesta.encode() + b"jornada> "


class PruebaEnsayo(unittest.TestCase):
    """Recorre las órdenes completas, desde los argumentos hasta los ficheros."""

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.salida = Path(carpeta.name)
        self.fichero = self.salida / "medidas.csv"
        self.tiempo = Tiempo()
        self.placa = Placa(self.tiempo)
        respuesta = deriva.RespuestaNtp(UTC, 0.01, 0.02, 1, 8)
        for objeto, nombre, valor in (
            (deriva, "time", self.tiempo),
            (deriva, "consulta_ntp", lambda *_: respuesta),
            (deriva.serial, "Serial", lambda *_, **__: self.placa),
        ):
            sustituto = mock.patch.object(objeto, nombre, valor)
            sustituto.start()
            self.addCleanup(sustituto.stop)

    def ejecuta(self, *argumentos):
        with mock.patch("sys.argv", ["deriva.py", *argumentos, "--fichero", str(self.fichero)]), \
                contextlib.redirect_stdout(io.StringIO()) as texto, contextlib.redirect_stderr(io.StringIO()):
            deriva.main()
        return texto.getvalue()

    def ordena(self, orden, reloj="A", temperatura="21"):
        self.ejecuta(orden, "PUERTO", "--reloj", reloj, "--firmware", "af6bb19",
                     "--temperatura", temperatura, "--salida", str(self.salida))
        return deriva.lee_csv(self.fichero)[-1]

    def ordenes(self):
        return [fila["orden"] for fila in deriva.lee_csv(self.fichero)]

    def expediente(self, fila):
        return json.loads((self.salida / "evidencias" / f"{fila['ensayo_id']}.json").read_text())

    def test_recorre_inicio_y_mide(self):
        inicio = self.ordena("inicio")
        self.assertEqual(inicio["resultado"], "PENDIENTE")
        self.assertEqual(self.expediente(inicio)["incidencias"], [])

        self.tiempo.sleep(8 * DIA)
        self.placa.desfase += 0.5
        self.placa.dormida = True
        final = self.ordena("mide")
        expediente = self.expediente(final)
        self.assertEqual(final["resultado"], "CUMPLIDO")
        self.assertEqual(final["inicio_id"], inicio["ensayo_id"])
        self.assertEqual((final["reloj"], final["firmware"]), ("A", "af6bb19"))
        self.assertAlmostEqual(expediente["evaluacion"]["deriva_s"], 0.5, delta=expediente["evaluacion"]["error_s"])
        self.assertLess(expediente["evaluacion"]["error_s"], 0.1)
        self.assertEqual(len(expediente["incidencias"]), 1)
        self.assertEqual(expediente["sha256"], deriva.huella(expediente))
        informe = (self.salida / "informes" / f"{final['ensayo_id']}.html").read_text()
        self.assertIn(expediente["sha256"], informe)
        self.assertEqual(json.loads(self.ejecuta("informe"))["resultado"], "CUMPLIDO")

    def test_el_json_permite_recalcular_la_medida(self):
        fila = self.ordena("inicio")
        datos = self.expediente(fila)["datos"]
        minimo, maximo = deriva.acota_desfase([deriva.Lectura(**lectura) for lectura in datos["lecturas"]])
        ntp = (datos["ntp_antes"]["desfase_s"] + datos["ntp_despues"]["desfase_s"]) / 2
        self.assertAlmostEqual((minimo + maximo) / 2 - ntp, float(fila["desfase_s"]), places=6)
        self.assertAlmostEqual(datos["referencia"] + ntp, datetime.fromisoformat(fila["utc"]).timestamp(), places=5)

    def test_mide_rechaza_un_reloj_que_perdio_la_hora(self):
        self.ordena("inicio")
        self.tiempo.sleep(8 * DIA)
        self.placa.con_hora = False
        with self.assertRaisesRegex(SystemExit, "ha perdido la hora"):
            self.ordena("mide")
        self.assertEqual(self.ordenes(), ["ajuste", "inicio"])

    def test_mide_usa_el_inicio_del_mismo_reloj(self):
        inicio = self.ordena("inicio", "A")
        self.ordena("inicio", "B")
        self.tiempo.sleep(DIA)
        self.assertEqual(self.ordena("mide", "A")["inicio_id"], inicio["ensayo_id"])
        with self.assertRaisesRegex(SystemExit, "ningún inicio completo del reloj C"):
            self.ordena("mide", "C")

    def test_un_inicio_incompleto_invalida_el_anterior(self):
        self.ordena("inicio")
        self.tiempo.sleep(8 * DIA)
        self.placa.desfase += 3
        with mock.patch.object(deriva, "adquiere", side_effect=deriva.Fallo("corte")), \
                self.assertRaisesRegex(SystemExit, "corte"):
            self.ordena("inicio")
        with self.assertRaisesRegex(SystemExit, "ningún inicio completo del reloj A"):
            self.ordena("mide")

        repetido = self.ordena("inicio")
        self.tiempo.sleep(8 * DIA)
        self.placa.desfase += 3
        final = self.ordena("mide")
        self.assertEqual((final["inicio_id"], final["resultado"]), (repetido["ensayo_id"], "NO_CUMPLIDO"))

    def test_el_ajuste_se_anota_antes_de_poner_la_hora(self):
        with mock.patch.object(deriva, "pone_en_hora", side_effect=deriva.Fallo("corte")), \
                self.assertRaisesRegex(SystemExit, "corte"):
            self.ordena("inicio")
        self.assertEqual(self.ordenes(), ["ajuste"])

    def test_rechaza_una_placa_dada_de_alta(self):
        self.placa.alta = True
        with self.assertRaisesRegex(SystemExit, "dada de alta"):
            self.ordena("inicio")

    def test_temperatura_de_rnf_03(self):
        for valor in ("-0.1", "40.1", "60", "nan"):
            with self.subTest(valor), self.assertRaises(SystemExit):
                self.ordena("inicio", temperatura=valor)
        self.assertFalse(self.fichero.exists())
        self.ordena("inicio", "A", "0")
        self.ordena("inicio", "A", "40")

    def test_sin_informe_no_hay_fila_de_inicio(self):
        with mock.patch.object(deriva, "forma_informe", side_effect=OSError("disco lleno")), \
                self.assertRaises(SystemExit):
            self.ordena("inicio")
        self.assertEqual(self.ordenes(), ["ajuste"])


class PruebaCalculo(unittest.TestCase):
    """Comprueba la cota del desfase y la regla de decisión."""

    def test_acota_un_reloj_constante(self):
        minimo, maximo = deriva.acota_desfase(
            [deriva.Lectura(109 + i, 99.1 + i, 99.2 + i) for i in range(3)])
        self.assertLessEqual(minimo, 10)
        self.assertGreaterEqual(maximo, 10)

    def test_rechaza_lecturas_incompatibles(self):
        with self.assertRaises(deriva.Fallo):
            deriva.acota_desfase([deriva.Lectura(10, 0.0, 0.01), deriva.Lectura(20, 1.0, 1.01)])

    def evalua(self, desfase, error, dias=8, servidor="a"):
        utc = datetime(2026, 1, 1, tzinfo=timezone.utc)
        inicio = {"utc": utc.isoformat(), "desfase_s": "0", "error_total_s": str(error / 2), "servidor_ntp": "a"}
        final = {"utc": (utc + timedelta(days=dias)).isoformat(), "desfase_s": str(desfase),
                 "error_total_s": str(error / 2), "servidor_ntp": servidor}
        return deriva.evalua(inicio, final)["resultado"]

    def test_decision(self):
        self.assertEqual(self.evalua(0.5, 0.2), "CUMPLIDO")
        self.assertEqual(self.evalua(-2.5, 0.2), "NO_CUMPLIDO")
        self.assertEqual(self.evalua(1.9, 0.3), "NO_CONCLUYENTE")
        self.assertEqual(self.evalua(0.1, 0.01, dias=6.9), "INTERMEDIO")

    def test_rechaza_servidores_distintos(self):
        with self.assertRaises(deriva.Fallo):
            self.evalua(0.1, 0.01, servidor="b")

    def test_rechaza_otra_cabecera(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "medidas.csv"
            ruta.write_text("a,b\n1,2\n")
            with self.assertRaises(deriva.Fallo):
                deriva.lee_csv(ruta)


if __name__ == "__main__":
    unittest.main()
