"""Versión 4.2.0.0 y documentación de «Metas 2027» (T13, S4, D15).

Sin Qt, sin red y sin importar ADA_Nova (arranca la app real): la versión se lee del código fuente con `ast`; el manual
(`manual para ADA 4.0.md` y `manualADA4.html`, mantenidos a mano) se comprueba como texto, y los números que explica
(bandas de color, máximo 65 %) se comparan con las fuentes únicas `metas2027_evaluacion` / `metas2027_reglas`.
"""
import ast
import re
import sys
import unicodedata
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import metas2027_evaluacion as evaluacion  # noqa: E402
import metas2027_export as exportacion  # noqa: E402
import metas2027_reglas as reglas  # noqa: E402

FUENTE = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
MANUAL_MD = (RAIZ / "manual para ADA 4.0.md").read_text(encoding="utf-8")
MANUAL_HTML = (RAIZ / "manualADA4.html").read_text(encoding="utf-8")
RUTA_MANUAL_GUERRERO = RAIZ / "manualGuerrero.html"
SPEC = (RAIZ / "ADA_Nova_4.0.5.1.spec").read_text(encoding="utf-8")

# Pestañas que ve el Dinamizador (el manual general solo habla de estas).
PESTANAS = ("Mi cumplimiento", "Acumulado", "Histórico 2025–2026", "Reglas y datos")
# Pestañas exclusivas del Modo Guerrero (solo van en manualGuerrero.html).
PESTANAS_GUERRERO = ("Vista nacional", "Detalle por Infoplaza", "Acumulado", "Histórico 2025–2026")
# Lo que el manual del Dinamizador no puede nombrar ni insinuar.
PROHIBIDAS = ("guerrero", "facilitador", "vista nacional", "detalle por infoplaza", "cuadro final nacional",
              "ranking nacional", "promedios nacionales", "avance nacional", "cuadro de metas", "exportar excel",
              "exportar consolidado", "precarga", "prefetch", "otros roles", "que ve cada rol")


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


def _normalizado(texto):
    """Minúsculas y sin tildes, para comparar sin importar mayúsculas ni acentos."""
    sin_tildes = unicodedata.normalize("NFD", texto)
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").lower()


def _marca(texto):
    """«A.D.A. 4.0» y «ADA 4.0» se leen igual: se quitan los puntos de las siglas."""
    return texto.replace("A.D.A.", "ADA").replace("A.D.A", "ADA")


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


class ManualGeneralSinModoGuerreroTest(unittest.TestCase):
    """El Dinamizador no sabe nada del Modo Guerrero: el manual general no lo nombra ni lo insinúa."""

    def test_ningun_formato_nombra_lo_exclusivo_de_los_facilitadores(self):
        for nombre, texto in (("md", MANUAL_MD), ("html", _texto_plano(MANUAL_HTML)), ("html crudo", MANUAL_HTML)):
            normalizado = _normalizado(texto)
            for palabra in PROHIBIDAS:
                self.assertNotIn(palabra, normalizado, f"{nombre}: «{palabra}»")

    def test_la_marca_es_ada_4_2_en_titulo_portada_e_intro(self):
        titulo = re.search(r"<title>(.*?)</title>", MANUAL_HTML, re.S).group(1)
        self.assertIn("ADA 4.2", _marca(titulo))
        portada = re.search(r'<header id="intro" class="hero">(.*?)</header>', MANUAL_HTML, re.S).group(1)
        self.assertIn("ADA 4.2", _marca(_texto_plano(portada)))
        marca_lateral = re.search(r'<div class="brand">(.*?)</div>', MANUAL_HTML, re.S).group(1)
        self.assertIn("ADA 4.2", _marca(_texto_plano(marca_lateral)))
        self.assertIn("ADA 4.2", _marca(MANUAL_MD.splitlines()[0]))

    def test_no_queda_la_marca_ada_4_0(self):
        for nombre, texto in (("md", MANUAL_MD), ("html", _texto_plano(MANUAL_HTML))):
            self.assertNotRegex(_marca(texto), r"ADA 4\.0\b", nombre)

    def test_el_manual_del_dinamizador_solo_lista_sus_pestanas(self):
        for texto in (_seccion_md(), _texto_plano(_seccion_html())):
            for pestana in PESTANAS:
                self.assertIn(pestana, texto)

    def test_conserva_los_finales_de_linea_consistentes(self):
        # Los blobs versionados son LF; con core.autocrlf el árbol de trabajo queda en CRLF. Cualquiera de los dos
        # sirve, pero no mezclados (una edición a mano que deja líneas con otro final).
        for ruta in ("manual para ADA 4.0.md", "manualADA4.html"):
            datos = (RAIZ / ruta).read_bytes()
            crlf = datos.count(b"\r\n")
            lf_solos = datos.count(b"\n") - crlf
            self.assertEqual(datos.count(b"\r") - crlf, 0, f"{ruta}: hay CR sueltos")
            self.assertTrue(crlf == 0 or lf_solos == 0, f"{ruta}: finales mezclados ({crlf} CRLF y {lf_solos} LF)")


class ManualGuerreroTest(unittest.TestCase):
    """manualGuerrero.html: el manual corto de los facilitadores, solo con lo que existe en el código."""

    @classmethod
    def setUpClass(cls):
        cls.existe = RUTA_MANUAL_GUERRERO.is_file()
        cls.html = RUTA_MANUAL_GUERRERO.read_text(encoding="utf-8") if cls.existe else ""
        cls.texto = _texto_plano(cls.html)

    def test_existe(self):
        self.assertTrue(self.existe, "falta manualGuerrero.html")

    def test_usa_el_mismo_aspecto_que_el_manual_general(self):
        self.assertIn("--primary: #1d4ed8;", self.html)
        for clase in ("sidebar", "main-content", "note", "procedure-box", "step-list"):
            self.assertIn(f'class="{clase}', self.html.replace("class='", 'class="'), clase)
        self.assertTrue(self.html.lstrip().startswith("<!DOCTYPE html>"))
        self.assertIn('<html lang="es">', self.html)

    def test_titulo_con_la_marca_ada_4_2(self):
        titulo = re.search(r"<title>(.*?)</title>", self.html, re.S).group(1)
        self.assertIn("ADA 4.2", _marca(titulo))
        self.assertNotRegex(_marca(self.texto), r"ADA 4\.0\b")

    def test_explica_que_es_exclusivo_de_facilitadores_y_como_se_activa(self):
        normalizado = _normalizado(self.texto)
        self.assertIn("modo guerrero", normalizado)
        self.assertIn("exclusivo de los facilitadores", normalizado)
        self.assertIn("Ctrl + F", self.texto)
        self.assertIn('QShortcut(QKeySequence("Ctrl+F"), self, self.toggle_guerrero_mode)', FUENTE)
        self.assertIn("MODO GUERRERO", self.texto)

    def test_menciona_cada_pestana_guerrero_de_metas_2027(self):
        for pestana in PESTANAS_GUERRERO:
            self.assertIn(pestana, self.texto)
        for frase in ("Todas las regionales", "Buscar Infoplaza o N.º", "Exportar Excel", "Cuadro final nacional"):
            self.assertIn(frase, self.texto)

    def test_los_nombres_de_archivo_son_los_que_genera_la_exportacion(self):
        self.assertIn(exportacion.nombre_archivo_nacional(2026, 11), self.texto)
        acumulado = exportacion.nombre_archivo_acumulado((2026, 9), (2026, 12))
        self.assertIn(acumulado, self.texto)

    def test_ids_y_enlaces_internos_son_consistentes(self):
        ids = set(re.findall(r'id="([^"]+)"', self.html))
        for destino in re.findall(r'href="#([^"]+)"', self.html):
            self.assertIn(destino, ids)

    def test_esta_empaquetado_igual_que_el_manual_general(self):
        general = "        ('manualADA4.html', '.'),\n"
        guerrero = "        ('manualGuerrero.html', '.'),\n"
        self.assertEqual(SPEC.count(general), 1)
        self.assertEqual(SPEC.count(guerrero), 1)
        self.assertEqual(SPEC.index(guerrero), SPEC.index(general) + len(general))

    def test_el_manual_general_no_enlaza_al_manual_guerrero(self):
        self.assertNotIn("manualGuerrero", MANUAL_HTML)
        self.assertNotIn("manualGuerrero", MANUAL_MD)


if __name__ == "__main__":
    unittest.main()
