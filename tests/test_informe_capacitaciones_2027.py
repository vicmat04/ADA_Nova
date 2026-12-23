"""Metas 2027 Etapa 1 (T3): pestaña «I. Capacitaciones» del Informe Cuatrimestral.

Sin red ni base real: `database_manager` se importa con APPDATA temporal, las
credenciales de Supabase no se leen y `db` / `supabase_manager` del módulo se
reemplazan por mocks. La parte con widgets corre con QT_QPA_PLATFORM=offscreen.
"""
import builtins
from datetime import date
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_APPDATA_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


def _importar_modulo_informe():
    """Importa el módulo sin tocar la BD real ni leer supabase_credentials.json."""
    previo = os.environ.get("APPDATA")
    os.environ["APPDATA"] = _APPDATA_TMP.name
    abrir_real = builtins.open

    def abrir_sin_credenciales(file, *args, **kwargs):
        if str(file).endswith("supabase_credentials.json"):
            raise FileNotFoundError(file)
        return abrir_real(file, *args, **kwargs)

    try:
        with patch.object(builtins, "open", abrir_sin_credenciales):
            import informe_cuatrimestral_module as modulo
    finally:
        if previo is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = previo
    return modulo


informe = _importar_modulo_informe()

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

import metas2027_reglas as reglas  # noqa: E402

CAT_OFICIAL_TEC = "Tecnología e Inteligencia Artificial (IA)"
CAT_OFICIAL_OTRA = "Idiomas"
CAT_ANTIGUA = "Informática Básica"

CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
        "orden": 50 + i, "vigente_desde": None}
       for i, n in enumerate([CAT_ANTIGUA, "Manualidades"])]
    + [{"tipo": "ACTIVIDAD", "nombre": "Cultural y Artística", "descripcion": "",
        "activo": True, "orden": 1, "vigente_desde": "2026-09"}]
)

CATALOGO_CAP = [c for c in CATALOGO if c["tipo"] == "CAPACITACION"]


class AyudantesPurosTest(unittest.TestCase):
    def test_columnas_periodo_anterior_no_cambian(self):
        self.assertEqual(
            informe.columnas_capacitaciones(False),
            [("mes", "Mes"), ("categoria", "Categoría"), ("tema", "Tema / Capacitación"),
             ("participantes", "Participantes"), ("horas", "Horas"),
             ("observaciones", "Observaciones"), ("accion", "Acción")],
        )

    def test_columnas_2027_agregan_imparte_y_puntos_meta(self):
        claves = [k for k, _ in informe.columnas_capacitaciones(True)]
        self.assertEqual(
            claves,
            ["mes", "categoria", "tema", "imparte", "participantes", "horas",
             "puntos", "observaciones", "accion"],
        )
        self.assertEqual(dict(informe.columnas_capacitaciones(True))["puntos"], "Puntos meta")

    def test_categorias_2027_solo_oficiales(self):
        nombres = [c["nombre"] for c in informe.categorias_capacitacion_para_periodo(CATALOGO_CAP, True)]
        self.assertEqual(sorted(nombres), sorted(reglas.CATEGORIAS_CAPACITACION))
        self.assertNotIn(CAT_ANTIGUA, nombres)

    def test_categorias_periodo_anterior_solo_antiguas(self):
        nombres = [c["nombre"] for c in informe.categorias_capacitacion_para_periodo(CATALOGO_CAP, False)]
        self.assertEqual(nombres, [CAT_ANTIGUA, "Manualidades"])

    def test_categorias_omite_inactivas_y_trata_vacio_como_antigua(self):
        cats = [
            {"nombre": "A", "activo": False, "vigente_desde": None},
            {"nombre": "B", "activo": True, "vigente_desde": ""},
            {"nombre": "C"},
        ]
        nombres = [c["nombre"] for c in informe.categorias_capacitacion_para_periodo(cats, False)]
        self.assertEqual(nombres, ["B", "C"])

    def test_categoria_anterior_se_detecta_solo_en_2027(self):
        self.assertTrue(informe.es_categoria_anterior(CAT_ANTIGUA))
        self.assertFalse(informe.es_categoria_anterior(CAT_OFICIAL_OTRA))
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_ANTIGUA, True),
                         "Informática Básica (categoría anterior)")
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_OFICIAL_OTRA, True), "Idiomas")
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_ANTIGUA, False), CAT_ANTIGUA)

    def test_texto_imparte(self):
        self.assertEqual(informe.texto_imparte("Dinamizador"), "Dinamizador")
        self.assertEqual(informe.texto_imparte("Institución aliada"), "Institución aliada")
        for faltante in (None, "", "  "):
            self.assertEqual(informe.texto_imparte(faltante), "Falta completar")

    def test_puntos_total_y_tooltip(self):
        cap = {"categoria": CAT_OFICIAL_TEC, "horas": 2, "imparte": "Dinamizador"}
        total, tooltip = informe.puntos_meta_capacitacion(cap)
        self.assertEqual(total, 9)
        self.assertEqual(tooltip, "categoría 3 + duración 2 + imparte 4 = 9 pts")

    def test_puntos_registro_incompleto_suma_cero_en_imparte(self):
        cap = {"categoria": CAT_ANTIGUA, "horas": 1.5, "imparte": None}
        total, tooltip = informe.puntos_meta_capacitacion(cap)
        self.assertEqual(total, 3)
        self.assertEqual(tooltip, "categoría 2 + duración 1 + imparte 0 = 3 pts")

    def test_validar_imparte_obligatorio(self):
        self.assertEqual(informe.validar_capacitacion_2027(None, 2), informe.MSG_IMPARTE_OBLIGATORIO)
        self.assertEqual(informe.validar_capacitacion_2027("", 2), informe.MSG_IMPARTE_OBLIGATORIO)

    def test_validar_horas_minimo_una_hora(self):
        self.assertEqual(informe.MSG_HORAS_MINIMAS,
                         "La duración se escribe como número, en horas, y no se acepta menos de 1 hora.")
        self.assertEqual(informe.validar_capacitacion_2027("Dinamizador", 0.5), informe.MSG_HORAS_MINIMAS)
        self.assertEqual(informe.validar_capacitacion_2027("Dinamizador", 0), informe.MSG_HORAS_MINIMAS)
        self.assertIsNone(informe.validar_capacitacion_2027("Dinamizador", 1))
        self.assertIsNone(informe.validar_capacitacion_2027("Institución aliada", 1.5))


class PestanaCapacitacionesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.db = MagicMock()
        self.db.get_catalogo_categorias_local.side_effect = (
            lambda tipo=None: [dict(c) for c in CATALOGO if tipo is None or c["tipo"] == tipo])
        self.db.get_informe_cuatrimestral_local.return_value = {}
        self.db.execute_query.return_value = []
        self.supabase = MagicMock()
        self.supabase.get_infoplaza.return_value = (None, "sin red")
        patches = [
            patch.object(informe, "db", self.db),
            patch.object(informe, "supabase_manager", self.supabase),
            patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 1)),
            # Fecha fija: la tira de meses no depende del reloj real
            patch.object(informe, "hoy_actual", lambda: date(2026, 12, 10)),
            patch.object(informe.QMessageBox, "warning", MagicMock()),
            patch.object(informe.QMessageBox, "information", MagicMock()),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.w = informe.InformeCuatrimestralWidget()
        self.addCleanup(self.w.deleteLater)
        self.w.spin_anio.setRange(2020, 2035)

    def ir_a_periodo(self, anio, cuat):
        self.w.spin_anio.setValue(anio)
        self.w.combo_cuat.setCurrentIndex(cuat - 1)
        self.assertEqual((self.w.current_anio, self.w.current_cuatrimestre), (anio, cuat))

    def encabezados(self):
        t = self.w.table_cap
        return [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]

    def categorias_combo(self):
        c = self.w.combo_cap_categoria
        return [c.itemText(i) for i in range(1, c.count())]

    def test_periodo_anterior_se_ve_como_hoy(self):
        self.ir_a_periodo(2026, 2)
        self.assertEqual(self.encabezados(), ["Mes", "Categoría", "Tema / Capacitación",
                                              "Participantes", "Horas", "Observaciones", "Acción"])
        self.assertTrue(self.w.combo_cap_imparte.isHidden())
        self.assertTrue(self.w.lbl_cap_imparte.isHidden())
        self.assertEqual(sorted(self.categorias_combo()), sorted([CAT_ANTIGUA, "Manualidades"]))

    def test_periodo_2027_formulario_y_columnas(self):
        self.ir_a_periodo(2026, 3)
        self.assertEqual(self.encabezados(),
                         ["Mes", "Categoría", "Tema / Capacitación", "Imparte", "Participantes",
                          "Horas", "Puntos meta", "Observaciones", "Acción"])
        c = self.w.combo_cap_imparte
        self.assertFalse(c.isHidden())
        self.assertEqual([c.itemText(i) for i in range(c.count())],
                         ["Seleccione…"] + reglas.IMPARTE_OPCIONES)
        self.assertEqual(c.currentIndex(), 0)
        self.assertEqual(self.w.spin_cap_part.value(), 5)
        self.assertEqual(sorted(self.categorias_combo()), sorted(reglas.CATEGORIAS_CAPACITACION))

    def test_cambiar_de_periodo_refresca_combo_y_columnas(self):
        self.ir_a_periodo(2026, 3)
        self.ir_a_periodo(2026, 2)
        self.assertEqual(self.w.table_cap.columnCount(), 7)
        self.assertNotIn(CAT_OFICIAL_OTRA, self.categorias_combo())
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.w.table_cap.columnCount(), 9)
        self.assertIn(CAT_OFICIAL_OTRA, self.categorias_combo())

    def test_tabla_2027_muestra_puntos_centrados_y_tooltip(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_capacitaciones_tabla([
            {"mes": "Septiembre", "categoria": CAT_OFICIAL_TEC, "tema": "Chatgpt",
             "participantes": 8, "horas": 2.0, "observaciones": "", "imparte": "Dinamizador"}])
        t = self.w.table_cap
        self.assertEqual(t.item(0, 3).text(), "Dinamizador")
        self.assertEqual(t.item(0, 6).text(), "9")
        self.assertEqual(t.item(0, 6).toolTip(), "categoría 3 + duración 2 + imparte 4 = 9 pts")
        for col in (4, 5, 6):
            self.assertTrue(t.item(0, col).textAlignment() & Qt.AlignHCenter, col)
        # el nombre oficial no se altera con Mayúscula Inicial
        self.assertEqual(t.item(0, 1).text(), CAT_OFICIAL_TEC)

    def test_registro_antiguo_se_marca_y_no_se_corrompe(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_capacitaciones_tabla([
            {"mes": "Septiembre", "categoria": CAT_ANTIGUA, "tema": "Word", "participantes": 3,
             "horas": 2.0, "observaciones": "", "imparte": None}])
        t = self.w.table_cap
        self.assertEqual(t.item(0, 1).text(), "Informática Básica (categoría anterior)")
        self.assertTrue(t.item(0, 1).toolTip())
        self.assertEqual(t.item(0, 3).text(), "Falta completar")
        self.assertEqual(t.item(0, 6).text(), "4")  # 2 + 2 + 0
        caps = self.w.obtener_capacitaciones_de_tabla()
        self.assertEqual(caps[0]["categoria"], CAT_ANTIGUA)
        self.assertIsNone(caps[0]["imparte"])

    def test_imparte_viaja_en_la_ida_y_vuelta_de_la_tabla(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_capacitaciones_tabla([
            {"mes": "Octubre", "categoria": CAT_OFICIAL_OTRA, "tema": "Ingles Basico",
             "participantes": 4, "horas": 1.5, "observaciones": "Ok", "imparte": "Institución aliada"}])
        cap = self.w.obtener_capacitaciones_de_tabla()[0]
        self.assertEqual(cap["imparte"], "Institución aliada")
        self.assertEqual(cap["categoria"], CAT_OFICIAL_OTRA)
        self.assertEqual(cap["horas"], 1.5)
        self.assertEqual(cap["participantes"], 4)

    def test_periodo_anterior_conserva_imparte_existente_sin_columna(self):
        self.ir_a_periodo(2026, 2)
        self.w.render_capacitaciones_tabla([
            {"mes": "Junio", "categoria": CAT_ANTIGUA, "tema": "Excel", "participantes": 5,
             "horas": 2.0, "observaciones": "", "imparte": "Dinamizador"}])
        t = self.w.table_cap
        self.assertEqual(t.item(0, 1).text(), CAT_ANTIGUA)
        self.assertEqual(self.w.obtener_capacitaciones_de_tabla()[0]["imparte"], "Dinamizador")

    def llenar_formulario(self, categoria, imparte_idx, horas):
        w = self.w
        w.infoplaza_id = "7"
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(categoria))
        w.combo_cap_tema.setText("Taller de prueba")
        w.combo_cap_imparte.setCurrentIndex(imparte_idx)
        w.spin_cap_horas.setValue(horas)

    def test_agregar_exige_imparte(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL_OTRA, 0, 2)
        self.w.agregar_capacitacion()
        self.assertEqual(self.w.table_cap.rowCount(), 0)
        informe.QMessageBox.warning.assert_called_once()
        self.assertIn(informe.MSG_IMPARTE_OBLIGATORIO, informe.QMessageBox.warning.call_args[0])
        self.db.save_informe_cuatrimestral_local.assert_not_called()

    def test_agregar_rechaza_menos_de_una_hora(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL_OTRA, 1, 0.5)
        self.w.agregar_capacitacion()
        self.assertEqual(self.w.table_cap.rowCount(), 0)
        self.assertIn(informe.MSG_HORAS_MINIMAS, informe.QMessageBox.warning.call_args[0])

    def test_agregar_guarda_imparte_y_horas_decimales(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL_TEC, 1, 1.5)
        self.w.agregar_capacitacion()
        self.assertEqual(self.w.table_cap.rowCount(), 1)
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["capacitaciones"][0]
        self.assertEqual(guardado["imparte"], "Dinamizador")
        self.assertEqual(guardado["horas"], 1.5)
        self.assertEqual(guardado["categoria"], CAT_OFICIAL_TEC)
        self.assertEqual(self.w.combo_cap_imparte.currentIndex(), 0)

    def test_editar_registro_antiguo_obliga_a_elegir_y_reemplaza_la_fila(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_capacitaciones_tabla([
            {"mes": "Septiembre", "categoria": CAT_ANTIGUA, "tema": "Word", "participantes": 3,
             "horas": 2.0, "observaciones": "", "imparte": None}])
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 1))
        self.assertEqual(w.edit_row_cap_idx, 0)
        self.assertEqual(w.combo_cap_categoria.currentIndex(), 0)  # categoría vieja no existe en el combo
        self.assertEqual(w.combo_cap_imparte.currentIndex(), 0)
        w.agregar_capacitacion()  # sin elegir categoría: rechaza
        self.assertEqual(w.table_cap.item(0, 1).text(), "Informática Básica (categoría anterior)")
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_OFICIAL_OTRA))
        w.combo_cap_imparte.setCurrentIndex(2)
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 1)
        cap = w.obtener_capacitaciones_de_tabla()[0]
        self.assertEqual((cap["categoria"], cap["imparte"]), (CAT_OFICIAL_OTRA, "Institución aliada"))
        self.assertEqual(w.table_cap.item(0, 1).text(), CAT_OFICIAL_OTRA)

    def test_periodo_anterior_agrega_sin_imparte_ni_minimo(self):
        self.ir_a_periodo(2026, 2)
        self.w.actualizar_modo_facilitador(True)  # S10: solo el administrador edita informes anteriores a sept. 2026
        w = self.w
        w.infoplaza_id = "7"
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_ANTIGUA))
        w.combo_cap_tema.setText("Taller")
        w.spin_cap_horas.setValue(0)
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 1)
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["capacitaciones"][0]
        self.assertIsNone(guardado["imparte"])
        self.assertEqual(guardado["horas"], 0)

    def test_carga_desde_nube_conserva_imparte_al_guardar(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        data = {"header": {}, "servicios": [], "otras_actividades": [],
                "capacitaciones": [{"mes": "Octubre", "categoria": CAT_OFICIAL_OTRA, "tema": "Ingles",
                                    "participantes": 4, "horas": 2.0, "observaciones": "",
                                    "imparte": "Dinamizador"}]}
        self.supabase.pull_informe_full.return_value = (data, None)
        w.cargar_informe_actual(force_cloud_pull=True)
        enviado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["capacitaciones"][0]
        self.assertEqual(enviado["imparte"], "Dinamizador")
        self.assertEqual(w.table_cap.item(0, 3).text(), "Dinamizador")
        w.auto_sync_guardar_local_y_cloud()
        self.assertEqual(w._pending_sync_payload[1][0]["imparte"], "Dinamizador")


if __name__ == "__main__":
    unittest.main()



class CatalogoSinDescripcionTest(PestanaCapacitacionesTest):
    """Las categorías oficiales sembradas por la migración no traen descripción (NULL)."""

    def setUp(self):
        modulo = sys.modules[__name__]
        original = modulo.CATALOGO
        modulo.CATALOGO = [dict(c, descripcion=None) for c in original]
        self.addCleanup(setattr, modulo, "CATALOGO", original)
        super().setUp()

    def test_arranca_con_descripciones_nulas(self):
        self.ir_a_periodo(2026, 3)
        self.assertGreater(len(self.categorias_combo()), 0)
        self.assertGreater(self.w.combo_act_categoria.count(), 1)
