# Evaluación de impacto en la protección de datos

> Documento de diseño del Trabajo Fin de Estudios. Los identificadores RF y RNF corresponden a los requisitos del anexo A de la memoria, y las fases, a las tres entregas del TFG.

Es una evaluación de diseño. La empresa que use el sistema con datos reales debe completarla con su contexto, el parecer del delegado de protección de datos, si lo tiene, y la opinión de la representación de las personas trabajadoras.

Sigue la guía [Gestión del riesgo y evaluación de impacto en tratamientos de datos personales](https://www.aepd.es/documento/gestion-riesgo-y-evaluacion-impacto-en-tratamientos-datos-personales.pdf) de la Agencia Española de Protección de Datos (2021).

## 1. Descripción del tratamiento

| Aspecto | Descripción |
|---|---|
| Responsable | La empresa que implanta el sistema. Caso de referencia, pyme de 10 a 49 personas |
| Finalidad | Registrar el inicio y el fin de la jornada diaria. No se usa para evaluar el rendimiento |
| Base jurídica | Obligación legal (art. 6.1.c del RGPD), por el artículo 34.9 del Estatuto de los Trabajadores |
| Interesados | Personas trabajadoras de la empresa |
| Datos | Dispositivo, secuencia, hora, identificador seudonimizado de la tarjeta y tipo de fichaje. En Odoo, su asociación con la persona empleada |
| Categorías especiales | Ninguna. No hay biometría ni geolocalización |
| Destinatarios | La propia persona, la representación de las personas trabajadoras y la Inspección de Trabajo |
| Encargados y transferencias | Ninguno en el despliegue local. Si la empresa contrata el alojamiento, deberá añadirse |
| Conservación | En el dispositivo, hasta el acuse. En Odoo, cuatro años, tras los que se propone el borrado y un responsable lo aprueba, por si existe un litigio abierto |
| Decisiones automatizadas | Ninguna. Las cuarentenas las resuelve una persona con motivo escrito |

## 2. Por qué procede la evaluación

La guía asigna un nivel de riesgo muy alto al uso de Internet de las cosas y alto al tratamiento sistemático, y el nivel del conjunto no puede ser inferior al del factor más alto. La gestión de personal obligatoria por ley en una pyme figura en la lista de tratamientos excluidos, pero ante la duda la guía recomienda evaluar.

## 3. Necesidad y proporcionalidad

- **Idóneo:** registra el inicio y el fin de la jornada donde se trabaja, como exige el artículo 34.9 del Estatuto de los Trabajadores.
- **Necesario:** el papel no permite comprobar alteraciones, y la biometría y el teléfono personal afectan más a la persona.
- **Proporcionado:** recoge cinco campos, no localiza a nadie ni mide su actividad, y protege a la persona frente a la alteración de su registro.

## 4. Factores de riesgo

Los niveles iniciales son los de la guía. Los niveles tras las medidas son una estimación propia y suponen completada la fase 3.

| Factor | Nivel inicial | Medidas | Nivel tras las medidas |
|---|---|---|---|
| Control del empleado | Medio | Solo entrada y salida, sin localización ni medida de la actividad (RNF-08) | Bajo |
| Identificadores únicos | Medio | Seudonimización con HMAC en el dispositivo (RNF-07) | Bajo |
| Tratamiento sistemático | Alto | Cinco campos, finalidad única y borrado a los cuatro años (RF-01, RNF-08, RNF-14) | Medio |
| Empleados | Bajo | Medios aportados por la empresa y acceso a los propios fichajes (RNF-17) | Bajo |
| Internet de las cosas | Muy alto | Cifrado de flash, arranque seguro, TLS 1.3 y ausencia de servicios a la escucha (RNF-05, RNF-06, RNF-09, RNF-11) | Medio |

## 5. Escenarios

Cada celda indica el nivel y, entre paréntesis, la probabilidad y el impacto. Son estimaciones de diseño, no datos medidos.

| ID | Escenario | Riesgo inicial | Medidas | Riesgo residual |
|---|---|---|---|---|
| RP-01 | Robo o pérdida del dispositivo con fichajes sin sincronizar | Alto (alta, limitado) | Cifrado de flash, seudónimos y borrado tras el acuse (RNF-05, RNF-07, RF-07) | Bajo (baja, muy limitado) |
| RP-02 | Alteración o borrado de fichajes por la empresa | Muy alto (alta, significativo) | Firma del dispositivo, auditoría y acuses conservados (RF-03, RF-07, RF-08) | Medio (improbable, significativo) |
| RP-03 | Uso de los fichajes para evaluar el rendimiento | Muy alto (alta, significativo) | Minimización, permisos separados e información a la plantilla (RNF-08) | Medio (baja, limitado) |
| RP-04 | Pérdida de fichajes por un corte o una avería | Alto (alta, limitado) | Borrado solo tras el acuse y sincronización automática (RF-06, RF-07, RNF-01) | Medio (baja, limitado) |
| RP-05 | Acceso interno sin necesidad a los registros de Odoo | Alto (alta, limitado) | Grupos de permisos y auditoría (RF-08) | Medio (baja, limitado) |
| RP-06 | Fichaje atribuido a otra persona por préstamo de la tarjeta | Alto (baja, significativo) | Tarjeta autenticada, control del encargado y corrección que conserva el original (RF-08, RF-12) | Medio (baja, limitado) |
| RP-07 | Interceptación de los datos en la red WiFi | Medio (baja, limitado) | TLS 1.3 y seudónimos (RNF-06, RNF-07) | Bajo (improbable, limitado) |
| RP-08 | Conservación más allá del plazo | Alto (alta, limitado) | Propuesta de borrado a los cuatro años con aprobación (RNF-14) | Bajo (baja, muy limitado) |
| RP-09 | Falta de información o de acceso a los propios fichajes | Alto (alta, limitado) | Hoja informativa, confirmación en pantalla y exportación (RF-10, RNF-14) | Bajo (baja, muy limitado) |
| RP-10 | Jornada incompleta por una cuarentena sin resolver | Alto (baja, significativo) | Incidencia visible y resolución con motivo escrito (RF-08) | Medio (baja, limitado) |

## 6. Conclusión

Con las medidas previstas, ningún escenario queda por encima del nivel medio. **La conclusión no es válida para datos reales mientras el cifrado de flash y el arranque seguro no estén activos.** La evaluación debe repetirse si se incorporan biometría, geolocalización u otra finalidad.
