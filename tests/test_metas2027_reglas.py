import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import metas2027_reglas as R


class PeriodoTests(unittest.TestCase):
    def test_reglas_2027_from_september_2026(self):
        self.assertFalse(R.usa_reglas_2027(2026, 2))  # mayo a agosto 2026
        self.assertTrue(R.usa_reglas_2027(2026, 3))   # septiembre a diciembre 2026
        self.assertTrue(R.usa_reglas_2027(2027, 1))
        self.assertFalse(R.usa_reglas_2027(2025, 3))


class CategoriasTests(unittest.TestCase):
    def test_official_lists(self):
        self.assertEqual(len(R.CATEGORIAS_CAPACITACION), 10)
        self.assertEqual(len(R.CATEGORIAS_ACTIVIDAD), 12)
        self.assertEqual(R.CATEGORIAS_CAPACITACION[0], "Tecnología e Inteligencia Artificial (IA)")
        self.assertEqual(R.CATEGORIAS_CAPACITACION[1], "Tecnología")
        self.assertEqual(R.CATEGORIAS_ACTIVIDAD[-1], "Otras")

    def test_es_categoria_vigente(self):
        self.assertTrue(R.es_categoria_vigente("CAPACITACION", "Idiomas"))
        self.assertFalse(R.es_categoria_vigente("CAPACITACION", "Ofimática"))
        self.assertTrue(R.es_categoria_vigente("ACTIVIDAD", "Cívica y Ciudadana"))
        self.assertFalse(R.es_categoria_vigente("ACTIVIDAD", "Idiomas"))


class PuntosPresencialTests(unittest.TestCase):
    def test_tecnologia_3h_dinamizador(self):
        p = R.puntos_capacitacion("Tecnología e Inteligencia Artificial (IA)", 3, "Dinamizador")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (3, 3, 4, 10))

    def test_otra_categoria_1h_aliada(self):
        p = R.puntos_capacitacion("Idiomas", 1, "Institución aliada")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (2, 1, 2, 5))

    def test_duration_boundaries(self):
        self.assertEqual(R.puntos_capacitacion("Tecnología", 1.5, "Dinamizador").duracion, 1)
        self.assertEqual(R.puntos_capacitacion("Tecnología", 2, "Dinamizador").duracion, 2)
        self.assertEqual(R.puntos_capacitacion("Tecnología", 2.9, "Dinamizador").duracion, 2)
        self.assertEqual(R.puntos_capacitacion("Tecnología", 8, "Dinamizador").duracion, 3)
        self.assertEqual(R.puntos_capacitacion("Tecnología", 0.5, "Dinamizador").duracion, 0)

    def test_missing_imparte_scores_zero(self):
        p = R.puntos_capacitacion("Tecnología", 2, None)
        self.assertEqual((p.quien, p.total), (0, 5))


class PuntosVirtualTests(unittest.TestCase):
    def test_categoria_and_participante(self):
        p = R.puntos_curso_virtual("Tecnología", 5, "Dinamizador")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (2, 1, 2, 5))
        p = R.puntos_curso_virtual("Idiomas", 5, "Usuario de la Infoplaza")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (1, 1, 1, 3))

    def test_duration_boundaries(self):
        d = lambda h: R.puntos_curso_virtual("Idiomas", h, "Dinamizador").duracion
        self.assertEqual([d(1), d(10), d(10.5), d(50), d(51), d(0.5)], [1, 1, 2, 2, 3, 0])


class PuntosActividadTests(unittest.TestCase):
    def test_any_category_scores_two(self):
        p = R.puntos_actividad(2, "Dinamizador")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (2, 2, 3, 7))
        p = R.puntos_actividad(1, "Institución aliada")
        self.assertEqual((p.categoria, p.duracion, p.quien, p.total), (2, 1, 2, 5))


class ValidacionYTextoTests(unittest.TestCase):
    def test_horas_minimo_una(self):
        self.assertTrue(R.horas_validas(1))
        self.assertTrue(R.horas_validas(1.5))
        self.assertFalse(R.horas_validas(0.5))
        self.assertFalse(R.horas_validas(None))

    def test_desglose_tooltip(self):
        p = R.puntos_capacitacion("Tecnología", 2, "Dinamizador")
        self.assertEqual(R.desglose(p, "imparte"), "categoría 3 + duración 2 + imparte 4 = 9 pts")


class CompromisosMensualesTests(unittest.TestCase):
    def test_constantes_del_compromiso(self):
        c = R.COMPROMISOS
        self.assertEqual((c["capacitaciones"].meta, c["capacitaciones"].valor), (30, 35))
        self.assertEqual((c["virtuales"].meta, c["virtuales"].valor), (40, 15))
        self.assertEqual((c["actividades"].meta, c["actividades"].valor), (10, 15))

    def test_porcentaje_proporcional_con_un_decimal_y_tope(self):
        self.assertEqual(R.porcentaje(15, 30, 35), 17.5)
        self.assertEqual(R.porcentaje(45, 30, 35), 35.0)   # tope: no pasa del valor del compromiso
        self.assertEqual(R.porcentaje(0, 30, 35), 0.0)
        self.assertEqual(R.porcentaje(7, 30, 35), 8.2)      # 8.1666...
        self.assertEqual(R.porcentaje(6, 40, 15), 2.3)      # 2.25 sube, igual que el mockup (half-up)

    def test_meses_evaluados_desde_septiembre_2026_hasta_hoy(self):
        self.assertEqual(R.meses_evaluados(date(2026, 8, 31)), [])
        self.assertEqual(R.meses_evaluados(date(2026, 9, 1)), [(2026, 9)])
        self.assertEqual(R.meses_evaluados(date(2026, 12, 10)),
                         [(2026, 9), (2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual(R.meses_evaluados(date(2027, 2, 3))[-2:], [(2027, 1), (2027, 2)])
        self.assertEqual(len(R.meses_evaluados(date(2027, 2, 3))), 6)

    def test_cuatrimestre_de_un_mes(self):
        self.assertEqual([R.cuatrimestre_de_mes(m) for m in (1, 4, 5, 8, 9, 12)], [1, 1, 2, 2, 3, 3])

    def test_nombre_mes_ignora_mayusculas_y_espacios(self):
        self.assertEqual(R.nombre_mes(" octubre "), "Octubre")
        self.assertEqual(R.nombre_mes("NOVIEMBRE"), "Noviembre")
        self.assertIsNone(R.nombre_mes(None))
        self.assertIsNone(R.nombre_mes(""))
        self.assertIsNone(R.nombre_mes("Brumario"))

    def test_puntos_por_mes_suma_y_omite_registros_sin_mes(self):
        regs = [{"mes": "octubre", "p": 5}, {"mes": "Octubre", "p": 4}, {"mes": "Noviembre", "p": 0},
                {"mes": None, "p": 9}, {"mes": "", "p": 9}, {"p": 9}]
        self.assertEqual(R.puntos_por_mes(regs, lambda r: r["p"]), {"Octubre": 9, "Noviembre": 0})

    def test_tarjeta_con_registros(self):
        t = R.tarjeta_mes(2026, 10, "capacitaciones", "ok", 15, hoy=date(2026, 12, 10))
        self.assertEqual((t.nombre, t.estado, t.actual), ("Octubre", "ok", False))
        self.assertEqual((t.linea_puntos, t.linea_pct), ("15 / 30 pts", "17.5 % de 35 %"))
        self.assertEqual(t.progreso, 0.5)

    def test_tarjeta_con_tope(self):
        t = R.tarjeta_mes(2026, 10, "capacitaciones", "ok", 45, hoy=date(2026, 12, 10))
        self.assertEqual((t.linea_puntos, t.linea_pct), ("45 / 30 pts", "35.0 % de 35 %"))
        self.assertEqual(t.progreso, 1.0)

    def test_tarjeta_marca_el_mes_actual(self):
        t = R.tarjeta_mes(2026, 12, "actividades", "ok", 5, hoy=date(2026, 12, 10))
        self.assertTrue(t.actual)
        self.assertEqual((t.linea_puntos, t.linea_pct), ("5 / 10 pts", "7.5 % de 15 %"))
        self.assertFalse(R.tarjeta_mes(2026, 11, "actividades", "ok", 5, hoy=date(2026, 12, 10)).actual)
        # mismo mes de otro año no es el actual
        self.assertFalse(R.tarjeta_mes(2026, 12, "actividades", "ok", 5, hoy=date(2027, 12, 10)).actual)

    def test_tarjeta_sin_registros_sin_datos_y_cargando(self):
        hoy = date(2026, 12, 10)
        t = R.tarjeta_mes(2026, 9, "virtuales", "vacio", None, hoy=hoy)
        self.assertEqual((t.linea_puntos, t.linea_pct, t.progreso), ("—", "sin registros", 0.0))
        t = R.tarjeta_mes(2026, 9, "virtuales", "sin_datos", None, hoy=hoy)
        self.assertEqual((t.linea_puntos, t.linea_pct), ("—", "sin datos"))
        t = R.tarjeta_mes(2026, 9, "virtuales", "cargando", None, hoy=hoy)
        self.assertEqual((t.linea_puntos, t.linea_pct), ("—", "cargando…"))

    def test_tarjeta_virtuales_usa_meta_40_y_valor_15(self):
        t = R.tarjeta_mes(2026, 9, "virtuales", "ok", 10, hoy=date(2026, 12, 10))
        self.assertEqual((t.linea_puntos, t.linea_pct), ("10 / 40 pts", "3.8 % de 15 %"))  # 3.75 sube


if __name__ == "__main__":
    unittest.main()
