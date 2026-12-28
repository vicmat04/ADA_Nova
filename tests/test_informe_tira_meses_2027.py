"""Metas 2027 Etapa 1 (T6, T9, T10): resumen por mes del Informe Cuatrimestral (S7, S11, S12).

Desde T10 la tira de tarjetas es la barra compacta de cada pestaña (indicadores de mes con barra fina); lo que
mide cada mes (puntos, % del compromiso, otros cuatrimestres desde Supabase) sigue igual. El contenido nuevo de
la barra, los filtros y los formularios se prueban en test_informe_barra_compacta_2027.py.

Sin red ni base real: `database_manager` se importa con APPDATA temporal, las
credenciales de Supabase no se leen y `db` / `supabase_manager` del módulo se
reemplazan por mocks. La parte con widgets corre con QT_QPA_PLATFORM=offscreen.
"""
import builtins
import os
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
from PyQt5.QtWidgets import QApplication, QLabel  # noqa: E402

import metas2027_reglas as reglas  # noqa: E402

CAT_TEC = reglas.CATEGORIAS_CAPACITACION[0]
CAT_OTRA = reglas.CATEGORIAS_CAPACITACION[5]
CAT_ACT = reglas.CATEGORIAS_ACTIVIDAD[0]
HOY_DIC_2026 = date(2026, 12, 10)
HOY_MAR_2027 = date(2027, 3, 5)


def cap(mes, horas=2, imparte="Dinamizador", categoria=CAT_TEC, tema="Taller"):
    return {"mes": mes, "categoria": categoria, "tema": tema, "participantes": 5, "horas": horas,
            "observaciones": "", "imparte": imparte}


def act(mes, horas=2, responsable="Dinamizador"):
    return {"mes": mes, "categoria": CAT_ACT, "actividad": "Feria", "participantes": 5, "horas": horas,
            "observaciones": "", "responsable": responsable}


def cv(mes, horas=12, participante="Dinamizador", categoria=CAT_TEC):
    return {"mes": mes, "categoria": categoria, "curso": "Excel", "plataforma": "PruébaT",
            "horas": horas, "participante": participante, "observaciones": ""}


CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True,
      "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True,
        "orden": i, "vigente_desde": "2026-09"}
       for i, n in enumerate(reglas.CATEGORIAS_ACTIVIDAD)]
)


class TiraMesesBase(unittest.TestCase):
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
        self.nube = {}          # (anio, cuatrimestre) -> contenido del informe, Exception o (None, error)
        self.consultas = []     # (infoplaza_numero, anio, cuatrimestre) pedidas a Supabase

        def pull(infoplaza_numero, anio, cuatrimestre):
            self.consultas.append((infoplaza_numero, anio, cuatrimestre))
            res = self.nube.get((anio, cuatrimestre), {})
            if isinstance(res, Exception):
                raise res
            if isinstance(res, tuple):
                return res
            return {"header": None, "capacitaciones": [], "servicios": [], "otras_actividades": [],
                    "cursos_virtuales": [], **res}, None
        self.supabase.pull_informe_full.side_effect = pull
        patches = [
            patch.object(informe, "db", self.db),
            patch.object(informe, "supabase_manager", self.supabase),
            patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 3)),
            patch.object(informe, "hoy_actual", lambda: self.hoy),
            patch.object(informe.QMessageBox, "warning", MagicMock()),
            patch.object(informe.QMessageBox, "information", MagicMock()),
            # el hilo de consulta corre en el momento y en el mismo hilo: el test es determinista
            patch.object(informe.InformeCuatrimestralTiraMesesThread, "start", lambda hilo: hilo.run()),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.w = informe.InformeCuatrimestralWidget()
        self.addCleanup(self.w.deleteLater)
        self.w.spin_anio.setRange(2020, 2035)

    def ir_a_periodo(self, anio, cuat):
        """Cambia de período con una sola carga (sin pasar por períodos intermedios)."""
        w = self.w
        w.spin_anio.blockSignals(True)
        w.combo_cuat.blockSignals(True)
        w.spin_anio.setValue(anio)
        w.combo_cuat.setCurrentIndex(cuat - 1)
        w.spin_anio.blockSignals(False)
        w.combo_cuat.blockSignals(False)
        w.on_periodo_changed()
        self.assertEqual((w.current_anio, w.current_cuatrimestre), (anio, cuat))

    def cargar(self, anio, cuat, caps=(), acts=(), cvs=()):
        """Abre un período con datos locales, como al cargar el informe de una Infoplaza."""
        self.w.infoplaza_id = "7"
        self.db.get_informe_cuatrimestral_local.return_value = {
            "header": None, "capacitaciones": [dict(c) for c in caps], "servicios": [],
            "otras_actividades": [dict(a) for a in acts], "cursos_virtuales": [dict(c) for c in cvs]}
        self.ir_a_periodo(anio, cuat)

    def textos(self, tira):
        """(mes, puntos / meta, % del compromiso) de cada indicador; «—» y «sin registros» si el mes está vacío."""
        textos = []
        for c in tira.tarjetas():
            i = c.indicador
            ok = i.estado == "ok"
            textos.append((i.nombre, f"{i.puntos} / {i.meta} pts" if ok else "—",
                           i.porcentaje if ok else "sin registros"))
        return textos

    def mostrar(self):
        # Al mostrarse, la pestaña de Infoplazas carga y pinta su catálogo (showEvent -> load_data);
        # si otro test ya llenó ese catálogo, tarda ~30 s. La tira no la necesita.
        for clase in (informe.InfoplazasTabWidget, informe.RegionalesTabWidget):
            if hasattr(clase, "load_data"):
                p = patch.object(clase, "load_data", lambda *a, **k: None)
                p.start()
                self.addCleanup(p.stop)
        self.w.resize(1200, 900)
        self.w.show()
        self.addCleanup(self.w.hide)
        self.app.processEvents()
        self.app.processEvents()


class TiraMesesCapacitacionesTest(TiraMesesBase):
    def test_hay_una_tira_por_pestana_encima_del_formulario(self):
        w = self.w
        for tira, tab, form in [(w.tira_capacitaciones, w.tab_capacitaciones, w.form_box_cap),
                                (w.tira_actividades, w.tab_actividades, w.form_box_act),
                                (w.tira_cursos_virtuales, w.tab_cursos_virtuales, w.form_box_cv)]:
            lay = tab.layout()
            self.assertGreaterEqual(lay.indexOf(tira), 0)
            self.assertLess(lay.indexOf(tira), lay.indexOf(form))

    def test_meses_desde_septiembre_2026_hasta_el_mes_actual(self):
        self.cargar(2026, 3)
        meses = ["Septiembre", "Octubre", "Noviembre", "Diciembre"]
        self.assertEqual([t[0] for t in self.textos(self.w.tira_capacitaciones)], meses)
        self.assertEqual([t[0] for t in self.textos(self.w.tira_actividades)], meses)
        self.assertEqual([t[0] for t in self.textos(self.w.tira_cursos_virtuales)], meses)

    def test_mes_vacio_muestra_guion_y_sin_registros(self):
        self.cargar(2026, 3)
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[0], ("Septiembre", "—", "sin registros"))

    def test_exactamente_15_puntos_son_15_de_30_y_17_5_de_35(self):
        # 10 (3 + 3 + 4) + 5 (2 + 1 + 2)
        regs = [cap("Octubre", horas=5), cap("octubre", horas=1, categoria=CAT_OTRA, imparte="Institución aliada")]
        self.assertEqual(sum(informe.puntos_meta_capacitacion(c)[0] for c in regs), 15)
        self.cargar(2026, 3, caps=regs)
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[1],
                         ("Octubre", "15 / 30 pts", "17.5 % de 35 %"))

    def test_pasar_la_meta_queda_en_el_tope(self):
        self.cargar(2026, 3, caps=[cap("Noviembre", horas=5)] * 5)  # 10 pts cada una = 50
        tira = self.w.tira_capacitaciones
        self.assertEqual(self.textos(tira)[2], ("Noviembre", "50 / 30 pts", "35.0 % de 35 %"))
        barra = tira.tarjetas()[2].barra
        self.assertEqual(barra.value(), barra.maximum())

    def test_registros_sin_mes_no_cuentan(self):
        self.cargar(2026, 3, caps=[cap("Octubre", horas=5), cap("", horas=5), cap(None, horas=5)])
        textos = self.textos(self.w.tira_capacitaciones)
        self.assertEqual(textos[1][1], "10 / 30 pts")
        self.assertEqual([t[2] for t in textos if t[0] != "Octubre"], ["sin registros"] * 3)

    def test_mes_actual_con_chip_y_borde_resaltado(self):
        self.cargar(2026, 3)
        self.w.update_theme(False)
        tarjetas = self.w.tira_capacitaciones.tarjetas()
        self.assertEqual([c.chip_actual.isHidden() for c in tarjetas], [True, True, True, False])
        self.assertEqual(tarjetas[3].chip_actual.text(), "mes actual")
        self.assertIn("border: 1px solid #0284c7", tarjetas[3].styleSheet())
        self.assertNotIn("border: 1px solid #0284c7", tarjetas[0].styleSheet())

    def test_tema_oscuro_y_claro_cambian_los_colores(self):
        self.cargar(2026, 3)
        self.w.update_theme(True)
        oscuro = self.w.tira_capacitaciones.tarjetas()[0].styleSheet()
        self.w.update_theme(False)
        claro = self.w.tira_capacitaciones.tarjetas()[0].styleSheet()
        self.assertNotEqual(oscuro, claro)
        self.w.update_theme(True)
        self.assertEqual(self.w.tira_capacitaciones.tarjetas()[0].styleSheet(), oscuro)

    def test_oculta_antes_de_septiembre_2026_y_vuelve_a_aparecer(self):
        # T10: sin las tarjetas KPI, la barra de Capacitaciones queda solo con sus totales (ver barra_compacta);
        # Actividades y Cursos Virtuales no mostraban nada antes y siguen sin mostrarlo
        self.cargar(2026, 2)
        w = self.w
        self.assertTrue(w.tira_actividades.isHidden())
        self.assertTrue(w.tira_cursos_virtuales.isHidden())
        self.assertEqual(w.tira_capacitaciones.tarjetas(), [])
        self.assertTrue(w.tira_capacitaciones.lbl_meta.isHidden())
        self.assertEqual(self.consultas, [])
        self.cargar(2026, 3)
        tiras = (w.tira_capacitaciones, w.tira_actividades, w.tira_cursos_virtuales)
        self.assertFalse(any(t.isHidden() for t in tiras))
        self.assertFalse(any(t.lbl_meta.isHidden() for t in tiras))

    def test_actualiza_al_agregar_editar_y_eliminar(self):
        self.cargar(2026, 3)
        w = self.w
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Octubre"))
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Excel")
        w.spin_cap_horas.setValue(2)
        w.combo_cap_imparte.setCurrentIndex(1)  # Dinamizador: 3 + 2 + 4 = 9
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 1)
        self.assertEqual(self.textos(w.tira_capacitaciones)[1], ("Octubre", "9 / 30 pts", "10.5 % de 35 %"))
        # editar: pasa a 3 h -> 3 + 3 + 4 = 10
        w._on_table_cap_double_clicked(w.table_cap.model().index(0, w._cap_cols["tema"]))
        w.spin_cap_horas.setValue(3)
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 1)
        self.assertEqual(self.textos(w.tira_capacitaciones)[1][1], "10 / 30 pts")
        # eliminar
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_capacitacion(0)
        self.assertEqual(self.textos(w.tira_capacitaciones)[1], ("Octubre", "—", "sin registros"))

    def test_no_consulta_la_nube_por_cada_cambio(self):
        self.cargar(2026, 3)
        self.w.render_capacitaciones_tabla([cap("Octubre")])
        self.w.render_actividades_tabla([act("Octubre")])
        self.assertEqual(self.consultas, [])


class TiraMesesActividadesYVirtualesTest(TiraMesesBase):
    def test_actividades_meta_10_valor_15(self):
        self.cargar(2026, 3, acts=[act("Noviembre", horas=2)])  # 2 + 2 + 3 = 7
        self.assertEqual(self.textos(self.w.tira_actividades)[2], ("Noviembre", "7 / 10 pts", "10.5 % de 15 %"))
        self.assertEqual(self.textos(self.w.tira_actividades)[0], ("Septiembre", "—", "sin registros"))

    def test_actividades_actualiza_al_agregar(self):
        self.cargar(2026, 3)
        w = self.w
        w.combo_act_categoria.setCurrentIndex(w.combo_act_categoria.findText(CAT_ACT))
        w.txt_act_nombre.setText("feria")
        w.combo_act_mes.setCurrentIndex(w.combo_act_mes.findText("Diciembre"))
        w.combo_act_responsable.setCurrentIndex(2)  # Institución aliada
        w.spin_act_horas.setValue(3)  # 2 + 3 + 2 = 7
        w.agregar_actividad()
        self.assertEqual(w.table_act.rowCount(), 1)
        self.assertEqual(self.textos(w.tira_actividades)[3], ("Diciembre", "7 / 10 pts", "10.5 % de 15 %"))

    def test_virtuales_meta_40_valor_15(self):
        # 6 (2 + 2 + 2) + 6 (2 + 3 + 1)
        self.cargar(2026, 3, cvs=[cv("Octubre"), cv("Octubre", horas=60, participante="Usuario de la Infoplaza")])
        self.assertEqual(self.textos(self.w.tira_cursos_virtuales)[1], ("Octubre", "12 / 40 pts", "4.5 % de 15 %"))

    def test_virtuales_actualiza_al_agregar(self):
        self.cargar(2026, 3)
        w = self.w
        w.combo_cv_mes.setCurrentIndex(w.combo_cv_mes.findText("Septiembre"))
        w.combo_cv_categoria.setCurrentIndex(w.combo_cv_categoria.findText(CAT_TEC))
        w.txt_cv_curso.setText("excel")
        w.combo_cv_plataforma.setCurrentIndex(1)
        w.spin_cv_horas.setValue(12)
        w.combo_cv_participante.setCurrentIndex(2)  # Dinamizador -> 6
        w.agregar_curso_virtual()
        self.assertEqual(w.table_cv.rowCount(), 1)
        self.assertEqual(self.textos(w.tira_cursos_virtuales)[0], ("Septiembre", "6 / 40 pts", "2.3 % de 15 %"))


class TiraMesesOtrosCuatrimestresTest(TiraMesesBase):
    hoy = HOY_MAR_2027

    def test_meses_de_otros_cuatrimestres_vienen_de_la_nube(self):
        self.nube[(2026, 3)] = {"capacitaciones": [cap("Octubre", horas=5), cap("Diciembre", horas=5)],
                                "otras_actividades": [act("Noviembre")],
                                "cursos_virtuales": [cv("Septiembre")]}
        self.cargar(2027, 1, caps=[cap("Febrero", horas=5)])
        self.assertEqual(self.consultas, [(7, 2026, 3)])
        tira = self.w.tira_capacitaciones
        self.assertEqual([t[0] for t in self.textos(tira)],
                         ["Septiembre", "Octubre", "Noviembre", "Diciembre", "Enero", "Febrero", "Marzo"])
        self.assertEqual(self.textos(tira)[0][1:], ("—", "sin registros"))
        self.assertEqual(self.textos(tira)[1][1:], ("10 / 30 pts", "11.7 % de 35 %"))
        self.assertEqual(self.textos(tira)[3][1], "10 / 30 pts")
        self.assertEqual(self.textos(tira)[5][1], "10 / 30 pts")   # Febrero: tablas locales
        self.assertEqual(self.textos(self.w.tira_actividades)[2][1], "7 / 10 pts")
        self.assertEqual(self.textos(self.w.tira_cursos_virtuales)[0][1], "6 / 40 pts")

    def test_un_cuatrimestre_se_consulta_una_vez_y_se_reusa_al_volver(self):
        self.nube[(2026, 3)] = {"capacitaciones": [cap("Octubre", horas=5)]}
        self.cargar(2027, 1)
        self.w.render_capacitaciones_tabla([cap("Enero", horas=5)])
        self.w.render_actividades_tabla([])
        self.assertEqual(self.consultas, [(7, 2026, 3)])
        self.ir_a_periodo(2026, 3)      # ahora 2027-C1 es "otro": usa lo que ya tenía en las tablas
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[4], ("Enero", "10 / 30 pts", "11.7 % de 35 %"))
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.consultas, [(7, 2026, 3)])

    def test_error_de_la_nube_muestra_los_meses_como_vacios_y_no_rompe(self):
        self.nube[(2026, 3)] = (None, "sin red")
        self.cargar(2027, 1, caps=[cap("Enero", horas=5)])
        textos = self.textos(self.w.tira_capacitaciones)
        self.assertEqual([t[1:] for t in textos[:4]], [("—", "sin registros")] * 4)
        self.assertEqual(textos[4][1], "10 / 30 pts")

    def test_excepcion_de_la_nube_muestra_los_meses_como_vacios_y_no_rompe(self):
        self.nube[(2026, 3)] = RuntimeError("timeout")
        self.cargar(2027, 1)
        textos = self.textos(self.w.tira_actividades)
        self.assertEqual(textos[0][1:], ("—", "sin registros"))
        self.assertEqual(textos[4][1:], ("—", "sin registros"))

    def test_mientras_baja_muestra_el_mes_como_vacio_y_se_completa_al_llegar(self):
        iniciados = []
        with patch.object(informe.InformeCuatrimestralTiraMesesThread, "start",
                          lambda hilo: iniciados.append(hilo)):
            self.cargar(2027, 1)
        self.assertEqual(len(iniciados), 1)
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[0][1:], ("—", "sin registros"))
        self.nube[(2026, 3)] = {"capacitaciones": [cap("Septiembre", horas=5)]}
        iniciados[0].run()
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[0][1:], ("10 / 30 pts", "11.7 % de 35 %"))

    def test_sin_infoplaza_no_consulta_y_los_otros_meses_se_ven_vacios(self):
        self.ir_a_periodo(2027, 1)
        self.assertEqual(self.consultas, [])
        self.assertEqual(self.textos(self.w.tira_capacitaciones)[0][1:], ("—", "sin registros"))

    def test_el_hilo_emite_el_resultado_con_el_cuatrimestre_pedido(self):
        self.nube[(2026, 3)] = {"capacitaciones": [cap("Octubre")]}
        recibido = []
        hilo = informe.InformeCuatrimestralTiraMesesThread("7", 2026, 3)
        hilo.datos_listos.connect(lambda *a: recibido.append(a))
        hilo.run()
        self.assertEqual(recibido[0][:3], ("7", 2026, 3))
        self.assertEqual(recibido[0][3]["capacitaciones"], [cap("Octubre")])
        self.assertEqual(recibido[0][4], "")


class TiraMesesVistaTest(TiraMesesBase):
    hoy = HOY_MAR_2027

    def visibles(self, tira):
        return [t.indicador.nombre for t in tira.tarjetas() if not t.isHidden()]

    def test_cuatro_indicadores_visibles_y_abre_en_el_mes_actual(self):
        self.cargar(2027, 1)
        self.mostrar()
        tira = self.w.tira_capacitaciones
        self.assertEqual(len(tira.tarjetas()), 7)
        self.assertEqual(self.visibles(tira), ["Diciembre", "Enero", "Febrero", "Marzo"])
        self.assertFalse(tira.btn_anterior.isHidden())
        self.assertTrue(tira.btn_anterior.isEnabled())
        self.assertFalse(tira.btn_siguiente.isEnabled())   # ya está en el mes actual
        # el mes actual (el último) queda a la vista
        ultima = tira.tarjetas()[-1]
        self.assertTrue(ultima.isVisible())
        self.assertLessEqual(ultima.mapTo(tira, ultima.rect().bottomRight()).x(), tira.width())

    def test_las_flechas_recorren_los_meses_anteriores(self):
        self.cargar(2027, 1)
        self.mostrar()
        tira = self.w.tira_capacitaciones
        for _ in range(3):
            tira.btn_anterior.click()
        self.assertEqual(self.visibles(tira), ["Septiembre", "Octubre", "Noviembre", "Diciembre"])
        self.assertFalse(tira.btn_anterior.isEnabled())

    def test_actualizar_en_vivo_no_devuelve_el_desplazamiento_al_final(self):
        self.cargar(2027, 1)
        self.mostrar()
        tira = self.w.tira_capacitaciones
        for _ in range(3):
            tira.btn_anterior.click()
        self.w.render_capacitaciones_tabla([cap("Enero", horas=5)])
        self.assertEqual(self.visibles(tira), ["Septiembre", "Octubre", "Noviembre", "Diciembre"])
        self.assertEqual(self.textos(tira)[4][1], "10 / 30 pts")

    def test_con_cuatro_meses_no_hay_flechas(self):
        self.hoy = HOY_DIC_2026
        self.cargar(2026, 3)
        self.mostrar()
        tira = self.w.tira_capacitaciones
        self.assertTrue(tira.btn_anterior.isHidden())
        self.assertTrue(tira.btn_siguiente.isHidden())
        self.assertEqual(len(self.visibles(tira)), 4)


def aviso_visible(tira):
    """Texto del aviso de registros sin completar de la barra, o None si está oculto."""
    return None if tira.btn_aviso.isHidden() else tira.btn_aviso.text()


# T10 (S12f): un solo aviso, con el mismo texto sea cual sea la cantidad; reemplaza el «N registros sin mes»
AVISO = "⚠ Registros sin completar: complétalos para que sumen"


class TiraMesesRevisionT9Test(TiraMesesBase):
    """T9 (S11), revisado en T10 (S12): sin extras ni huecos, y un aviso cuando hay registros sin completar."""

    def tiras(self):
        w = self.w
        return {"cap": w.tira_capacitaciones, "act": w.tira_actividades, "cv": w.tira_cursos_virtuales}

    # --- se quitan los tres extras que no están en el mockup ---

    def test_la_tira_no_trae_titulo_ni_estados_ni_anio(self):
        self.hoy = HOY_MAR_2027
        self.nube[(2026, 3)] = (None, "sin red")
        self.cargar(2027, 1, caps=[cap("Enero")], acts=[act("Enero")], cvs=[cv("Enero")])
        for tira in self.tiras().values():
            textos = [lbl.text() for lbl in tira.findChildren(QLabel)]
            for prohibido in ("cargando", "sin datos", "2026", "2027"):
                self.assertFalse([t for t in textos if prohibido in t], f"{prohibido!r} en {textos}")
            self.assertFalse(hasattr(tira, "lbl_titulo"))
            self.assertEqual([t.lbl_mes.text() for t in tira.tarjetas()],
                             ["Sep", "Oct", "Nov", "Dic", "Ene", "Feb", "Mar"])

    # --- aviso de registros sin completar (los sin mes cuentan) ---

    def test_aviso_oculto_si_todos_los_registros_traen_mes(self):
        self.cargar(2026, 3, caps=[cap("Octubre")], acts=[act("Octubre")], cvs=[cv("Octubre")])
        for tira in self.tiras().values():
            self.assertIsNone(aviso_visible(tira))

    def test_aviso_igual_en_cada_pestana_sin_importar_la_cantidad(self):
        self.cargar(2026, 3, caps=[cap(""), cap(None), cap("Octubre")],
                    acts=[act(None), act("Octubre")], cvs=[cv(None), cv(""), cv(None), cv("Octubre")])
        for tira in self.tiras().values():
            self.assertEqual(aviso_visible(tira), AVISO)

    def test_aviso_no_cambia_lo_que_suman_los_meses(self):
        self.cargar(2026, 3, caps=[cap("Octubre", horas=5), cap("", horas=5)])
        textos = self.textos(self.w.tira_capacitaciones)
        self.assertEqual(textos[1][1], "10 / 30 pts")
        self.assertEqual([t[2] for t in textos if t[0] != "Octubre"], ["sin registros"] * 3)
        self.assertEqual(aviso_visible(self.w.tira_capacitaciones), AVISO)

    def test_aviso_se_actualiza_al_cargar_borrar_y_reemplazar_registros(self):
        self.cargar(2026, 3, caps=[cap("")], cvs=[cv(None)])
        w = self.w
        self.assertEqual(aviso_visible(w.tira_capacitaciones), AVISO)
        w.render_capacitaciones_tabla([cap(""), cap(""), cap(None)])
        self.assertEqual(aviso_visible(w.tira_capacitaciones), AVISO)
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_capacitacion(0)
            self.assertEqual(aviso_visible(w.tira_capacitaciones), AVISO)
            w.eliminar_capacitacion(0)
            w.eliminar_capacitacion(0)
        self.assertIsNone(aviso_visible(w.tira_capacitaciones))
        # cursos virtuales: borrar el único registro sin mes oculta el aviso
        self.assertEqual(aviso_visible(w.tira_cursos_virtuales), AVISO)
        with patch.object(w, "_confirmar_eliminacion", return_value=True):
            w.eliminar_curso_virtual(0)
        self.assertIsNone(aviso_visible(w.tira_cursos_virtuales))

    def test_aviso_de_actividades_desaparece_al_completar_el_mes_editando(self):
        sin_mes = {**act(None), "horas": None, "responsable": None}
        self.cargar(2026, 3, acts=[sin_mes, act("Octubre")])
        w = self.w
        self.assertEqual(aviso_visible(w.tira_actividades), AVISO)
        w._on_table_act_double_clicked(w.table_act.model().index(0, w._act_cols["actividad"]))
        w.combo_act_categoria.setCurrentIndex(w.combo_act_categoria.findText(CAT_ACT))
        w.combo_act_mes.setCurrentIndex(w.combo_act_mes.findText("Noviembre"))
        w.combo_act_responsable.setCurrentIndex(1)
        w.spin_act_horas.setValue(2)
        w.agregar_actividad()
        self.assertIsNone(w.edit_row_act_idx)
        self.assertIsNone(aviso_visible(w.tira_actividades))
        self.assertEqual(self.textos(w.tira_actividades)[2][1], "7 / 10 pts")

    def test_aviso_oculto_antes_de_septiembre_2026(self):
        self.cargar(2026, 2, caps=[cap("")])
        self.assertIsNone(aviso_visible(self.w.tira_capacitaciones))
        self.cargar(2026, 3, caps=[cap("")])
        self.assertEqual(aviso_visible(self.w.tira_capacitaciones), AVISO)
        self.cargar(2026, 2, caps=[cap("")])
        self.assertIsNone(aviso_visible(self.w.tira_capacitaciones))

    def test_aviso_tiene_color_legible_en_tema_oscuro_y_claro(self):
        self.cargar(2026, 3, caps=[cap("")])
        boton = self.w.tira_capacitaciones.btn_aviso
        self.w.update_theme(True)
        oscuro = boton.styleSheet()
        self.w.update_theme(False)
        claro = boton.styleSheet()
        self.assertNotEqual(oscuro, claro)
        self.w.update_theme(True)
        self.assertEqual(boton.styleSheet(), oscuro)


class DisposicionRevisionT9Test(TiraMesesBase):
    """T9 (S11), revisado en T10: sin huecos alrededor de la barra, combos de «Mes» y columna «Mes» sin recortes."""

    HUECO_MAXIMO = 24   # separación normal entre bloques (10 px) con margen para el aviso de una línea

    CAJAS = {"cap": "form_box_cap", "act": "form_box_act", "cv": "form_box_cv"}

    def setUp(self):
        super().setUp()
        self.cargar(2026, 3,
                    caps=[cap("Septiembre"), cap("")],
                    acts=[act("Diciembre"), {**act(None), "horas": None, "responsable": None}],
                    cvs=[cv("Septiembre"), cv(None)])
        self.w.update_theme(True)
        self.mostrar()

    def abrir(self, tab):
        self.w.tabs.setCurrentWidget(tab)
        self.app.processEvents()
        self.app.processEvents()

    def test_la_tira_queda_pegada_a_lo_de_arriba_y_al_formulario(self):
        w = self.w
        for tira, tab, form in [
                (w.tira_capacitaciones, w.tab_capacitaciones, w.form_box_cap),
                (w.tira_actividades, w.tab_actividades, w.form_box_act),
                (w.tira_cursos_virtuales, w.tab_cursos_virtuales, w.form_box_cv)]:
            self.abrir(tab)
            self.assertTrue(tira.isVisible())
            arriba = tira.mapTo(tab, tira.rect().topLeft()).y()   # T10: las tarjetas KPI y los rótulos ya no están
            abajo = form.mapTo(tab, form.rect().topLeft()).y() - tira.mapTo(tab, tira.rect().bottomLeft()).y()
            self.assertLessEqual(arriba, self.HUECO_MAXIMO, f"hueco sobre la tira de {tab.objectName() or tab}")
            self.assertLessEqual(abajo, self.HUECO_MAXIMO, f"hueco bajo la tira de {tab.objectName() or tab}")

    def test_la_tira_ocupa_solo_lo_que_necesita(self):
        self.abrir(self.w.tab_capacitaciones)
        tira = self.w.tira_capacitaciones
        self.assertIn(tira.height(), (tira.ALTO, tira.ALTO_DOS_FILAS))
        self.assertEqual(tira.sizePolicy().verticalPolicy(), tira.sizePolicy().Fixed)

    def test_combo_de_mes_muestra_el_nombre_completo_en_las_tres_pestanas(self):
        w = self.w
        for tab, combo in [(w.tab_capacitaciones, w.combo_cap_mes), (w.tab_actividades, w.combo_act_mes),
                           (w.tab_cursos_virtuales, w.combo_cv_mes)]:
            self.abrir(tab)
            fm = combo.fontMetrics()
            mas_largo = max(fm.horizontalAdvance(m) for m in reglas.MESES)
            # el texto cabe con el relleno (10 px a cada lado) y la flecha del combo
            self.assertGreaterEqual(combo.width(), mas_largo + 20 + 20)
            for i in range(combo.count()):
                self.assertGreaterEqual(combo.width(), fm.horizontalAdvance(combo.itemText(i)) + 40)
            self.assertEqual({combo.itemText(i) for i in range(combo.count())},
                             {"Septiembre", "Octubre", "Noviembre", "Diciembre"})

    def test_combo_de_mes_cabe_tambien_en_otros_cuatrimestres(self):
        self.cargar(2026, 1)
        for combo in (self.w.combo_cap_mes, self.w.combo_act_mes, self.w.combo_cv_mes):
            fm = combo.fontMetrics()
            self.assertGreaterEqual(combo.width(), fm.horizontalAdvance("Septiembre") + 40)

    def test_columna_mes_muestra_falta_completar_completo(self):
        w = self.w
        for tab, tabla, cols in [(w.tab_capacitaciones, w.table_cap, w._cap_cols),
                                 (w.tab_actividades, w.table_act, w._act_cols),
                                 (w.tab_cursos_virtuales, w.table_cv, w._cv_cols)]:
            self.abrir(tab)
            col = cols["mes"]
            fm = tabla.fontMetrics()
            ancho_texto = tabla.columnWidth(col) - 16   # relleno de la celda: 8 px a cada lado
            for texto in ("Falta completar", "Septiembre", "Diciembre"):
                self.assertEqual(fm.elidedText(texto, Qt.ElideRight, ancho_texto), texto, f"{tabla} {texto}")

    def test_las_celdas_de_mes_dicen_falta_completar_en_actividades_y_cursos(self):
        w = self.w
        self.assertEqual([w.table_act.item(r, w._act_cols["mes"]).text() for r in range(2)],
                         ["Diciembre", "Falta completar"])
        self.assertEqual([w.table_cv.item(r, w._cv_cols["mes"]).text() for r in range(2)],
                         ["Septiembre", "Falta completar"])

    def test_caja_de_cursos_virtuales_con_el_mismo_estilo_que_las_otras(self):
        w = self.w
        for oscuro in (True, False, True):
            w.update_theme(oscuro)
            estilos = {k: getattr(w, n).styleSheet() for k, n in self.CAJAS.items()}
            self.assertTrue(estilos["cap"])
            self.assertEqual(estilos["cv"], estilos["cap"])
            self.assertEqual(estilos["act"], estilos["cap"])

    def test_formulario_y_tabla_siguen_funcionando_con_el_ancho_nuevo(self):
        # PRESERVE: agregar un registro sigue dejando la fila y el mes en la tabla
        w = self.w
        self.abrir(w.tab_capacitaciones)
        w.combo_cap_mes.setCurrentIndex(w.combo_cap_mes.findText("Diciembre"))
        w.combo_cap_categoria.setCurrentIndex(w.combo_cap_categoria.findText(CAT_TEC))
        w.combo_cap_tema.setText("Excel")
        w.combo_cap_imparte.setCurrentIndex(1)
        w.agregar_capacitacion()
        self.assertEqual(w.table_cap.rowCount(), 3)
        meses = [w.table_cap.item(r, w._cap_cols["mes"]).text() for r in range(w.table_cap.rowCount())]
        self.assertEqual(meses, ["Septiembre", "Diciembre", ""])

