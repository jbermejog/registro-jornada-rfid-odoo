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
| Seudonimización, 32 bytes aleatorios | Dispositivo y Odoo | Ocultar el identificador de la tarjeta (RNF-07) |

La clave del servidor queda fuera de la base de datos para que no viaje en sus copias de seguridad. En el alta, la consola serie muestra la huella de la clave pública del dispositivo y el administrador la compara con la que registra Odoo.

**Codificación.** La clave pública ocupa 65 bytes, `0x04 || X || Y`, y quien la recibe comprueba que el punto pertenece a la curva. La firma ECDSA ocupa 64 bytes, `r || s`. El dispositivo firma con ECDSA determinista ([RFC 6979](https://www.rfc-editor.org/rfc/rfc6979)), que no necesita un número aleatorio en cada firma y se verifica igual. El identificador de clave son los 8 primeros bytes de SHA-256 de la clave pública y solo sirve para elegirla. La huella que se compara en el alta es el SHA-256 completo, de 32 bytes.

## 3. Formatos

Los campos son binarios, de longitud fija y con el byte más significativo primero. Así el firmware en C y el módulo en Python calculan el hash sobre los mismos bytes. Las horas son segundos UTC en enteros de 64 bits con signo, lo que evita ambigüedades en el cambio de horario. En todo mensaje se rechazan los bytes sobrantes.

### 3.1. Registro (67 bytes)

| Campo | Bytes | Contenido |
|---|---|---|
| version | 1 | 1 |
| clase | 1 | 1 fichaje, 2 incidencia técnica |
| dispositivo | 16 | Identificador del dispositivo |
| secuencia | 8 | Empieza en 1 y nunca se reinicia |
| hora | 8 | Hora del RTC |
| tarjeta | 32 | Seudónimo de la tarjeta, o ceros si la clase es 2 |
| tipo | 1 | Fichaje: 1 entrada, 2 salida. Incidencia: 1 parada del reloj, 2 ajuste de hora, 3 reinicio |

```
seudónimo = HMAC-SHA-256(clave de seudonimización, "SEUD1" || UID)
```

El UID son los 7 bytes que devuelve `GetCardUID` después de autenticar la tarjeta.

**Campos válidos.** Un fichaje tiene tipo 1 o 2 y tarjeta distinta de ceros. Una incidencia tiene código de 1 a 3 y tarjeta a ceros. La hora está entre el 1/1/2026 y la del servidor más 120 s.

Las incidencias técnicas ocupan su lugar en la cadena, no contienen datos personales y permiten que el fichaje conserve solo los cinco campos de RF-01.

### 3.2. Cadena

```
h(0) = SHA-256("GEN1" || dispositivo || clave pública del dispositivo)
h(i) = SHA-256("REG1" || h(i-1) || registro(i))
```

La clave pública entra con sus 65 bytes. Los prefijos impiden que un hash calculado para un uso sirva para otro.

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

La hora del cierre se valida como la de los registros.

### 3.4. Acuse (123 bytes)

Contiene la marca «ACUS», versión, conjunto de algoritmos, dispositivo, rango de secuencias, número de registros, hash final, estado (1 aceptado, 2 en cuarentena), hora del servidor, desfase medido y reto. Lo firma el servidor. El desfase es la hora en que el servidor emitió el reto menos la del cierre, que el dispositivo lee al recibirlo. Así no cuenta lo que tarda en llegar el lote. Se mide también si el reloj va adelantado y el lote queda en cuarentena. Solo vale 0 si la hora del cierre queda fuera del intervalo de 2026 a 2099.

### 3.5. Firmas y algoritmos

| Conjunto | Firmas exigidas | Fase |
|---|---|---|
| 1 | ECDSA P-256 con SHA-256 | 2 |
| 2 | ECDSA P-256 y ML-DSA | 3 |

| Algoritmo | Firma | Bytes |
|---|---|---|
| 0 | No válido | |
| 1 | ECDSA P-256 con SHA-256 | 64 |
| 2 | ML-DSA-65, reservado | 3.309 |
| 3 | ML-DSA-87, reservado | 4.627 |

Se exigen exactamente las firmas del conjunto, sin repetir y cada una con su longitud. En el conjunto 2 **deben ser válidas las dos**. El conjunto va dentro de los bytes firmados y Odoo guarda el mínimo exigido a cada dispositivo, de modo que nadie puede retirar la firma poscuántica sin que se note.

### 3.6. Mensajes

Los campos van seguidos, sin separadores. Una lista de firmas es su número (1 byte) y, por cada una, algoritmo (1), identificador de clave (8), longitud (2) y firma.

| Mensaje | Contenido | Bytes |
|---|---|---|
| Petición `/sesion` | «SESI» (4), versión (1), dispositivo (16) | 21 |
| Respuesta `/sesion` | «RETO» (4), versión (1), reto (32) | 37 |
| Petición `/lote` | Cierre (190), firmas, registros (67 cada uno, seguido de su hash de 32), hay acuse previo (1) y, si vale 1, acuse (123) y sus firmas | 20.266 con 200 registros |
| Respuesta `/lote` | Acuse (123), firmas y hay configuración (1) | 200 |

Los tamaños corresponden al conjunto 1. Los errores llevan solo el código HTTP. El dispositivo borra únicamente con un acuse verificado, nunca por el código recibido.

**Hash de cada registro.** El cierre firmado solo lleva el hash final, que revela que algo cambió, pero no dónde. Con el hash intermedio junto a cada registro, el servidor recalcula la cadena y señala el primero que no coincide. Si faltan o sobran registros, señala la primera secuencia afectada. Los hashes intermedios no están firmados: la posición orienta a quien investiga la incidencia, mientras que la integridad sigue dependiendo del hash final. Quien altere a la vez un registro y su hash también se detecta, aunque la posición señalada será la del registro siguiente o, si no lo hay, ninguna.

**Límite de peticiones.** nginx admite 10 seguidas por IP entre `/sesion` y `/lote`, con o sin barra final o prefijo de idioma (`/en/sesion`), que Odoo también acepta, y repone una cada 6 s. En el primer minuto pueden pasar hasta 19 y después, 10 por minuto. Al superarlo responde 429. El dispositivo conserva los registros y reintenta más tarde.

**Reto.** Queda ligado al dispositivo que lo pidió, caduca a los 5 minutos y sirve una vez. Cada dispositivo puede tener 100 vivos. Al pedir otro se descarta el más antiguo. Un dispositivo sin alta o revocado recibe un 403 y no se guarda reto.

**Configuración (RF-13).** Un bloque «CONF» de 144 bytes, firmado por el servidor y con un número siempre creciente, que se implementa en la fase 3. Irá en todas las respuestas 200, y el dispositivo conservará la red anterior hasta sincronizar con la nueva. En la fase 2 el byte «hay configuración» vale 0 y el dispositivo rechaza cualquier otro valor.

Hay mensajes completos de ejemplo en [`banco-pruebas/vectores/v1.json`](../banco-pruebas/vectores/v1.json).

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
    S->>S: Comprueba firmas, reto, secuencia y cadena
    S->>S: Calcula el desfase y firma el acuse
    S->>B: Una transacción con registros, auditoría y acuse
    B-->>S: Confirmada
    S-->>D: Acuse firmado
    D->>D: Verifica la firma y guarda el acuse
    D->>D: Borra los registros acusados
    D->>D: Contrasta el desfase con NTP, si responde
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
    D-->>A: Identificador, clave pública y huella en la consola serie
    A->>S: Registra el dispositivo y compara la huella
    S-->>A: Clave de servidor, CA, seudonimización y red
    A->>D: Carga esos datos y fija la hora
```

## 5. Reglas del servidor

El servidor aplica las comprobaciones en este orden y se detiene en la primera que falla.

| Situación | Asistencias | Acuse | El dispositivo borra | Incidencia |
|---|---|---|---|---|
| Firma no válida o dispositivo no registrado | No | No | No | Sí, agrupada por dispositivo y hora |
| Dispositivo revocado | No | No | No | Sí, guarda el lote como evidencia |
| Reto caducado, ya usado o de otro dispositivo | No | No | No | No, pide otro |
| Lote ya recibido | Sin cambios | El mismo | Sí | No |
| Último acuse con firma rota, o ausente si el cierre declara uno | No | No | No | Sí |
| Los registros no coinciden con el cierre | No | No | No | Sí, con la secuencia del primer registro afectado |
| Campo no válido en un registro o en la hora del cierre | No | Cuarentena | Sí | Sí |
| Acuse válido con secuencia mayor que la de Odoo | No | Cuarentena | Sí | Sí, posible copia antigua |
| Hueco de secuencia | No | Cuarentena | Sí | Sí |
| Cadena distinta de la almacenada | No | Cuarentena | Sí | Sí |
| Lote que solapa con lo ya recibido y coincide | Solo los nuevos | Aceptado | Sí | No |
| Parada del reloj, cambio de hora u hora anterior a la del registro previo | Sí | Aceptado | Sí | Sí, para revisión |
| Todo correcto | Sí | Aceptado | Sí | No |

**Firma antes que reto.** Así un tercero no puede gastar retos con lotes falsos. Las incidencias de firma no válida llevan un contador y no guardan el cuerpo del mensaje. Las de dispositivos no registrados se agrupan juntas.

**Campo no válido.** Se comprueba cuando firma, reto, número, secuencia, dispositivo y hash final ya son correctos. Lo recibido es entonces lo que envió el dispositivo, y reenviarlo no lo arreglaría.

**Lote repetido.** Se reconoce por dispositivo, última secuencia y hash final, solo entre los lotes acusados. Un lote atrasado que otro posterior ya contiene cuenta como solape: si coincide se acepta, y las posiciones no retroceden.

**Cuarentena con y sin acuse.** Si los registros no coinciden con el cierre firmado, lo recibido no es lo que envió el dispositivo. Acusarlo haría borrar la única copia buena, así que Odoo guarda la evidencia, no acusa y el dispositivo reintenta. La pantalla muestra error desde el primer fallo. Al tercero seguido el dispositivo deja de reintentar, y los datos se extraen por el puerto serie.

**Rechazo del servidor.** Si el servidor responde 403, porque el dispositivo no está registrado, está revocado o su firma no es válida, la pantalla muestra error y el dispositivo deja de buscar la red desde el primer rechazo. Conserva los registros. En los dos casos vuelve a intentarlo con la orden `sincroniza`, al reiniciar o al enchufar el cargador, si está montado el divisor de 5 V.

**Después de una cuarentena.** El servidor guarda dos posiciones por dispositivo, la última aceptada y la última custodiada, con su secuencia y su hash. Los lotes nuevos se comparan con la custodiada, y quedan también en cuarentena mientras haya lotes sin resolver.

**Orden de custodia.** El servidor guarda el mensaje completo del lote antes de firmar el acuse, porque ese acuse autoriza al dispositivo a borrar los registros.

**Acuse reenviado.** El dispositivo lo acepta aunque contenga un reto anterior, si coinciden la firma, el dispositivo, la secuencia y el hash.

**Resolución.** Requiere un permiso propio, distinto del de administrador de Odoo, y un motivo escrito que se guarda en la auditoría. Se hace lote a lote y en orden de llegada. Una secuencia nueva se registra y crea la asistencia, una idéntica no cambia nada y una conflictiva se queda en el lote sin tocar el registro original. El responsable decide si corrige la asistencia.

**Tras una cadena distinta.** El dispositivo sigue en cuarentena hasta darlo de alta con otro identificador y otra clave. Antes sincroniza lo pendiente.

**Registro legal.** Los registros aceptados se guardan en un modelo propio que solo admite inserciones, con dispositivo y secuencia únicos. `hr.attendance` se genera a partir de él. Si alguien corrige una asistencia, el registro original permanece.

**Tarjeta asignada tarde.** Un fichaje hecho con una tarjeta sin asignar se conserva y abre una incidencia. Al asignar la tarjeta con una fecha anterior al fichaje, Odoo recupera los que caen en la vigencia y aún no están en ninguna asistencia, en orden de hora, y cierra su incidencia con el nombre de quien la asignó. Incluye los que Odoo rechazó, porque a una salida pudo faltarle la entrada sin asignar. Si la fecha era errónea, se cierra la vigencia con el fin igual al inicio y se crea otra. No se admite una vigencia que se solape con la de otra persona.

**Salida olvidada.** Si falta la salida de un día, la asistencia queda abierta y Odoo rechaza la entrada siguiente, con su incidencia. Cuando llega la salida de esa segunda jornada, no se usa para cerrar la primera: se une a la entrada rechazada y forma una asistencia completa. La antigua sigue abierta hasta que una persona la corrige.

**Máximo de 16 horas.** Si faltan la salida de un día y la entrada del siguiente, la salida del segundo día no cierra la entrada del primero, porque daría una jornada falsa de 24 o 32 horas. Ninguna salida cierra una entrada de hace más de 16 horas: se abre una incidencia, los dos registros se conservan y una persona lo corrige. Entre dos jornadas median al menos 12 horas (artículo 34.3 del Estatuto de los Trabajadores), así que unir dos por error da más de 16 horas salvo que sumen menos de 4 de trabajo. Las jornadas largas reales, de hasta 16 horas, se registran sin intervención.

**Entrada pulsada por error al salir.** Si la salida llega en los 5 minutos siguientes a la entrada rechazada y la asistencia abierta empezó hace 16 horas o menos, la salida cierra esa asistencia. Con más de 16 horas se aplica la regla anterior. En los dos casos queda la incidencia de la entrada rechazada.

**Borrado a los cuatro años.** Una tarea diaria propone el borrado de los lotes recibidos hace más de cuatro años, salvo los que siguen en cuarentena. Lo aprueba un usuario con un permiso propio y un motivo escrito. Se borran el mensaje, los registros, las incidencias del lote y las asistencias que solo dependen de ellos, y quedan la fecha, el responsable, el motivo y las cantidades. Las posiciones de la cadena se guardan en el dispositivo dado de alta, así que la sincronización continúa. Antes de ese plazo, el módulo impide borrar lotes, registros e incidencias. Una asistencia sí se puede borrar, como permite Odoo, pero sus registros originales permanecen.

**Varios dispositivos.** Cada dispositivo sincroniza por su cuenta. Si una persona ficha la entrada en uno y la salida en otro, y la salida llega antes, no hay entrada que cerrar: se abre una incidencia y la asistencia queda abierta cuando llega la entrada. Los dos registros se conservan y la corrección es manual. Es una limitación conocida de esta versión.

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

## 7. Búsqueda de la red y reloj

**Búsqueda.** Mientras hay registros pendientes, el dispositivo busca la red de la empresa cada 5 minutos, valor que se configura al compilar. Si la red aparece y la entrega falla, la repite una sola vez a los 30 s. Con el divisor de 5 V montado, también busca al enchufar el cargador.

**Varios lotes por sesión.** Cada lote lleva como mucho 250 registros, valor que se configura al compilar, para que Odoo responda antes de los 15 s que espera el dispositivo. En una sesión se envían hasta cuatro lotes, cada uno con su reto y su acuse, y lo que quede sale en el ciclo siguiente. El dispositivo envía solo lo que tenía pendiente al empezar. Se detiene ante cualquier fallo y ajusta el reloj una vez, después del último lote.

La búsqueda es **pasiva**: escucha las balizas de los puntos de acceso y no emite nada. Solo transmite cuando ha oído la red de la empresa, y entonces se dirige a ese punto de acceso. Un sondeo activo difundiría la MAC del dispositivo y, si va dirigido, también el nombre de la red, allí donde esté la cuadrilla. A cambio, la red debe anunciar su nombre: con el nombre oculto, el dispositivo no la encuentra. Conviene que ese nombre no identifique a la empresa.

**Hora.** El dispositivo envía su hora dentro del cierre. Odoo calcula la diferencia con la suya y la guarda antes de que el dispositivo corrija nada (RF-09). La corrección tiene un límite de 120 s, para que un servidor manipulado no pueda desplazar la hora a voluntad. La suma de los ajustes de los últimos 30 días tampoco puede superar 120 s, porque muchos ajustes pequeños tendrían el mismo efecto. Al superar cualquiera de los dos límites, el dispositivo no toca el reloj, muestra error y exige ajuste por el puerto serie. Cada corrección queda anotada en la cadena como incidencia técnica.

**Contraste con NTP.** Después de guardar el acuse, y sin cortar la red, el dispositivo pide la hora a `ntp.roa.es`, del Real Instituto y Observatorio de la Armada. Se consulta después de enviar para que Odoo mida primero el desfase real (RF-09).

| Respuesta de NTP | Corrección |
|---|---|
| Coincide con la hora firmada por Odoo en 5 s | Con la hora de NTP |
| No llega en 3 s, o no se resuelve el nombre | Con el desfase del acuse |
| No coincide | Ninguna. El reloj no se toca y la pantalla muestra error |

La hora de Odoo se cuenta desde que emitió el reto, que es la del cierre más el desfase firmado. Así, lo que tarda en procesar el lote no parece una diferencia con NTP.

NTP viaja sin autenticar, de modo que quien controle la red puede falsificar la respuesta. Por eso nunca decide solo: puede impedir una corrección, pero no mover el reloj más de 5 s respecto a la hora firmada. Los límites de 120 s se aplican en todos los casos. Necesita DNS y salida a Internet por el puerto UDP 123, y se desactiva dejando vacío `SINCRONIZA_NTP_SERVIDOR`.

**Aviso en Odoo.** La hora también se puede cambiar por el puerto serie, sin límite. Cada cambio queda en la cadena, y Odoo abre una incidencia al recibirlo, igual que con una parada del reloj o con un registro anterior en hora al que lo precede. Los ajustes automáticos usan el mismo código, así que la incidencia añade el desfase que Odoo midió en el lote anterior para distinguirlos.

El dispositivo solo ajusta el reloj con un acuse que contenga el reto de la sesión en curso. Un acuse reenviado lleva la hora de un envío anterior: sirve para borrar los registros, pero no para ajustar la hora.

## 8. Comprobación con un modelo

La lógica se ha comprobado con el modelo de [`banco-pruebas/modelo`](../banco-pruebas/modelo/README.md), que usa firmas ECDSA P-256 y SHA-256 reales y simula el almacenamiento, la red y la base de datos.

| Serie de 1.000 simulaciones | Condiciones | Resultado |
|---|---|---|
| Cortes aleatorios | 13.326 cortes en los puntos 1 y 3 a 9 | 0 perdidos, 0 duplicados, 0 bloqueados |
| Cortes y lotes alterados | 10.823 cortes y 5.871 lotes alterados | 0 aceptados, 0 perdidos |
| Cuarentena con cortes | 5.274 cortes | Todos los registros conservados, 0 asistencias creadas |

El banco comprueba además la validación de campos, el orden entre firma y reto, los límites del reto, la resolución de cuarentenas y los vectores. Un registro custodiado en un lote no cuenta como perdido.

**Límites.** Comprueba las reglas, no el sistema construido. No cubre el análisis de los mensajes completos, el contraste con NTP, el fallo físico de la flash, TLS, ML-DSA, el ajuste del reloj, la revocación ni los puntos de corte 2 y 10.
