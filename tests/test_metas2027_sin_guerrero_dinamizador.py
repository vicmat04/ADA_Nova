"""Metas 2027 Etapa 2: el Dinamizador no ve ni una palabra del Modo Guerrero / Facilitador (pedido del usuario, 2026-12-30).

«El Dinamizador no tiene que saber nada del modo guerrero […] en la interfaz del Dinamizador no se debe hablar ni
mencionar ese modo, es uso exclusivo de facilitadores.»

Qt offscreen, sin red: los hilos de carga son los dobles de `test_metas2027_module`. Se arma el widget como Dinamizador,
se visita cada pestaña en cada estado (cargando / contenido / vacío / error) y se recoge TODO el texto visible: etiquetas,
botones, pestañas, selectores, marcadores de campos, tooltips y tablas (encabezados y celdas). Ninguno puede contener
«guerrero» ni «facilitador» (sin importar mayúsculas ni tildes). Con el Modo Guerrero activo todo sigue como estaba.
"""
import os
import sys
import unicodedata
import unittest
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtWidgets import (QAbstractButton, QComboBox, QLabel, QLineEdit, QTableWidget, QTabBar,  # noqa: E402
                             QWidget)

import metas2027_module as modulo  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_historico_vista as hist  # noqa: E402
import test_metas2027_module as base  # noqa: E402

PALABRAS = ("guerrero", "facilitador")


def normal(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")
    return sin_tildes.casefold()


def textos_visibles(widget: QWidget):
    """Todo texto que el usuario puede leer en `widget` y sus hijos: (origen, texto)."""
    hallados = []

    def anotar(origen, texto):
        if texto:
            hallados.append((origen, str(texto)))

    for w in [widget] + widget.findChildren(QWidget):
        nombre = f"{type(w).__name__}#{w.objectName()}"
        anotar(nombre + ".toolTip", w.toolTip())
        anotar(nombre + ".statusTip", w.statusTip())
        anotar(nombre + ".whatsThis", w.whatsThis())
        anotar(nombre + ".accessibleName", w.accessibleName())
        anotar(nombre + ".windowTitle", w.windowTitle())
        if isinstance(w, QLabel):
            anotar(nombre + ".text", w.text())
        if isinstance(w, QAbstractButton):
            anotar(nombre + ".text", w.text())
        if isinstance(w, QLineEdit):
            anotar(nombre + ".placeholder", w.placeholderText())
            anotar(nombre + ".text", w.text())
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                anotar(nombre + ".item", w.itemText(i))
                anotar(nombre + ".itemToolTip", w.itemData(i, 3))      # Qt.ToolTipRole
        if isinstance(w, QTabBar):
            for i in range(w.count()):
                anotar(nombre + ".tab", w.tabText(i))
                anotar(nombre + ".tabToolTip", w.tabToolTip(i))
        if isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                item = w.horizontalHeaderItem(c)
                if item is not None:
                    anotar(nombre + ".encabezado", item.text())
                    anotar(nombre + ".encabezadoToolTip", item.toolTip())
            for r in range(w.rowCount()):
                item = w.verticalHeaderItem(r)
                if item is not None:
                    anotar(nombre + ".filaEncabezado", item.text())
                for c in range(w.columnCount()):
                    celda = w.item(r, c)
                    if celda is not None:
                        anotar(nombre + ".celda", celda.text())
                        anotar(nombre + ".celdaToolTip", celda.toolTip())
    return hallados


def prohibidos(widget: QWidget):
    return [(o, t) for o, t in textos_visibles(widget) if any(p in normal(t) for p in PALABRAS)]


class SinGuerreroBase(base.Metas2027ShellBase):
    def mirar(self, w, contexto):
        """Recorre las pestañas del rol y afirma que nada menciona el modo; devuelve lo hallado por si se necesita."""
        w.resize(1500, 1100)
        malos = prohibidos(w)
        self.assertEqual(malos, [], f"{contexto}: el Dinamizador ve texto del Modo Guerrero")

    def recorrer(self, w, contexto):
        for clave in w.claves_pestanas():
            w.seleccionar_pestana(clave)
            self.mirar(w, f"{contexto} · {clave}")


class DinamizadorSinGuerreroTest(SinGuerreroBase):
    def test_el_recolector_detecta_las_palabras_sin_importar_mayusculas_ni_tildes(self):
        # Salvaguarda de la propia prueba: si el recolector no ve un texto, el resto pasaría en falso.
        w = QLabel("MODO GUERRERO")
        w.setToolTip("Para el Facilitador")
        self.assertEqual(len(prohibidos(w)), 2)
        self.assertEqual(normal("Facilitádor"), "facilitador")

    def test_cargando(self):
        w = self.crear()
        self.recorrer(w, "sin refrescar")
        w.refrescar()
        self.recorrer(w, "cargando")

    def test_contenido_en_todas_las_pestanas(self):
        for oscuro in (False, True):
            w = self.crear(oscuro=oscuro)
            w.refrescar()
            self.infoplaza.instancias[-1].entregar(cumpl.REGISTROS, "")
            self.catalogo.instancias[-1].entregar([dict(i) for i in base.CATALOGO], "")
            w.seleccionar_pestana("hist")
            self.historico.instancias[-1].entregar([hist.propia()], "")
            self.recorrer(w, f"contenido oscuro={oscuro}")
            self.assertEqual(w.estado_pestana("reglas")[0], "contenido")
            self.assertEqual(w.estado_pestana("hist")[0], "contenido")

    def test_reglas_y_datos_no_habla_del_otro_rol(self):
        w = self.crear()
        w.refrescar()
        w.seleccionar_pestana("reglas")
        v = w.pagina("reglas").cuerpo()
        self.assertEqual(prohibidos(v), [])
        # Solo lo que el Dinamizador sí ve: nada de «ranking y promedios nacionales».
        self.assertEqual(v.quien_ve[0], ["", "Dinamizador"])
        self.assertTrue(all(len(f) == 2 for f in v.quien_ve))
        self.assertEqual([f[0] for f in v.quien_ve[1:]],
                         ["Su Infoplaza, mes a mes", "Acumulado por rango de meses", "Histórico 2025–2026"])
        self.assertFalse(any("nacional" in normal(f[0]) for f in v.quien_ve))

    def test_vacio_sin_infoplaza_identificable(self):
        w = self.crear(usuario=None)
        w.refrescar()
        self.recorrer(w, "vacío sin Infoplaza")
        self.assertEqual(w.estado_pestana("mes")[0], "vacio")
        self.assertEqual(w.estado_pestana("hist")[0], "vacio")

    def test_vacio_antes_de_septiembre_2026(self):
        self.hoy = date(2026, 8, 31)
        w = self.crear()
        w.refrescar()
        self.recorrer(w, "vacío antes de sept 2026")
        self.assertEqual(w.estado_pestana("mes")[0], "vacio")

    def test_vacio_sin_registros_ni_historico(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(cumpl.regs(), "")
        self.catalogo.instancias[-1].entregar([dict(i) for i in base.CATALOGO], "")
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar([], "")
        self.recorrer(w, "vacío sin registros ni histórico")

    def test_error_en_todas_las_pestanas(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(None, "HTTP 500")
        self.catalogo.instancias[-1].entregar(None, "sin red")
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar(None, "sin red")
        self.recorrer(w, "error")
        self.assertEqual(w.estado_pestana("mes")[0], "error")
        self.assertEqual(w.estado_pestana("hist")[0], "error")

    def test_cambiar_de_rol_y_volver_no_deja_rastro(self):
        w = self.crear()
        w.refrescar()
        w.actualizar_modo_facilitador(True)
        w.actualizar_modo_facilitador(False)
        self.recorrer(w, "tras volver de Guerrero")


class GuerreroConservaSusTextosTest(SinGuerreroBase):
    """PRESERVE: con el Modo Guerrero activo todo sigue exactamente como estaba."""

    def test_subtitulo_y_pestanas(self):
        w = self.crear(guerrero=True)
        self.assertEqual(w.lbl_subtitulo.text(), "Modo Guerrero · todas las Infoplazas")
        self.assertEqual(self.nombres(w), base.GUERRERO)

    def test_quien_ve_que_completo_con_la_columna_guerrero_facilitador(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("reglas")
        v = w.pagina("reglas").cuerpo()
        self.assertEqual(v.lbl_titulo_quien.text(), "Quién ve qué")
        self.assertEqual(v.quien_ve, [
            ["", "Dinamizador", "Guerrero / Facilitador"],
            ["Su Infoplaza, mes a mes", "✔", "✔ (cualquiera)"],
            ["Ranking y promedios nacionales", "—", "✔"],
            ["Acumulado por rango de meses", "✔ (el suyo)", "✔ (todas)"],
            ["Histórico 2025–2026", "✔ (el suyo)", "✔ (todos)"],
        ])
        textos = [t for _, t in textos_visibles(v)]
        self.assertIn("Guerrero / Facilitador", textos)
        self.assertIn("Ranking y promedios nacionales", textos)

    def test_el_recolector_si_ve_el_texto_del_modo_en_guerrero(self):
        w = self.crear(guerrero=True)
        self.assertTrue(any("guerrero" in normal(t) for _, t in textos_visibles(w)))

    def test_cambiar_a_guerrero_vuelve_a_mostrar_los_textos(self):
        w = self.crear()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.lbl_subtitulo.text(), "Modo Guerrero · todas las Infoplazas")
        w.seleccionar_pestana("reglas")
        self.assertIn("Guerrero / Facilitador", [t for _, t in textos_visibles(w.pagina("reglas").cuerpo())])


if __name__ == "__main__":
    unittest.main()
