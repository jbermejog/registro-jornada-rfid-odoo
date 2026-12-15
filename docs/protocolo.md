# Protocolo de sincronización diferida, versión 1

> Documento de diseño del Trabajo Fin de Estudios. Los identificadores RF y RNF corresponden a los requisitos del anexo A de la memoria, y las fases, a las tres entregas del TFG.

## 1. Alcance y garantías

El protocolo lleva los fichajes desde el dispositivo hasta Odoo aunque pasen horas sin red y aunque la transferencia se corte en cualquier punto. Ofrece cuatro garantías:

1. Ningún fichaje confirmado en pantalla se pierde por un corte de red o de alimentación.
2. Ningún fichaje se registra dos veces.
3. Toda alteración posterior a la firma del lote se detecta.
4. El dispositivo solo borra lo que el servidor ha recibido íntegro y ha acusado con su firma.

**Lo que no garantiza.** La cadena de hash no usa ninguna clave. Quien pueda escribir en la flash antes de la firma podría recalcularla. Ese caso depende del cifrado de flash y del arranque seguro (RNF-05 y RNF-09), que se activan en la fase 3. El protocolo tampoco impide que la empresa borre datos en Odoo, pero hace detectable el borrado de lotes ya acusados mientras exista el dispositivo.

## 2. Claves

| Clave | Dónde está | Uso |
|---|---|---|
| Privada del dispositivo, ECDSA P-256 | Solo en el dispositivo, que la genera en el alta | Firmar el cierre de cada lote |
| Pública del dispositivo | Odoo | Verificar los lotes |
| Privada del servidor, ECDSA P-256 | Secreto de Docker, fuera de PostgreSQL | Firmar acuses y configuración |
| Pública del servidor y certificado de la CA | Dispositivo, cargados en el alta | Verificar acuses y autenticar TLS |
| Seudonimización, HMAC-SHA-256 | Dispositivo y Odoo | Ocultar el identificador de la tarjeta (RNF-07) |

La clave del servidor queda fuera de la base de datos para que no viaje en sus copias de seguridad. En el alta, la pantalla muestra la huella de la clave pública del dispositivo y el administrador la compara con la que registra Odoo.

## 3. Formatos

Los campos son binarios, de longitud fija y con el byte más significativo primero. Así el firmware en C y el módulo en Python calculan el hash sobre los mismos bytes. Las horas son segundos UTC, lo que evita ambigüedades en el cambio de horario.

### 3.1. Registro (67 bytes)

| Campo | Bytes | Contenido |
|---|---|---|
| version | 1 | 1 |
| clase | 1 | 1 fichaje, 2 incidencia técnica |
| dispositivo | 16 | Identificador del dispositivo |
| secuencia | 8 | Empieza en 1 y nunca se reinicia |
| hora | 8 | Hora del RTC |
| tarjeta | 32 | HMAC-SHA-256 del identificador, o ceros si la clase es 2 |
| tipo | 1 | Fichaje: 1 entrada, 2 salida. Incidencia: código |

Las incidencias técnicas son parada del reloj, ajuste de hora y reinicio. Ocupan su lugar en la cadena, no contienen datos personales y permiten que el fichaje conserve solo los cinco campos de RF-01.

### 3.2. Cadena

```
h(0) = SHA-256("GEN1" || dispositivo || clave pública del dispositivo)
h(i) = SHA-256("REG1" || h(i-1) || registro(i))
```

Los prefijos impiden que un hash calculado para un uso sirva para otro.

### 3.3. Cierre de lote (190 bytes)

| Campo | Bytes | Contenido |
|---|---|---|
| marca | 4 | «LOTE» |
| version | 1 | 1 |
| conjunto | 1 | Algoritmos de firma exigidos, según 3.5 |
| dispositivo | 16 | Identificador |
| primera, última | 8 + 8 | Rango de secuencias |
| número | 4 | Cantidad de registros |
| hash previo | 32 | Hash del último registro acusado |
| hash final | 32 | Hash del último registro del lote |
| hora | 8 | Hora del RTC al cerrar |
| arranques | 4 | Contador de reinicios |
| último acuse | 8 + 32 | Secuencia y hash del último acuse recibido |
| reto | 32 | Valor aleatorio que envió el servidor |

El mensaje completo contiene el cierre, sus firmas, los registros y el último acuse. Un lote de 200 fichajes ocupa unos 13,7 kB con ECDSA.

### 3.4. Acuse (123 bytes)

Contiene la marca «ACUS», versión, conjunto de algoritmos, dispositivo, rango de secuencias, número de registros, hash final, estado (1 aceptado, 2 en cuarentena), hora del servidor, desfase medido y reto. Lo firma el servidor.

### 3.5. Firmas y algoritmos

| Conjunto | Firmas exigidas | Fase |
|---|---|---|
| 1 | ECDSA P-256 con SHA-256 | 2 |
| 2 | ECDSA P-256 y ML-DSA | 3 |

Cada firma viaja con el identificador de su algoritmo, el identificador de su clave y su longitud. En el conjunto 2 **deben ser válidas las dos**. El conjunto va dentro de los bytes firmados y Odoo guarda el mínimo exigido a cada dispositivo, de modo que nadie puede retirar la firma poscuántica sin que se note.

## 4. Secuencias

### 4.1. Fichaje sin red

```mermaid
sequenceDiagram
    actor T as Trabajador
    participant D as Dispositivo
    participant F as Flash
    T->>D: Pulsa entrada o salida y acerca la tarjeta
    D->>D: Autentica la tarjeta y calcula el seudónimo
    D->>D: Lee el RTC, forma el registro y lo encadena
    D->>F: Escribe registro, hash y CRC
    F-->>D: Relectura correcta
    D-->>T: Muestra «correcto» y los pendientes
```

La pantalla confirma **después** de releer lo escrito. Si se corta antes, el trabajador no ve la confirmación y repite el gesto.

### 4.2. Sincronización

```mermaid
sequenceDiagram
    participant D as Dispositivo
    participant S as Módulo de Odoo
    participant B as PostgreSQL
    D->>S: TLS 1.3 y POST /sesion con su identificador
    S-->>D: Reto de un solo uso
    D->>D: Forma el cierre con el reto y lo firma
    D->>S: POST /lote con cierre, firmas, registros y último acuse
    S->>S: Comprueba reto, firmas, cadena y secuencia
    S->>S: Calcula el desfase y firma el acuse
    S->>B: Una transacción con registros, auditoría y acuse
    B-->>S: Confirmada
    S-->>D: Acuse firmado y configuración
    D->>D: Verifica la firma y guarda el acuse
    D->>D: Borra los registros acusados
    D->>D: Ajusta el reloj y anota la incidencia
```

El acuse se guarda en la misma transacción que los registros y se envía después de confirmarla. Si se pierde por el camino, el reenvío devuelve el mismo acuse.

### 4.3. Alta

```mermaid
sequenceDiagram
    actor A as Administrador
    participant D as Dispositivo
    participant S as Odoo
    A->>D: Conecta el cable serie en la empresa
    D->>D: Genera su par de claves
    D-->>A: Identificador, clave pública y huella en pantalla
    A->>S: Registra el dispositivo y compara la huella
    S-->>A: Clave de servidor, CA, seudonimización y red
    A->>D: Carga esos datos y fija la hora
```

## 5. Reglas del servidor

El servidor aplica las comprobaciones en este orden y se detiene en la primera que falla.

| Situación | Asistencias | Acuse | El dispositivo borra | Incidencia |
|---|---|---|---|---|
| Reto caducado o ya usado | No | No | No | No, pide otro |
| Firma no válida o dispositivo no registrado | No | No | No | Sí |
| Dispositivo revocado | No | No | No | Sí, guarda el lote como evidencia |
| Lote ya recibido | Sin cambios | El mismo | Sí | No |
| Los registros no coinciden con el cierre | No | No | No | Sí, con la posición del fallo |
| Lote que solapa con lo ya recibido y coincide | Solo los nuevos | Aceptado | Sí | No |
| Hueco de secuencia | No | Cuarentena | Sí | Sí |
| Cadena distinta de la almacenada | No | Cuarentena | Sí | Sí |
| Acuse válido con secuencia mayor que la de Odoo | No | Cuarentena | Sí | Sí, posible copia antigua |
| Todo correcto | Sí | Aceptado | Sí | No |

**Cuarentena con y sin acuse.** Si los registros no coinciden con el cierre firmado, lo recibido no es lo que envió el dispositivo. Acusarlo haría borrar la única copia buena, así que Odoo guarda la evidencia, no acusa y el dispositivo reintenta. Al tercer fallo la pantalla muestra error y los datos se extraen por el puerto serie.

**Después de una cuarentena.** Los lotes siguientes enlazan con el último custodiado y quedan también en cuarentena. Un responsable la resuelve con un motivo escrito, que se guarda en la auditoría, y entonces se crean las asistencias.

**Orden de custodia.** El servidor guarda los registros en cuarentena antes de firmar el acuse, porque ese acuse autoriza al dispositivo a borrarlos.

**Acuse reenviado.** El dispositivo lo acepta aunque contenga un reto anterior, si coinciden la firma, el dispositivo, la secuencia y el hash.

**Resolución.** Requiere un permiso propio, distinto del de administrador de Odoo.

**Registro legal.** Los registros recibidos se guardan en un modelo propio que solo admite inserciones. `hr.attendance` se genera a partir de él. Si alguien corrige una asistencia, el registro original permanece.

## 6. Casos de corte

| Punto del corte | Estado que queda | Recuperación |
|---|---|---|
| 1. Durante la escritura del fichaje | Registro incompleto, CRC no válido | Se descarta al arrancar. No hubo confirmación en pantalla |
| 2. Tras escribir y antes de mostrar «correcto» | Fichaje guardado | Si el trabajador repite, hay dos registros reales y Odoo los agrupa en una asistencia |
| 3. Tras recibir el reto | Nada enviado | Nueva sesión, el reto caduca |
| 4. Durante el envío | Odoo recibe un mensaje incompleto y lo descarta | Reenvío |
| 5. Odoo cae antes de confirmar la transacción | Sin cambios en la base de datos | Reenvío |
| 6. Odoo confirma y el acuse no llega | Odoo tiene los registros y el dispositivo también | Reenvío, por solape o repetición, sin duplicados |
| 7. El acuse llega y no se guarda | Igual que el 6 | Igual que el 6 |
| 8. Acuse guardado y registros sin borrar | Copia sobrante | Al arrancar se borra lo que cubre el acuse |
| 9. A mitad del borrado | Quedan algunos registros ya acusados | Igual que el 8 |
| 10. Durante el ajuste del reloj | Hora antigua o nueva, sin anotar | Al arrancar se compara con el último acuse y se anota |

## 7. Reloj

El dispositivo envía su hora dentro del cierre. Odoo calcula la diferencia con la suya y la guarda antes de que el dispositivo corrija nada (RF-09). La corrección tiene un límite de 120 s, para que un servidor manipulado no pueda desplazar la hora a voluntad. La suma de los ajustes de los últimos 30 días tampoco puede superar 120 s, porque muchos ajustes pequeños tendrían el mismo efecto. Al superar cualquiera de los dos límites, el dispositivo no toca el reloj, muestra error y exige ajuste por el puerto serie. Cada corrección queda anotada en la cadena como incidencia técnica.

El dispositivo solo ajusta el reloj con un acuse que contenga el reto de la sesión en curso. Un acuse reenviado lleva la hora de un envío anterior: sirve para borrar los registros, pero no para ajustar la hora.

## 8. Comprobación con un modelo

La lógica se ha comprobado con el modelo de [`banco-pruebas/modelo`](../banco-pruebas/modelo/README.md), que usa firmas ECDSA P-256 y SHA-256 reales y simula el almacenamiento, la red y la base de datos.

| Serie de 1.000 simulaciones | Condiciones | Resultado |
|---|---|---|
| Cortes aleatorios | 13.326 cortes en los puntos 1 y 3 a 9 | 0 perdidos, 0 duplicados, 0 bloqueados |
| Cortes y lotes alterados | 10.823 cortes y 5.871 lotes alterados | 0 aceptados, 0 perdidos |
| Cuarentena con cortes | 5.274 cortes | Todos los registros conservados, 0 asistencias creadas |

**Límites.** Comprueba las reglas, no el sistema construido. No cubre el fallo físico de la flash, TLS, ML-DSA, el ajuste del reloj, la revocación ni los puntos de corte 2 y 10.
