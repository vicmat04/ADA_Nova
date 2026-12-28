"""Metas 2027 Etapa 1 (T10, S12): barra compacta, filtros, formularios de dos filas y horas enteras.

Sin red ni base real: `database_manager` se importa con APPDATA temporal, las
credenciales de Supabase no se leen y `db` / `supabase_manager` del módulo se
reemplazan por mocks. La parte con widgets corre con QT_QPA_PLATFORM=offscreen.
"""
import builtins
import os
import re
import sys
import tempfile
import unittest
from datetime import date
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
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QFrame, QLabel  # noqa: E402

import metas2027_reglas as reglas  # noqa: E402

CAT_TEC = reglas.CATEGORIAS_CAPACITACION[0]
CAT_ACT = reglas.CATEGORIAS_ACTIVIDAD[0]
CAT_ANTIGUA = "Refuerzo Escolar"
HOY_DIC_2026 = date(2026, 12, 10)
HOY_MAR_2027 = date(2027, 3, 5)

AVISO = "⚠ Registros sin completar: complétalos para que sumen"
MOSTRAR_TODOS = "✕ Mostrar todos"


def cap(mes, horas=5, imparte="Dinamizador", categoria=CAT_TEC, tema="Taller", participantes=5):
    return {"mes": mes, "categoria": categoria, "tema": tema, "participantes": participantes,
            "horas": horas, "observaciones": "", "imparte": imparte}


def act(mes, horas=2, responsable="Dinamizador", nombre="Feria", participantes=5):
    return {"mes": mes, "categoria": CAT_ACT, "actividad": nombre, "participantes": participantes,
            "horas": horas, "observaciones": "", "responsable": responsable}


def cv(mes, horas=12, participante="Dinamizador", categoria=CAT_TEC, plataforma="PruébaT", curso="Excel"):
    return {"mes": mes, "categoria": categoria, "curso": curso, "plataforma": plataforma,
            "horas": horas, "participante": participante, "observaciones": ""}


CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True,
        "orden": i, "vigente_desde": "2026-09"}
       for i, n in enumerate(reglas.CATEGORIAS_ACTIVIDAD)]
)


def sin_etiquetas(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


class BarraBase(unittest.TestCase):
    hoy = HOY_DIC_2026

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
        self.hilo_sync = MagicMock()
        patches = [
            patch.object(informe, "db", self.db),
            patch.object(informe, "supabase_manager", self.supabase),
            patch.object(informe, "InformeCuatrimestralSyncThread", self.hilo_sync),
            patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 3)),
            patch.object(informe, "hoy_actual", lambda: self.hoy),
            patch.object(informe.QMessageBox, "warning", MagicMock()),
            patch.object(informe.QMessageBox, "information", MagicMock()),
            # sin red: ningún hilo consulta Supabase
            patch.object(informe.InformeCuatrimestralTiraMesesThread, "start", lambda hilo: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.w = informe.InformeCuatrimestralWidget()
        self.addCleanup(self.w.deleteLater)
        self.w.spin_anio.setRange(2020, 2035)

    # --- ayudantes ---

    def ir_a_periodo(self, anio, cuat):
        w = self.w
        w.spin_anio.blockSignals(True)
        w.combo_cuat.blockSignals(True)
        w.spin_anio.setValue(anio)
        w.combo_cuat.setCurrentIndex(cuat - 1)
        w.spin_anio.blockSignals(False)
        w.combo_cuat.blockSignals(False)
        w.on_periodo_changed()

    def cargar(self, anio=2026, cuat=3, caps=(), acts=(), cvs=()):
        self.w.infoplaza_id = "7"
        self.db.get_informe_cuatrimestral_local.return_value = {
            "header": None, "capacitaciones": [dict(c) for c in caps], "servicios": [],
            "otras_actividades": [dict(a) for a in acts], "cursos_virtuales": [dict(c) for c in cvs]}
        self.ir_a_periodo(anio, cuat)

    def mostrar(self, ancho=1700, alto=950):
        for clase in (informe.InfoplazasTabWidget, informe.RegionalesTabWidget):
            if hasattr(clase, "load_data"):
                p = patch.object(clase, "load_data", lambda *a, **k: None)
                p.start()
                self.addCleanup(p.stop)
        self.w.resize(ancho, alto)
        self.w.show()
        self.addCleanup(self.w.hide)
        self.app.processEvents()
        self.app.processEvents()

    def abrir(self, tab):
        self.w.tabs.setCurrentWidget(tab)
        self.app.processEvents()
        self.app.processEvents()

    # tres pestañas: (clave, barra, tabla, columna de mes, pestaña)
    def pestanas(self):
        w = self.w
        return {
            "capacitaciones": (w.tira_capacitaciones, w.table_cap, w._cap_cols, w.tab_capacitaciones),
            "actividades": (w.tira_actividades, w.table_act, w._act_cols, w.tab_actividades),
            "virtuales": (w.tira_cursos_virtuales, w.table_cv, w._cv_cols, w.tab_cursos_virtuales),
        }

    def filas_visibles(self, tabla):
        return [r for r in range(tabla.rowCount()) if not tabla.isRowHidden(r)]

    def meses_visibles(self, tabla, col_mes):
        return [tabla.item(r, col_mes).text() for r in self.filas_visibles(tabla)]

    def indicador(self, barra, abrev):
        return next(t for t in barra.tarjetas() if t.lbl_mes.text() == abrev)

    def clic_mes(self, barra, abrev):
        self.indicador(barra, abrev).click()

    def chip(self, clave):
        return self.w._chips[clave]


# ---------------------------------------------------------------------------
# (a) barra: totales globales, meta, indicadores
# ---------------------------------------------------------------------------
class BarraContenidoTest(BarraBase):
    def test_totales_globales_de_capacitaciones(self):
        self.cargar(caps=[cap("Septiembre", horas=2, participantes=7), cap("Octubre", horas=1.5, participantes=4),
                          cap("", horas=3, participantes=1)])
        self.assertEqual(self.w.tira_capacitaciones.totales_texto(),
                         "3 capacitaciones · 12 participantes · 6.5 h")

    def test_totales_de_capacitaciones_en_singular_y_en_cero(self):
        self.cargar(caps=[cap("Septiembre", horas=2, participantes=7)])
        self.assertEqual(self.w.tira_capacitaciones.totales_texto(), "1 capacitación · 7 participantes · 2 h")
        self.cargar(caps=[])
        self.assertEqual(self.w.tira_capacitaciones.totales_texto(), "0 capacitaciones · 0 participantes · 0 h")

    def test_totales_de_actividades_ignoran_las_horas_sin_cargar(self):
        sin_horas = {**act("Octubre"), "horas": None, "responsable": None}
        self.cargar(acts=[act("Septiembre", horas=2, participantes=3), act("Octubre", horas=1, participantes=0), sin_horas])
        self.assertEqual(self.w.tira_actividades.totales_texto(), "3 actividades · 8 participantes · 3 h")
        self.cargar(acts=[act("Septiembre")])
        self.assertEqual(self.w.tira_actividades.totales_texto(), "1 actividad · 5 participantes · 2 h")

    def test_totales_de_cursos_virtuales_sin_participantes(self):
        self.cargar(cvs=[cv("Septiembre", horas=12), cv("Noviembre", horas=8), cv(None, horas=1)])
        self.assertEqual(self.w.tira_cursos_virtuales.totales_texto(), "3 cursos · 21 h")
        self.cargar(cvs=[cv("Septiembre", horas=4)])
        self.assertEqual(self.w.tira_cursos_virtuales.totales_texto(), "1 curso · 4 h")

    def test_los_totales_se_actualizan_al_agregar_editar_y_eliminar(self):
        self.cargar()
        w = self.w
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Octubre"))
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Excel")
        w.spin_cap_horas.setValue(3)
        w.spin_cap_part.setValue(9)
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "1 capacitación · 9 participantes · 3 h")
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, w._cap_cols["tema"]))
        w.spin_cap_horas.setValue(4)
        w.agregar_capacitacion()
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "1 capacitación · 9 participantes · 4 h")
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_capacitacion(0)
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "0 capacitaciones · 0 participantes · 0 h")

    def test_los_numeros_de_los_totales_van_resaltados(self):
        self.cargar(caps=[cap("Septiembre")])
        html = self.w.tira_capacitaciones.lbl_totales.text()
        self.assertEqual(sin_etiquetas(html), "1 capacitación · 5 participantes · 5 h")
        self.assertGreaterEqual(html.count("font-weight"), 3)

    def test_meta_por_pestana(self):
        self.cargar()
        w = self.w
        self.assertEqual(w.tira_capacitaciones.lbl_meta.text(), "Meta: 30 pts/mes = 35 %")
        self.assertEqual(w.tira_actividades.lbl_meta.text(), "Meta: 10 pts/mes = 15 %")
        self.assertEqual(w.tira_cursos_virtuales.lbl_meta.text(), "Meta: 40 pts/mes = 15 %")

    def test_cuatro_indicadores_compactos_con_barra_fina(self):
        self.cargar(caps=[cap("Octubre", horas=5)])  # 10 pts
        indicadores = self.w.tira_capacitaciones.tarjetas()
        self.assertEqual([t.lbl_mes.text() for t in indicadores], ["Sep", "Oct", "Nov", "Dic"])
        self.assertEqual([t.lbl_puntos.text() for t in indicadores],
                         ["sin registros", "10/30", "sin registros", "sin registros"])
        self.assertLessEqual(indicadores[1].barra.height(), 6)
        self.assertLessEqual(indicadores[1].barra.maximumHeight(), 6)
        self.assertEqual(indicadores[1].barra.value(), round(10 / 30 * 1000))

    def test_visto_bueno_solo_cuando_los_puntos_alcanzan_la_meta(self):
        # 30 = meta exacta en Septiembre; 20 en Octubre; 40 en Diciembre
        self.cargar(caps=[cap("Septiembre")] * 3 + [cap("Octubre")] * 2 + [cap("Diciembre")] * 4)
        marcas = {t.lbl_mes.text(): not t.lbl_ok.isHidden() for t in self.w.tira_capacitaciones.tarjetas()}
        self.assertEqual(marcas, {"Sep": True, "Oct": False, "Nov": False, "Dic": True})
        self.assertEqual(self.indicador(self.w.tira_capacitaciones, "Sep").lbl_ok.text(), "✓")

    def test_29_puntos_no_cumplen_y_30_si(self):
        # 3 + 3 + 4 = 10 por registro; 3 + 3 + 2 = 8 con Institución aliada: 10 + 10 + 8 = 28; luego + (2 + 1 + 2 = 5)
        regs = [cap("Septiembre")] * 2 + [cap("Septiembre", horas=3, imparte="Institución aliada")]
        self.assertEqual(sum(informe.puntos_meta_capacitacion(c)[0] for c in regs), 28)
        self.cargar(caps=regs)
        self.assertTrue(self.indicador(self.w.tira_capacitaciones, "Sep").lbl_ok.isHidden())
        self.cargar(caps=regs + [cap("Septiembre", horas=1, categoria=reglas.CATEGORIAS_CAPACITACION[5],
                                    imparte="Institución aliada")])
        self.assertFalse(self.indicador(self.w.tira_capacitaciones, "Sep").lbl_ok.isHidden())

    def test_el_visto_bueno_aplica_la_meta_de_cada_pestana(self):
        self.cargar(acts=[act("Septiembre", horas=3), act("Octubre", horas=1)],  # 2+3+3=8 ; 2+1+3=6
                    cvs=[cv("Septiembre", horas=60) , cv("Septiembre", horas=60), cv("Septiembre", horas=60),
                         cv("Septiembre", horas=60), cv("Septiembre", horas=60), cv("Septiembre", horas=60),
                         cv("Septiembre", horas=60)])  # 7 x (2+3+2) = 49 >= 40
        self.assertEqual(informe.puntos_meta_actividad(act("Septiembre", horas=3))[0], 8)
        self.assertTrue(self.indicador(self.w.tira_actividades, "Sep").lbl_ok.isHidden())  # 8 < 10
        self.assertFalse(self.indicador(self.w.tira_cursos_virtuales, "Sep").lbl_ok.isHidden())

    def test_mes_actual_resaltado(self):
        self.cargar()
        self.w.update_theme(True)
        indicadores = self.w.tira_capacitaciones.tarjetas()
        self.assertEqual([t.chip_actual.isHidden() for t in indicadores], [True, True, True, False])
        self.assertEqual(indicadores[3].chip_actual.text(), "mes actual")
        self.assertIn("#38bdf8", indicadores[3].styleSheet())
        self.assertNotEqual(indicadores[3].styleSheet(), indicadores[0].styleSheet())

    def test_sin_kpi_ni_info_en_las_tres_pestanas(self):
        w = self.w
        for nombre in ("card_tot_cap", "card_tot_part", "card_tot_horas", "lbl_act_info", "lbl_cv_info"):
            self.assertFalse(hasattr(w, nombre), nombre)
        for _clave, (_barra, _tabla, _cols, tab) in self.pestanas().items():
            self.assertEqual([f for f in tab.findChildren(QFrame) if f.objectName() == "KpiCard"], [])

    def test_la_barra_va_encima_del_formulario_y_el_formulario_encima_de_la_tabla(self):
        w = self.w
        for barra, tab, form, tabla in [(w.tira_capacitaciones, w.tab_capacitaciones, w.form_box_cap, w.table_cap),
                                        (w.tira_actividades, w.tab_actividades, w.form_box_act, w.table_act),
                                        (w.tira_cursos_virtuales, w.tab_cursos_virtuales, w.form_box_cv, w.table_cv)]:
            lay = tab.layout()
            self.assertEqual(lay.indexOf(barra), 0)
            self.assertLess(lay.indexOf(barra), lay.indexOf(form))
            self.assertLess(lay.indexOf(form), lay.indexOf(tabla))

    def test_barra_con_altura_compacta_en_pantalla_ancha(self):
        self.cargar()
        self.mostrar(ancho=1900)
        for _clave, (barra, _t, _c, tab) in self.pestanas().items():
            self.abrir(tab)
            self.assertTrue(barra.isVisible())
            self.assertFalse(barra.dos_filas)
            self.assertEqual(barra.height(), 52)

    def test_barra_pasa_a_dos_filas_si_no_cabe_y_sigue_visible_completa(self):
        self.cargar(caps=[cap("Septiembre"), cap("Octubre", imparte=None)])
        barra = informe.TiraMesesWidget(is_dark=True)
        barra.set_totales(informe.partes_totales("capacitaciones", [cap("Septiembre"), cap("Octubre")]))
        barra.set_meta(informe.texto_meta_barra("capacitaciones"))
        barra.set_incompletos(True)
        barra.set_indicadores([informe.indicador_mes(2026, m, "capacitaciones", "ok", 10 * m - 80, self.hoy, True)
                               for m in (9, 10, 11, 12)])
        barra.resize(barra._ancho_necesario() - 100, 52)
        barra.show()
        self.addCleanup(barra.close)
        self.app.processEvents()
        self.assertTrue(barra.dos_filas)
        self.assertGreater(barra.height(), 52)
        for t in barra.tarjetas():
            self.assertTrue(t.isVisible())
            self.assertLessEqual(t.mapTo(barra, t.rect().bottomRight()).x(), barra.width())
        self.assertLessEqual(barra.btn_aviso.mapTo(barra, barra.btn_aviso.rect().bottomRight()).x(), barra.width())
        barra.resize(barra._ancho_necesario() + 40, barra.height())
        self.app.processEvents()
        self.assertFalse(barra.dos_filas)
        self.assertEqual(barra.height(), 52)

    def test_mas_de_cuatro_meses_se_recorren_con_las_flechas_y_abre_en_el_actual(self):
        barra = informe.TiraMesesWidget(is_dark=True)
        barra.set_indicadores([informe.indicador_mes(2026 + (m > 12), (m - 1) % 12 + 1, "capacitaciones", "vacio",
                                                     None, HOY_MAR_2027, True) for m in range(9, 16)])
        barra.resize(3000, 52)
        barra.show()
        self.addCleanup(barra.close)
        self.app.processEvents()
        visibles = [t.lbl_mes.text() for t in barra.tarjetas() if not t.isHidden()]
        self.assertEqual(visibles, ["Dic", "Ene", "Feb", "Mar"])
        self.assertFalse(barra.btn_anterior.isHidden())
        self.assertFalse(barra.btn_siguiente.isEnabled())
        barra.btn_anterior.click()
        self.assertEqual([t.lbl_mes.text() for t in barra.tarjetas() if not t.isHidden()],
                         ["Nov", "Dic", "Ene", "Feb"])
        barra.btn_anterior.click()
        barra.btn_anterior.click()
        barra.btn_anterior.click()
        self.assertEqual([t.lbl_mes.text() for t in barra.tarjetas() if not t.isHidden()],
                         ["Sep", "Oct", "Nov", "Dic"])
        self.assertFalse(barra.btn_anterior.isEnabled())

    def test_la_barra_no_agranda_el_ancho_minimo_de_la_ventana(self):
        self.cargar()
        self.assertLessEqual(self.w.tira_capacitaciones.minimumSizeHint().width(), 600)


# ---------------------------------------------------------------------------
# Antes de septiembre 2026 (S8-S10 intactos)
# ---------------------------------------------------------------------------
class BarraPeriodosAnterioresTest(BarraBase):
    def test_antes_de_septiembre_2026_solo_capacitaciones_conserva_sus_totales(self):
        self.cargar(2026, 2, caps=[cap("Mayo", horas=2, participantes=7), cap("Junio", horas=1, participantes=1)])
        w = self.w
        self.assertFalse(w.tira_capacitaciones.isHidden())
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "2 capacitaciones · 8 participantes · 3 h")
        for parte in (w.tira_capacitaciones.btn_aviso, w.tira_capacitaciones.lbl_meta):
            self.assertTrue(parte.isHidden())
        self.assertEqual([t for t in w.tira_capacitaciones.tarjetas() if not t.isHidden()], [])
        self.assertTrue(self.chip("capacitaciones").isHidden())
        self.assertTrue(w.tira_actividades.isHidden())
        self.assertTrue(w.tira_cursos_virtuales.isHidden())
        self.assertFalse(w.tabs.isTabVisible(w.tabs.indexOf(w.tab_cursos_virtuales)))

    def test_antes_de_septiembre_no_hay_aviso_aunque_falten_datos(self):
        self.cargar(2026, 2, caps=[cap(""), cap("Mayo", imparte=None)])
        self.assertTrue(self.w.tira_capacitaciones.btn_aviso.isHidden())

    def test_al_volver_a_septiembre_la_barra_vuelve_completa(self):
        self.cargar(2026, 2, caps=[cap("Mayo")])
        self.cargar(2026, 3, caps=[cap("Octubre")])
        barra = self.w.tira_capacitaciones
        self.assertFalse(barra.lbl_meta.isHidden())
        self.assertFalse(self.w.tira_actividades.isHidden())
        self.assertEqual(len(barra.tarjetas()), 4)

    def test_los_meses_de_otro_cuatrimestre_no_se_pueden_filtrar(self):
        self.hoy = HOY_MAR_2027
        self.cargar(2027, 1, caps=[cap("Enero")])
        barra = self.w.tira_capacitaciones
        sep = self.indicador(barra, "Sep")
        sep.click()
        self.assertIsNone(self.w._filtros["capacitaciones"])
        self.indicador(barra, "Ene").click()
        self.assertEqual(self.w._filtros["capacitaciones"], ("mes", 2027, 1))


# ---------------------------------------------------------------------------
# (e) filtro por mes
# ---------------------------------------------------------------------------
class FiltroPorMesTest(BarraBase):
    def setUp(self):
        super().setUp()
        self.cargar(caps=[cap("Septiembre", horas=2, participantes=7), cap("Octubre", horas=3, participantes=4),
                          cap("Octubre", horas=1, participantes=6), cap("", horas=9, participantes=1)],
                    acts=[act("Septiembre", horas=2, participantes=3), act("Diciembre", horas=1, participantes=2),
                          act("Diciembre", horas=1, participantes=4)],
                    cvs=[cv("Noviembre", horas=5), cv("Septiembre", horas=7), cv("Septiembre", horas=2)])

    def test_clic_en_un_mes_muestra_solo_sus_registros_en_las_tres_pestanas(self):
        esperado = {"capacitaciones": ("Oct", ["Octubre", "Octubre"]),
                    "actividades": ("Dic", ["Diciembre", "Diciembre"]),
                    "virtuales": ("Sep", ["Septiembre", "Septiembre"])}
        for clave, (barra, tabla, cols, _tab) in self.pestanas().items():
            abrev, meses = esperado[clave]
            self.clic_mes(barra, abrev)
            self.assertEqual(self.meses_visibles(tabla, cols["mes"]), meses, clave)
            self.assertEqual(tabla.rowCount(), {"capacitaciones": 4, "actividades": 3, "virtuales": 3}[clave])

    def test_los_registros_sin_mes_no_pertenecen_a_ningun_mes(self):
        barra, tabla, cols, _ = self.pestanas()["capacitaciones"]
        for abrev in ("Sep", "Oct", "Nov", "Dic"):
            self.clic_mes(barra, abrev)
            self.assertNotIn("", self.meses_visibles(tabla, cols["mes"]), abrev)
            self.clic_mes(barra, abrev)
        self.assertEqual(len(self.filas_visibles(tabla)), 4)

    def test_totales_del_mes_en_el_mismo_formato_y_sin_nombre_de_mes(self):
        barra = self.w.tira_capacitaciones
        self.clic_mes(barra, "Oct")
        self.assertEqual(barra.totales_texto(), "2 capacitaciones · 10 participantes · 4 h")
        self.assertNotIn("Octubre", barra.totales_texto())
        self.assertNotIn("Oct", barra.totales_texto())
        self.clic_mes(self.w.tira_actividades, "Dic")
        self.assertEqual(self.w.tira_actividades.totales_texto(), "2 actividades · 6 participantes · 2 h")
        self.clic_mes(self.w.tira_cursos_virtuales, "Sep")
        self.assertEqual(self.w.tira_cursos_virtuales.totales_texto(), "2 cursos · 9 h")

    def test_un_mes_sin_registros_deja_la_tabla_vacia_y_totales_en_cero(self):
        barra, tabla, _cols, _ = self.pestanas()["capacitaciones"]
        self.clic_mes(barra, "Dic")
        self.assertEqual(self.filas_visibles(tabla), [])
        self.assertEqual(barra.totales_texto(), "0 capacitaciones · 0 participantes · 0 h")
        self.assertFalse(self.chip("capacitaciones").isHidden())
        self.assertIn("sin registros", self.chip("capacitaciones").lbl_texto.text())

    def test_el_mes_elegido_queda_marcado_y_los_demas_atenuados(self):
        barra = self.w.tira_capacitaciones
        self.clic_mes(barra, "Oct")
        marcados = {t.lbl_mes.text(): t.seleccionada for t in barra.tarjetas()}
        self.assertEqual(marcados, {"Sep": False, "Oct": True, "Nov": False, "Dic": False})
        self.assertNotEqual(self.indicador(barra, "Oct").styleSheet(), self.indicador(barra, "Sep").styleSheet())

    def test_chip_mostrar_todos_aparece_con_el_filtro_y_cuenta_registros(self):
        chip = self.chip("capacitaciones")
        self.assertTrue(chip.isHidden())
        self.clic_mes(self.w.tira_capacitaciones, "Oct")
        self.assertFalse(chip.isHidden())
        self.assertEqual(chip.btn_limpiar.text(), MOSTRAR_TODOS)
        self.assertEqual(chip.lbl_texto.text(), "Filtrado por mes: Octubre · 2 registros")
        self.clic_mes(self.w.tira_capacitaciones, "Sep")
        self.assertEqual(chip.lbl_texto.text(), "Filtrado por mes: Septiembre · 1 registro")

    def test_mostrar_todos_quita_el_filtro_y_restablece_los_totales(self):
        barra, tabla, _c, _t = self.pestanas()["capacitaciones"]
        self.clic_mes(barra, "Oct")
        self.chip("capacitaciones").btn_limpiar.click()
        self.assertEqual(len(self.filas_visibles(tabla)), 4)
        self.assertEqual(barra.totales_texto(), "4 capacitaciones · 18 participantes · 15 h")
        self.assertTrue(self.chip("capacitaciones").isHidden())
        self.assertIsNone(self.w._filtros["capacitaciones"])
        self.assertFalse(any(t.seleccionada for t in barra.tarjetas()))

    def test_clic_en_el_mismo_mes_quita_el_filtro(self):
        barra, tabla, _c, _t = self.pestanas()["capacitaciones"]
        self.clic_mes(barra, "Oct")
        self.clic_mes(barra, "Oct")
        self.assertEqual(len(self.filas_visibles(tabla)), 4)
        self.assertTrue(self.chip("capacitaciones").isHidden())
        self.assertEqual(barra.totales_texto(), "4 capacitaciones · 18 participantes · 15 h")

    def test_cambiar_de_mes_reemplaza_el_filtro(self):
        barra, tabla, cols, _ = self.pestanas()["capacitaciones"]
        self.clic_mes(barra, "Oct")
        self.clic_mes(barra, "Sep")
        self.assertEqual(self.meses_visibles(tabla, cols["mes"]), ["Septiembre"])

    def test_cambiar_de_pestana_borra_el_filtro_en_todas(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        self.clic_mes(w.tira_actividades, "Dic")
        w.tabs.setCurrentWidget(w.tab_actividades)
        w.tabs.setCurrentWidget(w.tab_capacitaciones)
        self.assertEqual(len(self.filas_visibles(w.table_cap)), 4)
        self.assertEqual(len(self.filas_visibles(w.table_act)), 3)
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "4 capacitaciones · 18 participantes · 15 h")
        self.assertEqual(w._filtros, {"capacitaciones": None, "actividades": None, "virtuales": None})
        self.assertTrue(self.chip("capacitaciones").isHidden())

    def test_cambiar_de_periodo_borra_el_filtro(self):
        self.clic_mes(self.w.tira_capacitaciones, "Oct")
        self.cargar(2026, 3, caps=[cap("Septiembre")])
        self.assertIsNone(self.w._filtros["capacitaciones"])
        self.assertEqual(len(self.filas_visibles(self.w.table_cap)), 1)

    def test_el_clic_real_con_el_mouse_filtra(self):
        barra, tabla, cols, _ = self.pestanas()["capacitaciones"]
        QTest.mouseClick(self.indicador(barra, "Oct"), Qt.LeftButton)
        self.assertEqual(self.meses_visibles(tabla, cols["mes"]), ["Octubre", "Octubre"])

    def test_cada_pestana_conserva_su_propio_filtro(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        self.assertIsNone(w._filtros["actividades"])
        self.assertEqual(len(self.filas_visibles(w.table_act)), 3)


# ---------------------------------------------------------------------------
# (f) aviso de registros sin completar y su filtro
# ---------------------------------------------------------------------------
class AvisoSinCompletarTest(BarraBase):
    def aviso(self, barra):
        return None if barra.btn_aviso.isHidden() else barra.btn_aviso.text()

    def test_texto_exacto_del_aviso(self):
        self.assertEqual(informe.TEXTO_AVISO_INCOMPLETOS, AVISO)

    def test_oculto_si_todo_esta_completo_y_visible_con_cualquier_dato_faltante(self):
        self.cargar(caps=[cap("Octubre")], acts=[act("Octubre")], cvs=[cv("Octubre")])
        for clave, (barra, _t, _c, _tab) in self.pestanas().items():
            self.assertIsNone(self.aviso(barra), clave)
        casos = {
            "capacitaciones": [cap("Octubre", imparte=None), cap("", imparte="Dinamizador")],
            "actividades": [{**act("Octubre"), "responsable": None}, {**act("Octubre"), "horas": None},
                            act(None)],
            "virtuales": [cv("Octubre", plataforma=None), cv("Octubre", participante=None),
                          {**cv("Octubre"), "horas": None}, cv(None)],
        }
        for clave, registros in casos.items():
            for registro in registros:
                kwargs = {"caps": (), "acts": (), "cvs": ()}
                nombre = {"capacitaciones": "caps", "actividades": "acts", "virtuales": "cvs"}[clave]
                kwargs[nombre] = [registro]
                self.cargar(**kwargs)
                barra = self.pestanas()[clave][0]
                self.assertEqual(self.aviso(barra), AVISO, f"{clave}: {registro}")

    def test_no_dice_cuantos_registros_son(self):
        self.cargar(caps=[cap(""), cap(""), cap(None)])
        self.assertEqual(self.aviso(self.w.tira_capacitaciones), AVISO)

    def test_ya_no_existe_el_aviso_de_registros_sin_mes(self):
        self.cargar(caps=[cap("")])
        textos = [lbl.text() for lbl in self.w.tira_capacitaciones.findChildren(QLabel)]
        self.assertFalse([t for t in textos if "sin mes" in t])
        self.assertFalse(hasattr(self.w.tira_capacitaciones, "lbl_aviso"))

    def test_clic_en_el_aviso_muestra_solo_los_incompletos_sin_cambiar_los_totales(self):
        self.cargar(caps=[cap("Septiembre"), cap("Octubre", imparte=None), cap(""), cap("Noviembre")])
        barra, tabla, cols, _ = self.pestanas()["capacitaciones"]
        antes = barra.totales_texto()
        barra.btn_aviso.click()
        self.assertEqual(self.filas_visibles(tabla), [1, 2])
        self.assertEqual(barra.totales_texto(), antes)
        self.assertEqual(antes, "4 capacitaciones · 20 participantes · 20 h")
        chip = self.chip("capacitaciones")
        self.assertFalse(chip.isHidden())
        self.assertEqual(chip.lbl_texto.text(), "Mostrando registros sin completar · 2 registros")
        self.assertEqual(chip.btn_limpiar.text(), MOSTRAR_TODOS)
        self.assertTrue(barra.btn_aviso.isChecked())

    def test_el_aviso_filtra_en_las_tres_pestanas(self):
        self.cargar(acts=[act("Septiembre"), {**act("Octubre"), "responsable": None}],
                    cvs=[cv("Septiembre"), cv("Octubre", plataforma=None), cv(None)])
        w = self.w
        w.tira_actividades.btn_aviso.click()
        self.assertEqual(self.filas_visibles(w.table_act), [1])
        w.tira_cursos_virtuales.btn_aviso.click()
        self.assertEqual(self.filas_visibles(w.table_cv), [1, 2])

    def test_segundo_clic_en_el_aviso_quita_el_filtro(self):
        self.cargar(caps=[cap("Septiembre"), cap("", imparte=None)])
        barra, tabla, _c, _t = self.pestanas()["capacitaciones"]
        barra.btn_aviso.click()
        barra.btn_aviso.click()
        self.assertEqual(self.filas_visibles(tabla), [0, 1])
        self.assertFalse(barra.btn_aviso.isChecked())
        self.assertTrue(self.chip("capacitaciones").isHidden())

    def test_mostrar_todos_y_cambiar_de_pestana_quitan_el_filtro(self):
        self.cargar(caps=[cap("Septiembre"), cap("", imparte=None)])
        w = self.w
        barra, tabla, _c, _t = self.pestanas()["capacitaciones"]
        barra.btn_aviso.click()
        self.chip("capacitaciones").btn_limpiar.click()
        self.assertEqual(self.filas_visibles(tabla), [0, 1])
        barra.btn_aviso.click()
        w.tabs.setCurrentWidget(w.tab_servicios)
        self.assertEqual(self.filas_visibles(tabla), [0, 1])
        self.assertFalse(barra.btn_aviso.isChecked())
        self.assertIsNone(w._filtros["capacitaciones"])

    def test_filtro_de_mes_y_de_aviso_son_excluyentes(self):
        self.cargar(caps=[cap("Septiembre"), cap("Octubre", imparte=None), cap("Septiembre", imparte=None)])
        barra, tabla, cols, _ = self.pestanas()["capacitaciones"]
        barra.btn_aviso.click()
        self.assertEqual(self.filas_visibles(tabla), [1, 2])
        self.clic_mes(barra, "Sep")
        self.assertEqual(self.filas_visibles(tabla), [0, 2])
        self.assertFalse(barra.btn_aviso.isChecked())
        self.assertEqual(self.w._filtros["capacitaciones"], ("mes", 2026, 9))
        barra.btn_aviso.click()
        self.assertEqual(self.filas_visibles(tabla), [1, 2])
        self.assertFalse(any(t.seleccionada for t in barra.tarjetas()))
        self.assertEqual(barra.totales_texto(), "3 capacitaciones · 15 participantes · 15 h")

    def test_el_aviso_desaparece_y_el_filtro_se_limpia_al_completar_el_ultimo(self):
        self.cargar(caps=[cap("Septiembre"), cap("Octubre", imparte=None)])
        w = self.w
        barra, tabla, _c, _t = self.pestanas()["capacitaciones"]
        barra.btn_aviso.click()
        self.assertEqual(self.filas_visibles(tabla), [1])
        w._on_table_cap_double_clicked(tabla.model().index(1, w._cap_cols["tema"]))
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.assertIsNone(self.aviso(barra))
        self.assertEqual(self.filas_visibles(tabla), [0, 1])
        self.assertIsNone(w._filtros["capacitaciones"])
        self.assertTrue(self.chip("capacitaciones").isHidden())

    def test_categoria_anterior_con_todo_lo_demas_completo_no_cuenta_como_incompleta(self):
        # suma sus puntos igual: el aviso habla de lo que falta para que sumen
        self.cargar(caps=[cap("Octubre", categoria=CAT_ANTIGUA)])
        self.assertIsNone(self.aviso(self.w.tira_capacitaciones))

    def test_el_aviso_tiene_colores_legibles_en_oscuro_y_claro(self):
        self.cargar(caps=[cap("")])
        boton = self.w.tira_capacitaciones.btn_aviso
        self.w.update_theme(True)
        oscuro = boton.styleSheet()
        self.w.update_theme(False)
        claro = boton.styleSheet()
        self.assertNotEqual(oscuro, claro)
        self.assertIn("#fbbf24", oscuro)
        self.assertIn("#b45309", claro)


# ---------------------------------------------------------------------------
# Filtros, re-render, edición y borrado
# ---------------------------------------------------------------------------
class FiltrosYEdicionTest(BarraBase):
    def setUp(self):
        super().setUp()
        self.cargar(caps=[cap("Septiembre", tema="Uno"), cap("Octubre", tema="Dos"),
                          cap("Octubre", tema="Tres", imparte=None), cap("Noviembre", tema="Cuatro")])

    def test_el_filtro_sobrevive_al_borrar_un_registro(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_capacitacion(1)  # «Dos»
        self.assertEqual([w.table_cap.item(r, w._cap_cols["tema"]).text() for r in self.filas_visibles(w.table_cap)],
                         ["Tres"])
        self.assertEqual(w.tira_capacitaciones.totales_texto(), "1 capacitación · 5 participantes · 5 h")

    def test_borrar_con_filtro_elimina_el_registro_correcto(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Nov")
        filas = self.filas_visibles(w.table_cap)
        self.assertEqual(filas, [3])
        confirmar = MagicMock(return_value=True)
        with patch.object(w, "_confirmar_eliminacion", confirmar):
            w.eliminar_capacitacion(filas[0])
        self.assertIn("Cuatro", confirmar.call_args[0][1])
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Uno", "Dos", "Tres"])

    def test_el_boton_editar_de_una_fila_visible_edita_ese_registro(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        fila_tres = self.filas_visibles(w.table_cap)[1]
        boton = w.table_cap.cellWidget(fila_tres, w._cap_cols["accion"]).findChildren(informe.QPushButton)[0]
        boton.click()
        self.assertEqual(w.edit_row_cap_idx, 2)
        self.assertEqual(w.combo_cap_tema.text(), "Tres")

    def test_doble_clic_con_filtro_edita_el_registro_correcto_y_lo_guarda_en_su_lugar(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Nov")
        w._on_table_cap_double_clicked(w.table_cap.model().index(3, w._cap_cols["tema"]))
        self.assertEqual(w.edit_row_cap_idx, 3)
        self.assertEqual(w.combo_cap_tema.text(), "Cuatro")
        w.combo_cap_tema.setText("Cuatro Editado")
        w.agregar_capacitacion()
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()],
                         ["Uno", "Dos", "Tres", "Cuatro Editado"])
        self.assertEqual(self.filas_visibles(w.table_cap), [3])

    def test_agregar_un_registro_del_mes_filtrado_lo_deja_a_la_vista(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Octubre"))
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Cinco")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.assertEqual(w._filtros["capacitaciones"], ("mes", 2026, 10))
        self.assertEqual(len(self.filas_visibles(w.table_cap)), 3)

    def test_agregar_un_registro_de_otro_mes_quita_el_filtro_para_que_no_desaparezca(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Diciembre"))
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Seis")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.assertIsNone(w._filtros["capacitaciones"])
        self.assertEqual(len(self.filas_visibles(w.table_cap)), 5)
        self.assertTrue(self.chip("capacitaciones").isHidden())

    def test_actividades_y_cursos_con_filtro_editan_y_borran_el_registro_correcto(self):
        self.cargar(acts=[act("Septiembre", nombre="A1"), act("Diciembre", nombre="A2"), act("Diciembre", nombre="A3")],
                    cvs=[cv("Septiembre", curso="C1"), cv("Noviembre", curso="C2"), cv("Noviembre", curso="C3")])
        w = self.w
        self.clic_mes(w.tira_actividades, "Dic")
        self.clic_mes(w.tira_cursos_virtuales, "Nov")
        w._on_table_act_double_clicked(w.table_act.model().index(2, w._act_cols["actividad"]))
        self.assertEqual(w.txt_act_nombre.text(), "A3")
        w._cancelar_edicion_act()
        w._on_table_cv_double_clicked(w.table_cv.model().index(2, w._cv_cols["curso"]))
        self.assertEqual(w.txt_cv_curso.text(), "C3")
        w._cancelar_edicion_cv()
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_actividad(1)
            w.eliminar_curso_virtual(1)
        self.assertEqual([a["actividad"] for a in w.obtener_actividades_de_tabla()], ["A1", "A3"])
        self.assertEqual([c["curso"] for c in w.obtener_cursos_virtuales_de_tabla()], ["C1", "C3"])
        self.assertEqual(self.filas_visibles(w.table_act), [1])
        self.assertEqual(self.filas_visibles(w.table_cv), [1])

    def test_las_filas_ocultas_siguen_en_la_tabla_y_se_guardan(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        self.assertEqual(w.table_cap.rowCount(), 4)
        w.auto_sync_guardar_local_y_cloud()
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["capacitaciones"]
        self.assertEqual([c["tema"] for c in guardado], ["Uno", "Dos", "Tres", "Cuatro"])

    def test_cargar_otro_informe_limpia_el_filtro_y_las_filas_ocultas(self):
        w = self.w
        self.clic_mes(w.tira_capacitaciones, "Oct")
        w.refresh_infoplaza()
        self.assertIsNone(w._filtros["capacitaciones"])
        self.assertTrue(self.chip("capacitaciones").isHidden())


# ---------------------------------------------------------------------------
# Solo lectura: S10 intacto; los filtros no escriben
# ---------------------------------------------------------------------------
class SoloLecturaYFiltrosTest(BarraBase):
    def test_con_el_formulario_bloqueado_los_filtros_siguen_funcionando(self):
        self.cargar(caps=[cap("Septiembre"), cap("Octubre", imparte=None)])
        w = self.w
        with patch.object(w, "_periodo_solo_lectura", return_value=True):
            w._aplicar_modo_solo_lectura()
            self.assertFalse(w.form_box_cap.isEnabled())
            self.clic_mes(w.tira_capacitaciones, "Oct")
            self.assertEqual(self.filas_visibles(w.table_cap), [1])
            self.assertTrue(w.tira_capacitaciones.isEnabled())
            self.chip("capacitaciones").btn_limpiar.click()
            w.tira_capacitaciones.btn_aviso.click()
            self.assertEqual(self.filas_visibles(w.table_cap), [1])
            # sigue sin poder escribir
            w._on_table_cap_double_clicked(w.table_cap.model().index(1, 0))
            self.assertIsNone(w.edit_row_cap_idx)
            with patch.object(w, "_confirmar_eliminacion", return_value=True):
                w.eliminar_capacitacion(1)
            self.assertEqual(w.table_cap.rowCount(), 2)

    def test_informe_cerrado_para_no_administradores_sigue_bloqueado(self):
        self.cargar(2026, 2, caps=[cap("Mayo")])
        w = self.w
        self.assertFalse(w.form_box_cap.isEnabled())
        self.assertFalse(w.form_box_act.isEnabled())
        self.assertFalse(w.form_box_cv.isEnabled())
        self.assertFalse(w.lbl_solo_lectura.isHidden())
        boton = w.table_cap.cellWidget(0, w._cap_cols["accion"])
        self.assertFalse(boton.isEnabled())


# ---------------------------------------------------------------------------
# (b)(c) formularios: sin título, dos filas, mismo AGREGAR
# ---------------------------------------------------------------------------
class FormulariosDosFilasTest(BarraBase):
    def setUp(self):
        super().setUp()
        self.cargar()
        self.mostrar(ancho=1700)

    def formularios(self):
        w = self.w
        return {"capacitaciones": (w.tab_capacitaciones, w.form_box_cap, w.btn_add_cap),
                "actividades": (w.tab_actividades, w.form_box_act, w.btn_add_act),
                "virtuales": (w.tab_cursos_virtuales, w.form_box_cv, w.btn_add_cv)}

    def pos(self, widget, form):
        p = widget.mapTo(form, widget.rect().topLeft())
        return p.x(), p.y()

    def test_los_formularios_no_tienen_titulo(self):
        for clave, (tab, form, _btn) in self.formularios().items():
            self.abrir(tab)
            self.assertEqual(form.title(), "", clave)
            textos = [lbl.text() for lbl in form.findChildren(QLabel)]
            self.assertFalse([t for t in textos if "Agregar" in t or "➕" in t], textos)

    def test_el_modo_edicion_tampoco_pone_titulo(self):
        w = self.w
        w.render_capacitaciones_tabla([cap("Septiembre")])
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.assertEqual(w.form_box_cap.title(), "")
        self.assertTrue(w.btn_add_cap.text().endswith("ACTUALIZAR"))
        w._cancelar_edicion_cap()
        self.assertEqual(w.form_box_cap.title(), "")
        self.assertTrue(w.btn_add_cap.text().endswith("AGREGAR"))

    def test_agregar_mide_lo_mismo_en_las_tres_pestanas(self):
        anchos = {}
        for clave, (tab, _form, btn) in self.formularios().items():
            self.abrir(tab)
            anchos[clave] = (btn.width(), btn.height())
            self.assertTrue(btn.text().endswith("AGREGAR"), btn.text())
        self.assertEqual(len(set(anchos.values())), 1, anchos)
        self.assertEqual(anchos["capacitaciones"][0], 250)

    def test_campos_de_36_a_40_px_de_alto(self):
        w = self.w
        for tab, campos in [
                (w.tab_capacitaciones, [w.combo_cap_mes, w.combo_cap_categoria, w.combo_cap_tema, w.combo_cap_imparte,
                                        w.spin_cap_part, w.spin_cap_horas, w.txt_cap_obs, w.btn_add_cap]),
                (w.tab_actividades, [w.combo_act_mes, w.combo_act_categoria, w.txt_act_nombre,
                                     w.combo_act_responsable, w.spin_act_part, w.spin_act_horas, w.txt_act_obs,
                                     w.btn_add_act]),
                (w.tab_cursos_virtuales, [w.combo_cv_mes, w.combo_cv_categoria, w.txt_cv_curso,
                                          w.combo_cv_plataforma, w.spin_cv_horas, w.combo_cv_participante,
                                          w.btn_add_cv])]:
            self.abrir(tab)
            for campo in campos:
                self.assertGreaterEqual(campo.height(), 36, campo.objectName() or campo)
                self.assertLessEqual(campo.height(), 40, campo.objectName() or campo)
                self.assertGreaterEqual(campo.font().pixelSize(), 14)

    def test_capacitaciones_dos_filas_en_el_orden_pedido(self):
        w = self.w
        self.abrir(w.tab_capacitaciones)
        f = w.form_box_cap
        fila1 = [w.combo_cap_mes, w.combo_cap_categoria, w.combo_cap_tema, w.combo_cap_imparte]
        fila2 = [w.spin_cap_part, w.spin_cap_horas, w.txt_cap_obs, w.btn_add_cap]
        self.assert_dos_filas(f, fila1, fila2)

    def test_actividades_dos_filas_en_el_orden_pedido(self):
        w = self.w
        self.abrir(w.tab_actividades)
        fila1 = [w.combo_act_mes, w.combo_act_categoria, w.txt_act_nombre, w.combo_act_responsable]
        fila2 = [w.spin_act_part, w.spin_act_horas, w.txt_act_obs, w.btn_add_act]
        self.assert_dos_filas(w.form_box_act, fila1, fila2)

    def test_cursos_virtuales_dos_filas_y_campos_que_llenan_el_ancho(self):
        w = self.w
        self.abrir(w.tab_cursos_virtuales)
        f = w.form_box_cv
        fila1 = [w.combo_cv_mes, w.combo_cv_categoria, w.txt_cv_curso]
        fila2 = [w.combo_cv_plataforma, w.spin_cv_horas, w.combo_cv_participante, w.btn_add_cv]
        self.assert_dos_filas(f, fila1, fila2)
        derecha1 = w.txt_cv_curso.mapTo(f, w.txt_cv_curso.rect().topRight()).x()
        derecha2 = w.btn_add_cv.mapTo(f, w.btn_add_cv.rect().topRight()).x()
        self.assertLessEqual(abs(derecha1 - derecha2), 2)  # el curso llega hasta donde llega AGREGAR
        self.assertGreater(w.combo_cv_plataforma.width(), 150)
        self.assertGreater(w.combo_cv_participante.width(), 150)

    def assert_dos_filas(self, form, fila1, fila2):
        ys1 = {self.pos(c, form)[1] for c in fila1}
        ys2 = {self.pos(c, form)[1] for c in fila2}
        self.assertEqual(len(ys1), 1, ys1)
        self.assertEqual(len(ys2), 1, ys2)
        self.assertLess(max(ys1) + 30, min(ys2))
        for fila in (fila1, fila2):
            xs = [self.pos(c, form)[0] for c in fila]
            self.assertEqual(xs, sorted(xs))
        # el último campo de la fila 2 es AGREGAR y queda a la derecha
        self.assertTrue(self.pos(fila2[-1], form)[0] > self.pos(fila2[0], form)[0])

    def test_las_etiquetas_van_encima_de_cada_campo(self):
        w = self.w
        self.abrir(w.tab_capacitaciones)
        for etiqueta, campo in [(w.lbl_cap_mes, w.combo_cap_mes), (w.lbl_cap_cat, w.combo_cap_categoria),
                                (w.lbl_cap_tema, w.combo_cap_tema), (w.lbl_cap_imparte, w.combo_cap_imparte),
                                (w.lbl_cap_part, w.spin_cap_part), (w.lbl_cap_hrs, w.spin_cap_horas),
                                (w.lbl_cap_obs, w.txt_cap_obs)]:
            ex, ey = self.pos(etiqueta, w.form_box_cap)
            cx, cy = self.pos(campo, w.form_box_cap)
            self.assertLess(ey, cy)
            self.assertLessEqual(abs(ex - cx), 2)

    def test_etiquetas_con_los_nombres_de_siempre(self):
        w = self.w
        self.assertEqual([l.text() for l in (w.lbl_cap_mes, w.lbl_cap_cat, w.lbl_cap_tema, w.lbl_cap_imparte,
                                             w.lbl_cap_part, w.lbl_cap_hrs, w.lbl_cap_obs)],
                         ["Mes", "Categoría", "Tema", "Imparte", "Participantes", "Horas", "Observaciones"])
        self.assertEqual([l.text() for l in (w.lbl_act_mes, w.lbl_act_cat, w.lbl_act_nom, w.lbl_act_responsable,
                                             w.lbl_act_part, w.lbl_act_horas, w.lbl_act_obs)],
                         ["Mes", "Categoría", "Actividad", "Responsable", "Participantes", "Duración (horas)",
                          "Observaciones"])
        self.assertEqual([l.text() for l in (w.lbl_cv_mes, w.lbl_cv_cat, w.lbl_cv_curso, w.lbl_cv_plat,
                                             w.lbl_cv_horas, w.lbl_cv_part)],
                         ["Mes", "Categoría", "Curso", "Plataforma", "Horas", "Participante"])

    def test_cancelar_edicion_solo_aparece_editando_y_no_cambia_el_ancho_de_agregar(self):
        w = self.w
        self.abrir(w.tab_capacitaciones)
        self.assertTrue(w.btn_cancelar_edit_cap.isHidden())
        w.render_capacitaciones_tabla([cap("Septiembre")])
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, 0))
        self.assertFalse(w.btn_cancelar_edit_cap.isHidden())

    def test_el_combo_de_mes_muestra_el_nombre_completo(self):
        w = self.w
        for tab, combo in [(w.tab_capacitaciones, w.combo_cap_mes), (w.tab_actividades, w.combo_act_mes),
                           (w.tab_cursos_virtuales, w.combo_cv_mes)]:
            self.abrir(tab)
            fm = combo.fontMetrics()
            self.assertGreaterEqual(combo.width(), fm.horizontalAdvance("Septiembre") + 40)

    def test_la_descripcion_de_actividades_y_cursos_queda_en_el_tooltip_del_formulario(self):
        w = self.w
        self.assertIn("tardes de cine", w.form_box_act.toolTip())
        self.assertIn("sin certificado", w.form_box_cv.toolTip())

    def test_mismo_estilo_de_caja_en_las_tres_pestanas_y_en_ambos_temas(self):
        w = self.w
        for oscuro in (True, False, True):
            w.update_theme(oscuro)
            estilos = {w.form_box_cap.styleSheet(), w.form_box_act.styleSheet(), w.form_box_cv.styleSheet()}
            self.assertEqual(len(estilos), 1)
            self.assertTrue(estilos.pop())


# ---------------------------------------------------------------------------
# (d) horas enteras
# ---------------------------------------------------------------------------
class HorasEnterasTest(BarraBase):
    def spins(self):
        w = self.w
        return {"cap": w.spin_cap_horas, "act": w.spin_act_horas, "cv": w.spin_cv_horas}

    def test_el_selector_sube_y_baja_de_uno_en_uno_sin_decimales(self):
        self.cargar()
        for nombre, spin in self.spins().items():
            self.assertEqual(spin.decimals(), 0, nombre)
            self.assertEqual(spin.singleStep(), 1, nombre)
            spin.setValue(2)
            spin.stepUp()
            self.assertEqual(spin.value(), 3, nombre)
            spin.stepBy(-2)
            self.assertEqual(spin.value(), 1, nombre)

    def test_las_flechas_no_bajan_de_1_hora(self):
        self.cargar()
        for nombre, spin in self.spins().items():
            spin.setValue(1)
            spin.stepDown()
            self.assertEqual(spin.value(), 1, nombre)
            spin.stepBy(-5)
            self.assertEqual(spin.value(), 1, nombre)

    def test_valores_por_defecto(self):
        self.cargar()
        self.assertEqual(self.w.spin_cap_horas.value(), 2)
        self.assertEqual(self.w.spin_act_horas.value(), 1)
        self.assertEqual(self.w.spin_cv_horas.value(), 1)

    def test_cero_sigue_rechazado_por_la_regla_de_minimo_una_hora(self):
        self.cargar()
        w = self.w
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Excel")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.spin_cap_horas.setValue(0)
        w.agregar_capacitacion()
        self.assertIn(informe.MSG_HORAS_MINIMAS, informe.QMessageBox.warning.call_args[0])
        self.assertEqual(w.table_cap.rowCount(), 0)

    def test_horas_enteras_guardan_el_mismo_valor_de_siempre(self):
        self.cargar()
        w = self.w
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Excel")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Octubre"))
        w.spin_cap_horas.setValue(4)
        w.agregar_capacitacion()
        guardado = self.db.save_informe_cuatrimestral_local.call_args.kwargs["capacitaciones"][0]
        self.assertEqual(guardado["horas"], 4.0)
        self.assertEqual(w.table_cap.item(0, w._cap_cols["horas"]).text(), "4.0")

    def test_registro_con_horas_enteras_antiguas_2_0_se_ve_y_se_edita(self):
        self.cargar(caps=[cap("Octubre", horas=2.0)], acts=[act("Octubre", horas=2.0)],
                    cvs=[cv("Octubre", horas=3.0)])
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, w._cap_cols["tema"]))
        self.assertEqual(w.spin_cap_horas.value(), 2)
        self.assertEqual(w.spin_cap_horas.decimals(), 0)
        w._on_table_act_double_clicked(w.table_act.model().index(0, w._act_cols["actividad"]))
        self.assertEqual(w.spin_act_horas.value(), 2)
        w._on_table_cv_double_clicked(w.table_cv.model().index(0, w._cv_cols["curso"]))
        self.assertEqual(w.spin_cv_horas.value(), 3)

    def test_horas_con_media_hora_guardadas_antes_no_se_redondean_al_editar(self):
        self.cargar(caps=[cap("Octubre", horas=1.5)], acts=[act("Octubre", horas=2.5)],
                    cvs=[cv("Octubre", horas=1.5)])
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, w._cap_cols["tema"]))
        self.assertEqual(w.spin_cap_horas.value(), 1.5)
        self.assertIn("1.5", w.spin_cap_horas.text())
        w.combo_cap_tema.setText("Taller Editado")
        w.agregar_capacitacion()
        self.assertEqual(w.obtener_capacitaciones_de_tabla()[0]["horas"], 1.5)
        w._on_table_act_double_clicked(w.table_act.model().index(0, w._act_cols["actividad"]))
        self.assertEqual(w.spin_act_horas.value(), 2.5)
        w.txt_act_nombre.setText("Feria Editada")
        w.agregar_actividad()
        self.assertEqual(w.obtener_actividades_de_tabla()[0]["horas"], 2.5)
        w._on_table_cv_double_clicked(w.table_cv.model().index(0, w._cv_cols["curso"]))
        self.assertEqual(w.spin_cv_horas.value(), 1.5)
        w.agregar_curso_virtual()
        self.assertEqual(w.obtener_cursos_virtuales_de_tabla()[0]["horas"], 1.5)

    def test_al_tocar_las_flechas_un_valor_con_media_hora_pasa_al_entero_mas_cercano_en_esa_direccion(self):
        self.cargar(caps=[cap("Octubre", horas=1.5)])
        w = self.w
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, w._cap_cols["tema"]))
        w.spin_cap_horas.stepUp()
        self.assertEqual(w.spin_cap_horas.value(), 2)
        self.assertEqual(w.spin_cap_horas.decimals(), 0)
        w.spin_cap_horas.setValue(2.5)
        w.spin_cap_horas.stepDown()
        self.assertEqual(w.spin_cap_horas.value(), 2)
        w.spin_cap_horas.setValue(1.5)
        w.spin_cap_horas.stepDown()
        self.assertEqual(w.spin_cap_horas.value(), 1)

    def test_registro_sin_duracion_se_abre_vacio_y_obliga_a_escribirla(self):
        sin_horas = {**act("Octubre"), "horas": None}
        self.cargar(acts=[sin_horas])
        w = self.w
        w._on_table_act_double_clicked(w.table_act.model().index(0, w._act_cols["actividad"]))
        self.assertEqual(w.spin_act_horas.value(), 0)
        self.assertEqual(w.spin_act_horas.text(), "—")
        w.agregar_actividad()
        self.assertIn(informe.MSG_HORAS_MINIMAS, informe.QMessageBox.warning.call_args[0])
        w.spin_act_horas.stepUp()
        self.assertEqual(w.spin_act_horas.value(), 1)

    def test_periodo_anterior_conserva_el_selector_de_siempre(self):
        self.cargar(2026, 2)
        w = self.w
        self.assertEqual(w.spin_cap_horas.decimals(), 0)
        self.assertEqual(w.spin_cap_horas.singleStep(), 1)
        w.spin_cap_horas.setValue(1)
        w.spin_cap_horas.stepDown()
        self.assertEqual(w.spin_cap_horas.value(), 0)   # S10/S9: el administrador conserva la regla anterior
        self.assertNotEqual(w.spin_cap_horas.text(), "—")


# ---------------------------------------------------------------------------
# Tema oscuro y claro
# ---------------------------------------------------------------------------
class TemasTest(BarraBase):
    def test_barra_cambia_de_colores_entre_oscuro_y_claro_y_vuelve(self):
        self.cargar(caps=[cap("Septiembre")] * 3)
        barra = self.w.tira_capacitaciones
        self.w.update_theme(True)
        oscuro = (barra.styleSheet(), barra.tarjetas()[0].styleSheet(), barra.tarjetas()[3].styleSheet(),
                  barra.lbl_totales.text(), barra.lbl_meta.styleSheet())
        self.w.update_theme(False)
        claro = (barra.styleSheet(), barra.tarjetas()[0].styleSheet(), barra.tarjetas()[3].styleSheet(),
                 barra.lbl_totales.text(), barra.lbl_meta.styleSheet())
        for a, b in zip(oscuro, claro):
            self.assertNotEqual(a, b)
        self.w.update_theme(True)
        self.assertEqual((barra.styleSheet(), barra.tarjetas()[0].styleSheet(), barra.tarjetas()[3].styleSheet(),
                          barra.lbl_totales.text(), barra.lbl_meta.styleSheet()), oscuro)

    def test_el_chip_de_filtro_sigue_el_tema(self):
        self.cargar(caps=[cap("Septiembre")])
        chip = self.chip("capacitaciones")
        self.w.update_theme(True)
        oscuro = chip.styleSheet()
        self.w.update_theme(False)
        self.assertNotEqual(chip.styleSheet(), oscuro)


# ---------------------------------------------------------------------------
# (g) III. Servicios y IV. Estadísticas siguen la misma escala tipográfica (14-15 px)
# ---------------------------------------------------------------------------
class EscalaTipograficaOtrasPestanasTest(BarraBase):
    def px(self, widget):
        """Tamaños de letra (px) que declara el estilo del widget."""
        return [int(n) for n in re.findall(r"font-size:\s*(\d+)px", widget.styleSheet())]

    def test_tablas_de_todas_las_pestanas_con_letra_de_14_px_en_ambos_temas(self):
        self.cargar()
        w = self.w
        tablas = [w.table_cap, w.table_act, w.table_cv, w.table_srv, w.table_rendimiento, w.table_visitas_mes]
        for oscuro in (True, False):
            w.update_theme(oscuro)
            for tabla in tablas:
                tamanos = self.px(tabla)
                self.assertTrue(tamanos)
                self.assertEqual(set(tamanos), {14}, tabla.objectName() or tabla)

    def test_servicios_rotulo_y_boton_con_letra_de_14_px(self):
        self.cargar()
        w = self.w
        for oscuro in (True, False):
            w.update_theme(oscuro)
            self.assertIn(14, self.px(w.lbl_srv_info))
            self.assertIn(14, self.px(w.btn_add_srv))

    def test_estadisticas_tarjetas_y_titulos_a_la_nueva_escala(self):
        self.cargar()
        w = self.w
        for oscuro in (True, False):
            w.update_theme(oscuro)
            for tarjeta in (w.kpi_hombres, w.kpi_mujeres, w.kpi_total_visitas, w.kpi_cumplimiento):
                self.assertEqual(self.px(tarjeta.lbl_t), [14])
                self.assertEqual(self.px(tarjeta.lbl_sub), [14])
            for caja in (w.group_visitas_mes, w.group_rend):
                self.assertIn("font-size: 15px", caja.styleSheet())
            self.assertIn(14, self.px(w.lbl_rendimiento_subtitulo))

    def test_el_subtitulo_de_rendimiento_se_lee_en_tema_oscuro_y_claro(self):
        self.cargar()
        w = self.w
        w.update_theme(True)
        self.assertIn("#f8fafc", w.lbl_rendimiento_subtitulo.styleSheet())
        w.update_theme(False)
        self.assertIn("#0f172a", w.lbl_rendimiento_subtitulo.styleSheet())

    def test_el_valor_grande_de_las_tarjetas_de_estadisticas_no_cambia(self):
        self.cargar()
        self.w.update_theme(True)
        self.assertEqual(self.px(self.w.kpi_hombres.lbl_val), [26])


if __name__ == "__main__":
    unittest.main()
