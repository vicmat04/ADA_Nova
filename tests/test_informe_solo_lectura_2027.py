"""Metas 2027 Etapa 1 (T8, S10): informes anteriores a septiembre 2026, solo lectura para no administradores.

Sin red ni base real: `db` / `supabase_manager` del módulo son mocks y el hilo de
sincronización se reemplaza, así que ninguna prueba puede escribir en Supabase.
El administrador es el Modo Guerrero/Facilitador (`actualizar_modo_facilitador`).
"""
from datetime import date
import builtins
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
from PyQt5.QtWidgets import QAbstractItemView, QApplication, QCheckBox  # noqa: E402

import metas2027_reglas as reglas  # noqa: E402

AVISO = "Informe cerrado: los informes anteriores a septiembre 2026 son de solo lectura."
CAT_ANTIGUA = "Informática Básica"
CAT_OFICIAL = reglas.CATEGORIAS_CAPACITACION[0]
CAT_ACT_ANTIGUA = "Reunión Comunitaria"
CAT_ACT_OFICIAL = reglas.CATEGORIAS_ACTIVIDAD[0]

CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "CAPACITACION", "nombre": CAT_ANTIGUA, "descripcion": "", "activo": True,
        "orden": 60, "vigente_desde": None}]
    + [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True,
        "orden": i, "vigente_desde": "2026-09"}
       for i, n in enumerate(reglas.CATEGORIAS_ACTIVIDAD)]
    + [{"tipo": "ACTIVIDAD", "nombre": CAT_ACT_ANTIGUA, "descripcion": "", "activo": True,
        "orden": 60, "vigente_desde": None}]
)


class SoloLecturaTest(unittest.TestCase):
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
        self.hilo = MagicMock()
        patches = [
            patch.object(informe, "db", self.db),
            patch.object(informe, "supabase_manager", self.supabase),
            patch.object(informe, "InformeCuatrimestralSyncThread", self.hilo),
            patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 1)),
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
        self.w.infoplaza_id = "7"

    # --- ayudantes ---

    def ir_a_periodo(self, anio, cuat):
        self.w.spin_anio.setValue(anio)
        self.w.combo_cuat.setCurrentIndex(cuat - 1)
        self.assertEqual((self.w.current_anio, self.w.current_cuatrimestre), (anio, cuat))
        self.w.infoplaza_id = "7"

    def formularios(self):
        w = self.w
        return {"cap": w.form_box_cap, "act": w.form_box_act, "cv": w.form_box_cv,
                "srv": w.btn_add_srv, "firmas": w.group_firmas, "obs": w.group_obs}

    def assert_bloqueado(self, bloqueado):
        for nombre, widget in self.formularios().items():
            self.assertEqual(widget.isEnabled(), not bloqueado, nombre)
        self.assertEqual(self.w.lbl_solo_lectura.isHidden(), not bloqueado)
        if bloqueado:
            self.assertEqual(self.w.lbl_solo_lectura.text(), AVISO)

    def render_registros(self):
        w = self.w
        w.render_capacitaciones_tabla([
            {"mes": "Mayo", "categoria": CAT_ANTIGUA, "tema": "Word", "participantes": 3,
             "horas": 2.0, "observaciones": "", "imparte": None}])
        w.render_actividades_tabla([
            {"mes": "Mayo", "categoria": CAT_ACT_ANTIGUA, "nombre": "Reunión", "participantes": 3,
             "horas": 1.0, "observaciones": "", "responsable": None}])
        w.render_servicios_tabla([
            {"servicio_nombre": "Internet", "ofrecido": True, "es_personalizado": False, "observaciones": ""},
            {"servicio_nombre": "Servicio propio", "ofrecido": True, "es_personalizado": True,
             "observaciones": ""}])

    def botones_accion(self, tabla, columna):
        celda = tabla.cellWidget(0, columna)
        return celda.findChildren(informe.QPushButton)

    def llenar_cap(self, categoria=CAT_ANTIGUA):
        w = self.w
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(categoria))
        w.combo_cap_tema.setText("Taller de prueba")
        w.spin_cap_horas.setValue(2)

    def assert_nada_guardado(self):
        self.db.save_informe_cuatrimestral_local.assert_not_called()
        self.hilo.assert_not_called()
        self.supabase.push_informe_full.assert_not_called()

    # --- no administrador, antes de septiembre 2026: bloqueado ---

    def test_no_admin_c2_2026_bloquea_formularios_y_muestra_aviso(self):
        self.ir_a_periodo(2026, 2)
        self.assert_bloqueado(True)

    def test_todo_periodo_anterior_a_septiembre_2026_queda_bloqueado(self):
        for periodo in [(2026, 1), (2026, 2), (2025, 3)]:
            self.ir_a_periodo(*periodo)
            self.assert_bloqueado(True)

    def test_no_admin_c2_deshabilita_acciones_de_las_tablas(self):
        self.ir_a_periodo(2026, 2)
        self.render_registros()
        w = self.w
        for tabla, col in [(w.table_cap, w._col_cap("accion")), (w.table_act, w._col_act("accion")),
                           (w.table_srv, 4)]:
            botones = self.botones_accion(tabla, col)
            self.assertTrue(botones)
            for b in botones:
                self.assertFalse(b.isEnabled())
        chk = w.table_srv.cellWidget(0, 0).findChild(QCheckBox)
        self.assertFalse(chk.isEnabled())
        self.assertEqual(w.table_srv.editTriggers(), QAbstractItemView.NoEditTriggers)

    def test_no_admin_c2_no_agrega_ni_guarda(self):
        self.ir_a_periodo(2026, 2)
        self.llenar_cap()
        self.w.agregar_capacitacion()
        self.assertEqual(self.w.table_cap.rowCount(), 0)
        self.assert_nada_guardado()

    def test_no_admin_c2_no_edita_con_doble_clic(self):
        self.ir_a_periodo(2026, 2)
        self.render_registros()
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        w._on_table_act_double_clicked(w.table_act.model().index(0, 0))
        self.assertIsNone(w.edit_row_cap_idx)
        self.assertIsNone(w.edit_row_act_idx)
        self.assertEqual(w.combo_cap_tema.text(), "")
        self.assertEqual(w.txt_act_nombre.text(), "")
        self.assertFalse(w.btn_cancelar_edit_cap.isVisibleTo(w))

    def test_no_admin_c2_no_elimina(self):
        self.ir_a_periodo(2026, 2)
        self.render_registros()
        w = self.w
        filas_srv = w.table_srv.rowCount()
        propio = next(r for r in range(filas_srv) if w.table_srv.item(r, 1).text().lower() == "servicio propio")
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_capacitacion(0)
            w.eliminar_actividad(0)
            w.eliminar_servicio(propio)
        self.assertEqual(w.table_cap.rowCount(), 1)
        self.assertEqual(w.table_act.rowCount(), 1)
        self.assertEqual(w.table_srv.rowCount(), filas_srv)
        self.assert_nada_guardado()

    def test_punto_de_guardado_rechaza_aunque_el_boton_siga_habilitado(self):
        """Un botón «Actualizar Información» habilitado por error no puede escribir."""
        self.ir_a_periodo(2026, 2)
        self.w.btn_actualizar_firmas_obs.setEnabled(True)
        self.w.group_firmas.setEnabled(True)
        self.w.txt_obs_generales.setPlainText("cambio")
        self.w.actualizar_informacion_firmas()
        self.w.auto_sync_guardar_local_y_cloud(silent=False)
        self.w._ejecutar_sincronizacion_background()
        self.assert_nada_guardado()

    def test_cambio_de_computadoras_no_guarda_en_periodo_cerrado(self):
        self.ir_a_periodo(2026, 2)
        self.w.spin_pcs.setValue(self.w.spin_pcs.value() + 1)
        self.assert_nada_guardado()

    # --- PDF y navegación siguen disponibles ---

    def test_no_admin_c2_sigue_generando_el_pdf(self):
        self.ir_a_periodo(2026, 2)
        w = self.w
        self.assertTrue(w.btn_pdf.isEnabled())
        emitidos = []
        w.pdf_requested.connect(emitidos.append)
        dlg = MagicMock()
        dlg.exec_.return_value = informe.QDialog.Accepted
        dlg.obtener_pcs.return_value = w.spin_pcs.value()
        with patch.object(informe, "ConfirmarPcsDialog", return_value=dlg):
            w.emitir_pdf()
        self.assertEqual(len(emitidos), 1)
        self.assertEqual((emitidos[0]["anio"], emitidos[0]["cuatrimestre"]), (2026, 2))
        self.assert_nada_guardado()

    def test_no_admin_c2_puede_navegar_las_pestanas_y_el_periodo(self):
        self.ir_a_periodo(2026, 2)
        w = self.w
        self.assertTrue(w.tabs.isEnabled())
        for selector in (w.spin_anio, w.combo_cuat):
            self.assertTrue(selector.isEnabled())
        for i in range(w.tabs.count()):
            self.assertTrue(w.tabs.isTabEnabled(i))

    # --- administrador: edita como siempre ---

    def test_admin_c2_edita_como_antes(self):
        self.w.actualizar_modo_facilitador(True)
        self.ir_a_periodo(2026, 2)
        self.assert_bloqueado(False)
        self.llenar_cap()
        self.w.agregar_capacitacion()
        self.assertEqual(self.w.table_cap.rowCount(), 1)
        self.db.save_informe_cuatrimestral_local.assert_called_once()
        self.w._ejecutar_sincronizacion_background()
        self.hilo.assert_called_once()

    def test_admin_c2_doble_clic_y_eliminar_funcionan(self):
        self.w.actualizar_modo_facilitador(True)
        self.ir_a_periodo(2026, 2)
        self.render_registros()
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.assertEqual(w.edit_row_cap_idx, 0)
        self.assertEqual(w.combo_cap_tema.text(), "Word")
        for b in self.botones_accion(w.table_cap, w._col_cap("accion")):
            self.assertTrue(b.isEnabled())
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_actividad(0)
        self.assertEqual(w.table_act.rowCount(), 0)

    # --- septiembre 2026 en adelante: editable (S8) ---

    def test_no_admin_c3_2026_y_2027_son_editables(self):
        for periodo in [(2026, 3), (2027, 1)]:
            self.ir_a_periodo(*periodo)
            self.assert_bloqueado(False)

    def test_no_admin_c3_2026_agrega_edita_y_guarda(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_OFICIAL))
        w.combo_cap_tema.setText("Taller")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.spin_cap_horas.setValue(2)
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 1)
        for b in self.botones_accion(w.table_cap, w._col_cap("accion")):
            self.assertTrue(b.isEnabled())
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.assertEqual(w.edit_row_cap_idx, 0)
        self.db.save_informe_cuatrimestral_local.assert_called_once()
        w._ejecutar_sincronizacion_background()
        self.hilo.assert_called_once()

    # --- cambios de período y de rol ---

    def test_pasar_de_c2_a_c3_restaura_la_edicion_y_viceversa(self):
        self.ir_a_periodo(2026, 2)
        self.assert_bloqueado(True)
        self.ir_a_periodo(2026, 3)
        self.assert_bloqueado(False)
        self.w.render_cursos_virtuales_tabla([
            {"mes": "Octubre", "categoria": CAT_OFICIAL, "curso": "Excel", "plataforma": "PruébaT",
             "horas": 2.0, "participante": "Dinamizador"}])
        for b in self.botones_accion(self.w.table_cv, self.w._cv_cols["accion"]):
            self.assertTrue(b.isEnabled())
        self.ir_a_periodo(2026, 2)
        self.assert_bloqueado(True)
        self.render_registros()
        self.ir_a_periodo(2026, 3)
        self.w.render_servicios_tabla([
            {"servicio_nombre": "Internet", "ofrecido": True, "es_personalizado": False,
             "observaciones": ""}])
        self.assertTrue(self.w.table_srv.cellWidget(0, 0).findChild(QCheckBox).isEnabled())
        self.assertNotEqual(self.w.table_srv.editTriggers(), QAbstractItemView.NoEditTriggers)

    def test_cambiar_el_rol_actualiza_el_bloqueo_sin_cambiar_de_periodo(self):
        self.ir_a_periodo(2026, 2)
        self.assert_bloqueado(True)
        self.w.actualizar_modo_facilitador(True)
        self.assert_bloqueado(False)
        self.w.actualizar_modo_facilitador(False)
        self.assert_bloqueado(True)

    def test_al_perder_el_rol_se_cancela_la_edicion_en_curso(self):
        self.w.actualizar_modo_facilitador(True)
        self.ir_a_periodo(2026, 2)
        self.render_registros()
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.assertEqual(w.edit_row_cap_idx, 0)
        w.actualizar_modo_facilitador(False)
        self.assertIsNone(w.edit_row_cap_idx)

    def test_modo_inicial_toma_el_de_la_aplicacion_principal(self):
        class Principal:
            modo_guerrero_activo = True
        w = informe.InformeCuatrimestralWidget(main_app=Principal())
        self.addCleanup(w.deleteLater)
        w.spin_anio.setRange(2020, 2035)
        w.combo_cuat.setCurrentIndex(1)
        self.assertTrue(w.form_box_cap.isEnabled())
        self.assertTrue(w.lbl_solo_lectura.isHidden())

    # --- sincronización pendiente: sube al período donde se editó ---

    def destino_subido(self):
        kwargs = self.hilo.call_args.kwargs
        return kwargs["infoplaza_id"], kwargs["anio"], kwargs["cuatrimestre"]

    def test_admin_que_pierde_el_rol_igual_sube_su_edicion(self):
        w = self.w
        w.actualizar_modo_facilitador(True)
        self.ir_a_periodo(2026, 2)
        self.llenar_cap()
        w.agregar_capacitacion()
        w.actualizar_modo_facilitador(False)
        w._ejecutar_sincronizacion_background()
        self.hilo.assert_called_once()
        self.assertEqual(self.destino_subido(), ("7", 2026, 2))

    def test_edicion_pendiente_se_sube_a_su_periodo_al_cambiar_de_periodo(self):
        w = self.w
        self.ir_a_periodo(2026, 3)
        self.llenar_cap(CAT_OFICIAL)
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.hilo.assert_not_called()
        self.ir_a_periodo(2026, 2)
        self.hilo.assert_called_once()
        self.assertEqual(self.destino_subido(), ("7", 2026, 3))
        w._ejecutar_sincronizacion_background()
        self.hilo.assert_called_once()

    # --- más puntos de entrada en período cerrado ---

    def test_senales_programaticas_no_guardan_en_c2(self):
        self.ir_a_periodo(2026, 2)
        w = self.w
        self.render_registros()
        w.table_srv.item(0, 2).setText("x")
        chk = w.table_srv.cellWidget(0, 0).findChild(QCheckBox)
        chk.setChecked(not chk.isChecked())
        w.table_cap.item(0, w._col_cap("participantes")).setText("99")
        w.debounce_sync_timer.timeout.emit()
        self.assert_nada_guardado()

    def test_todos_los_puntos_de_entrada_rechazan_en_c2(self):
        self.ir_a_periodo(2026, 2)
        w = self.w
        self.render_registros()
        with patch.object(informe, "NuevoServicioDialog") as dialogo:
            w.agregar_servicio_personalizado()
            w.agregar_actividad()
            w.agregar_curso_virtual()
            w._on_table_srv_double_clicked(w.table_srv.model().index(0, 2))
            self.assertEqual(dialogo.call_count, 0)
        self.assertEqual(w.table_act.rowCount(), 1)
        self.assert_nada_guardado()

    def test_indice_de_edicion_no_sobrevive_al_cambio_de_periodo(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.render_capacitaciones_tabla([
            {"mes": "Octubre", "categoria": CAT_OFICIAL, "tema": "A", "participantes": 3,
             "horas": 2.0, "observaciones": "", "imparte": "Dinamizador"}])
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.ir_a_periodo(2026, 2)
        self.ir_a_periodo(2026, 3)
        self.assertIsNone(w.edit_row_cap_idx)

    def test_descarga_de_nube_en_c2_no_sube_nada(self):
        self.ir_a_periodo(2026, 2)
        self.supabase.pull_informe_full.return_value = (
            {"header": {"cant_computadoras": 7}, "capacitaciones": [], "servicios": [],
             "otras_actividades": []}, None)
        self.w.cargar_informe_actual(force_cloud_pull=True)
        self.hilo.assert_not_called()
        self.supabase.push_informe_full.assert_not_called()
        self.assert_bloqueado(True)


if __name__ == "__main__":
    unittest.main()
