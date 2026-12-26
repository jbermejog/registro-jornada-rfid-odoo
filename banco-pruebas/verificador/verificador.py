# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Comprueba fuera de Odoo que los registros guardados son los que firmó el dispositivo (AM-08)."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

RUTA = Path(__file__).parents[2] / "odoo" / "addons" / "registro_jornada_rfid" / "protocolo.py"


def carga_protocolo():
    """Carga protocolo.py por su ruta, porque el paquete que lo contiene necesita Odoo."""
    especificacion = importlib.util.spec_from_file_location("protocolo", RUTA)
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


protocolo = carga_protocolo()


def lee_lote(mensaje, clave):
    """Verifica la firma y la cadena de un mensaje. Devuelve su cierre y sus registros con su hash."""
    lector = protocolo.Lector(mensaje)
    firmado, cierre, firmas = protocolo.lee_cierre(lector)
    if not protocolo.verifica(clave, firmas, firmado):
        raise ValueError("la firma no es de la clave del acta")
    registros, _previo = protocolo.lee_registros(lector)
    cadena = protocolo.recorre_cadena(cierre, registros)
    return cierre, [(datos, valor) for (datos, _hash), valor in zip(registros, cadena, strict=True)]


def difiere(fila, datos, valor, retenido):
    """Devuelve los campos de la tabla que no salen de los bytes firmados.

    La hora solo puede estar vacía si el lote pasó por cuarentena, porque en uno aceptado todas son válidas.
    """
    campos = protocolo.Registro(*protocolo.REGISTRO.unpack(datos))
    esperado = {
        "datos": datos.hex(), "hash": valor.hex(), "clase": campos.clase, "tipo": campos.tipo,
        "tarjeta": None if campos.tarjeta == protocolo.CEROS else campos.tarjeta.hex()}
    distintos = [nombre for nombre, dato in esperado.items() if fila[nombre] != dato]
    if fila["hora"] != campos.hora and not (retenido and fila["hora"] is None):
        distintos.append("hora")
    return distintos


def comprueba(clave, exportacion, acusada=None):
    """Devuelve los problemas encontrados y los avisos que no lo son."""
    problemas, avisos = [], []
    firmados, retenidos, hashes = {}, set(), {}
    ultima = 0
    for lote in exportacion["lotes"] or []:
        if lote["resultado"] == "rechazado":
            continue
        try:
            cierre, registros = lee_lote(bytes.fromhex(lote["mensaje"]), clave)
        except ValueError as error:
            problemas.append(f"lote {lote['id']}: no válido, {error}")
            continue
        if cierre.primera == 1:
            previo = protocolo.hash_inicial(cierre.dispositivo, clave)
        else:
            previo = hashes.get(cierre.primera - 1)
        if previo is None and not hashes:
            avisos.append(f"lote {lote['id']}: es el primero que se conserva y empieza en {cierre.primera}")
        elif previo is None:
            problemas.append(f"lote {lote['id']}: hueco antes de la secuencia {cierre.primera}")
        elif previo != cierre.hash_previo:
            problemas.append(f"lote {lote['id']}: no enlaza con la secuencia {cierre.primera - 1}")
        retenido = lote["resultado"] == "cuarentena"
        pendiente = retenido and not lote["resuelto"]
        if pendiente:
            avisos.append(f"lote {lote['id']}: sigue en cuarentena, de {cierre.primera} a {cierre.ultima}")
        for secuencia, (datos, valor) in enumerate(registros, cierre.primera):
            hashes.setdefault(secuencia, valor)
            if pendiente:
                retenidos.add(secuencia)
            else:
                firmados.setdefault(secuencia, (datos, valor, retenido))
        ultima = max(ultima, cierre.ultima)

    filas = {fila["secuencia"]: fila for fila in exportacion["registros"] or []}
    for secuencia in sorted(firmados.keys() | filas.keys()):
        if secuencia not in filas:
            problemas.append(f"secuencia {secuencia}: falta en la tabla de registros")
        elif secuencia not in firmados:
            motivo = "su lote sigue en cuarentena" if secuencia in retenidos else "no está en ningún lote firmado"
            problemas.append(f"secuencia {secuencia}: sobra, {motivo}")
        elif distintos := difiere(filas[secuencia], *firmados[secuencia]):
            problemas.append(f"secuencia {secuencia}: distinto en {', '.join(distintos)}")
    if acusada is None:
        avisos.append("sin la última secuencia acusada no se detecta el borrado de los últimos lotes")
    elif acusada > ultima:
        problemas.append(f"faltan los lotes de {ultima + 1} a {acusada}, que el dispositivo tiene acusados")
    return problemas, avisos


def main():
    """Lee los argumentos, muestra el resultado y devuelve el código de salida."""
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("exportacion", type=Path, help="JSON obtenido con exporta.sql")
    argumentos.add_argument("clave", help="clave pública del acta de alta, 65 bytes en hexadecimal")
    argumentos.add_argument("--acusada", type=int, help="línea «acusada» de la orden estado del dispositivo")
    opciones = argumentos.parse_args()
    clave = bytes.fromhex(opciones.clave)
    protocolo.carga_clave_publica(clave)
    problemas, avisos = comprueba(clave, json.loads(opciones.exportacion.read_text()), opciones.acusada)
    sys.stdout.write(f"huella {protocolo.sha256(clave).hex()}\n")
    sys.stdout.writelines(f"AVISO {aviso}\n" for aviso in avisos)
    sys.stdout.writelines(f"PROBLEMA {problema}\n" for problema in problemas)
    sys.stdout.write(f"Problemas: {len(problemas)}\n")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
