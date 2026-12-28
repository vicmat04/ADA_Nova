"""Metas 2027 Etapa 1 (T11, S13): arreglos visuales rápidos del Informe Cuatrimestral.

(a) celdas «Falta completar» en color de aviso (ámbar), en tema oscuro y claro;
(b) etiquetas de las pestañas sin recortes;
(c) encabezado superior rediseñado (etiqueta «Año», ubicación solo en el tooltip, sin subtítulo);
(d) modo edición: «CANCELAR» y «✔ ACTUALIZAR» con espacio suficiente.

Sin red ni base real (mismos mocks que test_informe_barra_compacta_2027) y con QT_QPA_PLATFORM=offscreen.
Las medidas de texto usan tipografías reales de Windows cuando existen (QT_QPA_FONTDIR): sin ellas la
plataforma offscreen mide cualquier texto con una fuente de reserva y los recortes no se reproducen.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FUENTES_WINDOWS = r"C:\Windows\Fonts"
if os.path.isdir(_FUENTES_WINDOWS):
    os.environ.setdefault("QT_QPA_FONTDIR", _FUENTES_WINDOWS)
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtGui import QColor, QFont, QFontMetrics  # noqa: E402
from PyQt5.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QPushButton, QSpinBox  # noqa: E402

from test_informe_barra_compacta_2027 import (  # noqa: E402
    BarraBase, CAT_ANTIGUA, act, cap, cv, informe,
)

AMBAR_OSCURO = QColor("#fbbf24")
AMBAR_CLARO = QColor("#b45309")
FALTA = "Falta completar"


def sin_etiquetas(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


class VisualBase(BarraBase):
    """BarraBase con una tipografía real de la aplicación (Segoe UI) para que las medidas sean las de Windows."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._fuente_previa = QFont(cls.app.font())
        if os.environ.get("QT_QPA_FONTDIR"):
            cls.app.setFont(QFont("Segoe UI", 9))

    @classmethod
    def tearDownClass(cls):
        cls.app.setFont(cls._fuente_previa)

    def tema(self, oscuro: bool):
        self.w.update_theme(oscuro)
        self.app.processEvents()
        self.app.processEvents()


def nombre_de(widget) -> str:
    return widget.text() if hasattr(widget, "text") else (widget.objectName() or type(widget).__name__)


def pixeles_cercanos(tabla, fila: int, col: int, color: QColor, tolerancia: int = 60) -> int:
    """Cantidad de píxeles de la celda (tal como se ve en pantalla) cercanos a `color`."""
    imagen = tabla.viewport().grab().toImage()
    rect = tabla.visualRect(tabla.model().index(fila, col))
    n = 0
    for x in range(max(rect.left(), 0), min(rect.right(), imagen.width() - 1) + 1):
        for y in range(max(rect.top(), 0), min(rect.bottom(), imagen.height() - 1) + 1):
            c = imagen.pixelColor(x, y)
            if abs(c.red() - color.red()) + abs(c.green() - color.green()) + abs(c.blue() - color.blue()) < tolerancia:
                n += 1
    return n


# ---------------------------------------------------------------------------
# (a) «Falta completar» en color de aviso
# ---------------------------------------------------------------------------
class FaltaCompletarColorTest(VisualBase):
    MIN_PIXELES = 12   # un texto de 14 px en ámbar deja muchos más; el texto normal deja cero

    def casos(self):
        """(nombre, tabla, columnas que muestran «Falta completar» en la fila 1, columna normal en la fila 0)."""
        w = self.w
        return [
            ("capacitaciones", w.table_cap, [w._cap_cols["imparte"]], w._cap_cols["imparte"]),
            ("actividades", w.table_act,
             [w._act_cols["mes"], w._act_cols["responsable"], w._act_cols["horas"]], w._act_cols["responsable"]),
            ("virtuales", w.table_cv,
             [w._cv_cols["mes"], w._cv_cols["plataforma"], w._cv_cols["participante"]], w._cv_cols["plataforma"]),
        ]

    def preparar(self):
        self.cargar(
            caps=[cap("Octubre"), cap("Octubre", imparte=None)],
            acts=[act("Octubre"), act(None, horas=None, responsable=None)],
            cvs=[cv("Octubre"), cv(None, participante=None, plataforma=None)])
        self.mostrar()
        for tab in (self.w.tab_capacitaciones, self.w.tab_actividades, self.w.tab_cursos_virtuales):
            self.abrir(tab)

    def test_el_texto_de_la_celda_sigue_siendo_falta_completar(self):
        self.preparar()
        for nombre, tabla, cols, _ in self.casos():
            for col in cols:
                self.assertEqual(tabla.item(1, col).text(), FALTA, nombre)

    def verificar(self, oscuro: bool):
        ambar = AMBAR_OSCURO if oscuro else AMBAR_CLARO
        for nombre, tabla, cols, col_normal in self.casos():
            self.abrir({"capacitaciones": self.w.tab_capacitaciones, "actividades": self.w.tab_actividades,
                        "virtuales": self.w.tab_cursos_virtuales}[nombre])
            for col in cols:
                self.assertGreater(pixeles_cercanos(tabla, 1, col, ambar), self.MIN_PIXELES,
                                   f"{nombre}: la celda «Falta completar» (col {col}) no se ve ámbar")
            self.assertEqual(pixeles_cercanos(tabla, 0, col_normal, ambar), 0,
                             f"{nombre}: una celda normal no debe verse ámbar")

    def test_tema_oscuro_celdas_falta_completar_en_ambar_y_normales_no(self):
        self.preparar()
        self.tema(True)
        self.verificar(oscuro=True)

    def test_tema_claro_celdas_falta_completar_en_ambar_y_normales_no(self):
        self.preparar()
        self.tema(False)
        self.verificar(oscuro=False)

    def test_sobrevive_a_los_cambios_de_tema_sin_volver_a_cargar(self):
        self.preparar()
        for oscuro in (True, False, True, False):
            self.tema(oscuro)
            self.verificar(oscuro=oscuro)

    def test_sobrevive_a_volver_a_dibujar_las_tablas(self):
        self.preparar()
        self.tema(False)
        self.cargar(
            caps=[cap("Octubre"), cap("Octubre", imparte=None)],
            acts=[act("Octubre"), act(None, horas=None, responsable=None)],
            cvs=[cv("Octubre"), cv(None, participante=None, plataforma=None)])
        self.app.processEvents()
        self.verificar(oscuro=False)
        self.tema(True)
        self.verificar(oscuro=True)

    def test_la_categoria_anterior_tambien_se_ve_en_aviso(self):
        self.cargar(caps=[cap("Octubre", categoria=CAT_ANTIGUA), cap("Octubre")])
        self.mostrar()
        self.abrir(self.w.tab_capacitaciones)
        for oscuro, ambar in ((True, AMBAR_OSCURO), (False, AMBAR_CLARO)):
            self.tema(oscuro)
            col = self.w._cap_cols["categoria"]
            self.assertGreater(pixeles_cercanos(self.w.table_cap, 0, col, ambar), self.MIN_PIXELES)
            self.assertEqual(pixeles_cercanos(self.w.table_cap, 1, col, ambar), 0)

    def test_el_resto_de_la_fila_y_otras_tablas_no_cambian_de_color(self):
        self.preparar()
        for oscuro, ambar in ((True, AMBAR_OSCURO), (False, AMBAR_CLARO)):
            self.tema(oscuro)
            for nombre, tabla, _, _ in self.casos():
                self.abrir({"capacitaciones": self.w.tab_capacitaciones, "actividades": self.w.tab_actividades,
                            "virtuales": self.w.tab_cursos_virtuales}[nombre])
                for col in range(tabla.columnCount()):
                    if tabla.item(1, col) is not None and tabla.item(1, col).text() == FALTA:
                        continue
                    if tabla.item(1, col) is None:
                        continue
                    if "anterior" in tabla.item(1, col).text():
                        continue
                    self.assertEqual(pixeles_cercanos(tabla, 1, col, ambar), 0, f"{nombre} col {col}")


# ---------------------------------------------------------------------------
# (b) pestañas sin recortes
# ---------------------------------------------------------------------------
class PestanasSinRecorteTest(VisualBase):
    def verificar_pestanas(self):
        barra = self.w.tabs.tabBar()
        fuente = QFont(self.app.font())
        fuente.setPixelSize(13)
        fuente.setBold(True)   # el estilo de las pestañas es 13 px en negrita
        metricas = QFontMetrics(fuente)
        visibles = [i for i in range(barra.count()) if barra.isTabVisible(i)]
        self.assertGreaterEqual(len(visibles), 5)
        for i in visibles:
            texto = barra.tabText(i)
            necesario = metricas.horizontalAdvance(texto) + 2 * 12
            self.assertGreaterEqual(barra.tabRect(i).width(), necesario,
                                    f"pestaña «{texto}»: ancho {barra.tabRect(i).width()} < {necesario}")
        # ninguna se achica ni aparecen flechas de desplazamiento
        self.assertEqual(barra.elideMode(), Qt.ElideNone)

    def test_ninguna_etiqueta_recortada_en_claro_y_oscuro_a_1366_y_1650(self):
        self.cargar()
        for ancho in (1366, 1650):
            self.mostrar(ancho=ancho)
            for oscuro in (False, True):
                self.tema(oscuro)
                self.verificar_pestanas()

    def test_tampoco_las_pestanas_del_modo_facilitador(self):
        self.cargar()
        self.mostrar(ancho=1366)
        self.w.actualizar_modo_facilitador(True)
        self.tema(False)
        textos = [self.w.tabs.tabText(i) for i in range(self.w.tabs.count())]
        self.assertIn("Infoplazas", textos)
        self.assertIn("Avance Nacional", textos)
        self.verificar_pestanas()

    def test_la_primera_pestana_muestra_su_texto_completo(self):
        self.cargar()
        self.mostrar(ancho=1366)
        self.tema(False)
        self.assertEqual(self.w.tabs.tabText(0), "I. Capacitaciones")


# ---------------------------------------------------------------------------
# (c) encabezado superior
# ---------------------------------------------------------------------------
class EncabezadoTest(VisualBase):
    UBICACION = "Las Tablas, Los Santos"

    def poner_infoplaza(self):
        self.w.infoplaza_id = "613"
        self.w.infoplaza_info = {"numero": 613, "nombre": "El Carate", "distrito": "Las Tablas",
                                 "provincia": "Los Santos"}
        self.w.actualizar_encabezado_titulo()
        self.app.processEvents()

    def textos_visibles(self):
        return [sin_etiquetas(lbl.text()) for lbl in self.w.header_card.findChildren(QLabel)
                if not lbl.isHidden() and lbl.text()]

    def test_la_etiqueta_del_anio_dice_solo_anio(self):
        self.mostrar()
        self.assertEqual(self.w.lbl_anio.text(), "Año")
        self.assertFalse(any("REPORTE" in t.upper() for t in self.textos_visibles()))

    def test_el_nombre_va_sin_ubicacion_y_la_ubicacion_queda_en_el_tooltip(self):
        self.mostrar()
        self.poner_infoplaza()
        self.assertEqual(sin_etiquetas(self.w.lbl_titulo.text()), "613 - El Carate")
        self.assertIn(self.UBICACION, self.w.lbl_titulo.toolTip())
        for texto in self.textos_visibles():
            self.assertNotIn("Las Tablas", texto)
            self.assertNotIn("Los Santos", texto)

    def test_sin_ubicacion_el_nombre_no_trae_tooltip_de_ubicacion(self):
        self.mostrar()
        self.w.infoplaza_info = {"numero": 7, "nombre": "La Pasera"}
        self.w.actualizar_encabezado_titulo()
        self.assertEqual(sin_etiquetas(self.w.lbl_titulo.text()), "7 - La Pasera")
        self.assertNotIn("(", self.w.lbl_titulo.toolTip())

    def test_sin_subtitulo_de_informe_cuatrimestral(self):
        self.mostrar()
        self.poner_infoplaza()
        for texto in self.textos_visibles():
            self.assertNotIn("Informe Cuatrimestral", texto)
            self.assertNotIn("Septiembre a Diciembre", texto)
        # tampoco al cambiar de período
        self.ir_a_periodo(2026, 2)
        for texto in self.textos_visibles():
            self.assertNotIn("Informe Cuatrimestral", texto)

    def test_sin_infoplaza_se_conserva_la_indicacion_de_cargar_la_base(self):
        self.mostrar()
        self.w.infoplaza_id = None
        self.w.infoplaza_info = None
        self.w.actualizar_encabezado_titulo()
        self.assertTrue(any("Carga primero la base de datos" in t for t in self.textos_visibles()))
        self.poner_infoplaza()
        self.assertFalse(any("Carga primero la base de datos" in t for t in self.textos_visibles()))

    def controles(self):
        w = self.w
        return [w.lbl_anio, w.spin_anio, w.lbl_cuat, w.combo_cuat, w.lbl_pcs, w.spin_pcs, w.lbl_meta_badge, w.btn_pdf]

    def test_se_conservan_todos_los_controles_y_su_comportamiento(self):
        self.mostrar()
        w = self.w
        for control in self.controles():
            self.assertTrue(control.isVisible(), control.objectName() or type(control).__name__)
        self.assertIsInstance(w.spin_anio, QSpinBox)
        self.assertIsInstance(w.combo_cuat, QComboBox)
        self.assertIsInstance(w.spin_pcs, QSpinBox)
        self.assertIsInstance(w.chk_modo_prueba, QCheckBox)
        self.assertEqual([w.combo_cuat.itemText(i) for i in range(3)],
                         ["Enero a abril", "Mayo a agosto", "Septiembre a diciembre"])
        self.assertEqual(w.btn_pdf.text(), "📄 GENERAR INFORME")
        w.spin_pcs.setValue(4)
        self.assertEqual(w.lbl_meta_badge.text(), "Meta Mensual: 192")
        self.assertTrue(w.chk_modo_prueba.isHidden())
        w.actualizar_modo_facilitador(True)
        self.app.processEvents()
        self.assertFalse(w.chk_modo_prueba.isHidden())
        self.assertEqual(w.chk_modo_prueba.text(), "🧪 MODO DE PRUEBA")

    def test_una_sola_fila_con_controles_de_36_a_38_px_y_nada_recortado(self):
        for ancho in (1366, 1650):
            self.mostrar(ancho=ancho)
            self.poner_infoplaza()
            self.w.actualizar_modo_facilitador(True)
            for oscuro in (False, True):
                self.tema(oscuro)
                card = self.w.header_card
                controles = self.controles() + [self.w.chk_modo_prueba, self.w.lbl_titulo]
                for c in controles:
                    esquina = c.mapTo(card, c.rect().topLeft())
                    # dentro de la tarjeta y con todo el ancho que pide su contenido
                    self.assertGreaterEqual(esquina.x(), 0, f"{ancho}: {nombre_de(c)}")
                    self.assertLessEqual(esquina.x() + c.width(), card.width(), f"{ancho}: {nombre_de(c)}")
                    if isinstance(c, QSpinBox):
                        # el área de texto real del campo debe contener el valor más largo («2026», «100»)
                        texto = max((str(c.minimum()), str(c.maximum())), key=len)
                        necesario = QFontMetrics(c.font()).horizontalAdvance(texto)
                        self.assertGreaterEqual(c.lineEdit().width(), necesario + 4,
                                                f"{ancho}: el valor {texto} no cabe en el campo ({c.lineEdit().width()} px)")
                    elif c is not self.w.lbl_titulo:
                        self.assertGreaterEqual(c.width(), c.sizeHint().width(),
                                                f"{ancho}: {nombre_de(c)} recortado")
                for c in (self.w.spin_anio, self.w.combo_cuat, self.w.spin_pcs):
                    self.assertTrue(36 <= c.height() <= 38, f"alto {c.height()}")
                # una sola fila: todos se solapan en vertical
                centros = [c.mapTo(card, c.rect().center()).y() for c in controles]
                self.assertLessEqual(max(centros) - min(centros), 6)
                self.assertLessEqual(card.height(), 80)

    def test_los_tres_selectores_comparten_estilo_en_ambos_temas(self):
        # «Computadoras» y su campo quedaban con el estilo genérico de los inputs (13 px, sin negrita)
        for oscuro in (True, False):
            self.tema(oscuro)
            w = self.w
            self.assertEqual(w.lbl_pcs.styleSheet(), w.lbl_anio.styleSheet())
            self.assertEqual(w.lbl_cuat.styleSheet(), w.lbl_anio.styleSheet())
            self.assertEqual(w.spin_pcs.styleSheet(), w.spin_anio.styleSheet())
            self.assertEqual(w.combo_cuat.styleSheet(), w.spin_anio.styleSheet())

    def test_nombre_a_la_izquierda_y_controles_alineados_a_la_derecha(self):
        self.mostrar(ancho=1650)
        self.poner_infoplaza()
        card = self.w.header_card
        izq = self.w.lbl_titulo.mapTo(card, self.w.lbl_titulo.rect().topLeft()).x()
        anio = self.w.lbl_anio.mapTo(card, self.w.lbl_anio.rect().topLeft()).x()
        self.assertLess(izq, 40)
        self.assertGreater(anio, card.width() // 3)
        pdf = self.w.btn_pdf
        derecha = pdf.mapTo(card, pdf.rect().topRight()).x()
        self.assertGreater(derecha, card.width() - 260)

    def test_el_encabezado_cabe_en_1366_sin_ensanchar_la_ventana(self):
        self.mostrar(ancho=1366)
        self.w.actualizar_modo_facilitador(True)
        self.poner_infoplaza()
        self.assertLessEqual(self.w.header_card.minimumSizeHint().width(), 1366 - 30)

    def test_la_ubicacion_no_aparece_en_ningun_texto_ni_en_tema_claro_ni_oscuro(self):
        self.mostrar()
        self.poner_infoplaza()
        for oscuro in (True, False):
            self.tema(oscuro)
            for texto in self.textos_visibles():
                self.assertNotIn("Las Tablas", texto)
            self.assertIn(self.UBICACION, self.w.lbl_titulo.toolTip())


# ---------------------------------------------------------------------------
# (d) modo edición: CANCELAR y ACTUALIZAR legibles
# ---------------------------------------------------------------------------
class BotonesEdicionTest(VisualBase):
    PADDING = 14   # a cada lado del texto

    def pestanas_edicion(self):
        w = self.w
        return [
            ("capacitaciones", w.tab_capacitaciones, w.btn_add_cap, w.btn_cancelar_edit_cap, w.table_cap,
             w._cap_cols["tema"], w._on_table_cap_double_clicked),
            ("actividades", w.tab_actividades, w.btn_add_act, w.btn_cancelar_edit_act, w.table_act,
             w._act_cols["actividad"], w._on_table_act_double_clicked),
            ("virtuales", w.tab_cursos_virtuales, w.btn_add_cv, w.btn_cancelar_edit_cv, w.table_cv,
             w._cv_cols["curso"], w._on_table_cv_double_clicked),
        ]

    def preparar(self, ancho=1366):
        self.cargar(caps=[cap("Octubre", imparte=None)], acts=[act("Octubre")], cvs=[cv("Octubre")])
        self.mostrar(ancho=ancho)

    def texto_necesario(self, boton):
        return boton.fontMetrics().horizontalAdvance(boton.text()) + 2 * self.PADDING

    def editar(self, tabla, col, manejador):
        manejador(tabla.model().index(0, col))
        self.app.processEvents()
        self.app.processEvents()

    def test_etiquetas_exactas_en_modo_edicion(self):
        self.preparar()
        for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
            self.abrir(tab)
            self.assertEqual(agregar.text(), "＋ AGREGAR")
            self.editar(tabla, col, manejador)
            self.assertEqual(cancelar.text(), "CANCELAR", nombre)
            self.assertEqual(agregar.text(), "✔ ACTUALIZAR", nombre)

    def test_botones_de_edicion_tienen_ancho_holgado(self):
        """L23: "los botones cancelar y actualizar, deben ser más anchos" (en Windows real se cortaban)."""
        self.preparar(1650)
        for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
            self.abrir(tab)
            self.editar(tabla, col, manejador)
            self.assertGreaterEqual(cancelar.width(), 160, nombre)
            self.assertGreaterEqual(agregar.width(), 200, nombre)
            for boton in (cancelar, agregar):
                self.assertGreaterEqual(boton.width(), self.texto_necesario(boton) + 40, nombre)

    def test_cada_boton_cabe_completo_en_modo_edicion(self):
        for ancho in (1366, 1650):
            self.preparar(ancho)
            for oscuro in (False, True):
                self.tema(oscuro)
                for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
                    self.abrir(tab)
                    self.editar(tabla, col, manejador)
                    self.assertTrue(cancelar.isVisible(), nombre)
                    for boton in (cancelar, agregar):
                        self.assertGreaterEqual(
                            boton.width(), self.texto_necesario(boton),
                            f"{nombre} {ancho}: «{boton.text()}» mide {boton.width()} y necesita {self.texto_necesario(boton)}")
                    # los botones no se pisan ni se salen de la caja del formulario
                    self.assertLessEqual(cancelar.geometry().right(), agregar.geometry().left())
                    caja = {"capacitaciones": self.w.form_box_cap, "actividades": self.w.form_box_act,
                            "virtuales": self.w.form_box_cv}[nombre]
                    derecha = agregar.mapTo(caja, agregar.rect().topRight()).x()
                    self.assertLessEqual(derecha, caja.width())
                    manejador_cancelar = cancelar
                    manejador_cancelar.click()
                    self.app.processEvents()

    def test_el_resto_del_formulario_sigue_utilizable_en_edicion_a_1366(self):
        self.preparar(1366)
        for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
            self.abrir(tab)
            self.editar(tabla, col, manejador)
            campo = {"capacitaciones": self.w.txt_cap_obs, "actividades": self.w.txt_act_obs,
                     "virtuales": self.w.combo_cv_participante}[nombre]
            self.assertGreaterEqual(campo.width(), 150, nombre)
            cancelar.click()

    def test_al_volver_al_modo_agregar_se_restaura_el_ancho_uniforme(self):
        self.preparar()
        anchos_antes = {}
        for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
            self.abrir(tab)
            anchos_antes[nombre] = agregar.width()
        self.assertEqual(len(set(anchos_antes.values())), 1, anchos_antes)
        self.assertEqual(anchos_antes["capacitaciones"], informe.InformeCuatrimestralWidget.ANCHO_AGREGAR)
        for nombre, tab, agregar, cancelar, tabla, col, manejador in self.pestanas_edicion():
            self.abrir(tab)
            self.editar(tabla, col, manejador)
            cancelar.click()
            self.app.processEvents()
            self.app.processEvents()
            self.assertEqual(agregar.text(), "＋ AGREGAR")
            self.assertTrue(cancelar.isHidden(), nombre)
            self.assertEqual(agregar.width(), anchos_antes[nombre], nombre)

    def test_el_boton_agregar_en_modo_agregar_no_cambia_de_ancho_por_editar_otra_pestana(self):
        self.preparar()
        nombres = self.pestanas_edicion()
        _, tab_c, agregar_c, cancelar_c, tabla_c, col_c, man_c = nombres[0]
        _, tab_a, agregar_a, *_ = nombres[1]
        self.abrir(tab_a)
        antes = agregar_a.width()
        self.abrir(tab_c)
        self.editar(tabla_c, col_c, man_c)
        self.abrir(tab_a)
        self.assertEqual(agregar_a.width(), antes)
