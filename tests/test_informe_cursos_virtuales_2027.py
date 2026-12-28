"""Metas 2027 Etapa 1 (T5): pestaña «Cursos Virtuales» del Informe Cuatrimestral.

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

CAT_TEC = reglas.CATEGORIAS_CAPACITACION[0]
CAT_OTRA = reglas.CATEGORIAS_CAPACITACION[5]
CAT_ANTIGUA = "Informática Básica"
MSG_PARTICIPANTE = "Por favor seleccione quién completó el curso (Usuario de la Infoplaza o Dinamizador)."
MSG_HORAS = "La duración se escribe como número, en horas, y no se acepta menos de 1 hora."
TITULO_TAB = "Cursos Virtuales"

CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "CAPACITACION", "nombre": CAT_ANTIGUA, "descripcion": "",
        "activo": True, "orden": 60, "vigente_desde": None}]
)


class AyudantesPurosTest(unittest.TestCase):
    def test_columnas(self):
        self.assertEqual([t for _, t in informe.columnas_cursos_virtuales()],
                         ["Mes", "Categoría", "Curso", "Plataforma", "Participante",
                          "Horas", "Puntos meta", "Acción"])

    def test_puntos_total_y_tooltip(self):
        total, tip = informe.puntos_meta_curso_virtual(
            {"categoria": CAT_TEC, "horas": 12, "participante": "Dinamizador"})
        self.assertEqual(total, 6)
        self.assertEqual(tip, "categoría 2 + duración 2 + participante 2 = 6 pts")
        total, tip = informe.puntos_meta_curso_virtual(
            {"categoria": CAT_OTRA, "horas": 60, "participante": "Usuario de la Infoplaza"})
        self.assertEqual(total, 5)
        self.assertEqual(tip, "categoría 1 + duración 3 + participante 1 = 5 pts")

    def test_validar(self):
        ok = dict(mes="Septiembre", categoria=CAT_TEC, curso="Excel", plataforma="PruébaT",
                  horas=1, participante="Dinamizador")
        self.assertIsNone(informe.validar_curso_virtual(**ok))
        casos = [
            ("mes", None, informe.MSG_CV_MES),
            ("categoria", None, informe.MSG_CV_CATEGORIA),
            ("categoria", CAT_ANTIGUA, informe.MSG_CV_CATEGORIA),
            ("curso", "  ", informe.MSG_CV_CURSO),
            ("plataforma", None, informe.MSG_CV_PLATAFORMA),
            ("horas", 0.5, MSG_HORAS),
            ("participante", None, MSG_PARTICIPANTE),
        ]
        for campo, valor, msg in casos:
            with self.subTest(campo=campo, valor=valor):
                self.assertEqual(informe.validar_curso_virtual(**{**ok, campo: valor}), msg)


class PestanaCursosVirtualesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        catalogo = [dict(c) for c in CATALOGO]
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

    def tab_visible(self):
        idx = self.w.tabs.indexOf(self.w.tab_cursos_virtuales)
        return idx, self.w.tabs.isTabVisible(idx)

    def items(self, combo):
        return [combo.itemText(i) for i in range(combo.count())]

    def registro(self, **extra):
        base = {"mes": "Octubre", "categoria": CAT_TEC, "curso": "Excel Intermedio",
                "plataforma": "PruébaT", "horas": 12.0, "participante": "Dinamizador",
                "observaciones": ""}
        base.update(extra)
        return base

    def llenar(self, participante_idx=2, horas=12, plataforma="PruébaT"):
        w = self.w
        w.infoplaza_id = "7"
        w.combo_cv_mes.setCurrentIndex(w.combo_cv_mes.findText("Octubre"))
        w.combo_cv_categoria.setCurrentIndex(w.combo_cv_categoria.findText(CAT_TEC))
        w.txt_cv_curso.setText("excel intermedio")
        w.combo_cv_plataforma.setCurrentIndex(w.combo_cv_plataforma.findText(plataforma))
        w.spin_cv_horas.setValue(horas)
        w.combo_cv_participante.setCurrentIndex(participante_idx)

    # --- pestaña según período ---

    def test_tab_va_despues_de_actividades_y_se_oculta_antes_de_septiembre_2026(self):
        self.ir_a_periodo(2026, 2)
        idx, visible = self.tab_visible()
        self.assertEqual(idx, self.w.tabs.indexOf(self.w.tab_actividades) + 1)
        self.assertEqual(self.w.tabs.tabText(idx), TITULO_TAB)
        self.assertFalse(visible)
        self.ir_a_periodo(2026, 3)
        self.assertTrue(self.tab_visible()[1])
        self.ir_a_periodo(2027, 1)
        self.assertTrue(self.tab_visible()[1])

    def test_tooltips_de_pestanas_siguen_a_su_pestana(self):
        t = self.w.tabs
        self.assertEqual(t.tabToolTip(t.indexOf(self.w.tab_servicios)), "III. Servicios Brindados")
        self.assertEqual(t.tabToolTip(t.indexOf(self.w.tab_firmas)), "V. Firma y Observaciones")

    def test_formulario_ofrece_opciones_oficiales(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        self.assertEqual(self.items(w.combo_cv_mes), ["Septiembre", "Octubre", "Noviembre", "Diciembre"])
        self.assertEqual(self.items(w.combo_cv_categoria)[1:], reglas.CATEGORIAS_CAPACITACION)
        self.assertEqual(self.items(w.combo_cv_plataforma)[1:], reglas.PLATAFORMAS_VIRTUALES)
        self.assertEqual(self.items(w.combo_cv_participante)[1:], reglas.PARTICIPANTE_VIRTUAL_OPCIONES)
        self.assertEqual(w.spin_cv_horas.value(), 1)
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.items(w.combo_cv_mes), ["Enero", "Febrero", "Marzo", "Abril"])

    # --- tabla ---

    def test_tabla_muestra_puntos_centrados_y_tooltip(self):
        self.ir_a_periodo(2026, 3)
        t = self.w.table_cv
        self.w.render_cursos_virtuales_tabla([self.registro()])
        textos = [t.item(0, c).text() for c in range(7)]
        self.assertEqual(textos, ["Octubre", CAT_TEC, "Excel Intermedio", "PruébaT",
                                  "Dinamizador", "12.0", "6"])
        for c in (5, 6):
            self.assertEqual(int(t.item(0, c).textAlignment()) & int(Qt.AlignHCenter), int(Qt.AlignHCenter))
        self.assertEqual(t.item(0, 6).toolTip(), "categoría 2 + duración 2 + participante 2 = 6 pts")
        self.assertIsNotNone(t.cellWidget(0, 7))

    def test_ida_y_vuelta_de_la_tabla_conserva_los_datos(self):
        self.ir_a_periodo(2026, 3)
        reg = self.registro(observaciones="Con Certificado")
        self.w.render_cursos_virtuales_tabla([reg])
        self.assertEqual(self.w.obtener_cursos_virtuales_de_tabla(), [reg])

    # --- agregar / validar ---

    def test_agregar_exige_participante_y_no_guarda(self):
        self.ir_a_periodo(2026, 3)
        self.llenar(participante_idx=0)
        self.w.agregar_curso_virtual()
        self.assertEqual(self.w.table_cv.rowCount(), 0)
        self.assertIn(MSG_PARTICIPANTE, informe.QMessageBox.warning.call_args[0])
        self.db.save_informe_cuatrimestral_local.assert_not_called()

    def test_agregar_rechaza_menos_de_una_hora(self):
        self.ir_a_periodo(2026, 3)
        self.llenar(horas=0.5)
        self.w.agregar_curso_virtual()
        self.assertEqual(self.w.table_cv.rowCount(), 0)
        self.assertIn(MSG_HORAS, informe.QMessageBox.warning.call_args[0])
        self.db.save_informe_cuatrimestral_local.assert_not_called()

    def test_agregar_guarda_local_y_nube_y_restablece_formulario(self):
        self.ir_a_periodo(2026, 3)
        self.llenar(participante_idx=1, horas=60)
        self.w.agregar_curso_virtual()
        self.assertEqual(self.w.table_cv.rowCount(), 1)
        esperado = [self.registro(curso="Excel Intermedio", horas=60.0,
                                  participante="Usuario de la Infoplaza")]
        kwargs = self.db.save_informe_cuatrimestral_local.call_args.kwargs
        self.assertEqual(kwargs["cursos_virtuales"], esperado)
        self.assertEqual(self.w.table_cv.item(0, 6).text(), "6")
        self.assertEqual(self.w.combo_cv_participante.currentIndex(), 0)
        self.assertEqual(self.w.txt_cv_curso.text(), "")
        self.assertEqual(self.w._pending_sync_payload[4], esperado)
        hilo = informe.InformeCuatrimestralSyncThread("7", 2026, 3, {}, [], [], [], cvs=esperado)
        hilo.run()
        self.assertEqual(self.supabase.push_informe_full.call_args.kwargs["cursos_virtuales"], esperado)

    def test_periodo_anterior_no_toca_cursos_virtuales(self):
        self.ir_a_periodo(2026, 2)
        self.w.actualizar_modo_facilitador(True)  # S10: solo el administrador edita informes anteriores a sept. 2026
        self.w.infoplaza_id = "7"
        self.w.auto_sync_guardar_local_y_cloud()
        self.assertIsNone(self.db.save_informe_cuatrimestral_local.call_args.kwargs["cursos_virtuales"])
        self.assertIsNone(self.w._pending_sync_payload[4])
        hilo = informe.InformeCuatrimestralSyncThread("7", 2026, 2, {}, [], [], [])
        hilo.run()
        self.assertIsNone(self.supabase.push_informe_full.call_args.kwargs["cursos_virtuales"])

    # --- editar / eliminar ---

    def test_editar_reemplaza_la_fila(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_cursos_virtuales_tabla([self.registro(), self.registro(curso="Word")])
        w._on_table_cv_double_clicked(w.table_cv.model().index(1, 2))
        self.assertEqual(w.edit_row_cv_idx, 1)
        self.assertEqual(w.txt_cv_curso.text(), "Word")
        self.assertEqual(w.combo_cv_participante.currentText(), "Dinamizador")
        w.spin_cv_horas.setValue(3)
        w.agregar_curso_virtual()
        self.assertIsNone(w.edit_row_cv_idx)
        self.assertEqual(w.table_cv.rowCount(), 2)
        self.assertEqual(w.table_cv.item(1, 5).text(), "3.0")
        self.assertEqual(w.table_cv.item(0, 2).text(), "Excel Intermedio")

    def test_eliminar_pide_confirmacion_y_guarda(self):
        self.ir_a_periodo(2026, 3)
        w = self.w
        w.infoplaza_id = "7"
        w.render_cursos_virtuales_tabla([self.registro(), self.registro(curso="Word")])
        with patch.object(w, "_confirmar_eliminacion", return_value=True) as confirmar:
            w.eliminar_curso_virtual(0)
        confirmar.assert_called_once()
        self.assertEqual([r["curso"] for r in w.obtener_cursos_virtuales_de_tabla()], ["Word"])
        self.assertEqual(len(self.db.save_informe_cuatrimestral_local.call_args.kwargs["cursos_virtuales"]), 1)

    # --- carga ---

    def test_cambiar_de_periodo_limpia_la_tabla(self):
        self.ir_a_periodo(2026, 3)
        self.w.render_cursos_virtuales_tabla([self.registro()])
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.w.table_cv.rowCount(), 0)

    def test_carga_local_muestra_los_cursos(self):
        self.ir_a_periodo(2026, 3)
        self.w.infoplaza_id = "7"
        self.db.get_informe_cuatrimestral_local.return_value = {"cursos_virtuales": [self.registro()]}
        self.w.cargar_informe_actual(force_cloud_pull=False)
        self.assertEqual(self.w.table_cv.rowCount(), 1)

    def test_descarga_de_nube_guarda_los_cursos_en_local(self):
        self.ir_a_periodo(2026, 3)
        self.w.infoplaza_id = "7"
        self.supabase.pull_informe_full.return_value = (
            {"header": {}, "capacitaciones": [], "servicios": [], "otras_actividades": [],
             "cursos_virtuales": [self.registro()]}, None)
        self.w.cargar_informe_actual(force_cloud_pull=True)
        self.assertEqual(self.db.save_informe_cuatrimestral_local.call_args.kwargs["cursos_virtuales"],
                         [self.registro()])
        self.assertEqual(self.w.table_cv.rowCount(), 1)


if __name__ == "__main__":
    unittest.main()
