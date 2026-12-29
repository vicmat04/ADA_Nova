-- ============================================================================
-- ADA Nova 4.2.0.0 · Metas 2027 · Etapa 2 · Histórico 2025-26 (copia fija de solo lectura)
-- Tabla metas_historico_2025_2026: una fila por Infoplaza con el resultado final del
-- período nov 2025 - ago 2026, copiado de la hoja de Google «ResultadoMetas» (decisión D9).
-- Aditiva e idempotente: solo crea la tabla si no existe, activa RLS y deja una política de lectura.
-- No modifica ni borra datos existentes. Se puede ejecutar más de una vez.
--
-- PASOS (D10: los ejecuta la persona responsable en el editor SQL de Supabase):
--   1. RESPALDO primero (Database > Backups, o exportar las tablas informe_* si se prefiere).
--   2. Ejecutar ESTE archivo completo (crea la tabla vacía).
--   3. Importar los datos con UNO de los dos archivos que genera
--      `python scripts/exportar_historico_2025_2026.py` (quedan en backups/):
--        a) historico_2025_2026_<fecha>.sql  -> pegarlo y ejecutarlo en el editor SQL; o
--        b) historico_2025_2026_<fecha>.csv  -> Table Editor > metas_historico_2025_2026 > Insert > Import CSV.
--   4. Ejecutar las consultas de verificación del final de este archivo.
--
-- Solo lectura para la app: hay una política FOR SELECT y ninguna de escritura; el rol de servicio
-- (editor SQL) no pasa por RLS, por eso puede importar. No se usa upsert: la tabla real puede no
-- tener las restricciones esperadas (lección L6 de la Etapa 1).
-- Sin datos de personas: no incluye Dinamizador, Enlace ni correos.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS metas_historico_2025_2026 (
    infoplaza_numero INTEGER PRIMARY KEY,
    nombre_infoplaza TEXT NOT NULL,
    regional TEXT NOT NULL,
    provincia_comarca TEXT,
    pv_usuario_valor NUMERIC NOT NULL DEFAULT 0,
    pv_usuario_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    pv_dinamizador_valor NUMERIC NOT NULL DEFAULT 0,
    pv_dinamizador_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    virtuales_valor NUMERIC NOT NULL DEFAULT 0,
    virtuales_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    otras_capacit_valor NUMERIC NOT NULL DEFAULT 0,
    otras_capacit_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    otras_actividades_valor NUMERIC NOT NULL DEFAULT 0,
    otras_actividades_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    rs_publicar_valor NUMERIC NOT NULL DEFAULT 0,
    rs_publicar_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    rs_compartir_valor NUMERIC NOT NULL DEFAULT 0,
    rs_compartir_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    mesas_valor NUMERIC NOT NULL DEFAULT 0,
    mesas_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    buenas_acciones_valor NUMERIC NOT NULL DEFAULT 0,
    buenas_acciones_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    dia_internet_valor NUMERIC NOT NULL DEFAULT 0,
    dia_internet_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    bonus_valor NUMERIC NOT NULL DEFAULT 0,
    bonus_logrado NUMERIC(7,4) NOT NULL DEFAULT 0,
    reporte_2025_11 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2025_12 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_01 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_02 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_03 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_04 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_05 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_06 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_07 BOOLEAN NOT NULL DEFAULT FALSE,
    reporte_2026_08 BOOLEAN NOT NULL DEFAULT FALSE,
    avance_final NUMERIC(5,1) NOT NULL DEFAULT 0,
    puesto_regional INTEGER NOT NULL,
    total_regional INTEGER NOT NULL,
    exportado_en TIMESTAMPTZ DEFAULT NOW()
);

-- Documentación de la tabla y de cada columna.
COMMENT ON TABLE metas_historico_2025_2026 IS 'Metas 2025-26 (nov 2025 - ago 2026): resultado final por Infoplaza. Copia fija, solo lectura. Fuente: hoja ResultadoMetas.';
COMMENT ON COLUMN metas_historico_2025_2026.infoplaza_numero IS 'Número de la Infoplaza (columna «# Info» de la hoja ResultadoMetas). Clave primaria.';
COMMENT ON COLUMN metas_historico_2025_2026.nombre_infoplaza IS 'Nombre de la Infoplaza al cierre (hoja ResultadoMetas).';
COMMENT ON COLUMN metas_historico_2025_2026.regional IS 'Regional al cierre.';
COMMENT ON COLUMN metas_historico_2025_2026.provincia_comarca IS 'Provincia o comarca al cierre.';
COMMENT ON COLUMN metas_historico_2025_2026.pv_usuario_valor IS 'Plataformas Virtuales - Usuarios: cantidad lograda en el período (columna «P.V. USUARIO»). Meta total 100.';
COMMENT ON COLUMN metas_historico_2025_2026.pv_usuario_logrado IS 'Plataformas Virtuales - Usuarios: puntos logrados, de 0 a 10 (cumplimiento con tope del 100 % por el peso 10).';
COMMENT ON COLUMN metas_historico_2025_2026.pv_dinamizador_valor IS 'Plataformas Virtuales - Dinamizador: cantidad lograda en el período (columna «P.V. DINAMIZADOR»). Meta total 20.';
COMMENT ON COLUMN metas_historico_2025_2026.pv_dinamizador_logrado IS 'Plataformas Virtuales - Dinamizador: puntos logrados, de 0 a 10 (cumplimiento con tope del 100 % por el peso 10).';
COMMENT ON COLUMN metas_historico_2025_2026.virtuales_valor IS 'Capacitaciones Internas Virtuales: cantidad lograda en el período (columna «VIRTUALES»). Meta total 50.';
COMMENT ON COLUMN metas_historico_2025_2026.virtuales_logrado IS 'Capacitaciones Internas Virtuales: puntos logrados, de 0 a 15 (cumplimiento con tope del 100 % por el peso 15).';
COMMENT ON COLUMN metas_historico_2025_2026.otras_capacit_valor IS 'Capacitaciones Usuarios: cantidad lograda en el período (columna «Otras CAPACIT.»). Meta total 20.';
COMMENT ON COLUMN metas_historico_2025_2026.otras_capacit_logrado IS 'Capacitaciones Usuarios: puntos logrados, de 0 a 15 (cumplimiento con tope del 100 % por el peso 15).';
COMMENT ON COLUMN metas_historico_2025_2026.otras_actividades_valor IS 'Otras Actividades Usuarios: cantidad lograda en el período (columna «Otras Actividades»). Meta total 20.';
COMMENT ON COLUMN metas_historico_2025_2026.otras_actividades_logrado IS 'Otras Actividades Usuarios: puntos logrados, de 0 a 10 (cumplimiento con tope del 100 % por el peso 10).';
COMMENT ON COLUMN metas_historico_2025_2026.rs_publicar_valor IS 'Redes Sociales - Publicaciones: cantidad lograda en el período (columna «RS-Publicar»). Meta total 150.';
COMMENT ON COLUMN metas_historico_2025_2026.rs_publicar_logrado IS 'Redes Sociales - Publicaciones: puntos logrados, de 0 a 7.5 (cumplimiento con tope del 100 % por el peso 7.5).';
COMMENT ON COLUMN metas_historico_2025_2026.rs_compartir_valor IS 'Redes Sociales - Compartir: cantidad lograda en el período (columna «RS-Compartir»). Meta total 150.';
COMMENT ON COLUMN metas_historico_2025_2026.rs_compartir_logrado IS 'Redes Sociales - Compartir: puntos logrados, de 0 a 7.5 (cumplimiento con tope del 100 % por el peso 7.5).';
COMMENT ON COLUMN metas_historico_2025_2026.mesas_valor IS 'Mesas de Transformación: cantidad lograda en el período (columna «Mesas»). Meta total 3.';
COMMENT ON COLUMN metas_historico_2025_2026.mesas_logrado IS 'Mesas de Transformación: puntos logrados, de 0 a 15 (cumplimiento con tope del 100 % por el peso 15).';
COMMENT ON COLUMN metas_historico_2025_2026.buenas_acciones_valor IS 'Día de las Buenas Acciones: cantidad lograda en el período (columna «Buenas Acciones»). Meta total 1.';
COMMENT ON COLUMN metas_historico_2025_2026.buenas_acciones_logrado IS 'Día de las Buenas Acciones: puntos logrados, de 0 a 5 (cumplimiento con tope del 100 % por el peso 5).';
COMMENT ON COLUMN metas_historico_2025_2026.dia_internet_valor IS 'Día del Internet: cantidad lograda en el período (columna «DÍA DEL INTERNET»). Meta total 1.';
COMMENT ON COLUMN metas_historico_2025_2026.dia_internet_logrado IS 'Día del Internet: puntos logrados, de 0 a 5 (cumplimiento con tope del 100 % por el peso 5).';
COMMENT ON COLUMN metas_historico_2025_2026.bonus_valor IS 'Especialidad (Bonus) ⭐: cantidad lograda en el período (columna «BONUS»). Meta total 1.';
COMMENT ON COLUMN metas_historico_2025_2026.bonus_logrado IS 'Especialidad (Bonus) ⭐: puntos logrados, de 0 a 10 (cumplimiento con tope del 100 % por el peso 10). Bono: suma al avance final.';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2025_11 IS 'Subió reporte en Noviembre 2025 (columna «Noviembre» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2025_12 IS 'Subió reporte en Diciembre 2025 (columna «Diciembre» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_01 IS 'Subió reporte en Enero 2026 (columna «Enero» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_02 IS 'Subió reporte en Febrero 2026 (columna «Febrero» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_03 IS 'Subió reporte en Marzo 2026 (columna «Marzo» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_04 IS 'Subió reporte en Abril 2026 (columna «Abril» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_05 IS 'Subió reporte en Mayo 2026 (columna «Mayo» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_06 IS 'Subió reporte en Junio 2026 (columna «Junio» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_07 IS 'Subió reporte en Julio 2026 (columna «Julio» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.reporte_2026_08 IS 'Subió reporte en Agosto 2026 (columna «Agosto» de la hoja: Sí = verdadero).';
COMMENT ON COLUMN metas_historico_2025_2026.avance_final IS 'Avance final: suma de los puntos logrados de las 11 metas (incluye el bono), un decimal, como la calculadora de Metas Mensuales. Máximo 110.';
COMMENT ON COLUMN metas_historico_2025_2026.puesto_regional IS 'Puesto dentro de su regional por avance final (derivado al exportar; desempate por número de Infoplaza ascendente).';
COMMENT ON COLUMN metas_historico_2025_2026.total_regional IS 'Cantidad de Infoplazas de su regional en la copia (para «puesto N de M»).';

-- Mismo esquema de acceso que las demás tablas (ver supabase_schema.sql), pero solo lectura.
ALTER TABLE metas_historico_2025_2026 ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Lectura Historico Metas 2025-2026" ON metas_historico_2025_2026;
CREATE POLICY "Lectura Historico Metas 2025-2026" ON metas_historico_2025_2026 FOR SELECT USING (true);

-- Refrescar la caché de esquema de PostgREST para que la API vea la tabla nueva.
NOTIFY pgrst, 'reload schema';

COMMIT;

-- ============================================================================
-- VERIFICACIÓN (ejecutar aparte, después de importar; quitar el «-- » de cada consulta)
-- ============================================================================
-- Filas y números distintos (deben coincidir y ser iguales a las filas que informó el script):
-- SELECT count(*) AS filas, count(DISTINCT infoplaza_numero) AS distintas FROM metas_historico_2025_2026;
-- Filas por regional (la suma debe dar el total):
-- SELECT regional, count(*) AS infoplazas, round(avg(avance_final), 2) AS promedio FROM metas_historico_2025_2026 GROUP BY regional ORDER BY regional;
-- Rangos (las dos deben devolver 0 filas):
-- SELECT infoplaza_numero FROM metas_historico_2025_2026 WHERE avance_final < 0 OR avance_final > 110;
-- SELECT infoplaza_numero FROM metas_historico_2025_2026 WHERE puesto_regional < 1 OR puesto_regional > total_regional;
-- Totales para comparar con el resumen del script (suma y máximo del avance final):
-- SELECT round(sum(avance_final), 1) AS suma_avance, max(avance_final) AS maximo, min(avance_final) AS minimo FROM metas_historico_2025_2026;
-- Política de solo lectura (debe verse una sola política, cmd = SELECT):
-- SELECT policyname, cmd FROM pg_policies WHERE tablename = 'metas_historico_2025_2026';
