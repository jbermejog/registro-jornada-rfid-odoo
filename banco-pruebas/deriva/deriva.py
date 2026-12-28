# /// script
# requires-python = ">=3.10"
# dependencies = ["pyserial"]
# ///
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Mide contra NTP la deriva del DS3231 en siete días (RNF-03)."""

import argparse
import csv
import hashlib
import html
import json
import math
import platform
import re
import secrets
import socket
import struct
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import serial

LIMITE_S = 2.0
DIAS_MINIMOS = 7.0
TEMPERATURA_MINIMA, TEMPERATURA_MAXIMA = 0.0, 40.0
LECTURAS_MINIMAS = 5
SEGUNDOS_MINIMOS = 5.0
EPOCA_NTP = 2_208_988_800
BAUDIOS = 115200
FIN = rb"(HECHO|ESP_ERR\w*|ESP_FAIL)\r?\n(Command returned[^\n]*\n)?(?=\s*jornada>)"
CAMPOS = [
    "ensayo_id", "inicio_id", "orden", "reloj", "firmware", "utc", "desfase_s", "error_total_s",
    "error_serie_s", "error_ntp_s", "lecturas", "temperatura_c", "servidor_ntp", "puerto_serie",
    "duracion_s", "plataforma", "resultado",
]


class Fallo(Exception):
    """Error que invalida el ensayo."""


@dataclass(frozen=True)
class RespuestaNtp:
    """Diferencia entre UTC y el contador del ordenador, con su cota de error."""

    desfase_s: float
    error_s: float
    retardo_s: float
    estrato: int
    validas: int


@dataclass(frozen=True)
class Lectura:
    """Segundo que dio el reloj y contador del ordenador al pedirlo y al recibirlo."""

    segundo: int
    enviada: float
    recibida: float


@dataclass(frozen=True)
class Medida:
    """Desfase del reloj respecto a UTC y los datos necesarios para recalcularlo."""

    utc: datetime
    desfase_s: float
    error_serie_s: float
    error_ntp_s: float
    duracion_s: float
    referencia: float
    ntp_antes: RespuestaNtp
    ntp_despues: RespuestaNtp
    lecturas: list[Lectura]

    @property
    def error_total_s(self):
        """Suma de las cotas de error serie y NTP."""
        return self.error_serie_s + self.error_ntp_s


def marca_ntp(datos):
    """Convierte una marca NTP de 8 bytes en segundos UTC."""
    segundos, fraccion = struct.unpack("!II", datos)
    return segundos - EPOCA_NTP + fraccion / 2**32


def consulta_ntp(servidor, puerto=123, intentos=8, espera=2.0):
    """Devuelve la respuesta NTP válida con menor retardo."""
    validas = []
    for _ in range(intentos):
        testigo = secrets.token_bytes(8)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as conexion:
                conexion.settimeout(espera)
                conexion.connect((servidor, puerto))
                t1 = time.perf_counter()
                conexion.send(b"\x23" + bytes(39) + testigo)
                paquete = conexion.recv(512)
                t4 = time.perf_counter()
        except OSError:
            continue
        if len(paquete) < 48 or paquete[24:32] != testigo:
            continue
        aviso, version, modo, estrato = paquete[0] >> 6, paquete[0] >> 3 & 7, paquete[0] & 7, paquete[1]
        if aviso == 3 or version not in (3, 4) or modo != 4 or not 1 <= estrato <= 15:
            continue
        t2, t3 = marca_ntp(paquete[32:40]), marca_ntp(paquete[40:48])
        retardo = max(0.0, (t4 - t1) - (t3 - t2))
        validas.append((retardo, ((t2 - t1) + (t3 - t4)) / 2, estrato))
        time.sleep(0.15)
    if not validas:
        raise Fallo(f"{servidor}:{puerto} no da respuestas NTP válidas. Comprueba el DNS y la salida UDP.")
    retardo, desfase, estrato = min(validas)
    return RespuestaNtp(desfase, retardo / 2, retardo, estrato, len(validas))


class Consola:
    """Consola serie del dispositivo. Reinicia la placa si no responde y lo anota en `incidencias`."""

    def __init__(self, puerto):
        self.incidencias = []
        self.recibido = bytearray()
        self.serie = serial.Serial(puerto, BAUDIOS, timeout=0.02, write_timeout=3)
        try:
            time.sleep(0.3)
            self.serie.write(b"\n")
            try:
                self.ordena("estado", 2)
            except Fallo:
                self.reinicia()
        except Exception:
            self.serie.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.serie.close()

    def espera(self, patron, segundos):
        """Lee hasta que aparece el patrón. Devuelve el texto y el instante de recepción."""
        limite = time.perf_counter() + segundos
        while time.perf_counter() < limite:
            self.recibido.extend(self.serie.read(self.serie.in_waiting or 1))
            instante = time.perf_counter()
            if hallado := re.search(patron, self.recibido):
                texto = self.recibido[:hallado.end()].decode(errors="replace")
                del self.recibido[:hallado.end()]
                return texto, instante
        raise Fallo("La placa no responde. Comprueba el puerto, cierra otras consolas y pulsa RESET.")

    def ordena(self, orden, segundos=3):
        """Envía una orden. Devuelve la respuesta y los instantes de envío y de recepción."""
        self.recibido.clear()
        self.serie.reset_input_buffer()
        enviada = time.perf_counter()
        self.serie.write(orden.encode() + b"\n")
        texto, recibida = self.espera(FIN, segundos)
        return texto, enviada, recibida

    def reinicia(self):
        """Reinicia la placa con RTS. El DS3231 sigue contando."""
        self.incidencias.append({
            "utc_ordenador": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "descripcion": "La consola no respondía y se reinició la placa con RTS",
        })
        self.serie.dtr = False
        self.serie.rts = True
        time.sleep(0.2)
        self.serie.rts = False
        self.espera(rb"memoria \w+", 15)
        time.sleep(0.5)
        self.ordena("estado", 5)

    def estado(self):
        """Devuelve el estado del reloj, si la placa está dada de alta y la lectura de la hora."""
        texto, enviada, recibida = self.ordena("estado")
        reloj = re.search(r"^reloj (\w+)", texto, re.M)
        hora = re.search(r"^hora (-?\d+)", texto, re.M)
        if not reloj or not hora:
            raise Fallo("La respuesta de estado no trae el reloj o la hora.")
        return reloj[1], "identificador " in texto, Lectura(int(hora[1]), enviada, recibida)


def acota_desfase(lecturas):
    """Acota la diferencia entre el reloj y el contador del ordenador.

    El reloj da segundos enteros, así que al leer N su hora está en [N, N + 1),
    y la lectura ocurre entre el envío y la recepción.
    """
    minimo = max(lectura.segundo - lectura.recibida for lectura in lecturas)
    maximo = min(lectura.segundo + 1 - lectura.enviada for lectura in lecturas)
    if minimo > maximo:
        raise Fallo("Las lecturas del reloj no son compatibles entre sí. Repite la medida.")
    return minimo, maximo


def adquiere(consola, servidor, puerto_ntp, segundos):
    """Lee el reloj durante unos segundos, entre dos consultas NTP, y calcula su desfase."""
    antes = consulta_ntp(servidor, puerto_ntp)
    lecturas = []
    comienzo = time.perf_counter()
    while time.perf_counter() < comienzo + segundos:
        reloj, _alta, lectura = consola.estado()
        if reloj != "ESP_OK":
            raise Fallo(f"El reloj está en estado {reloj}.")
        lecturas.append(lectura)
        time.sleep(0.01)
    final = time.perf_counter()
    despues = consulta_ntp(servidor, puerto_ntp)
    if len(lecturas) < LECTURAS_MINIMAS:
        raise Fallo(f"Solo hay {len(lecturas)} lecturas y hacen falta {LECTURAS_MINIMAS}.")
    variacion = abs(despues.desfase_s - antes.desfase_s)
    if variacion > antes.error_s + despues.error_s + 0.02:
        raise Fallo("Las consultas NTP de antes y después no son compatibles. Repite la medida.")

    minimo, maximo = acota_desfase(lecturas)
    referencia = (comienzo + final) / 2
    desfase_ntp = (antes.desfase_s + despues.desfase_s) / 2
    return Medida(
        utc=datetime.fromtimestamp(referencia + desfase_ntp, timezone.utc),
        desfase_s=(minimo + maximo) / 2 - desfase_ntp,
        error_serie_s=(maximo - minimo) / 2,
        error_ntp_s=max(antes.error_s, despues.error_s) + variacion / 2,
        duracion_s=final - comienzo,
        referencia=referencia,
        ntp_antes=antes,
        ntp_despues=despues,
        lecturas=lecturas,
    )


def pone_en_hora(consola, desfase_ntp):
    """Pone el reloj en hora al empezar un segundo UTC y comprueba que la acepta."""
    objetivo = math.ceil(time.perf_counter() + desfase_ntp + 0.5)
    time.sleep(objetivo - time.perf_counter() - desfase_ntp)
    consola.ordena(f"hora {objetivo}")
    time.sleep(1)
    reloj, _alta, lectura = consola.estado()
    if reloj != "ESP_OK" or abs(lectura.segundo - lectura.recibida - desfase_ntp) > 2:
        raise Fallo("El reloj no ha aceptado la hora. Revisa las conexiones y la alimentación.")


def evalua(inicio, final):
    """Compara dos medidas del CSV con el límite de RNF-03."""
    segundos = (datetime.fromisoformat(final["utc"]) - datetime.fromisoformat(inicio["utc"])).total_seconds()
    if segundos <= 0:
        raise Fallo("La medida final debe ser posterior al inicio.")
    if inicio["servidor_ntp"] != final["servidor_ntp"]:
        raise Fallo("El inicio y la medida final usan servidores NTP distintos.")
    deriva = float(final["desfase_s"]) - float(inicio["desfase_s"])
    error = float(inicio["error_total_s"]) + float(final["error_total_s"])
    if segundos < DIAS_MINIMOS * 86400:
        resultado = "INTERMEDIO"
    elif abs(deriva) + error < LIMITE_S:
        resultado = "CUMPLIDO"
    elif abs(deriva) - error >= LIMITE_S:
        resultado = "NO_CUMPLIDO"
    else:
        resultado = "NO_CONCLUYENTE"
    return {
        "resultado": resultado,
        "deriva_s": deriva,
        "error_s": error,
        "deriva_ppm": deriva / segundos * 1e6,
        "duracion_dias": segundos / 86400,
    }


def lee_csv(ruta):
    """Devuelve las filas del CSV, o ninguna si aún no existe."""
    if not ruta.exists():
        return []
    with ruta.open(newline="", encoding="utf-8") as fichero:
        lector = csv.DictReader(fichero)
        filas = list(lector)
    if lector.fieldnames != CAMPOS:
        raise Fallo(f"La cabecera de {ruta} no es la esperada.")
    return filas


def anade_csv(ruta, fila):
    """Añade una fila al CSV y escribe la cabecera si es la primera."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not ruta.exists()
    with ruta.open("a", newline="", encoding="utf-8") as fichero:
        escritor = csv.DictWriter(fichero, CAMPOS)
        if nuevo:
            escritor.writeheader()
        escritor.writerow(fila)


def huella(expediente):
    """Calcula el SHA-256 del expediente sin su campo `sha256`."""
    contenido = {clave: valor for clave, valor in expediente.items() if clave != "sha256"}
    canonico = json.dumps(contenido, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonico.encode()).hexdigest()


def forma_informe(expediente):
    """Forma el informe HTML de una medida."""
    medicion, evaluacion = expediente["medicion"], expediente["evaluacion"] or {}
    filas = [
        ("Ensayo", medicion["ensayo_id"]),
        ("Inicio del que parte", medicion["inicio_id"]),
        ("Orden", medicion["orden"]),
        ("Resultado", medicion["resultado"]),
        ("Reloj", medicion["reloj"]),
        ("Firmware", medicion["firmware"]),
        ("Fecha UTC", medicion["utc"]),
        ("Temperatura (°C)", medicion["temperatura_c"]),
        ("Servidor NTP", medicion["servidor_ntp"]),
        ("Lecturas", medicion["lecturas"]),
        ("Desfase (s)", medicion["desfase_s"]),
        ("Cota de error (s)", medicion["error_total_s"]),
    ]
    if evaluacion:
        filas += [
            ("Duración (días)", f"{evaluacion['duracion_dias']:.3f}"),
            ("Deriva (s)", f"{evaluacion['deriva_s']:+.6f}"),
            ("Deriva (ppm)", f"{evaluacion['deriva_ppm']:+.4f}"),
            ("Cota de error de la deriva (s)", f"{evaluacion['error_s']:.6f}"),
        ]
    filas += [("Incidencia", f"{i['utc_ordenador']}: {i['descripcion']}") for i in expediente["incidencias"]]
    filas.append(("SHA-256 del contenido", expediente["sha256"]))
    tabla = "\n".join(f"<tr><th>{html.escape(a)}</th><td>{html.escape(str(b))}</td></tr>" for a, b in filas)
    return f"""<!doctype html>
<html lang="es"><meta charset="utf-8"><title>Deriva del reloj (RNF-03)</title>
<style>body{{font:15px system-ui;max-width:900px;margin:40px auto;padding:0 20px;color:#222}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccc;padding:9px;text-align:left}}
th{{width:38%;background:#f3f5f7}}</style>
<h1>Deriva del reloj (RNF-03)</h1>
<table>
{tabla}
</table>
<p>Se cumple si, tras al menos siete días, la deriva más su cota de error es menor de 2 s.
No es una calibración trazable.</p>
</html>
"""


def guarda(salida, expediente):
    """Escribe el expediente JSON, con su SHA-256, y el informe HTML. Devuelve sus rutas."""
    expediente["sha256"] = huella(expediente)
    identificador = expediente["medicion"]["ensayo_id"]
    evidencia = salida / "evidencias" / f"{identificador}.json"
    informe = salida / "informes" / f"{identificador}.html"
    for ruta in (evidencia, informe):
        ruta.parent.mkdir(parents=True, exist_ok=True)
    evidencia.write_text(
        json.dumps(expediente, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    informe.write_text(forma_informe(expediente), encoding="utf-8")
    return evidencia, informe


def mide(opciones):
    """Hace la medida inicial o la final y guarda el JSON, el HTML y, al final, la fila del CSV.

    El inicio anota antes un `ajuste`, que invalida los inicios anteriores de ese reloj aunque falle después.
    """
    filas, inicio = lee_csv(opciones.fichero), None
    if opciones.orden == "mide":
        inicio = next((fila for fila in reversed(filas)
                       if fila["reloj"] == opciones.reloj and fila["orden"] != "mide"), None)
        if not inicio or inicio["orden"] == "ajuste":
            raise Fallo(f"No hay ningún inicio completo del reloj {opciones.reloj}.")

    with Consola(opciones.puerto) as consola:
        reloj, alta, _lectura = consola.estado()
        if alta:
            raise Fallo("La placa está dada de alta y puede ajustar el reloj. Usa una placa sin alta.")
        if opciones.orden == "inicio":
            desfase_ntp = consulta_ntp(opciones.ntp, opciones.puerto_ntp).desfase_s
            anade_csv(opciones.fichero, {"orden": "ajuste", "reloj": opciones.reloj})
            pone_en_hora(consola, desfase_ntp)
        elif reloj != "ESP_OK":
            raise Fallo(f"El reloj está en estado {reloj}: ha perdido la hora durante el ensayo.")
        medida = adquiere(consola, opciones.ntp, opciones.puerto_ntp, opciones.segundos)

    fila = {
        "ensayo_id": str(uuid.uuid4()),
        "inicio_id": inicio["ensayo_id"] if inicio else "",
        "orden": opciones.orden,
        "reloj": opciones.reloj,
        "firmware": opciones.firmware,
        "utc": medida.utc.isoformat(timespec="microseconds"),
        "desfase_s": f"{medida.desfase_s:.9f}",
        "error_total_s": f"{medida.error_total_s:.9f}",
        "error_serie_s": f"{medida.error_serie_s:.9f}",
        "error_ntp_s": f"{medida.error_ntp_s:.9f}",
        "lecturas": len(medida.lecturas),
        "temperatura_c": f"{opciones.temperatura:.2f}",
        "servidor_ntp": opciones.ntp,
        "puerto_serie": opciones.puerto,
        "duracion_s": f"{medida.duracion_s:.3f}",
        "plataforma": platform.platform(),
        "resultado": "PENDIENTE",
    }
    evaluacion = evalua(inicio, fila) if inicio else None
    if evaluacion:
        fila["resultado"] = evaluacion["resultado"]
    rutas = guarda(opciones.salida, {
        "requisito": {"id": "RNF-03", "limite_s": LIMITE_S, "dias_minimos": DIAS_MINIMOS},
        "medicion": fila,
        "evaluacion": evaluacion,
        "incidencias": consola.incidencias,
        "datos": {
            "python": sys.version,
            "puerto_ntp": opciones.puerto_ntp,
            "ntp_antes": asdict(medida.ntp_antes),
            "ntp_despues": asdict(medida.ntp_despues),
            "referencia": medida.referencia,
            "lecturas": [asdict(lectura) for lectura in medida.lecturas],
        },
    })
    anade_csv(opciones.fichero, fila)

    sys.stdout.write(f"Desfase: {medida.desfase_s:+.6f} s ± {medida.error_total_s:.6f} s\n")
    if evaluacion:
        sys.stdout.write(f"RNF-03: {evaluacion['resultado']}, deriva {evaluacion['deriva_s']:+.6f} s "
                         f"en {evaluacion['duracion_dias']:.3f} días\n")
    sys.stdout.writelines(f"{ruta}\n" for ruta in (*rutas, opciones.fichero))


def informa(opciones):
    """Muestra el resultado de la última medida final, recalculado desde el CSV."""
    filas = lee_csv(opciones.fichero)
    finales = [fila for fila in filas if fila["orden"] == "mide"]
    if not finales:
        raise Fallo("No hay ninguna medida final.")
    final = finales[-1]
    inicio = next(fila for fila in filas if fila["ensayo_id"] == final["inicio_id"])
    sys.stdout.write(json.dumps({"reloj": final["reloj"], **evalua(inicio, final)}, ensure_ascii=False, indent=2) + "\n")


def temperatura(texto):
    """Lee la temperatura y exige el intervalo de RNF-03."""
    valor = float(texto)
    if not TEMPERATURA_MINIMA <= valor <= TEMPERATURA_MAXIMA:
        raise argparse.ArgumentTypeError("RNF-03 exige una temperatura de entre 0 y 40 °C")
    return valor


def duracion(texto):
    """Lee los segundos de adquisición y exige el mínimo."""
    valor = float(texto)
    if not SEGUNDOS_MINIMOS <= valor < math.inf:
        raise argparse.ArgumentTypeError(f"deben ser al menos {SEGUNDOS_MINIMOS:g} segundos")
    return valor


def lee_opciones():
    """Lee los argumentos."""
    argumentos = argparse.ArgumentParser(description=__doc__)
    ordenes = argumentos.add_subparsers(dest="orden", required=True)
    for nombre, ayuda in (("inicio", "pone el reloj en hora y hace la medida inicial"),
                          ("mide", "hace la medida final y la compara con el inicio")):
        orden = ordenes.add_parser(nombre, help=ayuda)
        orden.add_argument("puerto", help="puerto serie, como /dev/cu.wchusbserial10")
        orden.add_argument("--reloj", required=True, help="módulo DS3231 físico, como DS3231SN-2")
        orden.add_argument("--firmware", required=True, help="commit del firmware grabado, como af6bb19")
        orden.add_argument("--temperatura", required=True, type=temperatura, help="temperatura ambiente en °C")
        orden.add_argument("--segundos", type=duracion, default=20.0, help="duración de la adquisición")
        orden.add_argument("--ntp", default="ntp.roa.es", help="servidor NTP")
        orden.add_argument("--puerto-ntp", type=int, default=123, help="puerto UDP del servidor NTP")
        orden.add_argument("--salida", type=Path, default=Path("ensayos"), help="carpeta de evidencias e informes")
        orden.add_argument("--fichero", type=Path, default=Path("ensayos/medidas.csv"), help="CSV de medidas")
    informe = ordenes.add_parser("informe", help="muestra el último resultado")
    informe.add_argument("--fichero", type=Path, default=Path("ensayos/medidas.csv"), help="CSV de medidas")
    return argumentos.parse_args()


def main():
    """Ejecuta la orden y termina con código 1 si el ensayo no es válido."""
    opciones = lee_opciones()
    try:
        informa(opciones) if opciones.orden == "informe" else mide(opciones)
    except (Fallo, OSError) as error:
        sys.exit(f"Ensayo no válido: {error}")


if __name__ == "__main__":
    main()
