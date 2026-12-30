"""Metas 2027 Etapa 2 (T11, S10, S11, D11-D13): «📥 Exportar Excel» de «Vista nacional» y de «Acumulado» (Guerrero).

Dos capas, sin red ni Supabase ni disco fuera de un directorio temporal:
* `metas2027_export` (sin Qt): arma y guarda el libro .xlsx a partir de las filas que la vista ya calculó con la API de
  T1. Los libros se leen de vuelta con openpyxl.
* El cableado en las vistas: el botón se habilita con datos, el clic pide la ruta con `QFileDialog.getSaveFileName`
  (aquí simulado) y escribe solo lo que la tabla muestra tras el filtro regional y la búsqueda; cancelar no escribe.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from openpyxl import load_workbook  # noqa: E402

import metas2027_evaluacion as E  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import test_metas2027_acumulado as acu  # noqa: E402
import test_metas2027_nacional as nac  # noqa: E402

HOY = nac.HOY
MENSAJES = "metas2027_module.QMessageBox"
FORMATO_PCT = '0.0" %"'                    # número con un decimal y el símbolo (D13 + decisión L26)


def _importar():
    import metas2027_export as export          # falla (RED) hasta que exista el módulo
    return export


def hoja_de(ruta):
    libro = load_workbook(ruta)
    return libro, libro.active


def es_numero(valor):
    """Número de verdad (no texto ni booleano); xlsx guarda 35.0 como 35 y lo devuelve entero."""
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def filas_hoja(hoja):
    return [[c.value for c in fila] for fila in hoja.iter_rows()]


# Encabezados de la tabla de la vista (sin las columnas «pts» que añade el Excel)
ENC_NAC = nac.ENCABEZADOS
ENC_NAC_XLSX = ["#", "N.º", "Infoplaza", "Regional", "Presenc. /35", "Presenc. pts", "Virtual /15", "Virtual pts",
                "Formac. /20", "Activ. /15", "Activ. pts", "Redes /15", "Desafío", "Total mes"]
ENC_ACU = acu.ENCABEZADOS


def puestos_nac(regional=None, busqueda=None, mes=12):
    return E.ranking(nac.filas_t1(mes), regional, busqueda)


def filas_acu(desde=None, hasta=None, regional=None):
    return acu.t1(desde, hasta, regional)


# ---------------------------------------------------------------------------
# Nombres de archivo (D11)
# ---------------------------------------------------------------------------
class NombreArchivoTest(unittest.TestCase):
    def test_vista_nacional_lleva_mes_y_anio(self):
        export = _importar()
        self.assertEqual(export.nombre_archivo_nacional(2026, 12), "Metas2027_Diciembre_2026.xlsx")
        self.assertEqual(export.nombre_archivo_nacional(2026, 9), "Metas2027_Septiembre_2026.xlsx")
        self.assertEqual(export.nombre_archivo_nacional(2027, 1), "Metas2027_Enero_2027.xlsx")

    def test_acumulado_lleva_el_rango(self):
        export = _importar()
        self.assertEqual(export.nombre_archivo_acumulado((2026, 9), (2026, 12)),
                         "Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx")
        self.assertEqual(export.nombre_archivo_acumulado((2026, 12), (2027, 2)),
                         "Metas2027_Acumulado_Diciembre_2026_a_Febrero_2027.xlsx")

    def test_acumulado_de_un_solo_mes_no_repite_el_mes(self):
        export = _importar()
        self.assertEqual(export.nombre_archivo_acumulado((2026, 11), (2026, 11)), "Metas2027_Acumulado_Noviembre_2026.xlsx")

    def test_acumulado_con_regional_la_incluye_sin_acentos_y_sin_espacios(self):
        export = _importar()
        self.assertEqual(export.nombre_archivo_acumulado((2026, 9), (2026, 12), "Chiriquí"),
                         "Metas2027_Acumulado_Chiriqui_Septiembre_2026_a_Diciembre_2026.xlsx")
        self.assertEqual(export.nombre_archivo_acumulado((2026, 9), (2026, 12), "Los Santos"),
                         "Metas2027_Acumulado_Los_Santos_Septiembre_2026_a_Diciembre_2026.xlsx")
        self.assertEqual(export.nombre_archivo_acumulado((2026, 11), (2026, 11), "Panamá Oeste"),
                         "Metas2027_Acumulado_Panama_Oeste_Noviembre_2026.xlsx")

    def test_acumulado_sin_regional_o_todas_no_agrega_nada(self):
        export = _importar()
        base_ = "Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx"
        for regional in (None, "", "   "):
            self.assertEqual(export.nombre_archivo_acumulado((2026, 9), (2026, 12), regional), base_)

    def test_la_regional_no_deja_caracteres_peligrosos_en_el_nombre(self):
        export = _importar()
        nombre = export.nombre_archivo_acumulado((2026, 9), (2026, 12), 'Ñandú/Norte: "A"*?<>|'+chr(92)+'x')
        self.assertTrue(nombre.startswith("Metas2027_Acumulado_") and nombre.endswith("_Septiembre_2026_a_Diciembre_2026.xlsx"))
        for malo in ' /:*?"<>|' + chr(92):
            self.assertNotIn(malo, nombre)
        self.assertTrue(nombre.isascii())
        self.assertIn("Nandu_Norte", nombre)

    def test_vista_nacional_conserva_su_nombre(self):
        export = _importar()
        self.assertEqual(export.nombre_archivo_nacional(2026, 12), "Metas2027_Diciembre_2026.xlsx")


# ---------------------------------------------------------------------------
# Libro de «Vista nacional»
# ---------------------------------------------------------------------------
class LibroNacionalTest(unittest.TestCase):
    def setUp(self):
        self.export = _importar()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ruta = str(Path(self.dir.name) / "nacional.xlsx")

    def guardar(self, puestos, encabezados=ENC_NAC):
        tabla = self.export.tabla_nacional(puestos, encabezados)
        self.export.guardar_excel(tabla, self.ruta)
        return load_workbook(self.ruta)

    def test_encabezados_son_los_de_la_tabla_mas_las_columnas_de_puntos(self):
        hoja = self.guardar(puestos_nac()).active
        self.assertEqual([c.value for c in hoja[1]], ENC_NAC_XLSX)

    def test_una_fila_por_infoplaza_del_ranking_y_en_su_orden(self):
        puestos = puestos_nac()
        hoja = self.guardar(puestos).active
        self.assertEqual(hoja.max_row, 1 + len(puestos))
        self.assertEqual(len(puestos), 6)
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], [613, 4, 50, 273, 700, 701])
        self.assertEqual([hoja.cell(r, 1).value for r in range(2, hoja.max_row + 1)], [1, 2, 3, 4, 5, 6])

    def test_valores_de_la_primera_fila(self):
        hoja = self.guardar(puestos_nac()).active
        # 613: 35.0 % (30 pts), 15.0 % (42 pts), 15.0 % (16 pts), total 65.0
        self.assertEqual([c.value for c in hoja[2]],
                         [1, 613, "El Carate", "Los Santos", 35.0, 30, 15.0, 42, "—", 15.0, 16, "—", "—", 65.0])

    def test_porcentajes_son_numeros_con_un_decimal_y_puntos_enteros(self):
        hoja = self.guardar(puestos_nac()).active
        fila_273 = next(r for r in range(2, hoja.max_row + 1) if hoja.cell(r, 2).value == 273)
        self.assertEqual(hoja.cell(fila_273, 5).value, 23.3)              # Presenc. %
        self.assertEqual(hoja.cell(fila_273, 14).value, 35.3)             # Total mes
        for r in range(2, hoja.max_row + 1):
            for c in (5, 7, 10):
                self.assertTrue(es_numero(hoja.cell(r, c).value))
                self.assertEqual(hoja.cell(r, c).number_format, FORMATO_PCT)
            for c in (6, 8, 11):
                self.assertIsInstance(hoja.cell(r, c).value, int)
                self.assertEqual(hoja.cell(r, c).number_format, "0")
            self.assertEqual(hoja.cell(r, 1).number_format, "0")
            self.assertEqual(hoja.cell(r, 2).number_format, "0")

    def test_total_mes_numerico_con_un_decimal_y_sin_registros_como_en_la_tabla(self):
        hoja = self.guardar(puestos_nac()).active
        por_numero = {hoja.cell(r, 2).value: r for r in range(2, hoja.max_row + 1)}
        self.assertEqual(hoja.cell(por_numero[613], 14).value, 65.0)
        self.assertEqual(hoja.cell(por_numero[613], 14).number_format, FORMATO_PCT)
        self.assertEqual(hoja.cell(por_numero[700], 14).value, "sin registros")     # sin informe
        self.assertEqual(hoja.cell(por_numero[701], 14).value, "sin registros")     # sin registros en diciembre

    def test_columnas_pendientes_con_raya_en_todas_las_filas(self):
        hoja = self.guardar(puestos_nac()).active
        for r in range(2, hoja.max_row + 1):
            self.assertEqual([hoja.cell(r, c).value for c in (9, 12, 13)], ["—", "—", "—"])

    def test_encabezados_pendientes_llevan_el_texto_de_la_tabla_como_comentario(self):
        hoja = self.guardar(puestos_nac()).active
        for c in (9, 12, 13):
            self.assertEqual(hoja.cell(1, c).comment.text, E.TEXTO_PENDIENTE)
        for c in (1, 5, 6, 14):
            self.assertIsNone(hoja.cell(1, c).comment)

    def test_sin_filas_extra_de_titulo_ni_metadatos(self):
        hoja = self.guardar(puestos_nac()).active
        self.assertEqual(hoja.min_row, 1)
        self.assertEqual(hoja.cell(1, 1).value, "#")
        self.assertEqual(hoja.max_column, len(ENC_NAC_XLSX))

    def test_filtro_regional_y_busqueda_dejan_solo_esas_filas(self):
        hoja = self.guardar(puestos_nac(regional="Chiriquí")).active
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], [4, 273])
        self.assertEqual([hoja.cell(r, 1).value for r in range(2, hoja.max_row + 1)], [1, 2])        # puestos tras filtrar
        hoja = self.guardar(puestos_nac(busqueda="carat")).active
        self.assertEqual(hoja.max_row, 2)
        self.assertEqual(hoja.cell(2, 3).value, "El Carate")

    def test_sin_filas_solo_los_encabezados(self):
        hoja = self.guardar([]).active
        self.assertEqual(hoja.max_row, 1)
        self.assertEqual([c.value for c in hoja[1]], ENC_NAC_XLSX)

    def test_nombre_vacio_usa_infoplaza_numero_y_regional_vacia_raya(self):
        catalogo = [{"numero": 800, "nombre": "", "regional": "", "cerrada": False}]
        puestos = E.ranking(E.evaluar_infoplazas(catalogo, {}, 2026, 12, HOY))
        hoja = self.guardar(puestos).active
        self.assertEqual(hoja.cell(2, 3).value, "Infoplaza 800")
        self.assertEqual(hoja.cell(2, 4).value, "—")

    def test_hoja_con_nombre_encabezado_en_negrita_e_inmovilizado(self):
        libro = self.guardar(puestos_nac())
        hoja = libro.active
        self.assertEqual(hoja.title, "Vista nacional")
        self.assertTrue(all(c.font.bold for c in hoja[1]))
        self.assertEqual(hoja.freeze_panes, "A2")

    def test_guardar_devuelve_la_ruta_y_deja_un_xlsx_valido(self):
        tabla = self.export.tabla_nacional(puestos_nac(), ENC_NAC)
        devuelta = self.export.guardar_excel(tabla, self.ruta)
        self.assertEqual(str(devuelta), self.ruta)
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir()], ["nacional.xlsx"])
        self.assertTrue(load_workbook(self.ruta))


# ---------------------------------------------------------------------------
# Libro de «Acumulado»
# ---------------------------------------------------------------------------
class LibroAcumuladoTest(unittest.TestCase):
    def setUp(self):
        self.export = _importar()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ruta = str(Path(self.dir.name) / "acumulado.xlsx")

    def guardar(self, resultado, encabezados=ENC_ACU, filas=None):
        tabla = self.export.tabla_acumulado(resultado.filas if filas is None else filas, encabezados)
        self.export.guardar_excel(tabla, self.ruta)
        return load_workbook(self.ruta)

    def test_encabezados_son_los_de_la_tabla(self):
        hoja = self.guardar(filas_acu()).active
        self.assertEqual([c.value for c in hoja[1]], ENC_ACU)

    def test_una_fila_por_infoplaza_en_el_orden_de_t1(self):
        r = filas_acu()
        hoja = self.guardar(r).active
        self.assertEqual(hoja.max_row, 1 + len(r.filas))
        self.assertEqual([hoja.cell(i, 2).value for i in range(2, hoja.max_row + 1)], acu.ORDEN)
        self.assertEqual([hoja.cell(i, 1).value for i in range(2, hoja.max_row + 1)], [1, 2, 3, 4, 5, 6])

    def test_valores_de_la_primera_fila(self):
        hoja = self.guardar(filas_acu()).active
        # 613: sep 65.0, oct sin registros, nov 35.0, dic 65.0 → promedio (650 + 0 + 350 + 650) / 4 = 41.2 (media entera de décimas)
        promedio = E.acumulado_infoplazas(acu.CATALOGO, acu.REGISTROS, HOY).filas[0].acumulado.promedio_decimas / 10
        self.assertEqual([c.value for c in hoja[2]],
                         [1, 613, "El Carate", "Los Santos", 65.0, "—", 35.0, 65.0, "2 de 4", promedio])

    def test_meses_y_promedio_son_numeros_con_un_decimal_y_sin_registros_es_raya(self):
        hoja = self.guardar(filas_acu()).active
        for r in range(2, hoja.max_row + 1):
            for c in range(5, 9):
                valor = hoja.cell(r, c).value
                if valor == "—":
                    continue
                self.assertTrue(es_numero(valor))
                self.assertEqual(hoja.cell(r, c).number_format, FORMATO_PCT)
            self.assertTrue(es_numero(hoja.cell(r, 10).value))
            self.assertEqual(hoja.cell(r, 10).number_format, FORMATO_PCT)
            self.assertEqual(hoja.cell(r, 1).number_format, "0")
            self.assertEqual(hoja.cell(r, 2).number_format, "0")
        por_numero = {hoja.cell(r, 2).value: r for r in range(2, hoja.max_row + 1)}
        self.assertEqual(hoja.cell(por_numero[700], 5).value, "—")               # sin informe: todos los meses —
        self.assertEqual(hoja.cell(por_numero[700], 10).value, 0.0)              # y promedio 0.0 (D3)
        self.assertEqual(hoja.cell(por_numero[700], 9).value, "0 de 4")

    def test_meses_al_maximo_es_el_texto_de_la_tabla(self):
        hoja = self.guardar(filas_acu()).active
        self.assertEqual(hoja.cell(2, 9).value, "2 de 4")

    def test_rango_mas_corto_trae_menos_columnas_de_mes(self):
        r = filas_acu((2026, 10), (2026, 11))
        encabezados = ["#", "N.º", "Infoplaza", "Regional", "Oct 26", "Nov 26", "Meses al máximo (65 %)", "Promedio acumulado"]
        hoja = self.guardar(r, encabezados).active
        self.assertEqual(hoja.max_column, 8)
        self.assertEqual([c.value for c in hoja[1]], encabezados)

    def test_filtro_regional_deja_solo_esa_regional(self):
        r = filas_acu(regional="Chiriquí")
        hoja = self.guardar(r).active
        self.assertEqual([hoja.cell(i, 2).value for i in range(2, hoja.max_row + 1)], [4, 273])
        self.assertEqual({hoja.cell(i, 4).value for i in range(2, hoja.max_row + 1)}, {"Chiriquí"})

    def test_sin_filas_solo_los_encabezados_y_sin_titulos(self):
        hoja = self.guardar(filas_acu(), filas=[]).active
        self.assertEqual(hoja.max_row, 1)
        self.assertEqual(hoja.title, "Acumulado")
        self.assertEqual(hoja.freeze_panes, "A2")


# ---------------------------------------------------------------------------
# Cableado de «Vista nacional»
# ---------------------------------------------------------------------------
class PruebaConDialogo:
    """Ruta temporal y simulacro del diálogo «Guardar como» + los mensajes (nada modal en las pruebas)."""

    def preparar(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.mensajes = MagicMock()
        p = patch(MENSAJES, self.mensajes)
        p.start()
        self.addCleanup(p.stop)

    def ruta_elegida(self, nombre="salida.xlsx"):
        ruta = str(Path(self.dir.name) / nombre)
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(ruta, "Excel (*.xlsx)"))
        self.dialogo = p.start()
        self.addCleanup(p.stop)
        return ruta

    def cancelar(self):
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=("", ""))
        self.dialogo = p.start()
        self.addCleanup(p.stop)

    def archivos(self):
        return sorted(p.name for p in Path(self.dir.name).iterdir())


class ExportarNacionalTest(nac.NacionalBase, PruebaConDialogo):
    def setUp(self):
        super().setUp()
        self.preparar()

    def test_el_boton_se_habilita_con_datos_y_ya_no_dice_t11(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.btn_exportar.text(), "📥 Exportar Excel")
        self.assertTrue(v.btn_exportar.isEnabled())
        self.assertNotEqual(v.btn_exportar.toolTip(), "Disponible en T11")
        self.assertNotIn("T11", v.btn_exportar.toolTip())

    def test_sin_filas_visibles_el_boton_queda_deshabilitado_y_vuelve_con_filas(self):
        v = self.vista(self.abrir())
        v.buscador.setText("zzz-no-existe")
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertFalse(v.btn_exportar.isEnabled())
        v.buscador.setText("")
        self.assertTrue(v.btn_exportar.isEnabled())

    def test_sin_datos_no_hay_boton_activo(self):
        v = self.vista(self.abrir(catalogo=[], registros={}))
        self.assertTrue(v.btn_exportar is None or not v.btn_exportar.isEnabled())

    def test_clic_pide_el_nombre_por_defecto_y_escribe_las_filas_de_la_tabla(self):
        ruta = self.ruta_elegida()
        w = self.abrir()
        v = self.vista(w)
        v.btn_exportar.click()
        self.dialogo.assert_called_once()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Diciembre_2026.xlsx")    # mes y año de la vista
        self.assertIn("xlsx", self.dialogo.call_args[0][3])
        self.assertEqual(self.archivos(), ["salida.xlsx"])
        hoja = hoja_de(ruta)[1]
        self.assertEqual([c.value for c in hoja[1]], ENC_NAC_XLSX)
        self.assertEqual(hoja.max_row - 1, v.tabla.rowCount())
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], v.numeros)
        self.assertEqual([hoja.cell(r, 3).value for r in range(2, hoja.max_row + 1)], self.columna(v, 2))
        self.assertEqual(hoja.cell(2, 14).value, 65.0)

    def test_el_nombre_por_defecto_sigue_al_mes_elegido(self):
        self.ruta_elegida()
        w = self.abrir()
        self.elegir_mes(w, 11)
        self.vista(w).btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Noviembre_2026.xlsx")

    def test_exporta_solo_lo_filtrado_por_regional_y_busqueda(self):
        ruta = self.ruta_elegida()
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], [4, 273])
        v.combo_regional.setCurrentIndex(0)
        v.buscador.setText("tonos")
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        self.assertEqual(hoja.max_row, 2)
        self.assertEqual(hoja.cell(2, 3).value, "Tonosí")
        self.assertEqual(hoja.cell(2, 1).value, 1)

    def test_exporta_el_mismo_orden_y_valores_que_la_tabla(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        for r in range(v.tabla.rowCount()):
            self.assertEqual(hoja.cell(r + 2, 2).value, int(v.celda(r, 1)[0]))
            self.assertEqual(hoja.cell(r + 2, 4).value, v.celda(r, 3)[0])
            self.assertEqual(f"{hoja.cell(r + 2, 5).value:.1f}", v.celda(r, 4)[0])           # Presenc. %
            self.assertEqual(f"{hoja.cell(r + 2, 6).value} pts", v.celda(r, 4)[1])          # Presenc. pts
            total = v.celda(r, 10)[0]
            esperado = hoja.cell(r + 2, 14).value
            self.assertEqual(esperado if isinstance(esperado, str) else f"{esperado:.1f} %", total)

    def test_encabezados_del_excel_son_los_de_la_tabla_y_solo_se_suman_los_pts(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        tabla = [v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())]
        excel = [c.value for c in hoja_de(ruta)[1][1]]
        self.assertEqual([h for h in excel if not h.endswith(" pts")], tabla)

    def test_el_archivo_del_boton_lleva_formato_con_simbolo_y_las_rayas_de_la_tabla(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        numericas = 0
        for r in range(v.tabla.rowCount()):
            for col_excel in (5, 7, 10, 14):                       # Presenc. %, Virtual %, Activ. %, Total mes
                celda = hoja.cell(r + 2, col_excel)
                if es_numero(celda.value):
                    numericas += 1
                    self.assertEqual(celda.number_format, FORMATO_PCT, (r, col_excel))
                else:
                    self.assertEqual(celda.value, "sin registros")
            for col_tabla, col_excel in ((6, 9), (8, 12), (9, 13)):      # Formac., Redes, Desafío: pendientes (D12)
                self.assertEqual(v.celda(r, col_tabla)[0], "—")
                self.assertEqual(hoja.cell(r + 2, col_excel).value, "—")
        self.assertGreater(numericas, 0)

    def test_exito_avisa_con_la_ruta(self):
        ruta = self.ruta_elegida()
        self.vista(self.abrir()).btn_exportar.click()
        self.mensajes.information.assert_called_once()
        self.assertIn(ruta, self.mensajes.information.call_args[0][2])
        self.mensajes.critical.assert_not_called()

    def test_cancelar_no_escribe_nada_ni_avisa(self):
        self.cancelar()
        self.vista(self.abrir()).btn_exportar.click()
        self.dialogo.assert_called_once()
        self.assertEqual(self.archivos(), [])
        self.mensajes.information.assert_not_called()
        self.mensajes.critical.assert_not_called()

    def test_agrega_la_extension_si_falta(self):
        self.ruta_elegida("sin_extension")
        self.vista(self.abrir()).btn_exportar.click()
        self.assertEqual(self.archivos(), ["sin_extension.xlsx"])

    def test_un_fallo_al_guardar_muestra_el_error_y_no_rompe(self):
        ruta = str(Path(self.dir.name) / "no_existe" / "salida.xlsx")
        p = patch.object(modulo.QFileDialog, "getSaveFileName", return_value=(ruta, ""))
        p.start()
        self.addCleanup(p.stop)
        self.vista(self.abrir()).btn_exportar.click()
        self.mensajes.critical.assert_called_once()
        self.mensajes.information.assert_not_called()
        self.assertEqual(self.archivos(), [])

    def test_exportar_no_cambia_lo_que_muestra_la_vista(self):
        self.ruta_elegida()
        w = self.abrir()
        v = self.vista(w)
        v.buscador.setText("a")
        antes = ([self.columna(v, c) for c in range(v.tabla.columnCount())], v.numeros[:], v.combo_regional.currentText())
        v.btn_exportar.click()
        self.assertIs(self.vista(w), v)
        despues = ([self.columna(v, c) for c in range(v.tabla.columnCount())], v.numeros[:], v.combo_regional.currentText())
        self.assertEqual(antes, despues)
        self.assertEqual(v.buscador.text(), "a")


# ---------------------------------------------------------------------------
# Cableado de «Acumulado»
# ---------------------------------------------------------------------------
class ExportarAcumuladoTest(acu.AcuBase, PruebaConDialogo):
    def setUp(self):
        super().setUp()
        self.preparar()

    def test_el_boton_se_habilita_con_datos_y_ya_no_dice_t11(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.btn_exportar.text(), "📥 Exportar Excel")
        self.assertTrue(v.btn_exportar.isEnabled())
        self.assertNotIn("T11", v.btn_exportar.toolTip())

    def test_sin_filas_visibles_el_boton_queda_deshabilitado_y_vuelve_con_filas(self):
        v = self.vista(self.abrir())
        v.buscador.setText("zzz-no-existe")
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertFalse(v.btn_exportar.isEnabled())
        v.buscador.setText("")
        self.assertTrue(v.btn_exportar.isEnabled())

    def test_sin_infoplazas_el_boton_queda_deshabilitado(self):
        todas_cerradas = [dict(i, cerrada=True) for i in acu.CATALOGO]
        v = self.vista(self.abrir(catalogo=todas_cerradas))
        self.assertFalse(v.btn_exportar.isEnabled())

    def test_clic_escribe_las_filas_y_columnas_de_la_tabla_con_el_nombre_del_rango(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx")
        hoja = hoja_de(ruta)[1]
        self.assertEqual([c.value for c in hoja[1]], self.sucesion(v))
        self.assertEqual(hoja.max_row - 1, v.tabla.rowCount())
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], v.numeros)
        self.assertEqual(hoja.title, "Acumulado")

    def test_el_nombre_y_las_columnas_siguen_al_rango_elegido(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 10))
        self.elegir(v.combo_hasta, (2026, 11))
        v.btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Acumulado_Octubre_2026_a_Noviembre_2026.xlsx")
        hoja = hoja_de(ruta)[1]
        self.assertEqual([c.value for c in hoja[1]],
                         ["#", "N.º", "Infoplaza", "Regional", "Oct 26", "Nov 26", "Meses al máximo (65 %)",
                          "Promedio acumulado"])

    def test_exporta_solo_lo_filtrado_por_regional_y_busqueda(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx")
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Acumulado_Chiriqui_Septiembre_2026_a_Diciembre_2026.xlsx")
        hoja = hoja_de(ruta)[1]
        self.assertEqual([hoja.cell(r, 2).value for r in range(2, hoja.max_row + 1)], [4, 273])
        v.combo_regional.setCurrentIndex(0)                      # «Todas las regionales»: vuelve el nombre sin regional
        v.btn_exportar.click()
        self.assertEqual(self.dialogo.call_args[0][2], "Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx")
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.buscador.setText("boq")
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        self.assertEqual(hoja.max_row, 2)
        self.assertEqual(hoja.cell(2, 3).value, "Boquete")
        self.assertEqual(hoja.cell(2, 1).value, 1)

    def test_valores_numericos_iguales_a_los_de_la_tabla(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        for r in range(v.tabla.rowCount()):
            for c in range(4, 8):
                visible = v.celda(r, c)[0]
                valor = hoja.cell(r + 2, c + 1).value
                self.assertEqual(valor if isinstance(valor, str) else f"{valor:.1f}%", visible)
            self.assertEqual(f"{hoja.cell(r + 2, 10).value:.1f} %", v.celda(r, 9)[0])
            self.assertEqual(hoja.cell(r + 2, 9).value, v.celda(r, 8)[0])

    def test_el_archivo_del_boton_lleva_formato_con_simbolo_y_las_rayas_de_la_tabla(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        hoja = hoja_de(ruta)[1]
        meses = rayas = 0
        for r in range(v.tabla.rowCount()):
            for c in range(4, 8):                                  # una columna por mes del rango
                valor = hoja.cell(r + 2, c + 1).value
                if v.celda(r, c)[0] == "—":
                    rayas += 1
                    self.assertEqual(valor, "—")
                else:
                    meses += 1
                    self.assertTrue(es_numero(valor))
                    self.assertEqual(hoja.cell(r + 2, c + 1).number_format, FORMATO_PCT, (r, c))
            self.assertEqual(hoja.cell(r + 2, 10).number_format, FORMATO_PCT)      # Promedio acumulado
        self.assertGreater(meses, 0)
        self.assertGreater(rayas, 0)                               # el caso con «—» sí está en los datos de prueba

    def test_cancelar_no_escribe_nada_ni_avisa(self):
        self.cancelar()
        self.vista(self.abrir()).btn_exportar.click()
        self.dialogo.assert_called_once()
        self.assertEqual(self.archivos(), [])
        self.mensajes.information.assert_not_called()
        self.mensajes.critical.assert_not_called()

    def test_exito_avisa_y_error_avisa(self):
        ruta = self.ruta_elegida()
        v = self.vista(self.abrir())
        v.btn_exportar.click()
        self.mensajes.information.assert_called_once()
        self.assertIn(ruta, self.mensajes.information.call_args[0][2])
        mala = str(Path(self.dir.name) / "no_existe" / "x.xlsx")
        self.dialogo.return_value = (mala, "")
        v.btn_exportar.click()
        self.mensajes.critical.assert_called_once()


# ---------------------------------------------------------------------------
# Lo que no debe cambiar
# ---------------------------------------------------------------------------
class PreserveTest(acu.AcuBase, PruebaConDialogo):
    def setUp(self):
        super().setUp()
        self.preparar()

    def abrir_dinamizador(self):
        w = self.crear(guerrero=False)
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(acu.R613, "")
        w.seleccionar_pestana("acu")
        return w

    def test_el_acumulado_del_dinamizador_sigue_sin_exportar(self):
        v = self.vista(self.abrir_dinamizador())
        self.assertIsInstance(v, modulo.VistaAcumuladoPropio)
        self.assertIsNone(v.btn_exportar)
        self.assertEqual([b.text() for b in v.findChildren(modulo.QPushButton) if "Exportar" in b.text()], [])

    def test_la_tabla_del_acumulado_no_cambia_por_el_boton(self):
        v = self.vista(self.abrir())
        self.assertEqual(self.sucesion(v), acu.ENCABEZADOS)
        self.assertEqual(self.columna(v, 1), [str(n) for n in acu.ORDEN])

    def test_el_modulo_de_exportacion_no_importa_qt_ni_red(self):
        fuente = (RAIZ / "metas2027_export.py").read_text(encoding="utf-8")
        for prohibido in ("PyQt5", "requests", "urlopen", "supabase", "upsert"):
            self.assertNotIn(prohibido, fuente)

    def test_el_modulo_sigue_sin_importar_nada_pesado(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for pesado in ("openpyxl", "pandas", "cuatrimestral_supabase_manager"):
            self.assertNotIn(pesado, fuente)


if __name__ == "__main__":
    unittest.main()
