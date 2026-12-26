-- Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
-- Trabajo Fin de Estudios del Grado en Ingeniería Informática,
-- Universidad Internacional de La Rioja (UNIR).
-- Copyright (C) 2026 José Javier Bermejo González
-- SPDX-License-Identifier: LGPL-3.0-or-later

SELECT json_build_object(
  'lotes', (SELECT json_agg(json_build_object(
      'id', id, 'resultado', resultado, 'resuelto', fecha_resolucion IS NOT NULL,
      'mensaje', encode(mensaje, 'hex')) ORDER BY id)
    FROM registro_jornada_lote WHERE dispositivo_id = :id),
  'registros', (SELECT json_agg(json_build_object(
      'secuencia', secuencia, 'datos', encode(datos, 'hex'), 'hash', hash, 'clase', clase,
      'tipo', tipo, 'hora', extract(epoch FROM hora)::bigint, 'tarjeta', tarjeta)
      ORDER BY secuencia)
    FROM registro_jornada_registro WHERE dispositivo_id = :id));
