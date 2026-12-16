# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Genera los vectores de prueba del protocolo, con claves solo de ensayo.

Los retos y las firmas ECDSA cambian en cada ejecución. El resto es fijo.
"""

import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec

from modelo_protocolo import (
    MIN_TIMESTAMP, SUITE, Device, Server, card_pseudonym, key_id, public_key_bytes, sha256,
)

DESTINO = Path(__file__).parent.parent / "vectores" / "v1.json"
UID = bytes.fromhex("04a1b2c3d4e5f6")


def clave_de_ensayo(nombre):
    """Deriva una clave P-256 fija y pública, sin valor fuera de las pruebas."""
    escalar = int.from_bytes(sha256(b"ENSAYO", nombre), "big")
    return ec.derive_private_key(escalar, ec.SECP256R1())


def firmas(clave_publica, firma):
    """Serializa la lista de firmas del conjunto 1."""
    return bytes([1, SUITE]) + key_id(clave_publica) + len(firma).to_bytes(2, "big") + firma


def describe_clave(clave):
    """Devuelve la clave de ensayo en los formatos del protocolo."""
    publica = clave.public_key()
    return {
        "clave_privada": clave.private_numbers().private_value.to_bytes(32, "big").hex(),
        "clave_publica": public_key_bytes(publica).hex(),
        "id_clave": key_id(publica).hex(),
    }


def genera():
    """Recorre dos sincronizaciones, sin acuse previo y con él."""
    clave_servidor, clave_dispositivo = clave_de_ensayo(b"servidor"), clave_de_ensayo(b"dispositivo")
    clave_tarjeta = sha256(b"ENSAYO", b"seudonimo")
    seudonimo = card_pseudonym(clave_tarjeta, UID)
    servidor = Server(private_key=clave_servidor)
    dispositivo = Device(servidor, sha256(b"ENSAYO", b"identificador")[:16], clave_dispositivo)
    registros, cadena, lotes = [], [dispositivo.genesis_hash], []

    def sincroniza(hora):
        previo, enviado = dispositivo.acknowledgement, []
        cadena.extend(h for _, h in dispositivo.records)
        dispositivo.synchronize(servidor, hora, mutation=lambda *lote: enviado.extend(lote) or lote)
        cierre, firma, pendientes = enviado
        acuse = dispositivo.acknowledgement
        anexo = b"\x01" + previo.raw + firmas(clave_servidor.public_key(), previo.signature) if previo else b"\x00"
        lotes.append({
            "cierre": cierre.hex(),
            "firma_cierre": firma.hex(),
            "acuse": acuse.raw.hex(),
            "firma_acuse": acuse.signature.hex(),
            "peticion": (cierre + firmas(clave_dispositivo.public_key(), firma) + b"".join(pendientes) + anexo).hex(),
            "respuesta": (acuse.raw + firmas(clave_servidor.public_key(), acuse.signature) + b"\x00").hex(),
        })

    registros.append(dispositivo.record_event(MIN_TIMESTAMP + 60, 1, card=seudonimo))
    registros.append(dispositivo.record_event(MIN_TIMESTAMP + 120, 3, record_class=2))
    sincroniza(MIN_TIMESTAMP + 180)
    registros.append(dispositivo.record_event(MIN_TIMESTAMP + 240, 2, card=seudonimo))
    sincroniza(MIN_TIMESTAMP + 300)

    return {
        "version": 1,
        "aviso": "Claves de ensayo publicadas. No usar fuera de las pruebas.",
        "dispositivo": {"identificador": dispositivo.device_id.hex(), **describe_clave(clave_dispositivo)},
        "servidor": describe_clave(clave_servidor),
        "tarjeta": {"clave": clave_tarjeta.hex(), "uid": UID.hex(), "seudonimo": seudonimo.hex()},
        "registros": [r.hex() for r in registros],
        "cadena": [h.hex() for h in cadena],
        "lotes": lotes,
    }


if __name__ == "__main__":
    DESTINO.parent.mkdir(exist_ok=True)
    DESTINO.write_text(json.dumps(genera(), indent=2, ensure_ascii=False) + "\n")
