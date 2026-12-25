# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Protocolo de registro encadenado y sincronización autenticada.

Requisitos: Python >= 3.10 y ``cryptography``.

AVISO DE PRODUCCIÓN
-------------------
Las clases de este módulo mantienen el estado en memoria para reproducir el
modelo original. Antes de desplegarlo deben añadirse persistencia transaccional,
control de concurrencia, gestión/rotación de claves, límites de recursos y una
política operativa para cuarentena. La memoria del proceso no es almacenamiento
seguro ni durable.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
import threading
import time
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)

# ---------------------------------------------------------------------------
# Constantes del protocolo y formatos binarios (big-endian).
# No modificar estos formatos sin versionar el protocolo.
# ---------------------------------------------------------------------------
VERSION = 1
SUITE = 1
MAGIC_RECORD = b"REG1"
MAGIC_BATCH = b"LOTE"
MAGIC_ACK = b"ACUS"
MAGIC_PSEUDONYM = b"SEUD1"
STATUS_OK = 1
STATUS_QUARANTINE = 2
RECORD_CLASS_CHECKIN = 1
RECORD_CLASS_INCIDENT = 2
VALID_KINDS = {RECORD_CLASS_CHECKIN: (1, 2), RECORD_CLASS_INCIDENT: (1, 2, 3)}
MIN_TIMESTAMP = 1_767_225_600
MAX_TIMESTAMP = 4_102_444_800
MAX_CLOCK_AHEAD_SECONDS = 120
DEFAULT_NONCE_TTL_SECONDS = 300.0
MAX_LIVE_NONCES = 100
ZERO_HASH = bytes(32)
NONCE_SIZE = 32
DEVICE_ID_SIZE = 16
HASH_SIZE = 32
PUBLIC_KEY_SIZE = 65
SIGNATURE_SIZE = 64
UID_SIZE = 7
MAX_BATCH_RECORDS = 10_000  # límite defensivo; ajustar a la capacidad real.

RECORD = struct.Struct(">BB16sQq32sB")
BATCH = struct.Struct(">4sBB16sQQI32s32sqIQ32s32s")
ACK = struct.Struct(">4sBB16sQQI32sBqq32s")
ITEM_SIZE = RECORD.size + HASH_SIZE  # cada registro viaja con su hash


class ProtocolError(ValueError):
    """Mensaje recibido mal formado o incompatible con el protocolo."""


class SimulatedInterruption(RuntimeError):
    """Interrupción inyectada por el banco de pruebas de resiliencia."""


@dataclass(frozen=True)
class BatchEnvelope:
    """Campos interpretados de un lote firmado por un dispositivo."""

    device_id: bytes
    first_seq: int
    last_seq: int
    count: int
    previous_hash: bytes
    final_hash: bytes
    created_at: int
    boot_counter: int
    acknowledged_seq: int
    previous_ack_hash: bytes
    nonce: bytes


@dataclass
class QuarantinedBatch:
    """Lote custodiado. ``resolution`` guarda el motivo escrito al resolverlo."""

    envelope: BatchEnvelope
    raw: bytes
    signature: bytes
    records: tuple[bytes, ...]
    resolution: Optional[str] = None


@dataclass(frozen=True)
class Acknowledgement:
    """Acuse firmado por el servidor, serializado en el formato A."""

    raw: bytes
    signature: bytes

    @property
    def fields(self) -> tuple:
        return ACK.unpack(self.raw)


# ---------------------------------------------------------------------------
# Primitivas criptográficas.
# ---------------------------------------------------------------------------
def sha256(*parts: bytes) -> bytes:
    """Calcula SHA-256 sobre la concatenación de fragmentos binarios."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part)
    return digest.digest()


def generate_key() -> ec.EllipticCurvePrivateKey:
    """Genera una clave privada ECDSA P-256 mediante el CSPRNG del sistema."""
    return ec.generate_private_key(ec.SECP256R1())


def public_key_bytes(public_key: ec.EllipticCurvePublicKey) -> bytes:
    """Serializa la clave pública como punto sin comprimir, 0x04 || X || Y."""
    return public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )


def load_public_key(raw: bytes) -> ec.EllipticCurvePublicKey:
    """Carga una clave de 65 bytes y comprueba que el punto está en la curva."""
    if len(raw) != PUBLIC_KEY_SIZE:
        raise ProtocolError("Longitud inválida para clave pública")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError as exc:
        raise ProtocolError("Clave pública inválida") from exc


def key_id(public_key: ec.EllipticCurvePublicKey) -> bytes:
    """Devuelve los 8 primeros bytes de SHA-256 de la clave pública."""
    return sha256(public_key_bytes(public_key))[:8]


def card_pseudonym(key: bytes, uid: bytes) -> bytes:
    """Calcula el seudónimo de una tarjeta a partir de su UID de 7 bytes."""
    if len(uid) != UID_SIZE:
        raise ProtocolError("Longitud inválida para UID")
    return hmac.digest(key, MAGIC_PSEUDONYM + uid, "sha256")


def sign(private_key: ec.EllipticCurvePrivateKey, message: bytes) -> bytes:
    """Firma con ECDSA/SHA-256 y devuelve r || s, 64 bytes."""
    r, s = decode_dss_signature(private_key.sign(message, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def verify(public_key: ec.EllipticCurvePublicKey, signature: bytes, message: bytes) -> bool:
    """Verifica una firma r || s de 64 bytes."""
    if len(signature) != SIGNATURE_SIZE:
        return False
    der = encode_dss_signature(int.from_bytes(signature[:32], "big"),
                               int.from_bytes(signature[32:], "big"))
    try:
        public_key.verify(der, message, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def valid_timestamp(timestamp: int, server_time: int) -> bool:
    """Comprueba que la hora está entre el 1/1/2026 y la del servidor más 120 s."""
    return MIN_TIMESTAMP <= timestamp <= server_time + MAX_CLOCK_AHEAD_SECONDS


def valid_fields(record: tuple, server_time: int) -> bool:
    """Valida versión, clase, tipo, tarjeta y hora de un registro."""
    version, record_class, _, _, timestamp, card, kind = record
    return (
        version == VERSION
        and kind in VALID_KINDS.get(record_class, ())
        and (card == ZERO_HASH) == (record_class == RECORD_CLASS_INCIDENT)
        and valid_timestamp(timestamp, server_time)
    )


def _unpack_exact(layout: struct.Struct, raw: bytes, label: str) -> tuple:
    """Desempaqueta únicamente mensajes de longitud exacta."""
    if not isinstance(raw, bytes) or len(raw) != layout.size:
        raise ProtocolError(f"Longitud inválida para {label}")
    try:
        return layout.unpack(raw)
    except struct.error as exc:
        raise ProtocolError(f"Formato inválido para {label}") from exc


# ---------------------------------------------------------------------------
# Servidor: registro de dispositivos, validación y confirmación idempotente.
# ---------------------------------------------------------------------------
class Server:
    """Valida lotes firmados y mantiene la cabeza de cadena por dispositivo.

    El bloqueo protege las transiciones de estado dentro de un único proceso.
    En producción, debe sustituirse/complementarse con transacciones en BBDD.
    """

    def __init__(
        self,
        nonce_ttl_seconds: float = DEFAULT_NONCE_TTL_SECONDS,
        private_key: Optional[ec.EllipticCurvePrivateKey] = None,
    ) -> None:
        """Inicializa el servidor con caducidad para los retos."""
        if nonce_ttl_seconds <= 0:
            raise ValueError("nonce_ttl_seconds debe ser positivo")
        self.nonce_ttl_seconds = float(nonce_ttl_seconds)
        self._private_key = private_key or generate_key()
        self.public_key = self._private_key.public_key()
        self.devices: dict[bytes, ec.EllipticCurvePublicKey] = {}
        self.events: dict[tuple[bytes, int], bytes] = {}
        self.quarantine: list[QuarantinedBatch] = []
        self.acknowledgements: dict[tuple[bytes, int, bytes], Acknowledgement] = {}
        self.accepted: dict[bytes, tuple[int, bytes]] = {}
        self.custodied: dict[bytes, tuple[int, bytes]] = {}
        self.chain: dict[tuple[bytes, int], bytes] = {}
        self.forked: set[bytes] = set()
        self.incidents: list[str] = []
        self.affected: list[int] = []
        self.signature_failures: Counter = Counter()
        self._nonces: dict[bytes, tuple[bytes, float]] = {}
        self._issued: dict[bytes, int] = {}
        self._lock = threading.RLock()

    def register_device(self, device_id: bytes, public_key: bytes) -> None:
        """Registra un dispositivo con su clave de 65 bytes y crea su hash génesis.

        El identificador es inmutable: volver a registrar uno existente con otra
        clave debe tratarse como una operación administrativa explícita.
        """
        if not isinstance(device_id, bytes) or len(device_id) != DEVICE_ID_SIZE:
            raise ProtocolError("Identificador de dispositivo inválido")
        with self._lock:
            if device_id in self.devices:
                raise ProtocolError("El dispositivo ya está registrado")
            self.devices[device_id] = load_public_key(public_key)
            genesis = (0, sha256(b"GEN1", device_id, public_key))
            self.accepted[device_id] = genesis
            self.custodied[device_id] = genesis

    def create_session(self, device_id: bytes, server_time: Optional[int] = None) -> bytes:
        """Emite un reto de un solo uso ligado al dispositivo y anota su hora.

        Al llegar al máximo de retos vivos se descarta el más antiguo.
        """
        with self._lock:
            if device_id not in self.devices:
                raise ProtocolError("Dispositivo no registrado")
            self._purge_expired_nonces()
            live = [nonce for nonce, (owner, _) in self._nonces.items() if owner == device_id]
            if len(live) >= MAX_LIVE_NONCES:
                del self._nonces[live[0]]
            nonce = os.urandom(NONCE_SIZE)
            self._nonces[nonce] = (device_id, time.monotonic())
            if server_time is not None:
                self._issued[nonce] = server_time
        return nonce

    def _purge_expired_nonces(self) -> None:
        """Elimina retos caducados; debe invocarse manteniendo ``_lock``."""
        expiry = time.monotonic() - self.nonce_ttl_seconds
        self._nonces = {nonce: entry for nonce, entry in self._nonces.items()
                        if entry[1] > expiry}

    def _consume_nonce(self, nonce: bytes, device_id: bytes) -> bool:
        """Consume el reto si está vivo y pertenece al dispositivo."""
        self._purge_expired_nonces()
        if self._nonces.get(nonce, (None,))[0] != device_id:
            return False
        del self._nonces[nonce]
        return True

    def in_quarantine(self, device_id: bytes) -> bool:
        """Indica si el dispositivo tiene lotes sin resolver o una cadena distinta."""
        return device_id in self.forked or any(
            batch.envelope.device_id == device_id and batch.resolution is None
            for batch in self.quarantine)

    def resolve_quarantine(self, device_id: bytes, reason: str) -> list[int]:
        """Resuelve el lote pendiente más antiguo y devuelve las secuencias en conflicto.

        Las secuencias nuevas se registran, las idénticas no cambian nada y las
        conflictivas se quedan en el lote sin tocar el registro original.
        """
        if not reason.strip():
            raise ValueError("La resolución exige un motivo escrito")
        with self._lock:
            batch = next((item for item in self.quarantine
                          if item.envelope.device_id == device_id and item.resolution is None), None)
            if batch is None:
                raise ProtocolError("No hay lotes pendientes de resolver")
            conflicts = []
            for sequence, raw in enumerate(batch.records, batch.envelope.first_seq):
                if self.events.setdefault((device_id, sequence), raw) != raw:
                    conflicts.append(sequence)
            if not conflicts and batch.envelope.last_seq > self.accepted[device_id][0]:
                self.accepted[device_id] = (batch.envelope.last_seq, batch.envelope.final_hash)
            batch.resolution = reason
            return conflicts

    def _parse_batch(self, raw: bytes) -> BatchEnvelope:
        fields = _unpack_exact(BATCH, raw, "lote")
        magic, version, suite, device_id, first, last, count, prev_hash, final_hash, created, boot, ack_seq, ack_hash, nonce = fields
        if magic != MAGIC_BATCH or version != VERSION or suite != SUITE:
            raise ProtocolError("Cabecera de lote no admitida")
        if len(prev_hash) != HASH_SIZE or len(final_hash) != HASH_SIZE or len(ack_hash) != HASH_SIZE:
            raise ProtocolError("Hash de lote inválido")
        if len(nonce) != NONCE_SIZE:
            raise ProtocolError("Nonce inválido")
        if count < 1 or count > MAX_BATCH_RECORDS:
            raise ProtocolError("Número de registros fuera de límites")
        if first < 1 or last < first or last - first + 1 != count:
            raise ProtocolError("Rango de secuencia incoherente")
        return BatchEnvelope(device_id, first, last, count, prev_hash, final_hash,
                             created, boot, ack_seq, ack_hash, nonce)

    def _validate_previous_ack(self, device_id: bytes, ack: Optional[Acknowledgement],
                               batch: BatchEnvelope) -> bool:
        """Comprueba que el cliente referencia exactamente su último acuse.

        Evita aceptar como base una confirmación válida pero perteneciente a
        otro dispositivo o a una secuencia/hash distintos.
        """
        if batch.acknowledged_seq == 0:
            return ack is None and batch.previous_ack_hash == ZERO_HASH
        if ack is None or not verify(self.public_key, ack.signature, ack.raw):
            return False
        try:
            fields = _unpack_exact(ACK, ack.raw, "acuse previo")
        except ProtocolError:
            return False
        return (
            fields[0] == MAGIC_ACK
            and fields[1] == VERSION
            and fields[2] == SUITE
            and fields[3] == device_id
            and fields[5] == batch.acknowledged_seq
            and fields[7] == batch.previous_hash
            and sha256(ack.raw) == batch.previous_ack_hash
            # Una cuarentena también es un estado confirmado por el servidor.
            # El dispositivo puede continuar referenciando ese acuse; la
            # política de publicación de eventos sigue siendo independiente.
            and fields[8] in (STATUS_OK, STATUS_QUARANTINE)
        )

    def submit_batch(
        self,
        raw_batch: bytes,
        signature: bytes,
        records: Sequence[bytes],
        previous_ack: Optional[Acknowledgement],
        server_time: int,
        interruption: Optional[str] = None,
    ) -> tuple[str, Optional[Acknowledgement]]:
        """Valida y procesa un lote de forma idempotente.

        Cada elemento de ``records`` son los 67 bytes de un registro y los 32 de
        su hash, que no está firmado y solo señala el primero que no coincide.

        La firma se comprueba antes que el reto, para que un tercero no pueda
        gastar retos con lotes falsos. Un lote en cuarentena se custodia antes
        de firmar su acuse, porque ese acuse autoriza a borrar los registros.
        """
        try:
            batch = self._parse_batch(raw_batch)
        except ProtocolError:
            with self._lock:
                self.incidents.append("formato")
            return "no_integro", None

        with self._lock:
            device_id = batch.device_id
            public_key = self.devices.get(device_id)
            if public_key is None or not verify(public_key, signature, raw_batch):
                known_device = device_id if public_key else None
                self.signature_failures[known_device, server_time // 3600] += 1
                return "firma", None

            if not self._consume_nonce(batch.nonce, device_id):
                return "nonce", None

            duplicate_key = (device_id, batch.last_seq, batch.final_hash)
            if duplicate_key in self.acknowledgements:
                return "repetido", self.acknowledgements[duplicate_key]

            if not self._validate_previous_ack(device_id, previous_ack, batch):
                self.incidents.append("acuse_previo")
                return "no_integro", None

            calculated_hash = batch.previous_hash
            hashes_by_seq = {batch.first_seq - 1: batch.previous_hash}
            fields_are_valid = valid_timestamp(batch.created_at, server_time)
            issued_at = self._issued.pop(batch.nonce, server_time)
            clock_offset = (issued_at - batch.created_at
                            if MIN_TIMESTAMP <= batch.created_at < MAX_TIMESTAMP else 0)

            def mismatch(reason: str, sequence: int = 0) -> tuple[str, None]:
                self.incidents.append(reason)
                self.affected.append(sequence)
                return "no_integro", None

            raw_records = []
            for expected_seq, item in enumerate(records, batch.first_seq):
                if len(item) != ITEM_SIZE:
                    return mismatch("registro_formato", expected_seq)
                raw_record, claimed_hash = item[:RECORD.size], item[RECORD.size:]
                fields = RECORD.unpack(raw_record)
                if fields[2] != device_id or fields[3] != expected_seq:
                    return mismatch("secuencia", expected_seq)
                fields_are_valid = fields_are_valid and valid_fields(fields, server_time)
                calculated_hash = sha256(b"REG1", calculated_hash, raw_record)
                if calculated_hash != claimed_hash:
                    return mismatch("cadena", expected_seq)
                hashes_by_seq[expected_seq] = calculated_hash
                raw_records.append(raw_record)

            if len(records) != batch.count:
                return mismatch("incompleta", batch.first_seq + min(len(records), batch.count))
            if calculated_hash != batch.final_hash:
                return mismatch("cadena")

            current_seq, current_hash = self.custodied[device_id]
            reasons = [] if fields_are_valid else ["campo"]
            if batch.acknowledged_seq > current_seq:
                reasons.append("copia_antigua")
            elif batch.first_seq > current_seq + 1:
                reasons.append("hueco")
            elif batch.last_seq < current_seq:
                if self.chain.get((device_id, batch.last_seq)) != batch.final_hash:
                    reasons.append("bifurcacion")
            elif hashes_by_seq[current_seq] != current_hash:
                reasons.append("bifurcacion")
            forked = "bifurcacion" in reasons
            advances = forked or batch.last_seq > current_seq

            if interruption == "antes_commit":
                raise SimulatedInterruption("Interrupción antes de confirmar el lote")

            self.incidents.extend(reasons)
            if forked:
                self.forked.add(device_id)

            if reasons or self.in_quarantine(device_id):
                status = STATUS_QUARANTINE
                self.quarantine.append(
                    QuarantinedBatch(batch, raw_batch, signature, tuple(raw_records)))
            else:
                status = STATUS_OK
                for sequence, raw_record in enumerate(raw_records, batch.first_seq):
                    self.events.setdefault((device_id, sequence), raw_record)
                if advances:
                    self.accepted[device_id] = (batch.last_seq, batch.final_hash)
            if advances:
                self.custodied[device_id] = (batch.last_seq, batch.final_hash)
                self.chain.update({(device_id, sequence): value
                                   for sequence, value in hashes_by_seq.items()})

            ack_raw = ACK.pack(
                MAGIC_ACK, VERSION, SUITE, batch.device_id,
                batch.first_seq, batch.last_seq, batch.count,
                batch.final_hash, status, server_time,
                clock_offset, batch.nonce,
            )
            acknowledgement = Acknowledgement(ack_raw, sign(self._private_key, ack_raw))
            self.acknowledgements[duplicate_key] = acknowledgement

            if interruption == "tras_commit":
                raise SimulatedInterruption("Interrupción después de confirmar el lote")
            return ("cuarentena" if status == STATUS_QUARANTINE else "ok"), acknowledgement


# ---------------------------------------------------------------------------
# Dispositivo: creación de eventos, hash encadenado y sincronización.
# ---------------------------------------------------------------------------
Mutation = Callable[[bytes, bytes, list[bytes]], tuple[bytes, bytes, list[bytes]]]


class Device:
    """Dispositivo que conserva eventos hasta recibir un acuse válido."""

    def __init__(
        self,
        server: Server,
        device_id: Optional[bytes] = None,
        private_key: Optional[ec.EllipticCurvePrivateKey] = None,
    ) -> None:
        self.device_id = device_id or os.urandom(DEVICE_ID_SIZE)
        self._private_key = private_key or generate_key()
        self.server_public_key = server.public_key
        public_key = public_key_bytes(self._private_key.public_key())
        server.register_device(self.device_id, public_key)
        self.records: list[tuple[bytes, bytes]] = []
        self.acknowledgement: Optional[Acknowledgement] = None
        self.genesis_hash = sha256(b"GEN1", self.device_id, public_key)
        self.boot_counter = 0
        self._lock = threading.RLock()

    def _base(self) -> tuple[int, bytes]:
        """Devuelve la secuencia/hash cubiertos por el último acuse aceptado."""
        if self.acknowledgement is None:
            return 0, self.genesis_hash
        fields = self.acknowledgement.fields
        return fields[5], fields[7]

    def record_event(
        self, timestamp: int, kind: int, interrupted: bool = False,
        record_class: int = RECORD_CLASS_CHECKIN, card: Optional[bytes] = None,
    ) -> bytes:
        """Añade un evento de clase 1 (fichaje) o 2 (incidencia técnica).

        ``kind`` es el subtipo/código del último byte; ``record_class`` ocupa
        el segundo byte del registro, según la definición del protocolo.
        ``card`` es el seudónimo de la tarjeta; sin él se usa uno aleatorio.
        """
        if not isinstance(timestamp, int) or timestamp < 0:
            raise ValueError("timestamp debe ser un entero no negativo")
        if kind not in VALID_KINDS.get(record_class, ()):
            raise ValueError("Clase o tipo de registro no definidos")
        if record_class == RECORD_CLASS_INCIDENT:
            card = ZERO_HASH
        with self._lock:
            if self.records:
                previous_fields = RECORD.unpack(self.records[-1][0])
                sequence, previous_hash = previous_fields[3], self.records[-1][1]
            else:
                sequence, previous_hash = self._base()
            raw = RECORD.pack(VERSION, record_class, self.device_id, sequence + 1,
                              timestamp, card or os.urandom(32), kind)
            if interrupted:
                raise SimulatedInterruption("Interrupción antes de persistir el evento")
            self.records.append((raw, sha256(b"REG1", previous_hash, raw)))
            return raw

    def _clean_confirmed(self) -> None:
        """Elimina localmente solo los eventos cubiertos por el acuse guardado."""
        acknowledged_sequence, _ = self._base()
        self.records = [
            item for item in self.records
            if RECORD.unpack(item[0])[3] > acknowledged_sequence
        ]

    def synchronize(
        self,
        server: Server,
        timestamp: int,
        interruption: Optional[str] = None,
        mutation: Optional[Mutation] = None,
    ) -> str:
        """Envía los eventos pendientes y conserva el acuse tras verificarlo."""
        with self._lock:
            self._clean_confirmed()
            if not self.records:
                return "vacio"

            nonce = server.create_session(self.device_id, timestamp + 2)
            if interruption == "sesion":
                raise SimulatedInterruption("Interrupción tras solicitar sesión")

            base_sequence, base_hash = self._base()
            raw_records = [raw + value for raw, value in self.records]
            first_sequence = base_sequence + 1
            last_sequence = base_sequence + len(raw_records)
            final_hash = self.records[-1][1]
            previous_ack_hash = (sha256(self.acknowledgement.raw)
                                 if self.acknowledgement else ZERO_HASH)
            raw_batch = BATCH.pack(
                MAGIC_BATCH, VERSION, SUITE, self.device_id,
                first_sequence, last_sequence, len(raw_records),
                base_hash, final_hash, timestamp, self.boot_counter,
                base_sequence, previous_ack_hash, nonce,
            )
            signature = sign(self._private_key, raw_batch)
            if mutation is not None:
                raw_batch, signature, raw_records = mutation(raw_batch, signature, raw_records)
            if interruption == "envio":
                raise SimulatedInterruption("Interrupción antes del envío")

            status, acknowledgement = server.submit_batch(
                raw_batch, signature, raw_records, self.acknowledgement,
                timestamp + 3, interruption,
            )
            if acknowledgement is None:
                return status
            if interruption == "acuse_sin_guardar":
                raise SimulatedInterruption("Acuse recibido, pero no persistido")
            if not verify(self.server_public_key, acknowledgement.signature, acknowledgement.raw):
                raise ProtocolError("Firma del acuse no válida")

            ack_fields = _unpack_exact(ACK, acknowledgement.raw, "acuse")
            if (ack_fields[0] != MAGIC_ACK or ack_fields[1] != VERSION
                    or ack_fields[2] != SUITE or ack_fields[3] != self.device_id
                    or ack_fields[5] != last_sequence or ack_fields[7] != final_hash
                    or ack_fields[8] not in (STATUS_OK, STATUS_QUARANTINE)):
                raise ProtocolError("El acuse no corresponde al lote enviado")
            # No se exige igualdad del nonce: ante pérdida del acuse, el
            # servidor devuelve el acuse original, cuyo nonce pertenece a la
            # primera transmisión. La firma ya se ha verificado y la
            # correspondencia se acredita por dispositivo, secuencia y hash.

            self.acknowledgement = acknowledgement
            if interruption == "acuse_guardado":
                raise SimulatedInterruption("Acuse persistido antes de limpiar registros")
            if interruption == "borrado":
                # Simula una eliminación parcial posterior a guardar el acuse.
                self.records = self.records[len(self.records) // 2:]
                raise SimulatedInterruption("Interrupción durante limpieza local")
            self._clean_confirmed()
            return status


# ---------------------------------------------------------------------------
# Ejecución de demostración. Las pruebas completas deben vivir en tests/.
# ---------------------------------------------------------------------------
def run_smoke_test() -> None:
    """Ejecuta un recorrido básico sin modificar el generador aleatorio global."""
    server = Server()
    device = Device(server)
    expected: list[bytes] = []
    for index in range(1, 6):
        expected.append(device.record_event(MIN_TIMESTAMP + index * 60, 1))
    result = device.synchronize(server, MIN_TIMESTAMP + 400)
    received = [server.events[(device.device_id, seq)] for seq in sorted(
        sequence for dev_id, sequence in server.events if dev_id == device.device_id
    )]
    assert result == "ok"
    assert received == expected
    assert not device.records
    print("Prueba básica correcta: 5 eventos confirmados, sin pendientes.")


if __name__ == "__main__":
    run_smoke_test()
