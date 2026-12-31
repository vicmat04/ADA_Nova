"""Metas 2027 Etapa 2 (T9, S12, pedido del 2026-12-30): el «Cuadro final nacional 2025–2026» del Histórico es el
«Cuadro de Metas» de siempre, pero calculado con la copia fija de Supabase.

El usuario pidió que la tabla del Histórico (Modo Guerrero) aparezca «tal cual» el menú «Cuadro de Metas»
(`metas_card_module.MetasTableView`): mismas columnas, etiquetas, orden, formatos, Estado, barra de progreso,
«Meses Subidos» / «Metas al 100%» como «n/10», orden, filtros Regional / Provincia / Buscar, pie «Mostrando n de 431
infoplazas» y la exportación «Exportar Metas a Excel». Estas pruebas fijan eso en tres capas, sin red ni Supabase:

* Las reglas puras de `metas2027_datos` (`estado_cuadro`, `fila_cuadro`) y el libro de `metas2027_export`
  (`tabla_cuadro`, `nombre_archivo_cuadro`).
* La vista (`VistaHistorico`) con la tabla, los filtros y el botón de exportar (el diálogo «Guardar como» simulado).
* Un diferencial contra el código REAL del Cuadro (`MetasCalculator` + `MetasTableView.exportar_excel`, solo funciones
  puras y la tabla local; nunca la hoja de Google): lo que calcula la copia fija es lo que calcularía el Cuadro con los
  mismos números.
"""
import os
import random
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from openpyxl import load_workbook  # noqa: E402
from PyQt5.QtCore import QPoint, QUrl, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QPushButton  # noqa: E402

import metas2027_datos as D  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_historico_vista as hv  # noqa: E402

MENSAJES = "metas2027_module.QMessageBox"
ENCABEZADOS = ["#", "ID", "Infoplaza", "Regional", "Provincia", "Progreso (%)", "Estado", "Meses Subidos", "Metas al 100%"]
VERDE_C, AMARILLO_C, ROJO_C = "#28a745", "#ffc107", "#ef5350"        # colores del Cuadro (`MetasCalculator._determinar_colores`)
PROVINCIAS = {"Chiriquí": ("Chiriquí", "Bocas del Toro"), "Los Santos": ("Los Santos", "Herrera"),
              "Panamá": ("Panamá", "Panamá Oeste"), "Veraguas": ("Veraguas", "Coclé")}
TODOS_LOS_VALORES = {m.clave: m.meta_total for m in D.HISTORICO_METAS if not m.bonus}
TODOS_LOS_MESES = tuple(s for s, _ in D.HISTORICO_MESES)


def fila_p(numero, nombre, regional, provincia, avance, valores=None, reportes=()):
    """Fila de `metas_historico_2025_2026` con provincia propia (la tabla real la llama `provincia_comarca`)."""
    f = hv.fila(numero, nombre, regional, valores=valores, reportes=reportes, avance=avance)
    f["provincia_comarca"] = provincia
    return f


def nacional_p(n=431):
    """n Infoplazas con provincias distintas dentro de cada regional y avances repetidos (empates por N.º)."""
    filas = []
    for i in range(1, n + 1):
        regional = hv.REGIONALES[i % 4]
        provincia = PROVINCIAS[regional][(i // 4) % 2]
        avance = ((i * 37) % 111) + (0.5 if i % 3 == 0 else 0.0)
        filas.append(fila_p(i, f"Infoplaza {i:03d}", regional, provincia, avance))
    return filas


def orden_esperado(filas, regional="", provincia="", texto=""):
    texto = texto.strip().casefold()
    elegidas = [f for f in filas if (not regional or f["regional"] == regional)
                and (not provincia or f["provincia_comarca"] == provincia)
                and (not texto or texto in f["nombre_infoplaza"].casefold() or texto in str(f["infoplaza_numero"]))]
    return [f["infoplaza_numero"] for f in sorted(elegidas, key=lambda f: (-f["avance_final"], f["infoplaza_numero"]))]


# Siete Infoplazas en los bordes del Estado del Cuadro (umbrales 72.0 y 45.0 con los 10 meses del período).
BORDES = [
    fila_p(1, "Alanje", "Chiriquí", "Chiriquí", 110.0, dict(TODOS_LOS_VALORES, bonus=1), TODOS_LOS_MESES),
    fila_p(2, "Boquete", "Chiriquí", "Bocas del Toro", 72.0, dict(TODOS_LOS_VALORES, rs_compartir=90), TODOS_LOS_MESES[:9]),
    fila_p(3, "Tonosí", "Los Santos", "Los Santos", 71.9, {"pv_usuario": 100}, TODOS_LOS_MESES[:5]),
    fila_p(4, "Soná", "Veraguas", "Veraguas", 45.0, {"pv_usuario": 99}, ()),
    fila_p(5, "Macaracas", "Los Santos", "Herrera", 44.9, {"otras_capacit": 20, "mesas": 3}, TODOS_LOS_MESES[:1]),
    fila_p(6, "Penonomé", "Veraguas", "Coclé", 0.0),
    fila_p(7, "Capira", "Panamá", "Panamá Oeste", 72.0, {"bonus": 1}, TODOS_LOS_MESES[2:4]),
]


# ---------------------------------------------------------------------------
# Reglas puras de `metas2027_datos`
# ---------------------------------------------------------------------------
class EstadoCuadroTest(unittest.TestCase):
    """Estado del Cuadro: umbrales dinámicos 8 y 5 puntos por mes vencido; con el período cerrado son 9 meses (72 y 45)."""

    def test_umbrales_del_periodo_cerrado(self):
        self.assertEqual(D.CUADRO_UMBRAL_EXCELENTE_DECIMAS, 720)
        self.assertEqual(D.CUADRO_UMBRAL_BUENO_DECIMAS, 450)

    def test_mapeo_en_los_bordes(self):
        casos = [(1100, "excelente"), (1000, "excelente"), (721, "excelente"), (720, "excelente"), (719, "bueno"),
                 (451, "bueno"), (450, "bueno"), (449, "necesita_atencion"), (1, "necesita_atencion"),
                 (0, "necesita_atencion")]
        for decimas, clave in casos:
            self.assertEqual(D.estado_cuadro(decimas), clave, decimas)

    def test_etiquetas_y_colores_son_los_del_cuadro(self):
        self.assertEqual(D.CUADRO_ESTADOS["excelente"], ("EXCELENTE", VERDE_C))
        self.assertEqual(D.CUADRO_ESTADOS["bueno"], ("BUENO", AMARILLO_C))
        self.assertEqual(D.CUADRO_ESTADOS["necesita_atencion"], ("NECESITA ATENCION", ROJO_C))   # sin tilde, como el Cuadro

    def test_no_depende_de_la_fecha_de_hoy(self):
        """Está congelado: ni `datetime` ni el reloj de la app intervienen."""
        import inspect
        self.assertNotIn("now(", inspect.getsource(D.estado_cuadro))
        self.assertNotIn("today", inspect.getsource(D.estado_cuadro))


class FilaCuadroTest(unittest.TestCase):
    def test_meses_subidos_cuenta_los_reportes_de_los_diez_meses(self):
        for n in (0, 1, 7, 10):
            f = D.fila_cuadro(hv.fila(5, "X", "Panamá", reportes=TODOS_LOS_MESES[:n]))
            self.assertEqual((f.meses_subidos, f.meses_total), (n, 10))

    def test_metas_al_100_cuentan_las_diez_sin_el_bonus_y_el_total_es_diez(self):
        f = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores=TODOS_LOS_VALORES))
        self.assertEqual((f.metas_completas, f.metas_total), (10, 10))
        f = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores=dict(TODOS_LOS_VALORES, bonus=1)))
        self.assertEqual((f.metas_completas, f.metas_total), (10, 10))          # el bonus no suma al 10
        f = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores={"bonus": 1}))
        self.assertEqual((f.metas_completas, f.metas_total), (0, 10))           # solo el bonus: ninguna meta normal

    def test_una_meta_cuenta_cuando_la_cantidad_alcanza_la_meta_total_no_antes(self):
        for m in D.HISTORICO_METAS:
            if m.bonus:
                continue
            justo = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores={m.clave: m.meta_total}))
            antes = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores={m.clave: m.meta_total - 1}))
            sobre = D.fila_cuadro(hv.fila(5, "X", "Panamá", valores={m.clave: m.meta_total * 2}))
            self.assertEqual((justo.metas_completas, antes.metas_completas, sobre.metas_completas), (1, 0, 1), m.clave)

    def test_numeros_de_la_base_como_texto_tambien_se_leen(self):
        f = hv.fila(5, "X", "Panamá", avance=86.2)
        f["avance_final"] = "86.2"
        f["pv_usuario_valor"] = "100.0"
        r = D.fila_cuadro(f)
        self.assertEqual((r.avance_decimas, r.metas_completas), (862, 1))

    def test_datos_basicos_provincia_y_estado(self):
        f = D.fila_cuadro(fila_p(9, "Soná", "Veraguas", "Coclé", 45.0))
        self.assertEqual((f.numero, f.nombre, f.regional, f.provincia), (9, "Soná", "Veraguas", "Coclé"))
        self.assertEqual((f.avance_decimas, f.estado), (450, "bueno"))
        self.assertEqual((f.estado_texto, f.color), ("BUENO", AMARILLO_C))

    def test_la_provincia_tambien_se_lee_con_el_nombre_corto(self):
        f = hv.fila(9, "Soná", "Veraguas", avance=1.0)
        del f["provincia_comarca"]
        f["provincia"] = "Coclé"
        self.assertEqual(D.fila_cuadro(f).provincia, "Coclé")


# ---------------------------------------------------------------------------
# Libro de Excel (módulo puro)
# ---------------------------------------------------------------------------
BASE = ["ID", "Infoplaza", "Regional", "Provincia", "Progreso (%)", "Estado", "Meses Subidos", "Total Meses",
        "Metas al 100%", "Total Metas"]


class LibroCuadroTest(unittest.TestCase):
    @staticmethod
    def export():
        import metas2027_export as export
        return export

    def tabla(self, filas=None):
        return self.export().tabla_cuadro([D.fila_cuadro(f) for f in (BORDES if filas is None else filas)])

    def test_hoja_y_encabezados_como_el_cuadro(self):
        t = self.tabla()
        self.assertEqual(t.hoja, "Metas")
        self.assertEqual(list(t.encabezados[:10]), BASE)
        meses = [nombre for _, nombre in D.HISTORICO_MESES]
        metas = [m.columna_hoja for m in D.HISTORICO_METAS]
        self.assertEqual(list(t.encabezados[10:]), meses + metas)           # luego las columnas de la hoja de origen

    def test_primera_fila_con_los_valores_calculados(self):
        t = self.tabla()
        fila = t.filas[0]
        self.assertEqual(list(fila[:10]), [1, "Alanje", "Chiriquí", "Chiriquí", 1.1, "EXCELENTE", 10, 10, 10, 10])

    def test_progreso_es_fraccion_con_formato_0_00_porciento(self):
        t = self.tabla()
        col = list(t.encabezados).index("Progreso (%)")
        self.assertEqual([f[col] for f in t.filas], [1.1, 0.72, 0.719, 0.45, 0.449, 0.0, 0.72])
        self.assertEqual(t.formatos[col], "0.00%")
        self.assertTrue(all(fmt is None for i, fmt in enumerate(t.formatos) if i != col))

    def test_estado_meses_y_metas(self):
        t = self.tabla()
        i = {n: k for k, n in enumerate(t.encabezados)}
        self.assertEqual([f[i["Estado"]] for f in t.filas],
                         ["EXCELENTE", "EXCELENTE", "BUENO", "BUENO", "NECESITA ATENCION", "NECESITA ATENCION", "EXCELENTE"])
        self.assertEqual([f[i["Meses Subidos"]] for f in t.filas], [10, 9, 5, 0, 1, 0, 2])
        self.assertEqual({f[i["Total Meses"]] for f in t.filas}, {10})
        self.assertEqual({f[i["Total Metas"]] for f in t.filas}, {10})
        self.assertEqual(t.filas[0][i["Metas al 100%"]], 10)
        self.assertEqual(t.filas[5][i["Metas al 100%"]], 0)

    def test_columnas_de_la_hoja_meses_si_no_y_cantidades_numericas(self):
        t = self.tabla()
        i = {n: k for k, n in enumerate(t.encabezados)}
        self.assertEqual([t.filas[1][i[n]] for _, n in D.HISTORICO_MESES], ["Sí"] * 9 + ["No"])
        self.assertEqual([t.filas[3][i[n]] for _, n in D.HISTORICO_MESES], ["No"] * 10)
        self.assertEqual(t.filas[0][i["P.V. USUARIO"]], 100)
        self.assertEqual(t.filas[1][i["RS-Compartir"]], 90)
        self.assertEqual(t.filas[0][i["BONUS"]], 1)
        self.assertEqual(t.filas[5][i["BONUS"]], 0)
        self.assertIsInstance(t.filas[0][i["P.V. USUARIO"]], int)

    def test_las_filas_van_en_el_orden_recibido(self):
        """El Cuadro exporta sus filas en el orden de los datos (no el de la pantalla): aquí, el que se le pase."""
        t = self.tabla([BORDES[3], BORDES[0], BORDES[2]])
        self.assertEqual([f[0] for f in t.filas], [4, 1, 3])

    def test_sin_filas_solo_encabezados(self):
        t = self.tabla([])
        self.assertEqual(t.filas, ())
        self.assertEqual(list(t.encabezados[:10]), BASE)

    def test_no_se_exporta_nada_de_personas(self):
        t = self.tabla()
        self.assertFalse(any("nlace" in str(h) or "inamizador" in str(h) or "orreo" in str(h) for h in t.encabezados))

    def test_nombre_de_archivo_con_fecha_y_hora(self):
        export = self.export()
        self.assertEqual(export.nombre_archivo_cuadro(datetime(2026, 12, 30, 15, 7)), "Metas_ADA_2025_2026_20261230_1507.xlsx")
        self.assertEqual(export.nombre_archivo_cuadro(datetime(2027, 1, 2, 3, 4)), "Metas_ADA_2025_2026_20270102_0304.xlsx")

    def test_guardar_escribe_la_hoja_metas_con_el_formato(self):
        export = self.export()
        with tempfile.TemporaryDirectory() as d:
            ruta = export.guardar_excel(self.tabla(), Path(d) / "c.xlsx")
            libro = load_workbook(ruta)
            hoja = libro.active
            self.assertEqual(hoja.title, "Metas")
            self.assertEqual([c.value for c in hoja[1]][:10], BASE)
            self.assertEqual(hoja.max_row, 1 + len(BORDES))
            self.assertEqual(hoja["E2"].value, 1.1)
            self.assertEqual(hoja["E2"].number_format, "0.00%")
            self.assertEqual(hoja["A3"].value, 2)
            libro.close()


# ---------------------------------------------------------------------------
# La vista: tabla, filtros, pie y exportación
# ---------------------------------------------------------------------------
class CuadroBase(hv.HistBase):
    def abrir_cuadro(self, filas=None, oscuro=False):
        return self.abrir_gue(BORDES if filas is None else filas, oscuro=oscuro)

    @staticmethod
    def fila_de(v, numero):
        return v.numeros.index(numero)

    def texto(self, v, numero, columna):
        return v.celda(self.fila_de(v, numero), columna)[0]

    @staticmethod
    def opciones(combo):
        return [combo.itemText(i) for i in range(combo.count())]


class ColumnasTest(CuadroBase):
    def test_encabezados_en_el_orden_del_cuadro_y_sin_puesto_regional(self):
        v = self.vista(self.abrir_cuadro())
        self.assertEqual([v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())], ENCABEZADOS)
        self.assertNotIn("Puesto regional", ENCABEZADOS)
        self.assertFalse(any("Puesto regional" in v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())))

    def test_tooltips_de_meses_subidos_y_metas_al_100(self):
        v = self.vista(self.abrir_cuadro())
        h = v.tabla.horizontalHeaderItem
        self.assertTrue(h(7).toolTip().startswith("Muestra la cantidad de meses que el dinamizador ha subido."))
        self.assertTrue(h(8).toolTip().startswith("Indica cuántas metas ha cumplido la infoplaza al 100%."))
        self.assertNotIn("botón Ver metas", h(7).toolTip() + h(8).toolTip())     # ese botón no existe en el histórico

    def test_filas_del_cuadro_tal_cual(self):
        v = self.vista(self.abrir_cuadro())
        # orden: progreso descendente, empate (72.0) por N.º
        self.assertEqual(v.numeros, [1, 2, 7, 3, 4, 5, 6])
        esperado = {
            1: ["1", "1", "Alanje", "Chiriquí", "Chiriquí", "110.0%", "EXCELENTE", "10/10", "10/10"],
            2: ["2", "2", "Boquete", "Chiriquí", "Bocas del Toro", "72.0%", "EXCELENTE", "9/10", "9/10"],
            7: ["3", "7", "Capira", "Panamá", "Panamá Oeste", "72.0%", "EXCELENTE", "2/10", "0/10"],
            3: ["4", "3", "Tonosí", "Los Santos", "Los Santos", "71.9%", "BUENO", "5/10", "1/10"],
            4: ["5", "4", "Soná", "Veraguas", "Veraguas", "45.0%", "BUENO", "0/10", "0/10"],
            5: ["6", "5", "Macaracas", "Los Santos", "Herrera", "44.9%", "NECESITA ATENCION", "1/10", "2/10"],
            6: ["7", "6", "Penonomé", "Veraguas", "Coclé", "0.0%", "NECESITA ATENCION", "0/10", "0/10"],
        }
        for numero, textos in esperado.items():
            fila = self.fila_de(v, numero)
            self.assertEqual([v.celda(fila, c)[0] for c in range(9)], textos, numero)

    def test_progreso_estado_y_barra_con_los_colores_del_cuadro(self):
        v = self.vista(self.abrir_cuadro())
        colores = {1: VERDE_C, 2: VERDE_C, 7: VERDE_C, 3: AMARILLO_C, 4: AMARILLO_C, 5: ROJO_C, 6: ROJO_C}
        progresos = {1: 110.0, 2: 72.0, 7: 72.0, 3: 71.9, 4: 45.0, 5: 44.9, 6: 0.0}
        for numero, color in colores.items():
            fila = self.fila_de(v, numero)
            prog, estado = v.tabla.item(fila, 5), v.tabla.item(fila, 6)
            self.assertEqual(prog.data(modulo.ROL_PROGRESO), progresos[numero], numero)
            self.assertEqual(prog.data(modulo.ROL_COLOR), color, numero)
            self.assertEqual(estado.data(modulo.ROL_COLOR), color, numero)
            self.assertIsNone(estado.data(modulo.ROL_CHIP), numero)           # texto de color, sin chip

    def test_ya_no_hay_chip_ni_puesto_ni_segunda_linea(self):
        v = self.vista(self.abrir_cuadro())
        for fila in range(v.tabla.rowCount()):
            for c in range(v.tabla.columnCount()):
                self.assertIsNone(v.celda(fila, c)[2], (fila, c))

    def test_id_estado_y_contadores_centrados_el_resto_a_la_izquierda(self):
        v = self.vista(self.abrir_cuadro())
        for c in (1, 6, 7, 8):
            self.assertEqual(int(v.tabla.item(0, c).textAlignment()) & int(Qt.AlignHCenter), int(Qt.AlignHCenter), c)
        for c in (2, 3, 4):
            self.assertEqual(int(v.tabla.item(0, c).textAlignment()) & int(Qt.AlignLeft), int(Qt.AlignLeft), c)

    def test_el_delegado_pinta_la_barra_de_progreso(self):
        w = self.abrir_cuadro(hv.nacional(12))
        v = self.vista(w)
        self.assertIsInstance(v.delegado, modulo._DelegadoCuadro)
        from PyQt5.QtGui import QImage, QPainter
        from PyQt5.QtWidgets import QStyleOptionViewItem
        imagen = QImage(190, 46, QImage.Format_ARGB32)
        imagen.fill(Qt.white)
        pintor = QPainter(imagen)
        opcion = QStyleOptionViewItem()
        opcion.rect = imagen.rect()
        opcion.font = v.tabla.font()
        v.delegado.paint(pintor, opcion, v.tabla.model().index(0, 5))
        pintor.end()
        colores = {imagen.pixelColor(x, 23).name() for x in range(imagen.width())}
        self.assertGreater(len(colores), 1)                                     # algo se pintó (texto + barra)

    def test_la_barra_se_llena_hasta_el_100_aunque_el_progreso_pase_de_100(self):
        v = self.vista(self.abrir_cuadro())
        self.assertEqual(v.delegado.fraccion_barra(110.0), 1.0)
        self.assertEqual(v.delegado.fraccion_barra(45.0), 0.45)
        self.assertEqual(v.delegado.fraccion_barra(0.0), 0.0)

    def test_nombres_vacios_regional_y_provincia_como_el_cuadro(self):
        f = fila_p(8, "", "", "", 10.0)
        f["regional"] = ""
        v = self.vista(self.abrir_cuadro([f]))
        self.assertEqual([v.celda(0, c)[0] for c in (2, 3, 4)], ["Infoplaza 8", "S/R", "S/P"])


class OrdenYPieTest(CuadroBase):
    def test_431_filas_ordenadas_por_progreso_con_empate_por_numero(self):
        filas = nacional_p()
        v = self.vista(self.abrir_gue(filas))
        self.assertEqual(v.numeros, orden_esperado(filas))
        self.assertEqual(self.columna(v, 1), [str(n) for n in v.numeros])
        self.assertEqual(self.columna(v, 0)[:2] + self.columna(v, 0)[-1:], ["1", "2", "431"])
        progresos = [v.tabla.item(r, 5).data(modulo.ROL_PROGRESO) for r in range(431)]
        self.assertEqual(progresos, sorted(progresos, reverse=True))

    def test_pie_mostrando_n_de_431_infoplazas(self):
        v = self.vista(self.abrir_gue(nacional_p()))
        self.assertEqual(v.lbl_conteo.text(), "Mostrando 431 de 431 infoplazas")

    def test_pie_con_una_sola_infoplaza_sigue_diciendo_infoplazas(self):
        v = self.vista(self.abrir_cuadro([BORDES[0]]))
        self.assertEqual(v.lbl_conteo.text(), "Mostrando 1 de 1 infoplazas")


class FiltrosTest(CuadroBase):
    def abrir(self, filas=None):
        return self.vista(self.abrir_gue(nacional_p() if filas is None else filas))

    def test_controles_como_el_cuadro(self):
        v = self.abrir()
        self.assertEqual(v.buscador.placeholderText(), "Nombre o # Infoplaza")
        self.assertEqual(self.opciones(v.combo_regional), ["TODAS"] + sorted(hv.REGIONALES))
        self.assertEqual(self.opciones(v.combo_provincia),
                         ["TODAS"] + sorted({p for ps in PROVINCIAS.values() for p in ps}))
        textos = [e.text() for e in v.findChildren(modulo.QLabel)]
        for etiqueta in ("Regional:", "Provincia:", "Buscar:"):
            self.assertIn(etiqueta, textos)

    def test_provincias_dependen_de_la_regional(self):
        v = self.abrir()
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Los Santos"))
        self.assertEqual(self.opciones(v.combo_provincia), ["TODAS", "Herrera", "Los Santos"])
        v.combo_regional.setCurrentIndex(0)
        self.assertEqual(len(self.opciones(v.combo_provincia)), 1 + 8)

    def test_la_provincia_elegida_se_conserva_si_sigue_existiendo(self):
        v = self.abrir()
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Herrera"))
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Los Santos"))
        self.assertEqual(v.combo_provincia.currentText(), "Herrera")
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Chiriquí"))       # Herrera no es de Chiriquí
        self.assertEqual(v.combo_provincia.currentText(), "TODAS")

    def test_filtrar_por_regional(self):
        filas = nacional_p()
        v = self.abrir(filas)
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Panamá"))
        esperado = orden_esperado(filas, regional="Panamá")
        self.assertEqual(v.numeros, esperado)
        self.assertEqual(set(self.columna(v, 3)), {"Panamá"})
        self.assertEqual(self.columna(v, 0)[:3], ["1", "2", "3"])                 # el # es la posición tras filtrar
        self.assertEqual(v.lbl_conteo.text(), f"Mostrando {len(esperado)} de 431 infoplazas")

    def test_filtrar_por_provincia(self):
        filas = nacional_p()
        v = self.abrir(filas)
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Coclé"))
        self.assertEqual(v.numeros, orden_esperado(filas, provincia="Coclé"))
        self.assertEqual(set(self.columna(v, 4)), {"Coclé"})

    def test_buscar_por_nombre_o_numero_sin_distinguir_mayusculas(self):
        filas = nacional_p()
        v = self.abrir(filas)
        v.buscador.setText("INFOPLAZA 04")
        self.assertEqual(v.numeros, orden_esperado(filas, texto="infoplaza 04"))
        v.buscador.setText("  250 ")
        self.assertEqual(v.numeros, orden_esperado(filas, texto="250"))
        self.assertIn(250, v.numeros)
        v.buscador.setText("")
        self.assertEqual(len(v.numeros), 431)

    def test_regional_provincia_y_busqueda_se_combinan(self):
        filas = nacional_p()
        v = self.abrir(filas)
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Veraguas"))
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Coclé"))
        v.buscador.setText("9")
        esperado = orden_esperado(filas, "Veraguas", "Coclé", "9")
        self.assertTrue(esperado)
        self.assertEqual(v.numeros, esperado)
        self.assertEqual(v.lbl_conteo.text(), f"Mostrando {len(esperado)} de 431 infoplazas")

    def test_sin_resultados(self):
        v = self.abrir()
        v.buscador.setText("zzz")
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertEqual(v.lbl_conteo.text(), "Mostrando 0 de 431 infoplazas")
        self.assertTrue(v.lbl_sin_resultados.isVisibleTo(v))
        self.assertFalse(v.btn_exportar.isEnabled())

    def test_limpiar_aparece_con_un_filtro_y_los_quita_todos(self):
        filas = nacional_p()
        v = self.abrir(filas)
        self.assertEqual(v.btn_limpiar.text(), "🧹 Limpiar")
        self.assertFalse(v.btn_limpiar.isVisibleTo(v))
        v.buscador.setText("1")
        self.assertTrue(v.btn_limpiar.isVisibleTo(v))
        v.buscador.setText("")
        self.assertFalse(v.btn_limpiar.isVisibleTo(v))
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Herrera"))
        self.assertTrue(v.btn_limpiar.isVisibleTo(v))
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Los Santos"))
        v.buscador.setText("5")
        v.btn_limpiar.click()
        self.assertEqual((v.combo_regional.currentText(), v.combo_provincia.currentText(), v.buscador.text()), ("TODAS", "TODAS", ""))
        self.assertEqual(v.numeros, orden_esperado(filas))
        self.assertFalse(v.btn_limpiar.isVisibleTo(v))

    def test_los_filtros_viven_en_el_cascaron_y_sobreviven_a_los_repintados(self):
        w = self.abrir_gue(nacional_p())
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Chiriquí"))
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Bocas del Toro"))
        v.buscador.setText("1")
        self.assertEqual((w._his_regional, w._his_provincia, w._his_busqueda), ("Chiriquí", "Bocas del Toro", "1"))
        esperado = v.numeros
        w.update_theme(True)
        nueva = self.vista(w)
        self.assertIsNot(nueva, v)
        self.assertEqual((nueva.combo_regional.currentData(), nueva.combo_provincia.currentText(), nueva.buscador.text()),
                         ("Chiriquí", "Bocas del Toro", "1"))
        self.assertEqual(nueva.numeros, esperado)
        w.seleccionar_pestana("reglas")
        w.seleccionar_pestana("hist")
        self.assertEqual(self.vista(w).numeros, esperado)
        self.assertEqual(len(self.historico.instancias), 1)

    def test_provincia_que_ya_no_existe_se_ignora(self):
        w = self.abrir_gue(nacional_p(20))
        w._his_provincia = "Inventada"
        w.update_theme(False)
        v = self.vista(w)
        self.assertEqual(v.combo_provincia.currentText(), "TODAS")
        self.assertEqual(v.tabla.rowCount(), 20)


class FiltrosRegionalDosProvinciasTest(CuadroBase):
    def test_filtrar_por_regional_acota_las_provincias_antes_de_aplicar_la_provincia(self):
        """Una provincia guardada que no es de la regional elegida se descarta (como `actualizar_provincias` del Cuadro)."""
        w = self.abrir_gue(nacional_p(60))
        w._his_regional, w._his_provincia = "Veraguas", "Herrera"
        w.update_theme(False)
        v = self.vista(w)
        self.assertEqual((v.combo_regional.currentData(), v.combo_provincia.currentText()), ("Veraguas", "TODAS"))


# ---------------------------------------------------------------------------
# Lo que se conserva del Histórico
# ---------------------------------------------------------------------------
class ConservaTest(CuadroBase):
    def test_chip_congelado_titulo_y_ayuda_siguen_igual(self):
        v = self.vista(self.abrir_cuadro())
        self.assertEqual(v.lbl_tabla_titulo.text(), "Cuadro final nacional 2025–2026")
        self.assertEqual(v.chip_congelado.text(), "congelado")
        self.assertEqual(v.lbl_hint.text(), "Clic en una fila para ver el resultado de esa Infoplaza.")

    def test_clic_en_una_fila_muestra_su_resultado_arriba_en_la_misma_pestana(self):
        w = self.abrir_cuadro()
        v = self.vista(w)
        self.clic(v, self.fila_de(v, 3))
        self.assertEqual(v.elegida, 3)
        self.assertEqual(w.pestana_actual(), "hist")
        self.assertEqual(v.lbl_infoplaza.text(), "Tonosí · N.º 3 · Regional Los Santos")
        self.assertEqual(v.lbl_avance.text(), "71.9 %")

    def test_clic_en_cada_columna_nueva_elige_esa_fila(self):
        w = self.abrir_gue(nacional_p(30))
        v = self.vista(w)
        for columna in range(len(ENCABEZADOS)):
            self.clic(v, 2, columna)
            self.assertEqual(v.elegida, v.numeros[2], ENCABEZADOS[columna])

    def test_el_puesto_regional_sigue_en_la_tarjeta_de_la_infoplaza(self):
        f = fila_p(10, "El Carate", "Los Santos", "Los Santos", 86.2)
        f["puesto_regional"], f["total_regional"] = 8, 27
        w = self.abrir_gue([f, BORDES[0]])
        v = self.vista(w)
        self.clic(v, self.fila_de(v, 10))
        self.assertEqual(v.lbl_puesto_titulo.text(), "Puesto regional")
        self.assertEqual(v.lbl_puesto_valor.text(), "8 de 27")

    def test_el_resultado_de_arriba_usa_la_banda_90_60_no_el_estado_del_cuadro(self):
        """El avance final de la tarjeta sigue en sus bandas (90 / 60); el Estado de la tabla es el del Cuadro (72 / 45)."""
        w = self.abrir_cuadro()
        v = self.vista(w)
        self.clic(v, self.fila_de(v, 2))                      # 72.0 %: EXCELENTE en la tabla, ámbar arriba
        self.assertEqual(v.lbl_avance.property("banda"), "ambar")
        self.assertEqual(v.celda(self.fila_de(v, 2), 6)[0], "EXCELENTE")

    def test_tema_oscuro_pinta_la_misma_tabla(self):
        v = self.vista(self.abrir_cuadro(oscuro=True))
        self.assertTrue(v.oscuro)
        self.assertEqual(v.numeros, [1, 2, 7, 3, 4, 5, 6])
        self.assertTrue(v.delegado.oscuro)

    def test_la_tabla_sigue_sin_widgets_por_fila(self):
        v = self.vista(self.abrir_gue(nacional_p()))
        self.assertEqual(v.tabla.viewport().findChildren(modulo.QWidget), [])
        self.assertEqual(v.tabla.editTriggers(), v.tabla.NoEditTriggers)


class DinamizadorSinCambiosTest(CuadroBase):
    def test_el_dinamizador_no_ve_la_tabla_ni_filtros_ni_exportar(self):
        w = self.abrir_din()
        v = self.vista(w)
        for atributo in ("tabla", "combo_regional", "combo_provincia", "buscador", "btn_exportar", "btn_limpiar",
                         "chip_congelado", "lbl_conteo"):
            self.assertIsNone(getattr(v, atributo), atributo)
        textos = " ".join(cumpl.textos(w.pagina("hist")))
        self.assertNotIn("Cuadro final nacional", textos)
        self.assertNotIn("Exportar", textos)
        self.assertEqual([b.text() for b in v.findChildren(QPushButton)], [])

    def test_ningun_texto_del_dinamizador_menciona_guerrero_ni_facilitador(self):
        w = self.abrir_din()
        for oscuro in (False, True):
            w.update_theme(oscuro)
            for texto in cumpl.textos(w):
                self.assertNotIn("guerrero", texto.lower(), texto)
                self.assertNotIn("facilitador", texto.lower(), texto)

    def test_su_resultado_sigue_igual(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_avance.text(), "86.2 %")
        self.assertEqual(v.lbl_puesto_valor.text(), "8 de 27")
        self.assertEqual(v.lbl_infoplaza.text(), "El Carate · N.º 613 · Regional Los Santos")


# ---------------------------------------------------------------------------
# Orden por clic en el encabezado (el Cuadro real tiene `setSortingEnabled(True)`)
# ---------------------------------------------------------------------------
ORDENABLES = [
    fila_p(10, "Bugaba", "Chiriquí", "Chiriquí", 100.0, TODOS_LOS_VALORES, TODOS_LOS_MESES),                       # 10/10 · 10/10
    fila_p(2, "Alanje", "Chiriquí", "Bocas del Toro", 71.9, {"pv_usuario": 100}, TODOS_LOS_MESES[:2]),             # 2/10 · 1/10
    fila_p(100, "Tolé", "Panamá", "Panamá Oeste", 9.5, {}, TODOS_LOS_MESES[:9]),                                   # 9/10 · 0/10
    fila_p(33, "Chitré", "Los Santos", "Herrera", 45.0, {"pv_usuario": 100, "pv_dinamizador": 20, "mesas": 3},
           TODOS_LOS_MESES[:5]),                                                                                    # 5/10 · 3/10
]
POR_DEFECTO = [10, 2, 33, 100]                                  # Progreso (%) descendente: 100.0, 71.9, 45.0, 9.5


class OrdenPorEncabezadoTest(CuadroBase):
    def abrir(self, filas=None):
        return self.vista(self.abrir_gue(ORDENABLES if filas is None else filas))

    @staticmethod
    def clic_encabezado(v, columna):
        h = v.tabla.horizontalHeader()
        QTest.mouseClick(h.viewport(), Qt.LeftButton, Qt.NoModifier,
                         QPoint(h.sectionViewportPosition(columna) + h.sectionSize(columna) // 2, 5))

    def comprobar_coherencia(self, v):
        """Tras ordenar: `#` es 1..n, `numeros` sigue a la tabla y cada fila conserva sus propios datos."""
        n = v.tabla.rowCount()
        self.assertEqual(self.columna(v, 0), [str(i) for i in range(1, n + 1)])
        self.assertEqual(v.numeros, [int(t) for t in self.columna(v, 1)])
        por_numero = {f["infoplaza_numero"]: f for f in ORDENABLES}
        for r, numero in enumerate(v.numeros):
            if numero in por_numero:
                self.assertEqual(v.celda(r, 2)[0], por_numero[numero]["nombre_infoplaza"])
        self.assertEqual([r.numero for r in v.orden], v.numeros)

    def test_la_tabla_es_ordenable_y_el_encabezado_clicable_con_el_indicador_en_progreso_descendente(self):
        v = self.abrir()
        self.assertTrue(v.tabla.isSortingEnabled())
        h = v.tabla.horizontalHeader()
        self.assertTrue(h.sectionsClickable())
        self.assertTrue(h.isSortIndicatorShown())
        self.assertEqual((h.sortIndicatorSection(), h.sortIndicatorOrder()), (modulo.COL_HIST_PROGRESO, Qt.DescendingOrder))
        self.assertEqual(v.numeros, POR_DEFECTO)

    def test_las_otras_tablas_de_metas_2027_siguen_sin_orden_por_encabezado(self):
        for columnas in (modulo.COLUMNAS_RANKING,):
            tabla, _ = modulo._nueva_tabla(columnas, modulo.paleta(False))
            self.assertFalse(tabla.isSortingEnabled())
            self.assertFalse(tabla.horizontalHeader().sectionsClickable())

    def test_id_ordena_como_numero_no_como_texto(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertEqual(v.numeros, [2, 10, 33, 100])                  # como texto sería 10, 100, 2, 33
        self.comprobar_coherencia(v)
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertEqual(v.numeros, [100, 33, 10, 2])
        self.comprobar_coherencia(v)

    def test_progreso_ordena_como_numero(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_PROGRESO)               # ya estaba descendente: pasa a ascendente
        self.assertEqual(v.numeros, [100, 33, 2, 10])                  # como texto: "100.0%" iría antes que "9.5%" … y "71.9%" después
        self.comprobar_coherencia(v)
        self.clic_encabezado(v, modulo.COL_HIST_PROGRESO)
        self.assertEqual(v.numeros, POR_DEFECTO)

    def test_meses_subidos_y_metas_al_100_ordenan_por_su_cantidad(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_MESES)
        self.assertEqual(v.numeros, [2, 33, 100, 10])                  # 2/10, 5/10, 9/10, 10/10 (como texto, «10/10» iría primero)
        self.comprobar_coherencia(v)
        self.clic_encabezado(v, modulo.COL_HIST_METAS)
        self.assertEqual(v.numeros, [100, 2, 33, 10])                  # 0, 1, 3, 10 metas
        self.comprobar_coherencia(v)
        self.clic_encabezado(v, modulo.COL_HIST_METAS)
        self.assertEqual(v.numeros, [10, 33, 2, 100])

    def test_columnas_de_texto_ordenan_alfabeticamente(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_NOMBRE)
        self.assertEqual(v.numeros, [2, 10, 33, 100])                  # Alanje, Bugaba, Chitré, Tolé
        self.clic_encabezado(v, modulo.COL_HIST_REGIONAL)
        self.assertEqual([v.celda(r, 3)[0] for r in range(4)], ["Chiriquí", "Chiriquí", "Los Santos", "Panamá"])
        self.clic_encabezado(v, modulo.COL_HIST_PROVINCIA)
        self.assertEqual([v.celda(r, 4)[0] for r in range(4)], ["Bocas del Toro", "Chiriquí", "Herrera", "Panamá Oeste"])
        self.comprobar_coherencia(v)
        self.clic_encabezado(v, modulo.COL_HIST_ESTADO)
        self.assertEqual([v.celda(r, 6)[0] for r in range(4)], ["BUENO", "BUENO", "EXCELENTE", "NECESITA ATENCION"])
        self.comprobar_coherencia(v)

    def test_el_numero_de_fila_sigue_la_posicion_y_no_viaja_con_la_infoplaza(self):
        """Como el encabezado vertical del Cuadro: tras ordenar, la primera fila es la 1."""
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertEqual(self.columna(v, 0), ["1", "2", "3", "4"])
        self.assertEqual(self.columna(v, 1), ["2", "10", "33", "100"])

    def test_clic_en_una_fila_tras_ordenar_elige_la_infoplaza_de_esa_fila(self):
        w = self.abrir_gue(ORDENABLES)
        v = self.vista(w)
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)                 # [2, 10, 33, 100]
        for fila_, esperado in enumerate([2, 10, 33, 100]):
            self.clic(v, fila_, modulo.COL_HIST_NOMBRE)
            self.assertEqual(v.elegida, esperado, fila_)
            self.assertEqual(w._his_numero, esperado)
            self.assertEqual(v.delegado.fila_elegida, fila_)
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)                 # descendente: [100, 33, 10, 2]
        self.clic(v, 0, modulo.COL_HIST_ESTADO)
        self.assertEqual(v.elegida, 100)
        self.assertEqual(v.lbl_infoplaza.text().split(" · ")[1], "N.º 100")
        self.assertEqual(w.pestana_actual(), "hist")

    def test_la_fila_elegida_se_sigue_marcando_al_ordenar(self):
        v = self.abrir()
        self.clic(v, 1, 0)                                              # Infoplaza 2 (segunda en el orden por defecto)
        self.assertEqual(v.elegida, 2)
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertEqual(v.delegado.fila_elegida, v.numeros.index(2))

    def test_filtrar_vuelve_al_orden_por_defecto_como_el_cuadro(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertEqual(v.numeros, [2, 10, 33, 100])
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Chiriquí"))
        self.assertEqual(v.numeros, [10, 2])
        h = v.tabla.horizontalHeader()
        self.assertEqual((h.sortIndicatorSection(), h.sortIndicatorOrder()), (modulo.COL_HIST_PROGRESO, Qt.DescendingOrder))
        self.comprobar_coherencia(v)

    def test_empates_en_el_orden_por_defecto_siguen_por_numero(self):
        filas = nacional_p()
        v = self.abrir(filas)
        self.assertEqual(v.numeros, orden_esperado(filas))
        self.assertEqual(v.tabla.rowCount(), 431)

    def test_431_filas_se_ordenan_rapido_y_sin_perder_ninguna(self):
        import time
        v = self.abrir(nacional_p())
        t0 = time.perf_counter()
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.clic_encabezado(v, modulo.COL_HIST_NUMERO)
        self.assertLess(time.perf_counter() - t0, 3.0)
        self.assertEqual(v.numeros, list(range(431, 0, -1)))
        self.assertEqual(self.columna(v, 0)[-1], "431")

    def test_ordenar_no_cambia_lo_exportado_ni_lo_que_muestra_el_resto(self):
        v = self.abrir()
        self.clic_encabezado(v, modulo.COL_HIST_PROGRESO)
        self.assertEqual(v.lbl_conteo.text(), "Mostrando 4 de 4 infoplazas")
        with tempfile.TemporaryDirectory() as d, patch(MENSAJES), patch("metas2027_module.QDesktopServices"), \
                patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(str(Path(d) / "o.xlsx"), "")):
            v.btn_exportar.click()
            libro = load_workbook(Path(d) / "o.xlsx")
            self.assertEqual([libro.active.cell(r, 1).value for r in range(2, 6)], [2, 10, 33, 100])    # orden de datos
            libro.close()


# ---------------------------------------------------------------------------
# Exportar Metas a Excel
# ---------------------------------------------------------------------------
class ExportarTest(CuadroBase):
    def setUp(self):
        super().setUp()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.mensajes = MagicMock()
        self.escritorio = MagicMock()                          # QDesktopServices: nunca se abre un archivo de verdad
        self.si, self.no = MagicMock(name="si"), MagicMock(name="no")
        self.mensajes.return_value.addButton.side_effect = [self.si, self.no]
        self.mensajes.return_value.clickedButton.return_value = self.no
        for p in (patch(MENSAJES, self.mensajes), patch("metas2027_module.QDesktopServices", self.escritorio),
                  patch.object(modulo, "ahora_actual", lambda: datetime(2026, 12, 30, 15, 7))):
            p.start()
            self.addCleanup(p.stop)

    def ruta_elegida(self, nombre="cuadro.xlsx"):
        ruta = str(Path(self.dir.name) / nombre)
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(ruta, "Excel (*.xlsx)"))
        self.dialogo = p.start()
        self.addCleanup(p.stop)
        return ruta

    def test_el_boton_dice_exportar_metas_a_excel_y_se_habilita_con_filas(self):
        v = self.vista(self.abrir_cuadro())
        self.assertEqual(v.btn_exportar.text(), "📥 Exportar Metas a Excel")
        self.assertTrue(v.btn_exportar.isEnabled())

    def test_clic_pide_el_nombre_por_defecto_con_la_fecha(self):
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida()
        v.btn_exportar.click()
        self.dialogo.assert_called_once()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas_ADA_2025_2026_20261230_1507.xlsx")
        self.assertTrue(Path(ruta).exists())
        self.mensajes.information.assert_called_once()
        self.assertIn(ruta, self.mensajes.information.call_args[0][2])

    def test_dialogo_y_mensajes_como_el_cuadro_real(self):
        """Mismo título y filtro del diálogo, mismo aviso de éxito (`MetasTableView.exportar_excel`)."""
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida()
        v.btn_exportar.click()
        args = self.dialogo.call_args[0]
        self.assertEqual((args[1], args[3]), ("Guardar Excel", "Excel Files (*.xlsx)"))
        self.assertEqual(self.mensajes.information.call_args[0][1:],
                         ("Exportar", f"Archivo guardado exitosamente en:\n{ruta}"))

    def test_despues_de_guardar_pregunta_si_se_quiere_abrir_como_el_cuadro_real(self):
        v = self.vista(self.abrir_cuadro())
        self.ruta_elegida()
        v.btn_exportar.click()
        self.mensajes.assert_called_once_with(v)                               # QMessageBox(self)
        pregunta = self.mensajes.return_value
        pregunta.setWindowTitle.assert_called_once_with("Abrir Archivo")
        pregunta.setText.assert_called_once_with("¿Desea abrir el archivo ahora?")
        pregunta.setIcon.assert_called_once_with(self.mensajes.Question)
        self.assertEqual([c[0][0] for c in pregunta.addButton.call_args_list], ["Sí, abrir", "No"])
        self.assertEqual(pregunta.addButton.call_args_list[0][0][1], self.mensajes.YesRole)
        self.assertEqual(pregunta.addButton.call_args_list[1][0][1], self.mensajes.NoRole)
        pregunta.setDefaultButton.assert_called_once_with(self.si)
        pregunta.exec_.assert_called_once()

    def test_si_responde_que_si_abre_el_archivo_con_el_sistema(self):
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida()
        self.mensajes.return_value.clickedButton.return_value = self.si
        v.btn_exportar.click()
        self.escritorio.openUrl.assert_called_once()
        self.assertEqual(self.escritorio.openUrl.call_args[0][0], QUrl.fromLocalFile(ruta))

    def test_si_responde_que_no_o_cancela_el_archivo_no_se_abre(self):
        v = self.vista(self.abrir_cuadro())
        self.ruta_elegida()
        v.btn_exportar.click()                                                   # «No»
        self.escritorio.openUrl.assert_not_called()

    def test_cancelar_el_dialogo_no_pregunta_ni_abre(self):
        v = self.vista(self.abrir_cuadro())
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=("", ""))
        p.start()
        self.addCleanup(p.stop)
        v.btn_exportar.click()
        self.mensajes.assert_not_called()
        self.escritorio.openUrl.assert_not_called()

    def test_sin_filas_el_boton_esta_deshabilitado_y_exportar_avisa_como_el_cuadro(self):
        v = self.vista(self.abrir_cuadro())
        v.buscador.setText("zzz")
        self.assertFalse(v.btn_exportar.isEnabled())
        self.ruta_elegida()
        v._exportar()                                                            # por si se llamara por otra vía
        self.mensajes.information.assert_called_once()
        self.assertEqual(self.mensajes.information.call_args[0][1:], ("Exportar", "No hay datos para exportar."))
        self.dialogo.assert_not_called()
        self.assertEqual(list(Path(self.dir.name).iterdir()), [])

    def test_el_encabezado_del_archivo_es_simple_como_el_del_cuadro_real(self):
        """El Cuadro real escribe con pandas: encabezado sin negrita ni relleno, sin panel inmovilizado ni anchos."""
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida()
        v.btn_exportar.click()
        libro = load_workbook(ruta)
        hoja = libro.active
        for celda in hoja[1]:
            self.assertFalse(celda.font.b, celda.coordinate)
            self.assertIsNone(celda.fill.fill_type, celda.coordinate)
            self.assertIsNone(celda.alignment.horizontal, celda.coordinate)
        self.assertIsNone(hoja.freeze_panes)
        self.assertEqual(dict(hoja.column_dimensions), {})
        libro.close()

    def test_libro_con_las_columnas_del_cuadro_y_las_filas_filtradas_en_orden_de_datos(self):
        filas = nacional_p(40)
        v = self.vista(self.abrir_gue(filas))
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Chiriquí"))
        v.buscador.setText("1")
        ruta = self.ruta_elegida()
        v.btn_exportar.click()
        libro = load_workbook(ruta)
        hoja = libro.active
        self.assertEqual(hoja.title, "Metas")
        self.assertEqual([c.value for c in hoja[1]][:10], BASE)
        visibles = sorted(v.numeros)                                        # el Cuadro exporta en el orden de sus datos
        self.assertEqual([hoja.cell(r, 1).value for r in range(2, hoja.max_row + 1)], visibles)
        self.assertEqual(hoja.max_row - 1, len(v.numeros))
        self.assertEqual(hoja.cell(2, 5).number_format, "0.00%")
        libro.close()

    def test_progreso_estado_y_contadores_del_archivo_son_los_de_la_tabla(self):
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida()
        v.btn_exportar.click()
        libro = load_workbook(ruta)
        hoja = libro.active
        por_id = {hoja.cell(r, 1).value: [c.value for c in hoja[r]] for r in range(2, hoja.max_row + 1)}
        for numero in v.numeros:
            fila = self.fila_de(v, numero)
            texto = [v.celda(fila, c)[0] for c in range(9)]
            excel = por_id[numero]
            self.assertAlmostEqual(excel[4] * 100, float(texto[5].rstrip("%")), places=6)
            self.assertEqual(excel[5], texto[6])
            self.assertEqual(f"{excel[6]}/{excel[7]}", texto[7])
            self.assertEqual(f"{excel[8]}/{excel[9]}", texto[8])
        libro.close()

    def test_cancelar_no_escribe_ni_avisa(self):
        v = self.vista(self.abrir_cuadro())
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=("", ""))
        p.start()
        self.addCleanup(p.stop)
        v.btn_exportar.click()
        self.assertEqual(list(Path(self.dir.name).iterdir()), [])
        self.mensajes.information.assert_not_called()
        self.mensajes.critical.assert_not_called()

    def test_agrega_la_extension_y_avisa_un_fallo(self):
        v = self.vista(self.abrir_cuadro())
        ruta = self.ruta_elegida("sin_extension")
        v.btn_exportar.click()
        self.assertTrue(Path(ruta + ".xlsx").exists())
        p = patch.object(modulo.QFileDialog, "getSaveFileName",
                         return_value=(str(Path(self.dir.name) / "no_existe" / "x.xlsx"), ""))
        p.start()
        self.addCleanup(p.stop)
        v.btn_exportar.click()
        self.mensajes.critical.assert_called_once()
        self.assertEqual(self.mensajes.critical.call_args[0][1], "Error")
        self.assertTrue(self.mensajes.critical.call_args[0][2].startswith("Error al exportar: "))

    def test_exportar_no_cambia_lo_que_muestra_la_tabla(self):
        v = self.vista(self.abrir_cuadro())
        antes = [[v.celda(r, c)[0] for c in range(9)] for r in range(v.tabla.rowCount())]
        self.ruta_elegida()
        v.btn_exportar.click()
        despues = [[v.celda(r, c)[0] for c in range(9)] for r in range(v.tabla.rowCount())]
        self.assertEqual(antes, despues)


# ---------------------------------------------------------------------------
# Diferencial contra el código real del Cuadro de Metas (funciones puras + tabla local; sin red ni hoja de Google)
# ---------------------------------------------------------------------------
def _cuadro_real():
    """`metas_card_module` y `metas_config` reales; `APPDATA` apunta a un temporal solo si aún no se habían importado."""
    if "metas_config" in sys.modules and "metas_card_module" in sys.modules:
        return sys.modules["metas_card_module"], sys.modules["metas_config"]
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"APPDATA": tmp}):
        import metas_card_module as mc
        import metas_config as cfg
    return mc, cfg


MESES_CUADRO = [nombre for _, nombre in D.HISTORICO_MESES]


def datos_de_hoja(f):
    """La fila de «ResultadoMetas» (nombres de columna de la hoja) equivalente a una fila congelada."""
    d = {"# Info": f["infoplaza_numero"], "Nombre de la Infoplaza": f["nombre_infoplaza"], "Regional": f["regional"],
         "Provincia / Comarca": f["provincia_comarca"]}
    for sufijo, nombre in D.HISTORICO_MESES:
        d[nombre] = "Sí" if f[f"reporte_{sufijo}"] else "No"
    for m in D.HISTORICO_METAS:
        d[m.columna_hoja] = f[f"{m.clave}_valor"]
    return d


def metas_de_hoja():
    return {m.columna_hoja: {"meta_total": m.meta_total, "meta_mensual": 0, "porcentaje": str(m.peso)}
            for m in D.HISTORICO_METAS}


def filas_congeladas_desde_el_calculador(calc_cls, n_azar=120, semilla=2026):
    """Filas con la forma de la tabla Supabase cuyo logrado y avance final salen del `MetasCalculator` real (como el cierre)."""
    azar = random.Random(semilla)
    base = [dict(f) for f in BORDES]
    for i in range(n_azar):
        numero = 100 + i
        regional = hv.REGIONALES[i % 4]
        valores = {}
        for m in D.HISTORICO_METAS:
            opcion = azar.choice(["cero", "completa", "parcial", "sobre", "cero"])
            valores[m.clave] = {"cero": 0, "completa": m.meta_total, "sobre": m.meta_total * 2,
                                "parcial": azar.randint(0, int(m.meta_total))}[opcion]
        reportes = tuple(s for s in TODOS_LOS_MESES if azar.random() < 0.6)
        base.append(fila_p(numero, f"Infoplaza {numero}", regional, PROVINCIAS[regional][azar.randint(0, 1)], 0.0,
                           valores, reportes))
    metas = metas_de_hoja()
    for f in base:
        calc = calc_cls(datos_de_hoja(f), metas)
        for m, act in zip(D.HISTORICO_METAS, _actividades()):
            f[f"{m.clave}_logrado"] = round(calc.calcular_puntos_ganados(act)[0], 4)
        f["avance_final"] = calc.calcular_estado_global()["progreso"]
    return base


def _actividades():
    import metas_config as cfg
    return cfg.ACTIVIDADES


class DiferencialCuadroTest(CuadroBase):
    """Cada número de la tabla congelada es el que mostraría el Cuadro con los mismos datos (código real, sin red)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mc, cls.cfg = _cuadro_real()

    def setUp(self):
        super().setUp()
        for p in (patch.object(self.cfg, "get_mes_actual", lambda: (10, "Agosto")),
                  patch.object(self.cfg, "MESES_PERIODO", list(MESES_CUADRO))):
            p.start()
            self.addCleanup(p.stop)
        self.filas = filas_congeladas_desde_el_calculador(self.mc.MetasCalculator)
        self.datos_hoja = [datos_de_hoja(f) for f in self.filas]
        self.real = self.mc.MetasTableView()
        self.addCleanup(self.real.deleteLater)
        self.real.set_data(self.datos_hoja, metas_de_hoja())

    def real_por_id(self, tabla=None):
        t = (tabla or self.real).table
        salida = {}
        for r in range(t.rowCount()):
            ident = int(t.item(r, 0).text())
            salida[ident] = (t.item(r, 1).text(), t.item(r, 2).text(), t.item(r, 3).text(),
                             t.item(r, 4).data(Qt.EditRole), t.item(r, 4).data(Qt.UserRole),
                             t.item(r, 5).text(), t.item(r, 5).foreground().color().name(),
                             t.item(r, 6).text(), t.item(r, 7).text())
        return salida

    def mia_por_id(self, v):
        salida = {}
        for r, numero in enumerate(v.numeros):
            t = v.tabla
            salida[numero] = (v.celda(r, 2)[0], v.celda(r, 3)[0], v.celda(r, 4)[0], t.item(r, 5).data(modulo.ROL_PROGRESO),
                              t.item(r, 5).data(modulo.ROL_COLOR), v.celda(r, 6)[0], t.item(r, 6).data(modulo.ROL_COLOR),
                              v.celda(r, 7)[0], v.celda(r, 8)[0])
        return salida

    def test_el_oraculo_cubre_todos_los_estados(self):
        estados = {fila[5] for fila in self.real_por_id().values()}
        self.assertEqual(estados, {"EXCELENTE", "BUENO", "NECESITA ATENCION"})

    def test_cada_infoplaza_tiene_los_mismos_valores_que_el_cuadro_real(self):
        v = self.vista(self.abrir_gue(self.filas))
        real, mia = self.real_por_id(), self.mia_por_id(v)
        self.assertEqual(set(real), set(mia))
        self.assertEqual(len(real), 120 + len(BORDES))
        for ident in real:
            self.assertEqual(mia[ident], real[ident], ident)

    def test_mismo_orden_de_progreso_y_mismo_pie(self):
        v = self.vista(self.abrir_gue(self.filas))
        t = self.real.table
        orden_real = [t.item(r, 4).data(Qt.EditRole) for r in range(t.rowCount())]
        orden_mio = [v.tabla.item(r, 5).data(modulo.ROL_PROGRESO) for r in range(v.tabla.rowCount())]
        self.assertEqual(orden_mio, orden_real)
        self.assertEqual(v.lbl_conteo.text(), self.real.lbl_info_pie.text())

    def test_mismos_filtros_dan_las_mismas_infoplazas_y_el_mismo_pie(self):
        v = self.vista(self.abrir_gue(self.filas))
        combinaciones = [("Panamá", "TODAS", ""), ("TODAS", "Herrera", ""), ("Veraguas", "Coclé", ""),
                         ("TODAS", "TODAS", "infoplaza 11"), ("Los Santos", "TODAS", "1"), ("Chiriquí", "Bocas del Toro", "10"),
                         ("TODAS", "TODAS", "zzz"), ("TODAS", "TODAS", "  4  ")]
        for regional, provincia, texto in combinaciones:
            self.real.clear_filters()
            self.real.combo_reg.setCurrentText(regional)
            self.real.combo_prov.setCurrentText(provincia)
            self.real.txt_search.setText(texto)
            v.combo_regional.setCurrentIndex(0)
            v.combo_provincia.setCurrentIndex(0)
            v.buscador.setText("")
            v.combo_regional.setCurrentIndex(v.combo_regional.findText(regional))
            v.combo_provincia.setCurrentIndex(v.combo_provincia.findText(provincia))
            v.buscador.setText(texto)
            real = {int(self.real.table.item(r, 0).text()) for r in range(self.real.table.rowCount())}
            self.assertEqual(set(v.numeros), real, (regional, provincia, texto))
            self.assertEqual(v.lbl_conteo.text(), self.real.lbl_info_pie.text(), (regional, provincia, texto))
            self.assertEqual(self.opciones(v.combo_provincia), self.opciones(self.real.combo_prov), (regional, provincia, texto))

    def test_el_encabezado_es_clicable_y_ordena_como_el_real(self):
        v = self.vista(self.abrir_gue(self.filas))
        t_real, t_mia = self.real.table, v.tabla
        self.assertTrue(t_real.isSortingEnabled())
        self.assertTrue(t_mia.isSortingEnabled())
        self.assertTrue(t_real.horizontalHeader().sectionsClickable())
        self.assertTrue(t_mia.horizontalHeader().sectionsClickable())
        self.assertEqual(t_mia.horizontalHeader().isSortIndicatorShown(), t_real.horizontalHeader().isSortIndicatorShown())
        # orden inicial: Progreso (%) descendente (la columna 4 del Cuadro es la 5 aquí, por el «#»)
        self.assertEqual((t_real.horizontalHeader().sortIndicatorSection(), t_real.horizontalHeader().sortIndicatorOrder()),
                         (4, Qt.DescendingOrder))
        self.assertEqual((t_mia.horizontalHeader().sortIndicatorSection(), t_mia.horizontalHeader().sortIndicatorOrder()),
                         (modulo.COL_HIST_PROGRESO, Qt.DescendingOrder))
        # clic en «Progreso (%)»: ascendente, otro clic: descendente; misma secuencia de Infoplazas que el Cuadro real
        for _ in range(2):
            QTest.mouseClick(t_real.horizontalHeader().viewport(), Qt.LeftButton, Qt.NoModifier,
                             QPoint(t_real.horizontalHeader().sectionViewportPosition(4) + 5, 5))
            h = t_mia.horizontalHeader()
            QTest.mouseClick(h.viewport(), Qt.LeftButton, Qt.NoModifier,
                             QPoint(h.sectionViewportPosition(modulo.COL_HIST_PROGRESO) + 5, 5))
            self.assertEqual(t_mia.horizontalHeader().sortIndicatorOrder(), t_real.horizontalHeader().sortIndicatorOrder())
            self.assertEqual([int(t_real.item(r, 0).text()) for r in range(t_real.rowCount())], v.numeros)

    def test_el_excel_filtrado_por_regional_es_el_del_cuadro_real(self):
        v = self.vista(self.abrir_gue(self.filas))
        self.real.combo_reg.setCurrentText("Veraguas")
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        self.assertEqual(v.lbl_conteo.text(), self.real.lbl_info_pie.text())
        with tempfile.TemporaryDirectory() as d:
            ruta_real, ruta_mia = str(Path(d) / "real.xlsx"), str(Path(d) / "mia.xlsx")
            with patch.object(self.mc.QFileDialog, "getSaveFileName", return_value=(ruta_real, "")) as dialogo_real, \
                    patch.object(self.mc, "QMessageBox") as mensajes_real, patch.object(self.mc, "QDesktopServices"):
                self.real.exportar_excel()
            with patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(ruta_mia, "")) as dialogo_mio, \
                    patch(MENSAJES) as mensajes_mios, patch("metas2027_module.QDesktopServices"):
                v.btn_exportar.click()
            # mismo diálogo y mismos avisos (el nombre por defecto es el único cambio a propósito)
            self.assertEqual((dialogo_mio.call_args[0][1], dialogo_mio.call_args[0][3]),
                             (dialogo_real.call_args[0][1], dialogo_real.call_args[0][3]))
            self.assertEqual(mensajes_mios.information.call_args[0][1], mensajes_real.information.call_args[0][1])
            self.assertEqual(mensajes_mios.information.call_args[0][2].split(":\n")[0],
                             mensajes_real.information.call_args[0][2].split(":\n")[0])
            self.assertEqual(mensajes_mios.return_value.setText.call_args, mensajes_real.return_value.setText.call_args)
            real, mia = load_workbook(ruta_real), load_workbook(ruta_mia)
            hr, hm = real.active, mia.active
            self.assertGreater(hr.max_row, 10)
            self.assertEqual(hm.title, hr.title)
            self.assertEqual((hm.max_row, hm.max_column), (hr.max_row, hr.max_column))
            for r in range(1, hr.max_row + 1):
                for c in range(1, hr.max_column + 1):
                    a, b = hm.cell(r, c), hr.cell(r, c)
                    if isinstance(b.value, float):
                        self.assertAlmostEqual(a.value, b.value, places=6, msg=(r, c))
                    else:
                        self.assertEqual(a.value, b.value, (r, c))
                    self.assertEqual((a.number_format, a.font.b, a.fill.fill_type, a.alignment.horizontal),
                                     (b.number_format, b.font.b, b.fill.fill_type, b.alignment.horizontal), (r, c))
            self.assertEqual(hm.freeze_panes, hr.freeze_panes)
            self.assertEqual(dict(hm.column_dimensions).keys(), dict(hr.column_dimensions).keys())
            real.close()
            mia.close()

    def test_el_excel_tiene_las_mismas_hojas_columnas_filas_y_formatos_que_el_del_cuadro(self):
        v = self.vista(self.abrir_gue(self.filas))
        self.real.aplicar_filtros()                           # sin filtros: todas las filas, en el orden de los datos
        with tempfile.TemporaryDirectory() as d:
            ruta_real, ruta_mia = str(Path(d) / "real.xlsx"), str(Path(d) / "mia.xlsx")
            with patch.object(self.mc.QFileDialog, "getSaveFileName", return_value=(ruta_real, "")) as dialogo_real, \
                    patch.object(self.mc, "QMessageBox"), patch.object(self.mc, "QDesktopServices"):
                self.real.exportar_excel()
            self.assertRegex(dialogo_real.call_args[0][2], r"^Metas_ADA_\d{8}_\d{4}\.xlsx$")
            with patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(ruta_mia, "")), \
                    patch(MENSAJES, MagicMock()):
                v.btn_exportar.click()
            real, mia = load_workbook(ruta_real), load_workbook(ruta_mia)
            self.assertEqual(mia.sheetnames, real.sheetnames)
            hr, hm = real.active, mia.active
            self.assertEqual(hm.max_row, hr.max_row)
            self.assertEqual(hm.max_column, hr.max_column)
            self.assertEqual([c.value for c in hm[1]], [c.value for c in hr[1]])
            for r in range(2, hr.max_row + 1):
                fr, fm = [c.value for c in hr[r]], [c.value for c in hm[r]]
                self.assertEqual(len(fm), len(fr))
                for a, b in zip(fm, fr):
                    if isinstance(b, float):
                        self.assertAlmostEqual(a, b, places=6, msg=r)
                    else:
                        self.assertEqual(a, b, r)
                self.assertEqual(hm.cell(r, 5).number_format, hr.cell(r, 5).number_format)
            real.close()
            mia.close()


# ---------------------------------------------------------------------------
# Preservar: lo que no se toca
# ---------------------------------------------------------------------------
class PreserveTest(CuadroBase):
    def test_las_demas_pestanas_y_sus_encabezados_siguen_igual(self):
        w = self.abrir_cuadro()
        self.assertEqual(self.nombres(w), hv.base.GUERRERO)
        w.seleccionar_pestana("nac")
        self.nacional.instancias[-1].entregar(hv.SimpleNamespace(infoplazas=hv.base.CATALOGO, registros={}, periodos=[]), "")
        self.assertEqual([c[0] for c in modulo.COLUMNAS_RANKING][:4], ["#", "N.º", "Infoplaza", "Regional"])
        self.assertIsInstance(w.pagina("nac").cuerpo(), modulo.VistaNacional)

    def test_el_modulo_no_importa_el_cuadro_ni_nada_pesado(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for pesado in ("metas_card_module", "metas_calculator", "metas_config", "openpyxl", "pandas"):
            self.assertNotIn(pesado, fuente)
        export = (RAIZ / "metas2027_export.py").read_text(encoding="utf-8")
        for prohibido in ("PyQt5", "metas_card_module", "requests", "supabase", "upsert"):
            self.assertNotIn(prohibido, export)


if __name__ == "__main__":
    unittest.main()
