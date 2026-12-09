import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()
