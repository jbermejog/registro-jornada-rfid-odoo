# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import json
import random
import sys
from collections import Counter
from pathlib import Path

from modelo_protocolo import *

CORTES = [None, 'sesion', 'envio', 'antes_commit', 'tras_commit', 'acuse_sin_guardar', 'acuse_guardado', 'borrado']
T0 = MIN_TIMESTAMP
cambia = lambda b, i: b[:i] + bytes([b[i] ^ 1]) + b[i + 1:]
MANIPULA = {
    'altera fichaje': lambda c, g, r: (c, g, [cambia(r[0], 30)] + r[1:]),
    'altera cierre': lambda c, g, r: (cambia(c, 40), g, r),
    'altera firma': lambda c, g, r: (c, cambia(g, 20), r),
    'quita 3 ultimos': lambda c, g, r: (c, g, r[:-3]),
    'quita intermedio': lambda c, g, r: (c, g, r[:2] + r[3:]),
    'reordena': lambda c, g, r: (c, g, [r[1], r[0]] + r[2:]),
    'inserta': lambda c, g, r: (c, g, r + [r[-1]]),
}
POSICION = {'altera fichaje': 1, 'quita 3 ultimos': 6, 'quita intermedio': 3, 'reordena': 1, 'inserta': 9}
fallos = 0


def prueba(nombre, correcto, detalle=''):
    global fallos
    fallos += not correcto
    print('CORRECTO' if correcto else 'FALLO   ', nombre, detalle)


def custodiados(s):
    return {r for lote in s.quarantine for r in lote.records}


def copia(s):
    return {k: v.copy() for k, v in vars(s).items()
            if k in ('events', 'accepted', 'custodied', 'chain', 'acknowledgements')}


def restaura(s, c):
    vars(s).update(c)


def sincroniza(d, s, t, corte=None, mut=None):
    try:
        return d.synchronize(s, t, corte, mut)
    except SimulatedInterruption:
        return 'corte'
    except ProtocolError as e:
        return 'error: %s' % e


def cortes_aleatorios(con_manipulacion, semilla):
    random.seed(semilla)
    n = Counter()
    for _ in range(1000):
        s = Server(); d = Device(s); o = []; t = T0
        for _ in range(12):
            for _ in range(random.randint(3, 6) if con_manipulacion else random.randint(0, 6)):
                t += 60
                try:
                    o.append(d.record_event(t, random.choice((1, 2)), random.random() < .1))
                except SimulatedInterruption:
                    n['cortes'] += 1
            d._clean_confirmed()
            if con_manipulacion and len(d.records) >= 3 and random.random() < .5:
                n['alterados'] += 1
                antes = dict(s.events)
                r = sincroniza(d, s, t, None, random.choice(list(MANIPULA.values())))
                n['ya recibidos'] += r == 'repetido'
                n['aceptados'] += r not in ('no_integro', 'firma', 'repetido') or s.events != antes
            else:
                n['cortes'] += sincroniza(d, s, t, random.choice(CORTES)) == 'corte'
        for _ in range(3):
            sincroniza(d, s, t)
        g = [s.events[k] for k in sorted(s.events)]
        n['perdidos'] += len(set(o) - set(g)); n['duplicados'] += len(g) - len(set(g))
        n['bloqueados'] += bool(d.records); n['distintos'] += g != o
    return n


def cuarentena_con_cortes(semilla):
    random.seed(semilla)
    n = Counter()
    for _ in range(1000):
        s = Server(); d = Device(s); t = T0; nuevos = []
        for _ in range(3):
            for _ in range(random.randint(1, 4)):
                t += 1; d.record_event(t, 1)
            sincroniza(d, s, t, random.choice(CORTES))
        sincroniza(d, s, t)
        antigua = copia(s)
        for _ in range(2):
            t += 1; d.record_event(t, 1)
        sincroniza(d, s, t)
        restaura(s, antigua)
        for _ in range(6):
            for _ in range(random.randint(1, 4)):
                t += 1
                nuevos.append(d.record_event(t, random.choice((1, 2)), record_class=random.choice((1, 2))))
            n['cortes'] += sincroniza(d, s, t, random.choice(CORTES)) == 'corte'
        for _ in range(3):
            sincroniza(d, s, t)
        n['no custodiados'] += len(set(nuevos) - custodiados(s))
        n['asistencias creadas'] += len(set(nuevos) & set(s.events.values()))
        n['bloqueados'] += bool(d.records)
    return n


n = cortes_aleatorios(False, 7)
prueba('cortes aleatorios', not (n['perdidos'] or n['duplicados'] or n['bloqueados'] or n['distintos']), dict(n))
n = cortes_aleatorios(True, 11)
prueba('cortes y lotes alterados', not (n['perdidos'] or n['duplicados'] or n['bloqueados'] or n['distintos'] or n['aceptados']), dict(n))
n = cuarentena_con_cortes(3)
prueba('cuarentena con cortes', not (n['no custodiados'] or n['asistencias creadas'] or n['bloqueados']), dict(n))
for nombre, m in MANIPULA.items():
    s = Server(); d = Device(s); [d.record_event(T0 + i, 1) for i in range(8)]
    r = sincroniza(d, s, T0 + 9, None, m)
    prueba(nombre, r in ('no_integro', 'firma') and not s.events and len(d.records) == 8, r)
    if nombre in POSICION:
        prueba(nombre + ': posicion', s.affected == [POSICION[nombre]], s.affected)

s = Server(); d = Device(s); [d.record_event(T0 + i, 1) for i in range(8)]
sincroniza(d, s, T0 + 9, None, lambda c, g, r: (c, g, r[:4] + [cambia(r[4], 70)] + r[5:]))
prueba('hash intermedio alterado: posicion', s.incidents == ['cadena'] and s.affected == [5], s.affected)


def recalcula(i):
    """Altera el registro i y recalcula su hash, sin tocar los siguientes."""
    def m(c, g, r):
        datos = cambia(r[i][:RECORD.size], 30)
        return c, g, r[:i] + [datos + sha256(b'REG1', r[i - 1][RECORD.size:], datos)] + r[i + 1:]
    return m


for i, posicion in ((4, 6), (7, 0)):
    s = Server(); d = Device(s); [d.record_event(T0 + j, 1) for j in range(8)]
    r = sincroniza(d, s, T0 + 9, None, recalcula(i))
    prueba('registro %d y su hash alterados' % (i + 1), r == 'no_integro' and s.incidents == ['cadena']
           and s.affected == [posicion] and not s.events and len(d.records) == 8, s.affected)

s = Server(); d = Device(s); d.record_event(T0 + 1, 1); sincroniza(d, s, T0 + 2)
antigua = copia(s)
d.record_event(T0 + 3, 2); sincroniza(d, s, T0 + 4)
restaura(s, antigua)
q = [d.record_event(T0 + 5, 1)]; r1 = sincroniza(d, s, T0 + 6)
q.append(d.record_event(T0 + 7, 2)); r2 = sincroniza(d, s, T0 + 8)
prueba('copia antigua de Odoo en cuarentena', r1 == r2 == 'cuarentena' and s.incidents == ['copia_antigua'], (r1, r2))
prueba('la cuarentena conserva los registros', set(q) <= custodiados(s))
prueba('la cuarentena no crea asistencias', not set(q) & set(s.events.values()))
try:
    s.resolve_quarantine(d.device_id, ' '); r = 'resuelta'
except ValueError:
    r = 'rechazada'
prueba('resolver exige motivo', r == 'rechazada' and s.in_quarantine(d.device_id))
primera = s.resolve_quarantine(d.device_id, 'copia restaurada')
prueba('se resuelve lote a lote y en orden', primera == [] and q[0] in s.events.values() and q[1] not in s.events.values()
       and s.in_quarantine(d.device_id))
s.resolve_quarantine(d.device_id, 'copia restaurada')
d.record_event(T0 + 9, 1)
prueba('tras resolver todo se aceptan lotes', sincroniza(d, s, T0 + 10) == 'ok' and s.accepted == s.custodied)


def registro(clase=1, tipo=1, tarjeta=bytes([7]) * 32, hora=T0 + 5, version=1, cierre=T0 + 9):
    s = Server(); d = Device(s)
    r = RECORD.pack(version, clase, d.device_id, 1, hora, tarjeta, tipo)
    d.records.append((r, sha256(b'REG1', d.genesis_hash, r)))
    r = sincroniza(d, s, cierre)
    return r, len(s.events), len(custodiados(s)), len(d.records)


prueba('campos validos', registro() == registro(2, 3, ZERO_HASH) == registro(hora=T0) == registro(hora=T0 + 132)
       == ('ok', 1, 0, 0))
for nombre, campos in {
    'clase 0': {'clase': 0}, 'clase 99': {'clase': 99}, 'version 2': {'version': 2},
    'fichaje de tipo 0': {'tipo': 0}, 'fichaje de tipo 99': {'tipo': 99},
    'fichaje sin tarjeta': {'tarjeta': ZERO_HASH},
    'incidencia con tarjeta': {'clase': 2}, 'incidencia de codigo 4': {'clase': 2, 'tipo': 4, 'tarjeta': ZERO_HASH},
    'hora negativa': {'hora': -1}, 'hora anterior a 2026': {'hora': T0 - 1}, 'hora futura': {'hora': T0 + 133},
    'hora de cierre anterior a 2026': {'cierre': T0 - 4, 'hora': T0},
}.items():
    r = registro(**campos)
    prueba('cuarentena con acuse: ' + nombre, r == ('cuarentena', 0, 1, 0), r)


def refirma(d, **campos):
    nombres = ('marca', 'version', 'conjunto', 'dispositivo', 'primera', 'ultima', 'numero', 'previo', 'final',
               'hora', 'arranques', 'acuse', 'hash_acuse', 'reto')

    def m(c, g, r):
        c = BATCH.pack(*(dict(zip(nombres, BATCH.unpack(c))) | campos).values())
        return c, sign(d._private_key, c), r
    return m


s = Server(); d = Device(s); d.record_event(T0 + 1, 1)
r = sincroniza(d, s, T0 + 2, None, refirma(d, hora=-2 ** 63))
prueba('hora de cierre extrema, desfase 0', r == 'cuarentena' and d.acknowledgement.fields[10] == 0, r)
s = Server(); d = Device(s); d.record_event(T0 + 1, 1)
r = sincroniza(d, s, T0 + 2, None, refirma(d, hora=T0 + 134))
prueba('reloj adelantado: cuarentena con su desfase', r == 'cuarentena' and d.acknowledgement.fields[10] == -130, r)

s = Server(); d = Device(s)
b = [RECORD.pack(1, 1, d.device_id, i, T0 + i, bytes([i]) * 32, 1) for i in (3, 4)]
reto = s.create_session(d.device_id)
c = BATCH.pack(MAGIC_BATCH, 1, 1, d.device_id, 3, 4, 2, bytes(32), sha256(b'REG1', sha256(b'REG1', bytes(32), b[0]), b[1]),
               T0 + 5, 0, 0, ZERO_HASH, reto)
h3 = sha256(b'REG1', bytes(32), b[0])
r, a = s.submit_batch(c, sign(d._private_key, c), [b[0] + h3, b[1] + sha256(b'REG1', h3, b[1])], None, T0 + 6)
prueba('hueco en cuarentena con acuse', r == 'cuarentena' and a and s.incidents == ['hueco'] and set(b) == custodiados(s), r)

s = Server(); d = Device(s); original = d.record_event(T0 + 1, 1)
sincroniza(d, s, T0 + 2, 'acuse_sin_guardar')
d.records.clear(); otro = d.record_event(T0 + 1, 2); d.record_event(T0 + 3, 1)
r = sincroniza(d, s, T0 + 4)
prueba('cadena distinta en cuarentena', r == 'cuarentena' and s.incidents == ['bifurcacion'], r)
conflictos = s.resolve_quarantine(d.device_id, 'revisado')
prueba('el conflicto no toca el original', conflictos == [1] and s.events[d.device_id, 1] == original
       and otro in custodiados(s) and (d.device_id, 2) in s.events)
d.record_event(T0 + 5, 1)
prueba('la cadena distinta mantiene la cuarentena', sincroniza(d, s, T0 + 6) == 'cuarentena')

s = Server(); d = Device(s); d.record_event(T0 + 1, 1)
viejo = {}
sincroniza(d, s, T0 + 2, 'envio', lambda c, g, r: viejo.update(c=c, g=g, r=r) or (c, g, r))
d.record_event(T0 + 3, 2); r1 = sincroniza(d, s, T0 + 4)
r2, a = s.submit_batch(viejo['c'], viejo['g'], viejo['r'], None, T0 + 5)
d.record_event(T0 + 6, 1); r3 = sincroniza(d, s, T0 + 7)
prueba('lote atrasado ya contenido en otro', (r1, r2, r3) == ('ok',) * 3 and len(s.events) == 3 and not s.incidents, (r1, r2, r3))

for nombre, acuse in {'firma rota': lambda a: Acknowledgement(a.raw, cambia(a.signature, 5)), 'ausente': lambda a: None}.items():
    s = Server(); d = Device(s); d.record_event(T0 + 1, 1); sincroniza(d, s, T0 + 2); d.record_event(T0 + 3, 2)
    envio = {}
    sincroniza(d, s, T0 + 4, 'envio', lambda c, g, r: envio.update(c=c, g=g, r=r) or (c, g, r))
    r = s.submit_batch(envio['c'], envio['g'], envio['r'], acuse(d.acknowledgement), T0 + 4)
    prueba('acuse previo ' + nombre, r == ('no_integro', None) and s.incidents == ['acuse_previo'] and len(s.events) == 1, r)

s = Server(); d = Device(s); d.record_event(T0 + 1, 1)
envio = {}
sincroniza(d, s, T0 + 2, 'envio', lambda c, g, r: envio.update(c=c, g=g, r=r) or (c, g, r))
malos = [s.submit_batch(envio['c'], cambia(envio['g'], 20), envio['r'], None, T0 + 2)[0] for _ in range(3)]
bueno = s.submit_batch(envio['c'], envio['g'], envio['r'], None, T0 + 2)[0]
prueba('una firma falsa no gasta el reto', malos == ['firma'] * 3 and bueno == 'ok', (malos, bueno))
prueba('firmas no validas agrupadas', list(s.signature_failures.values()) == [3] and not s.incidents)
prueba('reto ya usado', s.submit_batch(envio['c'], envio['g'], envio['r'], None, T0 + 2) == ('nonce', None))

s = Server(); d = Device(s); d.record_event(T0 + 1, 1); ajeno = s.create_session(Device(s).device_id)
prueba('reto de otro dispositivo', sincroniza(d, s, T0 + 2, None, refirma(d, reto=ajeno)) == 'nonce' and ajeno in s._nonces)
caducado = s.create_session(d.device_id)
s._nonces[caducado] = (d.device_id, time.monotonic() - 301)
prueba('reto caducado', sincroniza(d, s, T0 + 2, None, refirma(d, reto=caducado)) == 'nonce')
primero = s.create_session(d.device_id)
for _ in range(150):
    s.create_session(d.device_id)
prueba('maximo de retos vivos', sum(o == d.device_id for o, _ in s._nonces.values()) == 100
       and primero not in s._nonces and ajeno in s._nonces)
try:
    s.create_session(bytes(16)); r = 'emitido'
except ProtocolError:
    r = 'rechazado'
prueba('sin alta no hay reto', r == 'rechazado')

s = Server(); d = Device(s)
for i in range(100):
    d.record_event(T0 + i, 1); sincroniza(d, s, T0 + i, 'tras_commit'); sincroniza(d, s, T0 + i)
prueba('los retos usados no se acumulan', not s._nonces, len(s._nonces))


def rechaza_clave(clave):
    try:
        Server().register_device(bytes(16), clave)
    except ProtocolError:
        return True
    return False


clave = public_key_bytes(generate_key().public_key())
prueba('clave fuera de la curva o sin formato', rechaza_clave(cambia(clave, 64)) and rechaza_clave(clave[1:])
       and not rechaza_clave(clave))

v = json.loads((Path(__file__).parent.parent / 'vectores' / 'v1.json').read_text())
x = lambda dato: bytes.fromhex(dato)
dispositivo, servidor = (load_public_key(x(v[k]['clave_publica'])) for k in ('dispositivo', 'servidor'))
prueba('vectores: seudonimo e identificadores de clave',
       card_pseudonym(x(v['tarjeta']['clave']), x(v['tarjeta']['uid'])) == x(v['tarjeta']['seudonimo'])
       and key_id(dispositivo) == x(v['dispositivo']['id_clave']) and key_id(servidor) == x(v['servidor']['id_clave']))
h = sha256(b'GEN1', x(v['dispositivo']['identificador']), x(v['dispositivo']['clave_publica']))
cadena = [h]
for r in v['registros']:
    h = sha256(b'REG1', h, x(r)); cadena.append(h)
prueba('vectores: cadena', cadena == [x(h) for h in v['cadena']])
prueba('vectores: firmas', all(verify(dispositivo, x(l['firma_cierre']), x(l['cierre']))
                               and verify(servidor, x(l['firma_acuse']), x(l['acuse'])) for l in v['lotes']))
print('\nPruebas fallidas:', fallos)
sys.exit(bool(fallos))
