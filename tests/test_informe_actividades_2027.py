"""Metas 2027 Etapa 1 (T4): pestaña «II. Actividades» del Informe Cuatrimestral.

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

CAT_OFICIAL = "Cultural y Artística"
CAT_OFICIAL_2 = "Salud y Bienestar"
CAT_ANTIGUA = "Reuniones"
MSG_RESPONSABLE = "Por favor seleccione el responsable de la actividad (Dinamizador o Institución aliada)."
MSG_MES = "Por favor seleccione el mes de la actividad."

CATALOGO = (
    [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_ACTIVIDAD)]
    + [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True,
        "orden": 50 + i, "vigente_desde": None}
       for i, n in enumerate([CAT_ANTIGUA, "Tardes De Cine"])]
    + [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
        "orden": i, "vigente_desde": "2026-09"}
       for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "CAPACITACION", "nombre": "Informática Básica", "descripcion": "",
        "activo": True, "orden": 60, "vigente_desde": None}]
)

CATALOGO_ACT = [c for c in CATALOGO if c["tipo"] == "ACTIVIDAD"]


class AyudantesPurosTest(unittest.TestCase):
    def test_columnas_periodo_anterior_no_cambian(self):
        self.assertEqual(
            informe.columnas_actividades(False),
            [("categoria", "Categoría"), ("actividad", "Otras Actividades / Eventos"),
             ("participantes", "Total Participantes"), ("observaciones", "Observaciones"),
             ("accion", "Acción")],
        )

    def test_columnas_2027_agregan_mes_responsable_duracion_y_puntos(self):
        columnas = informe.columnas_actividades(True)
        self.assertEqual(
            [k for k, _ in columnas],
            ["mes", "categoria", "actividad", "responsable", "participantes", "horas",
             "puntos", "observaciones", "accion"])
        titulos = dict(columnas)
        self.assertEqual(titulos["horas"], "Duración (horas)")
        self.assertEqual(titulos["responsable"], "Responsable")
        self.assertEqual(titulos["puntos"], "Puntos meta")

    def test_categorias_2027_solo_oficiales(self):
        nombres = [c["nombre"] for c in informe.categorias_actividad_para_periodo(CATALOGO_ACT, True)]
        self.assertEqual(sorted(nombres), sorted(reglas.CATEGORIAS_ACTIVIDAD))

    def test_categorias_periodo_anterior_solo_antiguas(self):
        nombres = [c["nombre"] for c in informe.categorias_actividad_para_periodo(CATALOGO_ACT, False)]
        self.assertEqual(nombres, [CAT_ANTIGUA, "Tardes De Cine"])

    def test_categoria_anterior_de_actividad_usa_la_lista_de_actividades(self):
        self.assertTrue(informe.es_categoria_anterior(CAT_ANTIGUA, "ACTIVIDAD"))
        self.assertFalse(informe.es_categoria_anterior(CAT_OFICIAL, "ACTIVIDAD"))
        # «Idiomas» es oficial de capacitaciones, no de actividades
        self.assertTrue(informe.es_categoria_anterior("Idiomas", "ACTIVIDAD"))
        self.assertFalse(informe.es_categoria_anterior("Idiomas"))
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_ANTIGUA, True, "ACTIVIDAD"),
                         "Reuniones (categoría anterior)")
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_OFICIAL, True, "ACTIVIDAD"), CAT_OFICIAL)
        self.assertEqual(informe.etiqueta_categoria_tabla(CAT_ANTIGUA, False, "ACTIVIDAD"), CAT_ANTIGUA)

    def test_texto_horas_actividad(self):
        self.assertEqual(informe.texto_horas_actividad(2), "2.0")
        self.assertEqual(informe.texto_horas_actividad(1.5), "1.5")
        for faltante in (None, "", "  ", "abc"):
            self.assertEqual(informe.texto_horas_actividad(faltante), "Falta completar")

    def test_puntos_total_y_tooltip(self):
        total, tooltip = informe.puntos_meta_actividad({"horas": 2, "responsable": "Dinamizador"})
        self.assertEqual(total, 7)
        self.assertEqual(tooltip, "categoría 2 + duración 2 + responsable 3 = 7 pts")
        total, tooltip = informe.puntos_meta_actividad({"horas": 3.5, "responsable": "Institución aliada"})
        self.assertEqual((total, tooltip), (7, "categoría 2 + duración 3 + responsable 2 = 7 pts"))

    def test_puntos_registro_incompleto_se_calcula_con_cero(self):
        total, tooltip = informe.puntos_meta_actividad({"horas": 1.5, "responsable": None})
        self.assertEqual((total, tooltip), (3, "categoría 2 + duración 1 + responsable 0 = 3 pts"))
        total, tooltip = informe.puntos_meta_actividad({"horas": None, "responsable": None})
        self.assertEqual((total, tooltip), (2, "categoría 2 + duración 0 + responsable 0 = 2 pts"))

    def test_validar_responsable_obligatorio(self):
        self.assertEqual(informe.MSG_RESPONSABLE_OBLIGATORIO, MSG_RESPONSABLE)
        self.assertEqual(informe.validar_actividad_2027(None, 2), MSG_RESPONSABLE)
        self.assertEqual(informe.validar_actividad_2027("", 2), MSG_RESPONSABLE)

    def test_validar_horas_misma_regla_que_capacitaciones(self):
        self.assertEqual(informe.validar_actividad_2027("Dinamizador", 0.5), informe.MSG_HORAS_MINIMAS)
        self.assertEqual(informe.validar_actividad_2027("Dinamizador", 0), informe.MSG_HORAS_MINIMAS)
        self.assertIsNone(informe.validar_actividad_2027("Dinamizador", 1))
        self.assertIsNone(informe.validar_actividad_2027("Institución aliada", 1.5))

    def test_campos_nuevos_actividad_normaliza_sin_inventar_valores(self):
        self.assertEqual(informe.campos_nuevos_actividad({}), (None, None, None))
        self.assertEqual(
            informe.campos_nuevos_actividad(
                {"mes": "octubre", "horas": "2", "responsable": " Dinamizador "}),
            ("Octubre", 2.0, "Dinamizador"))
        self.assertEqual(informe.campos_nuevos_actividad({"mes": "", "horas": "", "responsable": ""}),
                         (None, None, None))


class PestanaActividadesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        modulo = sys.modules[__name__]
        catalogo = [dict(c) for c in modulo.CATALOGO]
        self.db = MagicMock()
        self.db.get_catalogo_categorias_local.side_effect = (
            lambda tipo=None: [dict(c) for c in catalogo if tipo is None or c["tipo"] == tipo])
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
        t = self.w.table_act
        return [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]

    def categorias_combo(self):
        c = self.w.combo_act_categoria
        return [c.itemText(i) for i in range(1, c.count())]

    def items_combo(self, combo):
        return [combo.itemText(i) for i in range(combo.count())]

    def registro(self, **extra):
        base = {"categoria": CAT_OFICIAL, "actividad": "Feria Del Libro", "participantes": 8,
                "observaciones": "", "mes": "Septiembre", "horas": 2.0, "responsable": "Dinamizador"}
        base.update(extra)
        return base

    # --- período anterior: igual que hoy ---

    def test_periodo_anterior_se_ve_como_hoy(self):
        self.ir_a_periodo(2026, 2)
        self.assertEqual(self.encabezados(), ["Categoría", "Otras Actividades / Eventos",
                                              "Total Participantes", "Observaciones", "Acción"])
        for widget in (self.w.combo_act_mes, self.w.lbl_act_mes, self.w.combo_act_responsable,
                       self.w.lbl_act_responsable, self.w.spin_act_horas, self.w.lbl_act_horas):
            self.assertTrue(widget.isHidden())
        self.assertEqual(sorted(self.categorias_combo()), sorted([CAT_ANTIGUA, "Tardes De Cine"]))
        self.assertEqual(self.w.spin_act_part.value(), 0)

    def test_periodo_anterior_render_no_marca_ni_agrega_columnas(self):
        self.ir_a_periodo(2026, 2)
        self.w.render_actividades_tabla([
            {"categoria": CAT_ANTIGUA, "actividad": "reunion del acueducto", "participantes": 12,
             "observaciones": "ok"}])
        t = self.w.table_act
        self.assertEqual(t.columnCount(), 5)
        self.assertEqual([t.item(0, c).text() for c in range(4)],
                         ["Reuniones", "Reunion Del Acueducto", "12", "Ok"])
        self.assertTrue(t.item(0, 2).textAlignment() & Qt.AlignHCenter)

    def test_periodo_anterior_conserva_campos_nuevos_sin_columna(self):
        self.ir_a_periodo(2026, 2)
        self.w.render_actividades_tabla([self.registro(categoria=CAT_ANTIGUA, mes="Junio")])
        act = self.w.obtener_actividades_de_tabla()[0]
        self.assertEqual((act["mes"], act["horas"], act["responsable"]), ("Junio", 2.0, "Dinamizador"))
        self.assertEqual(act["categoria"], CAT_ANTIGUA)

    def test_periodo_anterior_agrega_sin_campos_nuevos_ni_minimo(self):
        self.ir_a_periodo(2026, 2)
        self.w.actualizar_modo_facilitador(True)  # S10: solo el administrador edita informes anteriores a sept. 2026
        w = self.w
        w.infoplaza_id = "7"
        w.combo_act_categoria.setCurrentIndex(w.combo_act_categoria.findText(CAT_ANTIGUA))
        w.txt_act_nombre.setText("Tarde de cine")
        w.spin_act_horas.setValue(0)
        w.agregar_actividad()
        self.assertEqual(w.table_act.rowCount(), 1)
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["otras_actividades"][0]
        self.assertEqual((guardado["mes"], guardado["horas"], guardado["responsable"]), (None, None, None))
        self.assertEqual(guardado["participantes"], 0)
        self.assertEqual(w.spin_act_part.value(), 0)

    def test_periodo_anterior_editar_conserva_campos_nuevos_del_registro(self):
        self.ir_a_periodo(2026, 2)
        self.w.actualizar_modo_facilitador(True)  # S10: solo el administrador edita informes anteriores a sept. 2026
        w = self.w
        w.infoplaza_id = "7"
        w.render_actividades_tabla([self.registro(categoria=CAT_ANTIGUA, mes="Junio")])
        w._on_table_act_double_clicked(w.table_act.model().index(0, 1))
        w.txt_act_nombre.setText("Feria Editada")
        w.agregar_actividad()
        act = w.obtener_actividades_de_tabla()[0]
        self.assertEqual((act["actividad"], act["mes"], act["horas"], act["responsable"]),
                         ("Feria Editada", "Junio", 2.0, "Dinamizador"))

    # --- período 2027: formulario, categorías y columnas ---

    def test_periodo_2027_formulario_y_columnas(self):
        self.ir_a_periodo(2026, 3)
        self.assertEqual(self.encabezados(),
                         ["Mes", "Categoría", "Otras Actividades / Eventos", "Responsable",
                          "Total Participantes", "Duración (horas)", "Puntos meta",
                          "Observaciones", "Acción"])
        w = self.w
        self.assertFalse(w.combo_act_mes.isHidden())
        self.assertFalse(w.combo_act_responsable.isHidden())
        self.assertFalse(w.spin_act_horas.isHidden())
        self.assertEqual(self.items_combo(w.combo_act_mes), informe.MESES_CUATRIMESTRE[3])
        self.assertEqual(self.items_combo(w.combo_act_responsable),
                         ["Seleccione…"] + reglas.RESPONSABLE_OPCIONES)
        self.assertEqual(w.combo_act_responsable.currentIndex(), 0)
        self.assertEqual(w.spin_act_part.value(), 5)
        self.assertEqual(w.spin_act_horas.decimals(), 0)    # T10 (S12d): horas enteras, de 1 en 1
        self.assertEqual(w.spin_act_horas.singleStep(), 1)
        self.assertEqual(sorted(self.categorias_combo()), sorted(reglas.CATEGORIAS_ACTIVIDAD))

    def test_meses_del_combo_siguen_al_cuatrimestre(self):
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.items_combo(self.w.combo_act_mes), informe.MESES_CUATRIMESTRE[1])

    def test_cambiar_de_periodo_refresca_combo_columnas_y_defecto(self):
        self.ir_a_periodo(2026, 3)
        self.ir_a_periodo(2026, 2)
        self.assertEqual(self.w.table_act.columnCount(), 5)
        self.assertNotIn(CAT_OFICIAL, self.categorias_combo())
        self.assertTrue(self.w.combo_act_responsable.isHidden())
        self.assertEqual(self.w.spin_act_part.value(), 0)
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.w.table_act.columnCount(), 9)
        self.assertIn(CAT_OFICIAL, self.categorias_combo())
        self.assertEqual(self.w.spin_act_part.value(), 5)

    def test_tabla_2027_muestra_campos_puntos_centrados_y_tooltip(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_actividades_tabla([self.registro()])
        t = self.w.table_act
        self.assertEqual(t.item(0, 0).text(), "Septiembre")
        self.assertEqual(t.item(0, 1).text(), CAT_OFICIAL)  # nombre oficial intacto
        self.assertEqual(t.item(0, 3).text(), "Dinamizador")
        self.assertEqual(t.item(0, 4).text(), "8")
        self.assertEqual(t.item(0, 5).text(), "2.0")
        self.assertEqual(t.item(0, 6).text(), "7")
        self.assertEqual(t.item(0, 6).toolTip(), "categoría 2 + duración 2 + responsable 3 = 7 pts")
        for col in (4, 5, 6):
            self.assertTrue(t.item(0, col).textAlignment() & Qt.AlignHCenter, col)

    def test_registro_antiguo_se_marca_y_no_se_corrompe(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_actividades_tabla([
            {"categoria": CAT_ANTIGUA, "actividad": "Reunion", "participantes": 3, "observaciones": ""}])
        t = self.w.table_act
        self.assertEqual(t.item(0, 1).text(), "Reuniones (categoría anterior)")
        self.assertEqual(t.item(0, 1).toolTip(), informe.TOOLTIP_CATEGORIA_ANTERIOR)
        for col in (0, 3, 5):
            self.assertEqual(t.item(0, col).text(), "Falta completar", col)
            self.assertTrue(t.item(0, col).toolTip(), col)
        self.assertEqual(t.item(0, 6).text(), "2")  # 2 + 0 + 0
        act = self.w.obtener_actividades_de_tabla()[0]
        self.assertEqual(act["categoria"], CAT_ANTIGUA)
        self.assertEqual((act["mes"], act["horas"], act["responsable"]), (None, None, None))

    def test_registro_parcialmente_incompleto_calcula_con_lo_que_tiene(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_actividades_tabla([self.registro(responsable=None, horas=1.5)])
        t = self.w.table_act
        self.assertEqual(t.item(0, 3).text(), "Falta completar")
        self.assertEqual(t.item(0, 6).text(), "3")  # 2 + 1 + 0
        self.assertEqual(t.item(0, 6).toolTip(), "categoría 2 + duración 1 + responsable 0 = 3 pts")

    def test_campos_nuevos_viajan_en_la_ida_y_vuelta_de_la_tabla(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_actividades_tabla([
            self.registro(mes="Octubre", categoria=CAT_OFICIAL_2, horas=1.5,
                          responsable="Institución aliada", participantes=4, observaciones="Ok")])
        act = self.w.obtener_actividades_de_tabla()[0]
        self.assertEqual(act, {"categoria": CAT_OFICIAL_2, "actividad": "Feria Del Libro",
                               "participantes": 4, "observaciones": "Ok", "mes": "Octubre",
                               "horas": 1.5, "responsable": "Institución aliada"})

    def test_celda_de_participantes_se_sanea_por_clave_de_columna(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_actividades_tabla([self.registro()])
        t = self.w.table_act
        t.item(0, 4).setText("1a2")
        self.assertEqual(t.item(0, 4).text(), "12")
        t.item(0, 1).setText("cívica y ciudadana")  # categoría oficial: no se pasa a Mayúscula Inicial
        self.assertEqual(t.item(0, 1).text(), "cívica y ciudadana")

    # --- agregar / editar / eliminar ---

    def llenar_formulario(self, categoria, responsable_idx, horas):
        w = self.w
        w.infoplaza_id = "7"
        w.combo_act_categoria.setCurrentIndex(w.combo_act_categoria.findText(categoria))
        w.txt_act_nombre.setText("Feria de prueba")
        w.combo_act_responsable.setCurrentIndex(responsable_idx)
        w.spin_act_horas.setValue(horas)

    def test_agregar_exige_responsable(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL, 0, 2)
        self.w.agregar_actividad()
        self.assertEqual(self.w.table_act.rowCount(), 0)
        informe.QMessageBox.warning.assert_called_once()
        self.assertIn(MSG_RESPONSABLE, informe.QMessageBox.warning.call_args[0])
        self.db.save_informe_cuatrimestral_local.assert_not_called()

    def test_agregar_rechaza_menos_de_una_hora(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL, 1, 0.5)
        self.w.agregar_actividad()
        self.assertEqual(self.w.table_act.rowCount(), 0)
        self.assertIn("La duración se escribe como número, en horas, y no se acepta menos de 1 hora.",
                      informe.QMessageBox.warning.call_args[0])
        self.db.save_informe_cuatrimestral_local.assert_not_called()

    def test_agregar_guarda_mes_horas_decimales_y_responsable(self):
        self.ir_a_periodo(2026, 3)
        self.llenar_formulario(CAT_OFICIAL, 2, 1.5)
        self.w.combo_act_mes.setCurrentIndex(self.w.combo_act_mes.findText("Noviembre"))
        self.w.agregar_actividad()
        self.assertEqual(self.w.table_act.rowCount(), 1)
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["otras_actividades"][0]
        self.assertEqual(guardado["responsable"], "Institución aliada")
        self.assertEqual(guardado["horas"], 1.5)
        self.assertEqual(guardado["mes"], "Noviembre")
        self.assertEqual(guardado["categoria"], CAT_OFICIAL)
        self.assertEqual(guardado["participantes"], 5)
        self.assertEqual(self.w.combo_act_responsable.currentIndex(), 0)
        self.assertEqual(self.w.spin_act_part.value(), 5)

    def test_editar_registro_antiguo_obliga_a_completar_y_reemplaza_la_fila(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_actividades_tabla([
            {"categoria": CAT_ANTIGUA, "actividad": "Reunion", "participantes": 3, "observaciones": ""}])
        w._on_table_act_double_clicked(w.table_act.model().index(0, 1))
        self.assertEqual(w.edit_row_act_idx, 0)
        self.assertEqual(w.combo_act_categoria.currentIndex(), 0)  # la categoría vieja no está en el combo
        self.assertEqual(w.combo_act_responsable.currentIndex(), 0)
        self.assertEqual(w.combo_act_mes.currentIndex(), -1)  # sin mes: hay que elegirlo
        self.assertEqual(w.spin_act_horas.value(), 0)  # sin duración: hay que escribirla
        self.assertEqual(w.txt_act_nombre.text(), "Reunion")
        w.agregar_actividad()  # sin elegir categoría: rechaza
        self.assertEqual(w.table_act.item(0, 1).text(), "Reuniones (categoría anterior)")
        w.combo_act_categoria.setCurrentIndex(w.combo_act_categoria.findText(CAT_OFICIAL_2))
        w.agregar_actividad()  # sin mes
        self.assertIn(MSG_MES, informe.QMessageBox.warning.call_args[0])
        w.combo_act_mes.setCurrentIndex(w.combo_act_mes.findText("Octubre"))
        w.agregar_actividad()  # sin responsable
        self.assertIn(MSG_RESPONSABLE, informe.QMessageBox.warning.call_args[0])
        w.combo_act_responsable.setCurrentIndex(1)
        w.agregar_actividad()  # duración 0
        self.assertIn(informe.MSG_HORAS_MINIMAS, informe.QMessageBox.warning.call_args[0])
        self.assertEqual(w.table_act.item(0, 1).text(), "Reuniones (categoría anterior)")
        w.spin_act_horas.setValue(3)
        w.agregar_actividad()
        self.assertEqual(w.table_act.rowCount(), 1)
        self.assertIsNone(w.edit_row_act_idx)
        act = w.obtener_actividades_de_tabla()[0]
        self.assertEqual((act["categoria"], act["mes"], act["horas"], act["responsable"]),
                         (CAT_OFICIAL_2, "Octubre", 3.0, "Dinamizador"))
        self.assertEqual(w.table_act.item(0, 1).text(), CAT_OFICIAL_2)
        self.assertEqual(w.table_act.item(0, 6).text(), "8")  # 2 + 3 + 3
        self.assertEqual(w.combo_act_mes.currentText(), "Octubre")  # el mes elegido queda, como en capacitaciones

    def test_cancelar_edicion_de_registro_sin_mes_vuelve_al_primer_mes(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.render_actividades_tabla([self.registro(mes=None)])
        w._on_table_act_double_clicked(w.table_act.model().index(0, 0))
        self.assertEqual(w.combo_act_mes.currentIndex(), -1)
        w._cancelar_edicion_act()
        self.assertEqual(w.combo_act_mes.currentIndex(), 0)

    def test_editar_carga_los_valores_del_registro_completo(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.render_actividades_tabla([self.registro(mes="Diciembre", categoria=CAT_OFICIAL_2,
                                                  responsable="Institución aliada", horas=2.5)])
        w._on_table_act_double_clicked(w.table_act.model().index(0, 3))
        self.assertEqual(w.combo_act_mes.currentText(), "Diciembre")
        self.assertEqual(w.combo_act_categoria.currentText(), CAT_OFICIAL_2)
        self.assertEqual(w.combo_act_responsable.currentText(), "Institución aliada")
        self.assertEqual(w.spin_act_horas.value(), 2.5)
        w._cancelar_edicion_act()
        self.assertIsNone(w.edit_row_act_idx)
        self.assertEqual(w.combo_act_responsable.currentIndex(), 0)
        self.assertEqual(w.spin_act_part.value(), 5)

    def test_cambiar_de_periodo_cancela_la_edicion(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.render_actividades_tabla([self.registro()])
        w._on_table_act_double_clicked(w.table_act.model().index(0, 2))
        self.assertEqual(w.edit_row_act_idx, 0)
        self.ir_a_periodo(2026, 2)
        self.assertIsNone(w.edit_row_act_idx)

    def test_eliminar_conserva_los_campos_nuevos_de_las_demas_filas(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_actividades_tabla([self.registro(actividad="Uno"),
                                    self.registro(actividad="Dos", mes="Octubre", responsable="Institución aliada")])
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_actividad(0)
        restante = w.obtener_actividades_de_tabla()
        self.assertEqual(len(restante), 1)
        self.assertEqual((restante[0]["actividad"], restante[0]["mes"], restante[0]["responsable"]),
                         ("Dos", "Octubre", "Institución aliada"))
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["otras_actividades"]
        self.assertEqual(guardado[0]["horas"], 2.0)

    # --- guardado y sincronización ---

    def test_carga_desde_nube_conserva_campos_nuevos_al_guardar_y_sincronizar(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        data = {"header": {}, "servicios": [], "capacitaciones": [],
                "otras_actividades": [self.registro(mes="Octubre", horas=1.5,
                                                    responsable="Institución aliada")]}
        self.supabase.pull_informe_full.return_value = (data, None)
        w.cargar_informe_actual(force_cloud_pull=True)
        enviado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["otras_actividades"][0]
        self.assertEqual((enviado["mes"], enviado["horas"], enviado["responsable"]),
                         ("Octubre", 1.5, "Institución aliada"))
        self.assertEqual(w.table_act.item(0, 3).text(), "Institución aliada")
        w.auto_sync_guardar_local_y_cloud()
        pendiente = w._pending_sync_payload[3][0]
        self.assertEqual((pendiente["mes"], pendiente["horas"], pendiente["responsable"]),
                         ("Octubre", 1.5, "Institución aliada"))
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["otras_actividades"][0]
        self.assertEqual((guardado["mes"], guardado["horas"], guardado["responsable"]),
                         ("Octubre", 1.5, "Institución aliada"))

    def test_hilo_de_sincronizacion_recibe_los_campos_nuevos(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_actividades_tabla([self.registro()])
        w.auto_sync_guardar_local_y_cloud()
        with patch.object(informe, "InformeCuatrimestralSyncThread") as hilo:
            w._ejecutar_sincronizacion_background()
        acts = hilo.call_args.kwargs["acts"]
        self.assertEqual((acts[0]["mes"], acts[0]["horas"], acts[0]["responsable"]),
                         ("Septiembre", 2.0, "Dinamizador"))

    def test_hilo_real_envia_los_campos_nuevos_a_push_informe_full(self):
        hilo = informe.InformeCuatrimestralSyncThread(
            "7", 2026, 3, {}, [], [], [self.registro()])
        hilo.run()
        enviado = self.supabase.push_informe_full.call_args.kwargs["otras_actividades"][0]
        self.assertEqual((enviado["mes"], enviado["horas"], enviado["responsable"]),
                         ("Septiembre", 2.0, "Dinamizador"))

    # --- PDF ---

    def test_pdf_recibe_las_mismas_claves_de_siempre_en_periodo_anterior(self):
        self.ir_a_periodo(2026, 2)
        w = self.w
        w.infoplaza_id = "7"
        w.render_actividades_tabla([
            {"categoria": CAT_ANTIGUA, "actividad": "reunion", "participantes": 12, "observaciones": "ok"}])
        recibido = []
        w.pdf_requested.connect(recibido.append)
        dialogo = MagicMock()
        dialogo.exec_.return_value = informe.QDialog.Accepted
        dialogo.obtener_pcs.return_value = w.spin_pcs.value()
        with patch.object(informe, "ConfirmarPcsDialog", return_value=dialogo), \
                patch.object(w, "main_app", None):
            w.emitir_pdf()
        self.assertEqual(len(recibido), 1)
        act = recibido[0]["otras_actividades"][0]
        self.assertEqual((act["categoria"], act["actividad"], act["participantes"], act["observaciones"]),
                         (CAT_ANTIGUA, "Reunion", 12, "Ok"))
        # la plantilla del PDF solo lee «actividad» y «observaciones»
        for clave in ("mes", "horas", "responsable"):
            self.assertIsNone(act[clave])


class CatalogoSinDescripcionTest(PestanaActividadesTest):
    """Las categorías oficiales sembradas por la migración no traen descripción (NULL)."""

    def setUp(self):
        modulo = sys.modules[__name__]
        original = modulo.CATALOGO
        modulo.CATALOGO = [dict(c, descripcion=None) for c in original]
        self.addCleanup(setattr, modulo, "CATALOGO", original)
        super().setUp()

    def test_arranca_con_descripciones_nulas(self):
        self.ir_a_periodo(2026, 3)
        self.assertEqual(len(self.categorias_combo()), len(reglas.CATEGORIAS_ACTIVIDAD))
        self.assertGreater(self.w.combo_cap_categoria.count(), 1)


if __name__ == "__main__":
    unittest.main()
