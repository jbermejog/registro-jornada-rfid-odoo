# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Formatos, cadena y firmas de docs/protocolo.md. No depende de Odoo."""

import hashlib
import hmac
import struct
from typing import NamedTuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)

VERSION = 1
CEROS = bytes(32)
FICHAJE, INCIDENCIA = 1, 2
ENTRADA, SALIDA = 1, 2
TIPOS = {FICHAJE: (ENTRADA, SALIDA), INCIDENCIA: (1, 2, 3)}
PARADA, AJUSTE, REINICIO = 1, 2, 3
ACEPTADO, CUARENTENA = 1, 2
HORA_MINIMA = 1_767_225_600
HORA_MAXIMA = 4_102_444_800
ADELANTO_MAXIMO = 120
MAX_REGISTROS = 10_000
MAX_SECUENCIA = 2**63 - 1

ECDSA_P256 = 1
LONGITUD_FIRMA = {ECDSA_P256: 64}
CONJUNTOS = {1: (ECDSA_P256,)}

SESION = struct.Struct(">4sB16s")
RETO = struct.Struct(">4sB32s")
REGISTRO = struct.Struct(">BB16sQq32sB")
CIERRE = struct.Struct(">4sBB16sQQI32s32sqIQ32s32s")
ACUSE = struct.Struct(">4sBB16sQQI32sBqq32s")
FIRMA = struct.Struct(">B8sH")
ELEMENTO = REGISTRO.size + 32

MAX_FIRMAS = 1 + FIRMA.size + LONGITUD_FIRMA[ECDSA_P256]
MAX_MENSAJE = CIERRE.size + ACUSE.size + 2 * MAX_FIRMAS + 1 + MAX_REGISTROS * ELEMENTO


class MensajeNoValido(ValueError):
    """El mensaje no cumple el formato del protocolo."""


class RegistrosNoCoinciden(ValueError):
    """Los registros no son los que cubre el cierre firmado."""

    def __init__(self, motivo, secuencia=0):
        super().__init__(motivo)
        self.motivo = motivo
        self.secuencia = secuencia


class Registro(NamedTuple):
    """Campos de un registro de 67 bytes."""

    version: int
    clase: int
    dispositivo: bytes
    secuencia: int
    hora: int
    tarjeta: bytes
    tipo: int


class Cierre(NamedTuple):
    """Campos del cierre de lote de 190 bytes."""

    marca: bytes
    version: int
    conjunto: int
    dispositivo: bytes
    primera: int
    ultima: int
    numero: int
    hash_previo: bytes
    hash_final: bytes
    hora: int
    arranques: int
    secuencia_acuse: int
    hash_acuse: bytes
    reto: bytes


class Acuse(NamedTuple):
    """Campos del acuse de 123 bytes."""

    marca: bytes
    version: int
    conjunto: int
    dispositivo: bytes
    primera: int
    ultima: int
    numero: int
    hash_final: bytes
    estado: int
    hora: int
    desfase: int
    reto: bytes


class Lector:
    """Consume un mensaje de principio a fin y rechaza lo que falte o sobre."""

    def __init__(self, datos):
        self.datos = datos
        self.posicion = 0

    def lee(self, longitud):
        """Devuelve los siguientes bytes."""
        fin = self.posicion + longitud
        if fin > len(self.datos):
            raise MensajeNoValido("Mensaje incompleto")
        trozo = self.datos[self.posicion:fin]
        self.posicion = fin
        return trozo

    def lee_firmas(self, conjunto):
        """Lee las firmas exigidas por el conjunto, en su orden."""
        algoritmos = CONJUNTOS[conjunto]
        if self.lee(1)[0] != len(algoritmos):
            raise MensajeNoValido("Número de firmas incorrecto")
        firmas = []
        for esperado in algoritmos:
            algoritmo, clave, longitud = FIRMA.unpack(self.lee(FIRMA.size))
            if algoritmo != esperado or longitud != LONGITUD_FIRMA[algoritmo]:
                raise MensajeNoValido("Firma no admitida")
            firmas.append((algoritmo, clave, self.lee(longitud)))
        return firmas

    def quedan(self):
        """Devuelve cuántos bytes faltan por leer."""
        return len(self.datos) - self.posicion

    def termina(self):
        """Comprueba que no sobran bytes."""
        if self.posicion != len(self.datos):
            raise MensajeNoValido("Sobran bytes")


def sha256(*partes):
    """Calcula SHA-256 sobre la concatenación de las partes."""
    return hashlib.sha256(b"".join(partes)).digest()


def carga_clave_publica(datos):
    """Carga una clave de 65 bytes y comprueba que el punto está en la curva."""
    if len(datos) != 65:
        raise MensajeNoValido("La clave pública debe tener 65 bytes")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), datos)
    except ValueError as error:
        raise MensajeNoValido("La clave pública no es un punto de la curva") from error


def bytes_clave_publica(clave):
    """Serializa una clave pública como 0x04 || X || Y."""
    return clave.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def id_clave(clave_publica):
    """Devuelve el identificador de una clave pública de 65 bytes."""
    return sha256(clave_publica)[:8]


def seudonimo(clave, uid):
    """Calcula el seudónimo de una tarjeta a partir de su UID de 7 bytes."""
    if len(uid) != 7:
        raise MensajeNoValido("El UID debe tener 7 bytes")
    return hmac.digest(clave, b"SEUD1" + uid, "sha256")


def firma(clave_privada, mensaje):
    """Firma un mensaje y devuelve la lista de firmas del conjunto 1."""
    r, s = decode_dss_signature(clave_privada.sign(mensaje, ec.ECDSA(hashes.SHA256())))
    clave = id_clave(bytes_clave_publica(clave_privada.public_key()))
    return (b"\x01" + FIRMA.pack(ECDSA_P256, clave, 64)
            + r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def verifica(clave_publica, firmas, mensaje):
    """Comprueba que todas las firmas son válidas y de la clave indicada."""
    publica = carga_clave_publica(clave_publica)
    for _algoritmo, clave, valor in firmas:
        if clave != id_clave(clave_publica):
            return False
        der = encode_dss_signature(
            int.from_bytes(valor[:32], "big"), int.from_bytes(valor[32:], "big"))
        try:
            publica.verify(der, mensaje, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
    return True


def hash_inicial(dispositivo, clave_publica):
    """Calcula h(0)."""
    return sha256(b"GEN1", dispositivo, clave_publica)


def lee_sesion(cuerpo):
    """Devuelve el identificador del dispositivo que pide un reto."""
    if len(cuerpo) != SESION.size:
        raise MensajeNoValido("Longitud incorrecta")
    marca, version, dispositivo = SESION.unpack(cuerpo)
    if marca != b"SESI" or version != VERSION:
        raise MensajeNoValido("Cabecera no admitida")
    return dispositivo


def crea_reto(reto):
    """Forma la respuesta de /sesion."""
    return RETO.pack(b"RETO", VERSION, reto)


def lee_cierre(lector):
    """Lee el cierre y sus firmas. Devuelve los bytes firmados, los campos y las firmas."""
    datos = lector.lee(CIERRE.size)
    cierre = Cierre(*CIERRE.unpack(datos))
    if cierre.marca != b"LOTE" or cierre.version != VERSION or cierre.conjunto not in CONJUNTOS:
        raise MensajeNoValido("Cabecera no admitida")
    if not (1 <= cierre.numero <= MAX_REGISTROS
            and 1 <= cierre.primera <= cierre.ultima <= MAX_SECUENCIA
            and cierre.ultima - cierre.primera + 1 == cierre.numero):
        raise MensajeNoValido("Rango de secuencias incoherente")
    return datos, cierre, lector.lee_firmas(cierre.conjunto)


def lee_registros(lector):
    """Lee los registros con sus hashes y el acuse previo, que puede faltar, hasta el final.

    El número de registros sale de la longitud y no del cierre, para poder señalar cuál falta.
    """
    resto = lector.quedan() - 1
    if resto % ELEMENTO == (ACUSE.size + MAX_FIRMAS) % ELEMENTO:
        resto -= ACUSE.size + MAX_FIRMAS
    if resto < 0 or resto % ELEMENTO:
        raise MensajeNoValido("Longitud incorrecta")
    registros = [
        (lector.lee(REGISTRO.size), lector.lee(32)) for _ in range(resto // ELEMENTO)]
    hay_acuse = lector.lee(1)[0]
    if hay_acuse > 1:
        raise MensajeNoValido("Indicador de acuse no admitido")
    previo = None
    if hay_acuse:
        datos = lector.lee(ACUSE.size)
        conjunto = Acuse(*ACUSE.unpack(datos)).conjunto
        if conjunto not in CONJUNTOS:
            raise MensajeNoValido("Conjunto no admitido")
        previo = datos, lector.lee_firmas(conjunto)
    lector.termina()
    return registros, previo


def acuse_previo_valido(cierre, previo, clave_servidor):
    """Comprueba que el acuse adjunto es el que declara el cierre."""
    if cierre.secuencia_acuse == 0:
        return previo is None and cierre.hash_acuse == CEROS
    if previo is None:
        return False
    datos, firmas = previo
    acuse = Acuse(*ACUSE.unpack(datos))
    return (
        verifica(clave_servidor, firmas, datos)
        and acuse.marca == b"ACUS"
        and acuse.version == VERSION
        and acuse.dispositivo == cierre.dispositivo
        and acuse.ultima == cierre.secuencia_acuse
        and acuse.hash_final == cierre.hash_previo
        and sha256(datos) == cierre.hash_acuse
    )


def recorre_cadena(cierre, registros):
    """Comprueba los registros contra el cierre y devuelve el hash de cada uno.

    Los hashes recibidos no están firmados. Solo señalan el primer registro que no coincide.
    """
    anterior, cadena = cierre.hash_previo, []
    for secuencia, (datos, recibido) in enumerate(registros, cierre.primera):
        registro = Registro(*REGISTRO.unpack(datos))
        if registro.dispositivo != cierre.dispositivo or registro.secuencia != secuencia:
            raise RegistrosNoCoinciden("secuencia", secuencia)
        anterior = sha256(b"REG1", anterior, datos)
        if anterior != recibido:
            raise RegistrosNoCoinciden("cadena", secuencia)
        cadena.append(anterior)
    if len(registros) != cierre.numero:
        raise RegistrosNoCoinciden(
            "incompleta", cierre.primera + min(len(registros), cierre.numero))
    if anterior != cierre.hash_final:
        raise RegistrosNoCoinciden("cadena")
    return cadena


def hora_valida(hora, hora_servidor):
    """Comprueba que la hora está entre el 1/1/2026 y la del servidor más 120 s."""
    return HORA_MINIMA <= hora <= hora_servidor + ADELANTO_MAXIMO


def campos_validos(registro, hora_servidor):
    """Valida versión, clase, tipo, tarjeta y hora de un registro."""
    return (
        registro.version == VERSION
        and registro.tipo in TIPOS.get(registro.clase, ())
        and (registro.tarjeta == CEROS) == (registro.clase == INCIDENCIA)
        and hora_valida(registro.hora, hora_servidor)
    )


def crea_acuse(cierre, estado, hora_servidor, emision):
    """Forma los 123 bytes del acuse.

    El desfase es la hora de emisión del reto menos la del cierre, para no contar lo que tarda en
    llegar el lote. Vale 0 si la hora del cierre queda fuera del intervalo del DS3231.
    """
    desfase = emision - cierre.hora if HORA_MINIMA <= cierre.hora < HORA_MAXIMA else 0
    return ACUSE.pack(
        b"ACUS", VERSION, cierre.conjunto, cierre.dispositivo, cierre.primera, cierre.ultima,
        cierre.numero, cierre.hash_final, estado, hora_servidor, desfase, cierre.reto)
