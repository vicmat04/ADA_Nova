# Metas 2027 · Etapa 1 — Captura en el Informe Cuatrimestral (v4.1.0.0)

Branch `feat/4.1.0.0-metas-2027`, baseline tag `v4.0.5.1`. Source of truth for rules: `propuesta-metas-2027/PROPUESTA.md` (sections 2–4, 8–10) and mockup `propuesta-metas-2027/index.html` (Informe Cuatrimestral view).
Stages 2 (menú Metas 2027), 3 (Desafío) and 4 (formación/redes) are out of scope here.

## Specs

- S1 Capacitaciones: add «Imparte» with options "Dinamizador" / "Institución aliada"; required. "La duración se escribe como número, en horas, y no se acepta menos de 1 hora." Participantes: "sin mínimo exigido; el campo trae 5 por defecto".
- S2 Actividades: add «Mes», «Duración (horas)» and «Responsable» ("Dinamizador" / "Institución aliada"); «Responsable» required; same duration rule as S1.
- S3 New tab «Cursos Virtuales»: mes, categoría, curso, plataforma, horas, participante ("Usuario de la Infoplaza" / "Dinamizador"). No certificate in this stage (L3: "Sin certificado por ahora").
- S4 Official categories (10 capacitación, 12 actividad, PROPUESTA §3) apply from September 2026: "Los informes entregados hasta agosto 2026 quedan igual, con sus categorías antiguas." "Lo que se registre desde septiembre 2026 usa las categorías nuevas." Existing records from Sep 2026 with old categories are not migrated (L3: "No migrar; que el Dinamizador las corrija"): they are flagged as old category and the Dinamizador fixes them by editing.
- S5 Points per record (PROPUESTA §2): presencial = categoría (Tecnología e IA / Tecnología = 3, otra = 2) + duración (1 h = 1; 2 h = 2; ≥3 h = 3) + imparte (Dinamizador = 4; Institución aliada = 2). Virtual = categoría (2/1) + duración (1–10 h = 1; >10–50 h = 2; >50 h = 3) + participante (Dinamizador = 2; Usuario = 1). Actividad = 2 + duración (1/2/3) + responsable (Dinamizador = 3; Institución aliada = 2).
- S6 Records table: column «Puntos meta» shows only the total; tooltip shows "categoría X + duración Y + imparte Z = N pts". Participantes, horas and Puntos meta centered.
- S7 Month summary strip above the form: one card per evaluated month up to the current one, 4 visible, horizontally scrollable, opens scrolled to the current month.
- S8 "Septiembre a noviembre 2026: el Dinamizador responsable podrá editar los registros ya cargados para completar los campos nuevos."
- S9 Compatibility: reports up to August 2026 still display and export the same, including «Exportar Consolidado» of Avance Nacional and the PDF.

## Tasks

| ID | Specs | Route | Commit |
|---|---|---|---|
| T1 Rules module `metas2027_reglas.py` (pure points/categories) + tests | S4, S5 | inline, test-first | b0f3d87 |
| T2 Data: Supabase migration SQL + SQLite migration + manager payloads | S1–S4, S9 | worker + verify (Risk item 3) | ec42dd2, 6215bb5, c206fdb |
| T3 Capacitaciones tab: Imparte, min 1 h, default 5, categories by period, points column | S1, S4–S6, S8 | worker (assess medium, no review due) | 3bf225d |
| T4 Actividades tab: Mes, Duración, Responsable, points column | S2, S4–S6, S8 | worker (assess medium, no review due) | 696a834 |
| T5 Cursos Virtuales tab | S3, S5, S6 | inline, test-first | da52b78 |
| T6 Month summary strip | S7 | worker (context backstop), test-first | 97c702b |
| T7 Compatibility check: pre-Sep-2026 report, PDF, Exportar Consolidado | S9 | verify | — |

## Log

- L1 (2026-12-09) User: "si, arranca." — after agreeing to implement the proposal in the app on a branch, next phase 4.1.0.0, plan by parts to review each one.
- L2 Exploration: informe tabs `informe_cuatrimestral_module.py:1397-1422`; Capacitaciones form `1640-1747`, Actividades `1800-1875` (no month field); edit via double-click already exists; categories from SQLite `get_catalogo_categorias_local`, synced from Supabase `catalogo_categorias`; push payloads `cuatrimestral_supabase_manager.py:348-401`; SQLite migration via PRAGMA/ALTER `database_manager.py:355-376`; `export_consolidado_nacional.py` reads `select=*`.
- L3 (2026-12-09) Decisions: certificado "Sin certificado por ahora"; Supabase changes "Lo aplica el agente" (needs DDL-capable credentials + prior backup); old categories "No migrar; que el Dinamizador las corrija"; points per record "Sí, desde la Etapa 1".
- L4 (2026-12-09) App credentials are REST-only (no DDL). User chose "Lo corro yo en el SQL Editor (recomendado)": user runs `migrations/2026-12-09_metas2027_etapa1.sql` in Supabase SQL Editor. T1 done in b0f3d87.
- L5 (2026-12-09) T2 verify: S1-S4, S9 met at data layer; F1 (legacy push sent new None keys; DELETE-then-POST ignored POST errors → silent wipe if migration missing) fixed in c206fdb (omit all-None new columns, return POST errors). F2: catalog now mixes old+new categories → T3/T4 must filter by `vigente_desde` and period. F3: UI save (`informe_cuatrimestral_module.py:4038`) and sync thread (`:117`) must carry new fields and `cursos_virtuales` (T3-T5). Native review: unavailable ("Windows DACL validation failed: protection").
- L6 (2026-12-09) User ran migration: "ERROR: 42P10: there is no unique or exclusion constraint matching the ON CONFLICT specification". Real cloud `catalogo_categorias` lacks UNIQUE(tipo, nombre) (differs from supabase_schema.sql); script rolled back. Replaced ON CONFLICT with temp table + INSERT WHERE NOT EXISTS + UPDATE.
- L7 (2026-12-09) Migration applied by user. Read-only check via REST: new columns and informe_cursos_virtuales respond; catalog 42 rows, 22 official with vigente_desde 2026-09, no duplicates, 20 old (16 cap, 4 act). Sep-Dec 2026 cloud data: capacitaciones 455 rows (440 old category, 59 Infoplazas); actividades 250 rows (171 old category, 47 Infoplazas).
- L8 (2026-12-09) User boot crash: "AttributeError: 'NoneType' object has no attribute 'strip'" at cargar_catalogos_categorias (official categories have NULL descripcion). Fixed with RED test (CatalogoSinDescripcionTest).
- L9 (2026-12-10) User: "si, arranquemos con t5 por favor". T5 done in da52b78: tab after II. Actividades, hidden before Sep 2026; save/sync/pull pass `cursos_virtuales` (None for earlier periods = untouched). 17 new tests, suite 163 OK. Native assess unassessable (untracked proposal folders); self-verification per plan. Slice note: branch is ~3.4k authored lines over 15 commits — choose delivery shape (chained PRs per task) when publishing.
- L10 (2026-12-10) User: "ya confirmé la pestaña y corre bien, sigamos" — T5 confirmed manually in the app; continue with T6.
- L11 (2026-12-10) T6 decision. User, asked where the strip gets months of OTHER cuatrimestres: "Bajarlos de Supabase (recomendado)" — "Siempre correcto, en cualquier PC. Es una consulta por cuatrimestre (hoy serían 1 o 2), en segundo plano, sin trabar la pantalla." Card content from mockup `propuesta-metas-2027/index.html:93-95,541-542,588` and `evaluar` `:252-262`: one strip per tab (I. Capacitaciones = compromiso «Capacitaciones presenciales» meta 30 pts valor 35 %; Cursos Virtuales = meta 40 pts valor 15 %; II. Actividades = meta 10 pts valor 15 %), above the form; one card per month from September 2026 up to the current calendar month; card = month name (+ chip "mes actual" and highlighted border on the current month), "<pts> / <meta> pts", "<pct> % de <valor> %" with pct = round(min(pts/meta,1)*valor, 1), and a progress bar; a month with no records shows "—" and "sin registros". Points of a month = sum of the per-record points (existing puntos_meta_* helpers) of records whose «mes» is that month; records without mes are not counted. Months of the loaded cuatrimestre update live from the tables (add/edit/delete); other cuatrimestres come from Supabase in a background thread. Strip hidden for periods before September 2026.
- L12 (2026-12-10) T6 done in 97c702b (worker + parent check). Deviations kept: half-up rounding like the mockup (Fraction), year added to card title only when the strip spans two years, small heading per strip, states «cargando…» / «sin datos». Suite was 146 s: TiraMesesVistaTest show() triggered InfoplazasTabWidget.showEvent -> load_data (~30 s each when another test loaded the real catalog first); fixed in the test by stubbing load_data. Earlier widget tests now pin hoy_actual(). Suite 199 OK in 23 s.
- L13 (2026-12-10) User: "ok, anota eso en lo pendiente para mañana, ya hoy no me da tiempo de revisar." Pending for 2026-12-11: (1) user reviews T6 strip in the app (Sep-Dec 2026 report, add a record and check the month card updates; use a test Infoplaza, dev app writes to production Supabase) and decides on the extras not in the mockup (strip heading, «cargando…»/«sin datos» states, year in card title across years); (2) then T7 compatibility check (reports <= Aug 2026, PDF, Exportar Consolidado); (3) choose delivery shape for the ~4.4k-line branch (chained PRs).
