"""Versión 4.2.0.0 y documentación de «Metas 2027» (T13, S4, D15).

Sin Qt, sin red y sin importar ADA_Nova (arranca la app real): la versión se lee del código fuente con `ast`; el manual
(`manual para ADA 4.0.md` y `manualADA4.html`, mantenidos a mano) se comprueba como texto, y los números que explica
(bandas de color, máximo 65 %) se comparan con las fuentes únicas `metas2027_evaluacion` / `metas2027_reglas`.
"""
import ast
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import metas2027_evaluacion as evaluacion  # noqa: E402
import metas2027_reglas as reglas  # noqa: E402

FUENTE = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
MANUAL_MD = (RAIZ / "manual para ADA 4.0.md").read_text(encoding="utf-8")
MANUAL_HTML = (RAIZ / "manualADA4.html").read_text(encoding="utf-8")

PESTANAS = ("Mi cumplimiento", "Detalle por Infoplaza", "Vista nacional", "Acumulado", "Histórico 2025–2026",
            "Reglas y datos")


def _constante(nombre):
    for nodo in ast.parse(FUENTE).body:
        if isinstance(nodo, ast.Assign) and any(isinstance(t, ast.Name) and t.id == nombre for t in nodo.targets):
            return ast.literal_eval(nodo.value)
    raise AssertionError(f"{nombre} no está definido en ADA_Nova.py")


def _seccion_md():
    inicio = MANUAL_MD.index("## 🏆 Metas 2027")
    siguiente = MANUAL_MD.find("\n---", inicio)
    return MANUAL_MD[inicio:siguiente]


def _seccion_html():
    inicio = MANUAL_HTML.index('<section id="metas2027">')
    return MANUAL_HTML[inicio:MANUAL_HTML.index("</section>", inicio)]


def _texto_plano(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


class VersionTest(unittest.TestCase):
    def test_version_es_4_2_0_0(self):
        self.assertEqual(_constante("VERSION"), "4.2.0.0")

    def test_version_ui_se_deriva_de_version(self):
        self.assertIn('VERSION_UI = ".".join(VERSION.split(".")[:3])', FUENTE)

    def test_no_queda_la_version_anterior_en_la_constante(self):
        self.assertNotIn('VERSION = "4.1.0.0"', FUENTE)

    def test_fecha_de_version_es_la_del_lanzamiento_con_el_mismo_formato(self):
        fecha = _constante("fechaVersion")
        self.assertEqual(fecha, "30/12/2026")
        self.assertRegex(fecha, r"^\d{2}/\d{2}/\d{4}$")


class ManualTest(unittest.TestCase):
    def test_md_tiene_la_seccion_y_cada_pestana(self):
        seccion = _seccion_md()
        for pestana in PESTANAS:
            self.assertIn(pestana, seccion)

    def test_html_tiene_la_seccion_el_enlace_del_indice_y_cada_pestana(self):
        self.assertIn('<a href="#metas2027">', MANUAL_HTML)
        texto = _texto_plano(_seccion_html())
        for pestana in PESTANAS:
            self.assertIn(pestana, texto)

    def test_la_seccion_va_despues_de_metas_estrategicas_y_antes_de_novedades(self):
        self.assertLess(MANUAL_MD.index("## 🎯 Módulo de Metas Estratégicas"), MANUAL_MD.index("## 🏆 Metas 2027"))
        self.assertLess(MANUAL_MD.index("## 🏆 Metas 2027"), MANUAL_MD.index("## 🔔 Centro de Novedades"))
        self.assertLess(MANUAL_HTML.index('<section id="metas">'), MANUAL_HTML.index('<section id="metas2027">'))
        self.assertLess(MANUAL_HTML.index('<section id="metas2027">'), MANUAL_HTML.index('<section id="novedades">'))

    def test_ambos_formatos_explican_lo_mismo(self):
        for texto in (_seccion_md(), _texto_plano(_seccion_html())):
            self.assertIn("65 %", texto)
            self.assertIn("3 de 5 compromisos", texto)
            self.assertIn("septiembre 2026", texto)
            self.assertIn("solo lectura", texto)
            self.assertIn("Exportar Excel", texto)
            self.assertIn("Según cierre", texto)
            self.assertIn("no es un ranking oficial", texto)
            self.assertIn("Pendiente de definir", texto)

    def test_los_numeros_del_manual_son_los_de_las_fuentes_unicas(self):
        self.assertEqual(evaluacion.MAXIMO, 65.0)
        for texto in (_seccion_md(), _texto_plano(_seccion_html())):
            self.assertIn(f"{evaluacion.UMBRAL_VERDE:.1f} %", texto)
            self.assertIn(f"{evaluacion.UMBRAL_AMBAR:.1f} %", texto)
            for compromiso in reglas.COMPROMISOS.values():
                self.assertIn(compromiso.nombre, texto)
                self.assertIn(f"{compromiso.valor} %", texto)
                self.assertIn(f"{compromiso.meta} puntos", texto)

    def test_no_promete_lo_que_no_existe(self):
        # El Desafío, la Formación continua y las Redes sociales están fuera de esta etapa; el gráfico mensual del
        # Histórico no se construyó (la fuente no tiene serie mensual).
        for texto in (_seccion_md(), _texto_plano(_seccion_html())):
            self.assertNotIn("Gestionar desafío", texto)
            self.assertNotIn("Avance mensual del período", texto)

    def test_pie_de_ambos_formatos_con_la_fecha_de_actualizacion(self):
        for texto in (MANUAL_MD, MANUAL_HTML):
            self.assertIn("Última actualización: 30 de diciembre, 2026", texto)
            self.assertNotIn("25 de marzo, 2026", texto)
        self.assertEqual(MANUAL_MD.count("Última actualización"), 1)
        self.assertEqual(MANUAL_HTML.count("Última actualización"), 1)

    def test_preserva_lo_anterior_del_manual(self):
        for texto in (MANUAL_MD, _texto_plano(MANUAL_HTML)):
            self.assertIn("Metas Estratégicas", texto)
            self.assertIn("Centro de Novedades", texto)
            self.assertIn("Protocolo de Soporte Técnico" if texto is MANUAL_MD else "Soporte", texto)
        self.assertEqual(MANUAL_MD.count("## 🎯 Módulo de Metas Estratégicas"), 1)
        self.assertEqual(MANUAL_HTML.count('<section id="metas">'), 1)


if __name__ == "__main__":
    unittest.main()
