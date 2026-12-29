"""Metas 2027 Etapa 2 (T1): evaluación mensual pura (S1, S2, S3, S9, S10, S11; D1-D8, D13).

Sin UI, sin base de datos y sin red: todo parte de diccionarios de registros y de una fecha «hoy» explícita.
"""
import builtins
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import metas2027_evaluacion as E
import metas2027_reglas as R

TEC = R.CATEGORIAS_CAPACITACION[0]      # Tecnología e IA
OTRA = R.CATEGORIAS_CAPACITACION[5]
ACT_CAT = R.CATEGORIAS_ACTIVIDAD[0]

HOY = date(2026, 12, 28)                # diciembre 2026: meses evaluados sep, oct, nov, dic


def cap(mes, anio=2026, horas=3, imparte="Dinamizador", categoria=TEC, tema="Taller", **extra):
    """Tecnología, 3 h, Dinamizador = 3 + 3 + 4 = 10 pts."""
    return {"anio": anio, "mes": mes, "categoria": categoria, "tema": tema, "horas": horas,
            "imparte": imparte, **extra}


def cap5(mes, anio=2026, categoria=OTRA, **extra):
    """Otra categoría, 1 h, Institución aliada = 2 + 1 + 2 = 5 pts."""
    return cap(mes, anio, horas=1, imparte="Institución aliada", categoria=categoria, **extra)


def cv(mes, anio=2026, horas=60, participante="Dinamizador", categoria=TEC, curso="Curso", **extra):
    """Tecnología, más de 50 h, Dinamizador = 2 + 3 + 2 = 7 pts."""
    return {"anio": anio, "mes": mes, "categoria": categoria, "curso": curso, "plataforma": "PruébaT",
            "horas": horas, "participante": participante, **extra}


def cv3(mes, anio=2026, categoria=OTRA, **extra):
    """Otra categoría, 1 h, Usuario = 1 + 1 + 1 = 3 pts."""
    return cv(mes, anio, horas=1, participante="Usuario de la Infoplaza", categoria=categoria, **extra)


def act(mes, anio=2026, horas=3, responsable="Dinamizador", actividad="Feria", **extra):
    """3 h, Dinamizador = 2 + 3 + 3 = 8 pts."""
    return {"anio": anio, "mes": mes, "categoria": ACT_CAT, "actividad": actividad, "horas": horas,
            "responsable": responsable, **extra}


def regs(caps=(), cvs=(), acts=()):
    return {"capacitaciones": list(caps), "virtuales": list(cvs), "actividades": list(acts)}


def ev(registros, mes=9, anio=2026, hoy=HOY):
    return E.evaluar_mes(registros, anio, mes, hoy)


class PuntosPorRegistroTests(unittest.TestCase):
    def test_same_points_as_etapa1_rules(self):
        self.assertEqual(E.puntos_registro("capacitaciones", cap("Septiembre")), 10)
        self.assertEqual(E.puntos_registro("capacitaciones", cap5("Septiembre")), 5)
        self.assertEqual(E.puntos_registro("virtuales", cv("Septiembre")), 7)
        self.assertEqual(E.puntos_registro("virtuales", cv3("Septiembre")), 3)
        self.assertEqual(E.puntos_registro("actividades", act("Septiembre")), 8)

    def test_missing_imparte_adds_zero_in_that_part(self):
        self.assertEqual(E.puntos_registro("capacitaciones", cap("Septiembre", imparte=None)), 6)
        self.assertEqual(E.puntos_registro("actividades", act("Septiembre", responsable=None)), 5)
        self.assertEqual(E.puntos_registro("virtuales", cv("Septiembre", participante=None)), 5)

    def test_category_is_normalized_like_the_informe(self):
        # «tecnología» en minúsculas se normaliza a «Tecnología» (categoría de puntaje alto) antes de puntuar
        self.assertEqual(E.puntos_registro("capacitaciones", cap("Septiembre", categoria="tecnología")), 10)
        self.assertEqual(E.puntos_registro("capacitaciones", cap("Septiembre", categoria=None)), 9)

    def test_normalizar_categoria_matches_supabase_manager(self):
        previo = builtins.open

        def sin_credenciales(file, *args, **kwargs):
            if str(file).endswith("supabase_credentials.json"):
                raise FileNotFoundError(file)
            return previo(file, *args, **kwargs)

        with patch.object(builtins, "open", sin_credenciales):
            from cuatrimestral_supabase_manager import _formatear_categoria
        for valor in [TEC, OTRA, ACT_CAT, "tecnología", "  IDIOMAS ", "ofimática básica", "", None,
                      "Tecnología e inteligencia artificial (ia)"]:
            self.assertEqual(R.normalizar_categoria(valor), _formatear_categoria(valor), repr(valor))


class ComprometidoMesTests(unittest.TestCase):
    def test_propuesta_example_15_of_30_is_half_the_commitment(self):
        # PROPUESTA §2: 15 de 30 pts = 50 % del compromiso = 17.5 puntos porcentuales (de 35)
        e = ev(regs(caps=[cap("Septiembre"), cap5("Septiembre")]))
        c = e.compromiso("capacitaciones")
        self.assertEqual((c.puntos, c.meta, c.valor), (15, 30, 35))
        self.assertEqual(c.pct, 17.5)
        self.assertEqual(c.progreso, 0.5)
        self.assertEqual(c.estado, "falta")
        self.assertEqual(c.faltan, 15)

    def test_commitments_in_force_are_the_three_of_etapa1(self):
        e = ev(regs())
        self.assertEqual([c.clave for c in e.compromisos], ["capacitaciones", "virtuales", "actividades"])
        self.assertEqual([(c.nombre, c.meta, c.valor) for c in e.compromisos],
                         [("Capacitaciones presenciales", 30, 35), ("Cursos virtuales", 40, 15),
                          ("Actividades", 10, 15)])

    def test_points_above_goal_are_kept_but_percentage_is_capped(self):
        e = ev(regs(caps=[cap("Septiembre")] * 4))     # 40 pts de 30
        c = e.compromiso("capacitaciones")
        self.assertEqual(c.puntos, 40)
        self.assertEqual(c.pct, 35.0)
        self.assertEqual(c.progreso, 1.0)
        self.assertEqual((c.estado, c.excedente, c.faltan), ("superada", 10, 0))

    def test_goal_met_exactly(self):
        c = ev(regs(caps=[cap("Septiembre")] * 3)).compromiso("capacitaciones")
        self.assertEqual((c.puntos, c.pct, c.estado, c.excedente, c.faltan), (30, 35.0, "cumplida", 0, 0))

    def test_rounding_is_half_up_not_bankers(self):
        # 6 pts virtuales: 6 × 15 / 40 = 2.25 → 2.3 (el redondeo al par daría 2.2)
        c = ev(regs(cvs=[cv3("Septiembre")] * 2)).compromiso("virtuales")
        self.assertEqual((c.puntos, c.pct), (6, 2.3))
        # 2 pts de otra categoría sin participante: 0.75 → 0.8
        c = ev(regs(cvs=[cv("Septiembre", horas=1, participante=None, categoria=OTRA)])).compromiso("virtuales")
        self.assertEqual((c.puntos, c.pct), (2, 0.8))

    def test_no_records_commitment_is_zero_and_all_points_missing(self):
        c = ev(regs()).compromiso("actividades")
        self.assertEqual((c.puntos, c.pct, c.faltan, c.estado, c.n_registros), (0, 0.0, 10, "falta", 0))

    def test_records_only_count_in_their_own_month_and_year(self):
        e = ev(regs(caps=[cap("Octubre"), cap("Septiembre", anio=2027), cap("Septiembre")]))
        self.assertEqual(e.compromiso("capacitaciones").puntos, 10)
        self.assertEqual(e.compromiso("capacitaciones").n_registros, 1)

    def test_month_name_is_case_and_space_tolerant(self):
        e = ev(regs(caps=[cap(" septiembre "), cap("SEPTIEMBRE")]))
        self.assertEqual(e.compromiso("capacitaciones").puntos, 20)


class TotalMesTests(unittest.TestCase):
    def test_total_is_sum_of_rounded_commitment_percentages(self):
        # cap 3 pts → 3.5 ; virtuales 6 pts → 2.3 ; actividades 5 pts → 7.5
        e = ev(regs(caps=[cap("Septiembre", horas=1, imparte=None, categoria=OTRA)],
                    cvs=[cv3("Septiembre")] * 2,
                    acts=[act("Septiembre", horas=1, responsable="Institución aliada")]))
        self.assertEqual([c.pct for c in e.compromisos], [3.5, 2.3, 7.5])
        self.assertEqual(e.total_decimas, 133)
        self.assertEqual(e.total, 13.3)

    def test_total_sums_tenths_exactly_without_float_drift(self):
        # 0.1 + 0.2 en float ≠ 0.3; la suma se hace en décimas enteras
        e = ev(regs(cvs=[cv3("Septiembre")]))      # 3 pts × 15 / 40 = 1.125 → 1.1
        self.assertEqual(e.total_decimas, 11)
        self.assertEqual(e.total, 1.1)

    def test_maximum_is_65_with_everything_over_goal(self):
        e = ev(regs(caps=[cap("Septiembre")] * 5, cvs=[cv("Septiembre")] * 10, acts=[act("Septiembre")] * 3))
        self.assertEqual(e.total, 65.0)
        self.assertEqual(e.total_decimas, 650)
        self.assertEqual(e.maximo, 65.0)
        self.assertEqual(E.MAXIMO, 65.0)
        self.assertEqual(e.banda, "verde")

    def test_aviso_text_for_maximum(self):
        self.assertEqual(E.AVISO_MAXIMO,
                         "Se evalúan 3 de 5 compromisos: por ahora el máximo posible es 65 %")

    def test_pending_commitments_contribute_nothing(self):
        e = ev(regs(caps=[cap("Septiembre")] * 3))
        self.assertEqual([p.clave for p in e.pendientes], ["formacion", "redes", "desafio"])
        self.assertEqual([p.nombre for p in e.pendientes],
                         ["Formación continua del Dinamizador", "Redes sociales", "Desafío del mes"])
        self.assertTrue(all(p.texto == "Pendiente de definir" for p in e.pendientes))
        self.assertEqual(e.total, 35.0)
        self.assertEqual(e.bono, 0.0)
        self.assertEqual(len(e.compromisos), 3)

    def test_empty_month_is_zero_and_flagged_sin_registros(self):
        e = ev(regs())
        self.assertEqual((e.total, e.total_decimas, e.sin_registros, e.banda), (0.0, 0, True, "rojo"))

    def test_month_with_records_is_not_sin_registros_even_with_zero_points(self):
        e = ev(regs(caps=[cap("Septiembre", horas=0, imparte=None, categoria=OTRA)]))
        # Otra categoría (2) + 0 h + sin imparte = 2 pts: hay registro
        self.assertFalse(e.sin_registros)

    def test_actual_flag_marks_the_current_month(self):
        self.assertTrue(ev(regs(), mes=12).actual)
        self.assertFalse(ev(regs(), mes=11).actual)

    def test_month_names(self):
        e = ev(regs(), mes=10)
        self.assertEqual((e.anio, e.mes, e.nombre), (2026, 10, "Octubre"))

    def test_future_or_pre_start_month_is_not_evaluated(self):
        self.assertIsNone(E.evaluar_mes(regs(), 2027, 1, HOY))
        self.assertIsNone(E.evaluar_mes(regs(), 2026, 8, HOY))
        self.assertFalse(E.mes_iniciado(2027, 1, HOY))
        self.assertTrue(E.mes_iniciado(2026, 9, HOY))

    def test_missing_commitment_keys_are_treated_as_empty(self):
        e = E.evaluar_mes({"capacitaciones": [cap("Septiembre")]}, 2026, 9, HOY)
        self.assertEqual(e.compromiso("virtuales").puntos, 0)


class RegistrosSinMesTests(unittest.TestCase):
    def test_records_without_mes_are_counted_apart_and_never_summed(self):
        e = ev(regs(caps=[cap("Septiembre"), cap(None), cap("")], cvs=[cv("no es un mes")],
                    acts=[act(None)]))
        self.assertEqual(e.compromiso("capacitaciones").puntos, 10)
        self.assertEqual(e.compromiso("capacitaciones").sin_mes, 2)
        self.assertEqual(e.compromiso("virtuales").sin_mes, 1)
        self.assertEqual(e.compromiso("virtuales").puntos, 0)
        self.assertEqual(e.compromiso("actividades").sin_mes, 1)
        self.assertEqual(e.sin_mes, 4)
        self.assertEqual(e.total_decimas, 117)      # solo los 10 pts de capacitaciones (11.7 %)

    def test_records_without_mes_do_not_hide_sin_registros(self):
        e = ev(regs(caps=[cap(None)]))
        self.assertTrue(e.sin_registros)
        self.assertEqual((e.total, e.sin_mes), (0.0, 1))

    def test_sin_mes_only_counts_records_of_the_same_cuatrimestre_when_known(self):
        e = ev(regs(caps=[cap(None, cuatrimestre=3), cap(None, cuatrimestre=2), cap(None, anio=2025,
                                                                                  cuatrimestre=3)]))
        self.assertEqual(e.sin_mes, 1)

    def test_record_with_valid_mes_but_without_anio_cannot_be_placed(self):
        sin_anio = cap("Septiembre")
        del sin_anio["anio"]
        e = ev(regs(caps=[sin_anio]))
        self.assertEqual(e.compromiso("capacitaciones").puntos, 0)
        self.assertEqual(e.sin_mes, 1)

    def test_con_anio_stamps_missing_year_without_mutating(self):
        original = cap("Septiembre")
        del original["anio"]
        sellados = E.con_anio([original, cap("Octubre", anio=2027)], 2026)
        self.assertEqual([r["anio"] for r in sellados], [2026, 2027])
        self.assertNotIn("anio", original)

    def test_aviso_text(self):
        self.assertIsNone(E.aviso_sin_mes(0))
        self.assertEqual(E.aviso_sin_mes(3), "3 registros sin mes: no suman")
        self.assertEqual(E.aviso_sin_mes(1), "1 registro sin mes: no suma")


class BandasTests(unittest.TestCase):
    def test_thresholds_are_scaled_to_the_attainable_65(self):
        self.assertEqual(E.UMBRAL_VERDE, 58.5)       # 90 % de 65
        self.assertEqual(E.UMBRAL_AMBAR, 39.0)       # 60 % de 65

    def test_band_boundaries(self):
        casos = [(65.0, "verde"), (58.5, "verde"), (58.4, "ambar"), (39.0, "ambar"), (38.9, "rojo"),
                 (0.0, "rojo")]
        for total, esperada in casos:
            self.assertEqual(E.banda(total), esperada, total)

    def test_band_from_tenths(self):
        self.assertEqual(E.banda_decimas(585), "verde")
        self.assertEqual(E.banda_decimas(584), "ambar")
        self.assertEqual(E.banda_decimas(390), "ambar")
        self.assertEqual(E.banda_decimas(389), "rojo")

    def test_real_month_bands(self):
        # 35 + 15 + 7.5 (1 actividad de 5 pts) = 57.5 → ámbar: no alcanza 58.5
        e = ev(regs(caps=[cap("Septiembre")] * 3, cvs=[cv("Septiembre")] * 6,
                    acts=[act("Septiembre", horas=1, responsable="Institución aliada")]))
        self.assertEqual(e.total, 57.5)
        self.assertEqual(e.banda, "ambar")
        # con 8 pts de actividades: 12.0 → 62.0 → verde
        e = ev(regs(caps=[cap("Septiembre")] * 3, cvs=[cv("Septiembre")] * 6, acts=[act("Septiembre")]))
        self.assertEqual(e.total, 62.0)
        self.assertEqual(e.banda, "verde")


class MesesTests(unittest.TestCase):
    def test_month_list_goes_up_to_the_current_month(self):
        self.assertEqual(E.meses_hasta(date(2026, 12, 28)), [(2026, 9), (2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual(len(E.meses_hasta(date(2027, 2, 1))), 6)
        self.assertEqual(E.meses_hasta(date(2026, 9, 1)), [(2026, 9)])
        self.assertEqual(E.meses_hasta(date(2026, 8, 31)), [])

    def test_labels(self):
        self.assertEqual(E.nombre_mes_anio(2026, 9), "Septiembre 2026")
        self.assertEqual(E.etiqueta_corta(2026, 9), "Sep 26")
        self.assertEqual(E.etiqueta_corta(2027, 1), "Ene 27")
        self.assertEqual(E.etiqueta_mes(2026, 12, HOY), "Diciembre 2026 (en curso)")
        self.assertEqual(E.etiqueta_mes(2026, 11, HOY), "Noviembre 2026")

    def test_tira_has_one_evaluation_per_month_up_to_today(self):
        tira = E.tira_mensual(regs(caps=[cap("Octubre")]), HOY)
        self.assertEqual([(t.anio, t.mes) for t in tira], [(2026, 9), (2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual([t.total for t in tira], [0.0, 11.7, 0.0, 0.0])

    def test_tira_range_is_clamped_and_swapped(self):
        tira = E.tira_mensual(regs(), HOY, desde=(2026, 12), hasta=(2026, 10))
        self.assertEqual([(t.anio, t.mes) for t in tira], [(2026, 10), (2026, 11), (2026, 12)])
        tira = E.tira_mensual(regs(), HOY, desde=(2026, 1), hasta=(2027, 6))
        self.assertEqual(len(tira), 4)
        self.assertEqual(E.tira_mensual(regs(), date(2026, 8, 1)), [])


class AcumuladoTests(unittest.TestCase):
    def test_spec_example_80_100_90_is_90(self):
        self.assertEqual(E.media_decimas([800, 1000, 900]), 900)

    def test_media_half_up(self):
        self.assertEqual(E.media_decimas([234, 0, 0, 0]), 59)    # 58.5 décimas → 59 (5.9)
        self.assertEqual(E.media_decimas([1, 0]), 1)             # 0.5 → 1
        self.assertIsNone(E.media_decimas([]))

    def test_acumulado_is_mean_of_evaluated_months_with_empty_months_as_zero(self):
        tira = E.tira_mensual(regs(caps=[cap("Septiembre"), cap("Noviembre")]), HOY)
        a = E.acumulado(tira)
        self.assertEqual([t.total for t in tira], [11.7, 0.0, 11.7, 0.0])
        self.assertEqual((a.n_meses, a.con_datos), (4, 2))
        self.assertEqual(a.promedio_decimas, 59)
        self.assertEqual(a.promedio, 5.9)
        self.assertEqual((a.desde, a.hasta), ((2026, 9), (2026, 12)))

    def test_acumulado_without_months_is_none(self):
        a = E.acumulado([])
        self.assertIsNone(a.promedio)
        self.assertEqual((a.n_meses, a.con_datos), (0, 0))

    def test_acumulado_without_data_has_zero_average_but_no_data(self):
        a = E.acumulado(E.tira_mensual(regs(), HOY))
        self.assertEqual((a.promedio, a.con_datos, a.n_meses), (0.0, 0, 4))

    def test_months_at_100_and_at_maximum(self):
        lleno = regs(caps=[cap("Septiembre")] * 3 + [cap("Octubre")] * 3, cvs=[cv("Septiembre")] * 6 + [cv("Octubre")] * 6,
                     acts=[act("Septiembre")] * 2 + [act("Octubre")] * 2)
        a = E.acumulado(E.tira_mensual(lleno, HOY))
        self.assertEqual(a.meses_maximo, 2)       # 65.0 = lo máximo posible hoy
        self.assertEqual(a.meses_100, 0)          # 100 % literal es inalcanzable con 3 compromisos
        self.assertEqual(a.promedio, 32.5)


def infoplaza(numero, nombre=None, regional="Panamá Oeste", cerrada=False):
    return {"numero": numero, "nombre": nombre or f"Infoplaza {numero}", "regional": regional,
            "cerrada": cerrada}


A = infoplaza(1, "Alfa", "Veraguas")
B = infoplaza(2, "Beta", "Veraguas")
C = infoplaza(3, "Gamma", "Chiriquí")
D = infoplaza(4, "Delta", "Chiriquí", cerrada=True)


class NacionalTests(unittest.TestCase):
    def datos(self):
        return {
            1: regs(caps=[cap("Septiembre")]),                       # 11.7
            3: regs(caps=[cap("Septiembre")] * 2),                   # 23.3 (20 pts × 35 / 30 = 23.33 → 23.3)
            4: regs(caps=[cap("Septiembre")] * 5, cvs=[cv("Septiembre")] * 10, acts=[act("Septiembre")] * 3),
        }                                                            # 2 sin informe; 4 cerrada con 65.0

    def filas(self):
        return E.evaluar_infoplazas([A, B, C, D], self.datos(), 2026, 9, HOY)

    def test_closed_infoplazas_are_excluded_and_missing_informe_counts_zero(self):
        filas = self.filas()
        self.assertEqual([f.numero for f in filas], [1, 2, 3])
        self.assertEqual([f.evaluacion.total for f in filas], [11.7, 0.0, 23.3])
        self.assertTrue(filas[1].evaluacion.sin_registros)
        self.assertEqual((filas[0].nombre, filas[0].regional), ("Alfa", "Veraguas"))

    def test_not_started_month_gives_no_rows(self):
        self.assertEqual(E.evaluar_infoplazas([A], {}, 2027, 1, HOY), [])

    def test_national_average_is_mean_of_open_infoplazas(self):
        r = E.resumen_nacional(self.filas())
        self.assertEqual(r.n_infoplazas, 3)
        self.assertEqual(r.promedio_decimas, 117)   # (117 + 0 + 233) / 3 = 116.67 → 117
        self.assertEqual(r.promedio, 11.7)

    def test_regional_averages(self):
        r = E.resumen_nacional(self.filas())
        self.assertEqual([(x.regional, x.n_infoplazas, x.promedio) for x in r.por_regional],
                         [("Chiriquí", 1, 23.3), ("Veraguas", 2, 5.9)])    # (11.7 + 0) / 2 = 5.85 → 5.9

    def test_per_commitment_national_average(self):
        r = E.resumen_nacional(self.filas())
        cap_ = r.por_compromiso["capacitaciones"]
        self.assertEqual(cap_.pct, 11.7)          # (11.7 + 0 + 23.3) / 3 = 11.67
        self.assertEqual(cap_.puntos, 10.0)       # (10 + 0 + 20) / 3 = 10.0
        self.assertEqual(r.por_compromiso["virtuales"].pct, 0.0)
        self.assertEqual(list(r.por_compromiso), ["capacitaciones", "virtuales", "actividades"])

    def test_kpis(self):
        r = E.resumen_nacional(self.filas())
        self.assertEqual(r.sin_registros, 1)
        self.assertEqual(r.en_100, 0)
        # rojo = < 39.0; excluye la que no tiene registros
        self.assertEqual(r.bajo, 2)
        self.assertEqual(r.conteo_bandas, {"verde": 0, "ambar": 0, "rojo": 3})

    def test_regional_filter_for_summary(self):
        r = E.resumen_nacional(self.filas(), regional="Veraguas")
        self.assertEqual((r.n_infoplazas, r.promedio), (2, 5.9))

    def test_empty_summary(self):
        r = E.resumen_nacional([])
        self.assertEqual((r.n_infoplazas, r.promedio, r.sin_registros), (0, None, 0))


class RankingTests(unittest.TestCase):
    def filas(self, datos):
        return E.evaluar_infoplazas([infoplaza(10, "Diez"), infoplaza(2, "Dos"), infoplaza(7, "Siete"),
                                     infoplaza(5, "Cinco", "Coclé")], datos, 2026, 9, HOY)

    def test_sorted_by_total_desc_with_sequential_positions_and_ties_by_numero(self):
        datos = {10: regs(caps=[cap("Septiembre")]), 2: regs(caps=[cap("Septiembre")]),
                 7: regs(caps=[cap("Septiembre")] * 2)}
        r = E.ranking(self.filas(datos))
        self.assertEqual([(p.posicion, p.fila.numero) for p in r], [(1, 7), (2, 2), (3, 10), (4, 5)])

    def test_no_shared_positions_even_when_all_zero(self):
        r = E.ranking(self.filas({}))
        self.assertEqual([(p.posicion, p.fila.numero) for p in r], [(1, 2), (2, 5), (3, 7), (4, 10)])

    def test_positions_are_recomputed_after_filtering(self):
        datos = {5: regs(caps=[cap("Septiembre")] * 3), 7: regs(caps=[cap("Septiembre")])}
        r = E.ranking(self.filas(datos), regional="Panamá Oeste")
        self.assertEqual([(p.posicion, p.fila.numero) for p in r], [(1, 7), (2, 2), (3, 10)])

    def test_search_by_name_or_number_case_insensitive_substring(self):
        filas = self.filas({})
        self.assertEqual([p.fila.numero for p in E.ranking(filas, busqueda="SIE")], [7])
        self.assertEqual([p.fila.numero for p in E.ranking(filas, busqueda="10")], [10])
        self.assertEqual([p.fila.numero for p in E.ranking(filas, busqueda="  dos ")], [2])
        self.assertEqual(E.ranking(filas, busqueda="zzz"), [])

    def test_ranking_does_not_mutate_input(self):
        filas = self.filas({7: regs(caps=[cap("Septiembre")])})
        antes = [f.numero for f in filas]
        E.ranking(filas)
        self.assertEqual([f.numero for f in filas], antes)


class AcumuladoNacionalTests(unittest.TestCase):
    def datos(self):
        return {1: regs(caps=[cap("Septiembre")] * 3, acts=[act("Octubre")] * 2),   # sep 35.0, oct 15.0
                3: regs(caps=[cap("Noviembre")]),                                     # nov 11.7
                4: regs(caps=[cap("Septiembre")] * 5)}                                # cerrada

    def test_rows_sorted_by_average_desc_ties_by_numero_and_cerradas_excluded(self):
        r = E.acumulado_infoplazas([A, B, C, D], self.datos(), HOY)
        self.assertEqual([f.numero for f in r.filas], [1, 3, 2])
        self.assertEqual([f.acumulado.promedio for f in r.filas], [12.5, 2.9, 0.0])   # 50/4, 11.7/4 = 2.925 → 2.9
        self.assertEqual(r.meses, [(2026, 9), (2026, 10), (2026, 11), (2026, 12)])

    def test_each_row_has_one_total_per_month(self):
        r = E.acumulado_infoplazas([A, B, C, D], self.datos(), HOY)
        self.assertEqual([t.total for t in r.filas[0].tira], [35.0, 15.0, 0.0, 0.0])
        self.assertEqual(r.filas[0].acumulado.meses_maximo, 0)

    def test_summary_kpis(self):
        r = E.acumulado_infoplazas([A, B, C, D], self.datos(), HOY)
        self.assertEqual(r.n_infoplazas, 3)
        self.assertEqual(r.promedio, 5.1)          # (12.5 + 2.9 + 0) / 3 = 5.13 → 5.1
        self.assertEqual(r.con_100, 0)
        self.assertEqual(r.bajo, 2)                # L19: red-band average, excluding Infoplazas without records in the range

    def test_range_and_regional_filter(self):
        r = E.acumulado_infoplazas([A, B, C, D], self.datos(), HOY, desde=(2026, 10), hasta=(2026, 12),
                                   regional="Veraguas")
        self.assertEqual(r.meses, [(2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual([f.numero for f in r.filas], [1, 2])
        self.assertEqual([f.acumulado.promedio for f in r.filas], [5.0, 0.0])
        self.assertEqual(r.promedio, 2.5)

    def test_range_is_swapped_and_clamped_to_current_month(self):
        r = E.acumulado_infoplazas([A], {}, HOY, desde=(2027, 5), hasta=(2026, 11))
        self.assertEqual(r.meses, [(2026, 11), (2026, 12)])

    def test_default_range_is_september_to_current_month(self):
        r = E.acumulado_infoplazas([A], {}, date(2027, 1, 15))
        self.assertEqual((r.meses[0], r.meses[-1]), ((2026, 9), (2027, 1)))

    def test_no_evaluated_months_gives_empty_result(self):
        r = E.acumulado_infoplazas([A, B], {}, date(2026, 8, 1))
        self.assertEqual((r.filas, r.meses, r.promedio, r.n_infoplazas), ([], [], None, 0))


class DetalleTests(unittest.TestCase):
    def test_rows_sorted_by_points_descending_stable_on_ties(self):
        regs_ = [cap5("Septiembre", tema="A"), cap("Septiembre", tema="B"), cap5("Septiembre", tema="C"),
                 cap("Septiembre", tema="D", horas=2)]       # 5, 10, 5, 9
        d = E.detalle_compromiso(regs_, "capacitaciones", 2026, 9)
        self.assertEqual([f.tema for f in d.filas], ["B", "D", "A", "C"])
        self.assertEqual([f.puntos for f in d.filas], [10, 9, 5, 5])
        self.assertEqual((d.total_puntos, d.meta), (29, 30))

    def test_row_fields_for_each_commitment(self):
        f = E.detalle_compromiso([cap("Septiembre", tema="T")], "capacitaciones", 2026, 9).filas[0]
        self.assertEqual((f.tema, f.categoria, f.horas, f.quien), ("T", TEC, 3, "Dinamizador"))
        self.assertEqual((f.pts_categoria, f.pts_duracion, f.pts_quien, f.puntos), (3, 3, 4, 10))
        f = E.detalle_compromiso([cv("Septiembre", curso="Excel")], "virtuales", 2026, 9).filas[0]
        self.assertEqual((f.tema, f.quien, f.puntos), ("Excel", "Dinamizador", 7))
        f = E.detalle_compromiso([act("Septiembre", actividad="Feria")], "actividades", 2026, 9).filas[0]
        self.assertEqual((f.tema, f.quien, f.puntos), ("Feria", "Dinamizador", 8))

    def test_only_records_of_that_month_and_sin_mes_counted_apart(self):
        d = E.detalle_compromiso([cap("Septiembre"), cap("Octubre"), cap(None), cap("")], "capacitaciones",
                                 2026, 9)
        self.assertEqual(len(d.filas), 1)
        self.assertEqual(d.sin_mes, 2)
        self.assertEqual(d.total_puntos, 10)

    def test_empty_detail(self):
        d = E.detalle_compromiso([], "virtuales", 2026, 9)
        self.assertEqual((d.filas, d.total_puntos, d.meta, d.sin_mes), ([], 0, 40, 0))

    def test_detail_total_matches_commitment_points(self):
        r = regs(caps=[cap5("Septiembre"), cap("Septiembre")])
        d = E.detalle_compromiso(r["capacitaciones"], "capacitaciones", 2026, 9)
        self.assertEqual(d.total_puntos, ev(r).compromiso("capacitaciones").puntos)


class PurezaTests(unittest.TestCase):
    def test_module_has_no_ui_db_or_network_imports(self):
        fuente = (Path(__file__).resolve().parents[1] / "metas2027_evaluacion.py").read_text(encoding="utf-8")
        for prohibido in ("PyQt5", "database_manager", "urllib", "requests", "supabase", "sqlite3",
                          "datetime.now", "date.today"):
            self.assertNotIn(prohibido, fuente, prohibido)

    def test_is_deterministic_for_the_same_today(self):
        r = regs(caps=[cap("Septiembre")])
        self.assertEqual(E.tira_mensual(r, HOY), E.tira_mensual(r, HOY))

    def test_inputs_are_not_mutated(self):
        r = regs(caps=[cap("Septiembre")])
        copia = {k: [dict(x) for x in v] for k, v in r.items()}
        E.tira_mensual(r, HOY)
        E.detalle_compromiso(r["capacitaciones"], "capacitaciones", 2026, 9)
        self.assertEqual(r, copia)


class ParidadConEtapa1Tests(unittest.TestCase):
    """Los puntos por registro son los mismos que muestra el Informe («Puntos meta»)."""

    def test_same_totals_as_informe_helpers(self):
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from test_informe_tira_meses_2027 import informe
        except Exception as exc:     # sin PyQt5 / entorno gráfico
            self.skipTest(f"módulo del Informe no disponible: {exc}")
        casos = {
            "capacitaciones": [cap("Septiembre"), cap5("Septiembre", categoria="tecnología"),
                               cap("Septiembre", imparte=None, categoria="ofimática")],
            "virtuales": [cv("Septiembre"), cv3("Septiembre", categoria="tecnología")],
            "actividades": [act("Septiembre"), act("Septiembre", responsable=None, horas=1)],
        }
        for clave, registros in casos.items():
            for r in registros:
                self.assertEqual(E.puntos_registro(clave, r),
                                 informe.InformeCuatrimestralWidget._puntos_de_registro(clave, r), (clave, r))


if __name__ == "__main__":
    unittest.main()
