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
import os
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

# ---------------------------------------------------------------------------
# Constantes del protocolo y formatos binarios (big-endian).
# No modificar estos formatos sin versionar el protocolo.
# ---------------------------------------------------------------------------
VERSION = 1
SUITE = 1
MAGIC_RECORD = b"REG1"
MAGIC_BATCH = b"LOTE"
MAGIC_ACK = b"ACUS"
STATUS_OK = 1
STATUS_QUARANTINE = 2
RECORD_CLASS_CHECKIN = 1
RECORD_CLASS_INCIDENT = 2
VALID_RECORD_CLASSES = frozenset({RECORD_CLASS_CHECKIN, RECORD_CLASS_INCIDENT})
DEFAULT_NONCE_TTL_SECONDS = 300.0
ZERO_HASH = bytes(32)
NONCE_SIZE = 32
DEVICE_ID_SIZE = 16
HASH_SIZE = 32
MAX_BATCH_RECORDS = 10_000  # límite defensivo; ajustar a la capacidad real.

RECORD = struct.Struct(">BB16sQq32sB")
BATCH = struct.Struct(">4sBB16sQQI32s32sqIQ32s32s")
ACK = struct.Struct(">4sBB16sQQI32sBqq32s")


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


def public_key_der(public_key: ec.EllipticCurvePublicKey) -> bytes:
    """Serializa la clave pública como SubjectPublicKeyInfo DER."""
    return public_key.public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def sign(private_key: ec.EllipticCurvePrivateKey, message: bytes) -> bytes:
    """Firma un mensaje con ECDSA/SHA-256."""
    return private_key.sign(message, ec.ECDSA(hashes.SHA256()))


def verify(public_key: ec.EllipticCurvePublicKey, signature: bytes, message: bytes) -> bool:
    """Verifica una firma; una firma inválida nunca se propaga como excepción."""
    try:
        public_key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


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

    def __init__(self, nonce_ttl_seconds: float = DEFAULT_NONCE_TTL_SECONDS) -> None:
        """Inicializa el servidor con caducidad para los retos."""
        if nonce_ttl_seconds <= 0:
            raise ValueError("nonce_ttl_seconds debe ser positivo")
        self.nonce_ttl_seconds = float(nonce_ttl_seconds)
        self._private_key = generate_key()
        self.public_key = self._private_key.public_key()
        self.devices: dict[bytes, ec.EllipticCurvePublicKey] = {}
        self.events: dict[tuple[bytes, int], bytes] = {}
        # Custodia separada para registros íntegros aún no publicables.
        self.quarantine_records: dict[tuple[bytes, int], bytes] = {}
        self.acknowledgements: dict[tuple[bytes, int, bytes], Acknowledgement] = {}
        self.heads: dict[bytes, tuple[int, bytes]] = {}
        self.quarantined: set[bytes] = set()
        self.incidents: list[str] = []
        # nonce -> instante monotónico de emisión.
        self._nonces: dict[bytes, float] = {}
        self._lock = threading.RLock()

    def register_device(self, device_id: bytes, public_key: ec.EllipticCurvePublicKey) -> None:
        """Registra un dispositivo y crea su hash génesis.

        El identificador es inmutable: volver a registrar uno existente con otra
        clave debe tratarse como una operación administrativa explícita.
        """
        if not isinstance(device_id, bytes) or len(device_id) != DEVICE_ID_SIZE:
            raise ProtocolError("Identificador de dispositivo inválido")
        with self._lock:
            if device_id in self.devices:
                raise ProtocolError("El dispositivo ya está registrado")
            self.devices[device_id] = public_key
            self.heads[device_id] = (0, sha256(b"GEN1", device_id, public_key_der(public_key)))

    def create_session(self) -> bytes:
        """Emite un reto aleatorio de un solo uso con caducidad configurada."""
        nonce = os.urandom(NONCE_SIZE)
        with self._lock:
            self._purge_expired_nonces()
            self._nonces[nonce] = time.monotonic()
        return nonce

    def _purge_expired_nonces(self, now: Optional[float] = None) -> None:
        """Elimina retos caducados; debe invocarse manteniendo ``_lock``."""
        current = time.monotonic() if now is None else now
        expiry = current - self.nonce_ttl_seconds
        for nonce, issued_at in list(self._nonces.items()):
            if issued_at <= expiry:
                del self._nonces[nonce]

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

        Los mensajes mal formados se rechazan antes de mutar el estado. El nonce
        solo se consume después de autenticar la firma, evitando que un tercero
        pueda invalidar sesiones enviando sobres falsificados.
        """
        try:
            batch = self._parse_batch(raw_batch)
        except ProtocolError:
            with self._lock:
                self.incidents.append("formato")
            return "no_integro", None

        with self._lock:
            public_key = self.devices.get(batch.device_id)
            if public_key is None or not verify(public_key, signature, raw_batch):
                self.incidents.append("firma")
                return "firma", None

            # Cada envío autenticado consume su reto, incluso si es un lote
            # repetido. Así los reintentos no dejan retos huérfanos acumulados.
            now_monotonic = time.monotonic()
            self._purge_expired_nonces(now_monotonic)
            issued_at = self._nonces.get(batch.nonce)
            if issued_at is None or now_monotonic - issued_at > self.nonce_ttl_seconds:
                self._nonces.pop(batch.nonce, None)
                return "nonce", None
            del self._nonces[batch.nonce]

            # Idempotencia: devolver el acuse original; su nonce es histórico.
            duplicate_key = (batch.device_id, batch.last_seq, batch.final_hash)
            if duplicate_key in self.acknowledgements:
                return "repetido", self.acknowledgements[duplicate_key]

            if not self._validate_previous_ack(batch.device_id, previous_ack, batch):
                self.incidents.append("acuse_previo")
                return "no_integro", None

            if len(records) != batch.count:
                self.incidents.append("truncado")
                return "no_integro", None

            current_seq, current_hash = self.heads[batch.device_id]
            calculated_hash = batch.previous_hash
            hashes_by_seq = {batch.first_seq - 1: batch.previous_hash}
            parsed_records: list[tuple[int, bytes]] = []

            # Se validan todos los registros antes de escribir ninguno.
            for offset, raw_record in enumerate(records):
                try:
                    fields = _unpack_exact(RECORD, raw_record, "registro")
                except ProtocolError:
                    self.incidents.append("registro_formato")
                    return "no_integro", None
                record_version, record_class, record_device, sequence, timestamp, _random, kind = fields
                expected_seq = batch.first_seq + offset
                # El segundo byte es la clase funcional: 1 fichaje, 2 incidencia.
                if (record_version != VERSION
                        or record_class not in VALID_RECORD_CLASSES
                        or record_device != batch.device_id or sequence != expected_seq):
                    self.incidents.append("secuencia")
                    return "no_integro", None
                calculated_hash = sha256(b"REG1", calculated_hash, raw_record)
                hashes_by_seq[sequence] = calculated_hash
                parsed_records.append((sequence, raw_record))

            if calculated_hash != batch.final_hash:
                self.incidents.append("cadena")
                return "no_integro", None

            # Detecta huecos y bifurcaciones respecto de la cabeza conocida.
            reason: Optional[str] = None
            if batch.first_seq > current_seq + 1:
                reason = "hueco"
            elif hashes_by_seq.get(current_seq) != current_hash:
                reason = "bifurcacion"

            if interruption == "antes_commit":
                raise SimulatedInterruption("Interrupción antes de confirmar el lote")

            if reason:
                self.incidents.append(reason)
                self.quarantined.add(batch.device_id)

            status = STATUS_QUARANTINE if batch.device_id in self.quarantined else STATUS_OK

            # Un lote íntegro puede avanzar la cabeza incluso si queda en
            # cuarentena por discontinuidad; los eventos no se publican.
            if reason in (None, "hueco"):
                self.heads[batch.device_id] = (batch.last_seq, batch.final_hash)

            # Prevalidación completa antes de escribir: evita inserciones
            # parciales si el estado previo contiene una colisión inesperada.
            collision = any(
                sequence > current_seq
                and (batch.device_id, sequence) in self.events
                and self.events[(batch.device_id, sequence)] != raw_record
                for sequence, raw_record in parsed_records
            )
            if collision:
                self.quarantined.add(batch.device_id)
                self.incidents.append("colision_evento")
                status = STATUS_QUARANTINE

            if status == STATUS_QUARANTINE:
                # Custodia antes de firmar/devolver el acuse. El dispositivo
                # puede limpiar su copia local sin provocar pérdida de datos.
                for sequence, raw_record in parsed_records:
                    key = (batch.device_id, sequence)
                    existing = self.quarantine_records.get(key)
                    if existing is not None and existing != raw_record:
                        raise ProtocolError("Colisión en almacén de cuarentena")
                    self.quarantine_records[key] = raw_record
            else:
                for sequence, raw_record in parsed_records:
                    if sequence > current_seq:
                        self.events[(batch.device_id, sequence)] = raw_record

            ack_raw = ACK.pack(
                MAGIC_ACK, VERSION, SUITE, batch.device_id,
                batch.first_seq, batch.last_seq, batch.count,
                batch.final_hash, status, server_time,
                server_time - batch.created_at, batch.nonce,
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

    def __init__(self, server: Server) -> None:
        self.device_id = os.urandom(DEVICE_ID_SIZE)
        self._private_key = generate_key()
        self.server_public_key = server.public_key
        server.register_device(self.device_id, self._private_key.public_key())
        self.records: list[tuple[bytes, bytes]] = []
        self.acknowledgement: Optional[Acknowledgement] = None
        self.genesis_hash = sha256(b"GEN1", self.device_id,
                                   public_key_der(self._private_key.public_key()))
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
        record_class: int = RECORD_CLASS_CHECKIN,
    ) -> bytes:
        """Añade un evento de clase 1 (fichaje) o 2 (incidencia técnica).

        ``kind`` es el subtipo/código del último byte; ``record_class`` ocupa
        el segundo byte del registro, según la definición del protocolo.
        """
        if not isinstance(timestamp, int) or timestamp < 0:
            raise ValueError("timestamp debe ser un entero no negativo")
        if not 0 <= kind <= 255:
            raise ValueError("kind debe estar entre 0 y 255")
        if record_class not in VALID_RECORD_CLASSES:
            raise ValueError("record_class debe ser 1 (fichaje) o 2 (incidencia)")
        with self._lock:
            if self.records:
                previous_fields = RECORD.unpack(self.records[-1][0])
                sequence, previous_hash = previous_fields[3], self.records[-1][1]
            else:
                sequence, previous_hash = self._base()
            raw = RECORD.pack(VERSION, record_class, self.device_id, sequence + 1,
                              timestamp, os.urandom(32), kind)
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

            nonce = server.create_session()
            if interruption == "sesion":
                raise SimulatedInterruption("Interrupción tras solicitar sesión")

            base_sequence, base_hash = self._base()
            raw_records = [raw for raw, _ in self.records]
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
        expected.append(device.record_event(index * 60, 1))
    result = device.synchronize(server, 400)
    received = [server.events[(device.device_id, seq)] for seq in sorted(
        sequence for dev_id, sequence in server.events if dev_id == device.device_id
    )]
    assert result == "ok"
    assert received == expected
    assert not device.records
    print("Prueba básica correcta: 5 eventos confirmados, sin pendientes.")


if __name__ == "__main__":
    run_smoke_test()
