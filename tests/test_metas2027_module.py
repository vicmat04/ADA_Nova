"""Metas 2027 Etapa 2 (T5, S5/S6/S14): cascarón de la pantalla «Metas 2027».

Qt offscreen. Nada de red ni de la base real: los hilos de carga (`metas2027_datos`) y el del catálogo se
reemplazan por dobles que solo registran que se iniciaron; cada prueba decide cuándo «llegan» los datos.
«Hoy» y el reloj están fijados.
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PyQt5.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel  # noqa: E402

import metas2027_evaluacion as evaluacion  # noqa: E402
import metas2027_module as modulo  # noqa: E402
from metas2027_module import Metas2027Widget  # noqa: E402

HOY = date(2026, 12, 10)
AVISO = "Se evalúan 3 de 5 compromisos: por ahora el máximo posible es 65 %"
CATALOGO = [
    {"numero": 613, "nombre": "El Carate", "regional": "Los Santos", "cerrada": False},
    {"numero": 273, "nombre": "Boquete", "regional": "Chiriquí", "cerrada": False},
    {"numero": 4, "nombre": "Alanje", "regional": "Chiriquí", "cerrada": False},
]
LOCAL = {"capacitaciones": [{"mes": "Diciembre", "anio": 2026}], "virtuales": [], "actividades": []}
REMOTO = {"capacitaciones": [], "virtuales": [], "actividades": [{"mes": "Octubre", "anio": 2026}]}
DINAMIZADOR = ["Mi cumplimiento", "Acumulado", "Histórico 2025–2026", "Reglas y datos"]
GUERRERO = ["Vista nacional", "Detalle por Infoplaza", "Acumulado", "Histórico 2025–2026", "Reglas y datos"]


class HiloFalso(QObject):
    """Doble de un hilo de carga: guarda sus argumentos y no hace nada al iniciarse."""
    datos_listos = pyqtSignal(object, str)
    instancias = None

    def __init__(self, *args, parent=None, **kwargs):
        super().__init__(parent)
        self.args = args
        self.kwargs = kwargs
        self.iniciado = False
        type(self).instancias.append(self)

    def start(self):
        self.iniciado = True

    def entregar(self, datos=None, error=""):
        self.datos_listos.emit(datos, error)


def hilo_falso(nombre):
    return type(nombre, (HiloFalso,), {"instancias": []})


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Metas2027ShellBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.nacional = hilo_falso("NacionalFalso")
        self.infoplaza = hilo_falso("InfoplazaFalso")
        self.catalogo = hilo_falso("CatalogoFalso")
        self.historico = hilo_falso("HistoricoFalso")                # T9: histórico 2025-26 (`metas2027_datos.CargaHistoricoThread`)
        self.locales = MagicMock(return_value=LOCAL)
        self.datos = SimpleNamespace(CargaNacionalThread=self.nacional, CargaInfoplazaThread=self.infoplaza,
                                     CargaHistoricoThread=self.historico, registros_locales=self.locales)
        self.reloj = Reloj()
        self.hoy = HOY
        for parche in (
            patch.object(modulo, "_datos", lambda: self.datos),
            patch.object(modulo, "CatalogoThread", self.catalogo),
            patch.object(modulo, "hoy_actual", lambda: self.hoy),
            patch.object(modulo, "_reloj", self.reloj),
        ):
            parche.start()
            self.addCleanup(parche.stop)

    def crear(self, guerrero=False, usuario="613@infoplazas.org.pa", oscuro=False, **extra):
        main = MagicMock(spec=[])
        main.modo_guerrero_activo = guerrero
        main.is_dark_mode = oscuro
        if usuario is not None:
            main.current_username = usuario
        for k, v in extra.items():
            setattr(main, k, v)
        w = Metas2027Widget(main_app=main)
        self.addCleanup(w.close)
        return w

    @staticmethod
    def nombres(w):
        return [w.tabs.tabText(i) for i in range(w.tabs.count())]

    def con_catalogo(self, w):
        """Entrega el catálogo al hilo pendiente (si lo hay)."""
        self.assertTrue(self.catalogo.instancias, "no se pidió el catálogo")
        self.catalogo.instancias[-1].entregar(list(CATALOGO), "")
        return w


class PestanasPorRolTest(Metas2027ShellBase):
    def test_dinamizador_ve_cuatro_pestanas_en_orden(self):
        w = self.crear()
        self.assertEqual(self.nombres(w), DINAMIZADOR)
        self.assertEqual(w.claves_pestanas(), ["mes", "acu", "hist", "reglas"])
        self.assertEqual(w.pestana_actual(), "mes")

    def test_guerrero_ve_cinco_pestanas_en_orden(self):
        w = self.crear(guerrero=True)
        self.assertEqual(self.nombres(w), GUERRERO)
        self.assertEqual(w.claves_pestanas(), ["nac", "ip", "acu", "hist", "reglas"])
        self.assertEqual(w.pestana_actual(), "nac")

    def test_no_hay_pestana_desafio(self):
        for guerrero in (False, True):
            self.assertFalse(any("Desafío" in n for n in self.nombres(self.crear(guerrero=guerrero))))

    def test_cambiar_de_rol_reconstruye_las_pestanas(self):
        w = self.crear()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(self.nombres(w), GUERRERO)
        w.actualizar_modo_facilitador(False)
        self.assertEqual(self.nombres(w), DINAMIZADOR)

    def test_si_la_pestana_actual_ya_no_existe_va_a_la_primera(self):
        w = self.crear()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.pestana_actual(), "nac")
        w.seleccionar_pestana("ip")
        w.actualizar_modo_facilitador(False)
        self.assertEqual(w.pestana_actual(), "mes")

    def test_si_la_pestana_actual_sigue_existiendo_se_conserva(self):
        w = self.crear()
        w.seleccionar_pestana("hist")
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.pestana_actual(), "hist")
        self.assertEqual(w.tabs.tabText(w.tabs.currentIndex()), "Histórico 2025–2026")
        w.seleccionar_pestana("reglas")
        w.actualizar_modo_facilitador(False)
        self.assertEqual(w.pestana_actual(), "reglas")

    def test_rol_inicial_solo_con_true_real(self):
        self.assertEqual(self.nombres(self.crear(guerrero=MagicMock())), DINAMIZADOR)


class EncabezadoTest(Metas2027ShellBase):
    def test_titulo_y_aviso_exactos(self):
        w = self.crear()
        self.assertEqual(w.lbl_titulo.text(), "Metas 2027")
        self.assertEqual(w.lbl_aviso.text(), AVISO)
        self.assertEqual(evaluacion.AVISO_MAXIMO, AVISO)
        self.assertEqual(self.crear(guerrero=True).lbl_aviso.text(), AVISO)

    def test_subtitulo_dinamizador_con_numero_mientras_carga_el_catalogo(self):
        w = self.crear()
        w.refrescar()
        self.assertIn("N.º 613", w.lbl_subtitulo.text())

    def test_subtitulo_dinamizador_con_nombre_y_regional(self):
        w = self.crear()
        w.refrescar()
        self.con_catalogo(w)
        self.assertEqual(w.lbl_subtitulo.text(), "El Carate · N.º 613 · Regional Los Santos")

    def test_subtitulo_guerrero(self):
        w = self.crear(guerrero=True)
        self.assertEqual(w.lbl_subtitulo.text(), "Modo Guerrero · todas las Infoplazas")

    def test_subtitulo_cambia_con_el_rol(self):
        w = self.crear()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.lbl_subtitulo.text(), "Modo Guerrero · todas las Infoplazas")
        w.actualizar_modo_facilitador(False)
        self.assertIn("613", w.lbl_subtitulo.text())

    def test_infoplaza_sale_del_usuario_cargado_como_el_informe(self):
        w = self.crear(usuario="273@infoplazas.org.pa")
        w.refrescar()
        self.assertIn("N.º 273", w.lbl_subtitulo.text())
        self.assertEqual(self.infoplaza.instancias[0].args[0], 273)

    def test_usuario_en_estado_de_carga_cae_al_informe(self):
        informe = SimpleNamespace(infoplaza_id="88")
        w = self.crear(usuario="Esperando Sincronización...", tab_informe_cuatrimestral=informe)
        w.refrescar()
        self.assertIn("N.º 88", w.lbl_subtitulo.text())

    def test_sin_infoplaza_identificable_estado_vacio(self):
        w = self.crear(usuario="Esperando Sincronización...")
        w.refrescar()
        estado, texto = w.estado_pestana("mes")
        self.assertEqual(estado, "vacio")
        self.assertEqual(texto, "No se pudo identificar la Infoplaza")
        self.assertEqual(self.infoplaza.instancias, [])


class SelectorDeMesTest(Metas2027ShellBase):
    ETIQUETAS = ["Septiembre 2026", "Octubre 2026", "Noviembre 2026", "Diciembre 2026 (en curso)"]

    def test_meses_hasta_hoy_con_el_actual_por_defecto(self):
        w = self.crear()
        textos = [w.combo_mes.itemText(i) for i in range(w.combo_mes.count())]
        self.assertEqual(textos, self.ETIQUETAS)
        self.assertEqual(w.combo_mes.currentText(), "Diciembre 2026 (en curso)")
        self.assertEqual(w.mes_seleccionado(), (2026, 12))

    def test_no_lista_meses_posteriores_a_hoy(self):
        self.hoy = date(2026, 10, 31)
        w = self.crear()
        self.assertEqual([w.combo_mes.itemText(i) for i in range(w.combo_mes.count())],
                         ["Septiembre 2026", "Octubre 2026 (en curso)"])
        self.assertEqual(w.mes_seleccionado(), (2026, 10))

    def test_cruza_de_anio(self):
        self.hoy = date(2027, 2, 3)
        w = self.crear()
        self.assertEqual(w.combo_mes.count(), 6)
        self.assertEqual(w.combo_mes.itemText(5), "Febrero 2027 (en curso)")

    def test_visible_solo_en_mi_cumplimiento_vista_nacional_y_detalle(self):
        w = self.crear()
        for clave, visible in (("mes", True), ("hist", False), ("reglas", False)):
            w.seleccionar_pestana(clave)
            self.assertEqual(w.combo_mes.isVisibleTo(w), visible, clave)
        w.actualizar_modo_facilitador(True)
        for clave, visible in (("nac", True), ("ip", True), ("acu", False), ("hist", False), ("reglas", False)):
            w.seleccionar_pestana(clave)
            self.assertEqual(w.combo_mes.isVisibleTo(w), visible, clave)

    def test_selector_de_infoplaza_solo_en_detalle_por_infoplaza(self):
        w = self.crear()
        for clave in w.claves_pestanas():
            w.seleccionar_pestana(clave)
            self.assertFalse(w.combo_infoplaza.isVisibleTo(w), clave)
        w.actualizar_modo_facilitador(True)
        for clave in w.claves_pestanas():
            w.seleccionar_pestana(clave)
            self.assertEqual(w.combo_infoplaza.isVisibleTo(w), clave == "ip", clave)

    def test_elegir_mes_vuelve_a_pintar_sin_nueva_descarga(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        with patch.object(Metas2027Widget, "_render_mi_cumplimiento", autospec=True,
                          side_effect=lambda self_, ctx: QLabel("x")) as render:
            w.combo_mes.setCurrentIndex(1)
        self.assertEqual(w.mes_seleccionado(), (2026, 10))
        self.assertEqual(render.call_args[0][1].mes, (2026, 10))
        self.assertEqual(len(self.infoplaza.instancias), 1)

    def test_al_pasar_de_mes_el_nuevo_mes_actual_es_el_predeterminado(self):
        w = self.crear()
        w.refrescar()
        self.hoy = date(2027, 1, 2)
        w.refrescar()
        self.assertEqual(w.mes_seleccionado(), (2027, 1))
        self.assertEqual(w.combo_mes.count(), 5)

    def test_refrescar_conserva_el_mes_elegido(self):
        w = self.crear()
        w.combo_mes.setCurrentIndex(0)
        w.refrescar()
        self.assertEqual(w.mes_seleccionado(), (2026, 9))

    def test_antes_de_septiembre_2026_estado_vacio_sin_cargas(self):
        self.hoy = date(2026, 8, 31)
        w = self.crear()
        w.refrescar()
        self.assertEqual(w.combo_mes.count(), 0)
        self.assertIsNone(w.mes_seleccionado())
        estado, texto = w.estado_pestana("mes")
        self.assertEqual(estado, "vacio")
        self.assertIn("septiembre 2026", texto)
        self.assertEqual(self.infoplaza.instancias, [])


class EstadosDeCargaTest(Metas2027ShellBase):
    def test_cargando_luego_datos_luego_error_en_mi_cumplimiento(self):
        w = self.crear()
        self.assertEqual(w.estado_pestana("mes")[0], "cargando")      # aún no se ha pedido nada
        w.refrescar()
        self.assertEqual(len(self.infoplaza.instancias), 1)
        self.assertTrue(self.infoplaza.instancias[0].iniciado)
        self.assertEqual(w.estado_pestana("mes")[0], "cargando")
        self.assertIn("Cargando", w.estado_pestana("mes")[1])
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        self.assertEqual(w.estado_pestana("mes")[0], "contenido")
        # Un error posterior reemplaza lo mostrado: nunca números a medias.
        w.refrescar()
        self.infoplaza.instancias[1].entregar(None, "sin red")
        estado, texto = w.estado_pestana("mes")
        self.assertEqual(estado, "error")
        self.assertIn("sin red", texto)

    def test_error_ofrece_reintentar_y_vuelve_a_cargar(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[0].entregar(None, "HTTP 500")
        pagina = w.pagina("mes")
        self.assertTrue(pagina.btn_reintentar.isVisibleTo(w))
        pagina.btn_reintentar.click()
        self.assertEqual(len(self.infoplaza.instancias), 2)
        self.assertEqual(w.estado_pestana("mes")[0], "cargando")
        self.infoplaza.instancias[1].entregar(REMOTO, "")
        self.assertEqual(w.estado_pestana("mes")[0], "contenido")
        self.assertFalse(pagina.btn_reintentar.isVisibleTo(w))

    def test_el_contenido_recibe_el_contexto_de_la_vista(self):
        w = self.crear()
        w.refrescar()
        recibido = []
        with patch.object(Metas2027Widget, "_render_mi_cumplimiento", autospec=True,
                          side_effect=lambda self_, ctx: recibido.append(ctx) or QLabel("vista")):
            self.infoplaza.instancias[0].entregar(REMOTO, "")
        ctx = recibido[-1]
        self.assertEqual(ctx.hoy, HOY)
        self.assertEqual(ctx.mes, (2026, 12))
        self.assertEqual(ctx.registros, REMOTO)
        self.assertFalse(ctx.es_guerrero)
        self.assertFalse(ctx.oscuro)
        self.assertEqual(ctx.infoplaza["numero"], 613)

    def test_el_widget_devuelto_por_el_render_es_el_cuerpo_de_la_pestana(self):
        w = self.crear()
        w.refrescar()
        cuerpo = QLabel("cuerpo de prueba")
        with patch.object(Metas2027Widget, "_render_mi_cumplimiento", autospec=True,
                          side_effect=lambda self_, ctx: cuerpo):
            self.infoplaza.instancias[0].entregar(REMOTO, "")
        self.assertIs(w.pagina("mes").cuerpo(), cuerpo)

    def test_ya_no_queda_ningun_marcador_en_construccion(self):
        """T10 llena la última pestaña pendiente: ninguna pestaña de ningún rol muestra «en construcción»."""
        for guerrero in (False, True):
            w = self.crear(guerrero=guerrero)
            w.refrescar()
            w.seleccionar_pestana("reglas")
            textos = [lbl.text() for lbl in w.pagina("reglas").findChildren(QLabel)]
            self.assertFalse(any("en construcción" in t.lower() for t in textos), textos)
            self.assertEqual(type(w.pagina("reglas").cuerpo()).__name__, "VistaReglas")

    def test_reglas_no_carga_nada_y_el_historico_pide_solo_el_suyo(self):
        w = self.crear()
        w.refrescar()
        n = len(self.infoplaza.instancias)
        w.seleccionar_pestana("reglas")
        self.assertEqual(w.estado_pestana("reglas")[0], "contenido")
        self.assertEqual(self.historico.instancias, [])
        w.seleccionar_pestana("hist")                                    # T9: lo baja en segundo plano (ver test_metas2027_historico_vista)
        self.assertEqual(w.estado_pestana("hist")[0], "cargando")
        self.assertEqual(len(self.historico.instancias), 1)
        self.assertEqual(len(self.infoplaza.instancias), n)              # sin descargas de Metas 2027 por el histórico

    def test_historico_de_un_dinamizador_sin_infoplaza_es_vacio(self):
        w = self.crear(usuario=None)
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.assertEqual(w.estado_pestana("hist")[0], "vacio")
        w.seleccionar_pestana("reglas")
        self.assertEqual(w.estado_pestana("reglas")[0], "contenido")


class OrigenDeLosDatosTest(Metas2027ShellBase):
    def test_dinamizador_usa_locales_para_su_cuatrimestre_y_supabase_para_el_resto(self):
        w = self.crear()
        w.refrescar()
        hilo = self.infoplaza.instancias[0]
        numero, hoy, locales = hilo.args[:3]
        self.assertEqual((numero, hoy), (613, HOY))
        self.assertEqual(locales, {(2026, 3): LOCAL})          # solo el cuatrimestre del mes actual
        self.locales.assert_called_once_with(613, 2026, 3)
        self.assertEqual(self.nacional.instancias, [])

    def test_usa_el_cuatrimestre_cargado_en_el_informe_si_esta_en_el_rango(self):
        self.hoy = date(2027, 2, 3)
        informe = SimpleNamespace(current_anio=2026, current_cuatrimestre=3)
        w = self.crear(tab_informe_cuatrimestral=informe)
        w.refrescar()
        self.assertEqual(list(self.infoplaza.instancias[0].args[2]), [(2026, 3)])
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        informe.current_anio, informe.current_cuatrimestre = 2027, 1
        w.refrescar()
        self.assertEqual(list(self.infoplaza.instancias[1].args[2]), [(2027, 1)])

    def test_un_periodo_del_informe_fuera_del_rango_cae_al_del_mes_actual(self):
        informe = SimpleNamespace(current_anio=2025, current_cuatrimestre=1)
        w = self.crear(tab_informe_cuatrimestral=informe)
        w.refrescar()
        self.assertEqual(list(self.infoplaza.instancias[0].args[2]), [(2026, 3)])

    def test_si_falla_la_lectura_local_se_carga_todo_de_supabase(self):
        self.locales.side_effect = RuntimeError("bd bloqueada")
        w = self.crear()
        w.refrescar()
        self.assertFalse(self.infoplaza.instancias[0].args[2])
        self.assertEqual(w.estado_pestana("mes")[0], "cargando")

    def test_guerrero_en_vista_nacional_carga_lo_nacional_y_nada_mas(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertEqual(self.nacional.instancias[0].args[0], HOY)
        self.assertEqual(self.infoplaza.instancias, [])
        self.assertEqual(self.catalogo.instancias, [])       # lo nacional ya trae el catálogo
        self.assertEqual(w.estado_pestana("nac")[0], "cargando")
        datos = SimpleNamespace(infoplazas=list(CATALOGO), registros={}, periodos=[(2026, 3)])
        self.nacional.instancias[0].entregar(datos, "")
        self.assertEqual(w.estado_pestana("nac")[0], "contenido")

    def test_acumulado_comparte_la_carga_nacional(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        datos = SimpleNamespace(infoplazas=list(CATALOGO), registros={}, periodos=[])
        self.nacional.instancias[0].entregar(datos, "")
        w.seleccionar_pestana("acu")
        self.assertEqual(w.estado_pestana("acu")[0], "contenido")
        self.assertEqual(len(self.nacional.instancias), 1)

    def test_error_nacional_se_muestra_en_vista_nacional_y_acumulado(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        self.nacional.instancias[0].entregar(None, "catálogo incompleto")
        for clave in ("nac", "acu"):
            w.seleccionar_pestana(clave)
            estado, texto = w.estado_pestana(clave)
            self.assertEqual(estado, "error", clave)
            self.assertIn("catálogo incompleto", texto)

    def test_detalle_por_infoplaza_pide_el_catalogo_y_llena_el_selector(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.assertEqual(w.estado_pestana("ip")[0], "cargando")
        self.assertEqual(len(self.catalogo.instancias), 1)
        self.con_catalogo(w)
        textos = [w.combo_infoplaza.itemText(i) for i in range(w.combo_infoplaza.count())]
        self.assertEqual(sorted(textos), sorted(["El Carate — Los Santos", "Boquete — Chiriquí", "Alanje — Chiriquí"]))
        # por defecto, la Infoplaza cargada en la app
        self.assertEqual(w.combo_infoplaza.currentText(), "El Carate — Los Santos")
        self.assertEqual(w.infoplaza_seleccionada(), 613)

    def test_elegir_otra_infoplaza_la_baja_de_supabase_sin_locales(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.con_catalogo(w)
        self.infoplaza.instancias[0].entregar(LOCAL, "")           # la cargada (613)
        self.assertEqual(self.infoplaza.instancias[0].args[0], 613)
        self.assertTrue(self.infoplaza.instancias[0].args[2])      # la propia usa lo local (D14)
        indice = w.combo_infoplaza.findText("Boquete — Chiriquí")
        w.combo_infoplaza.setCurrentIndex(indice)
        self.assertEqual(w.infoplaza_seleccionada(), 273)
        self.assertEqual(len(self.infoplaza.instancias), 2)
        otro = self.infoplaza.instancias[1]
        self.assertEqual(otro.args[0], 273)
        self.assertFalse(otro.args[2])
        self.assertEqual(w.estado_pestana("ip")[0], "cargando")
        otro.entregar(REMOTO, "")
        self.assertEqual(w.estado_pestana("ip")[0], "contenido")
        self.assertEqual(self.locales.call_count, 1)

    def test_error_del_catalogo_en_detalle_por_infoplaza(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.catalogo.instancias[-1].entregar(None, "sin red")
        estado, texto = w.estado_pestana("ip")
        self.assertEqual(estado, "error")
        self.assertIn("sin red", texto)
        w.pagina("ip").btn_reintentar.click()
        self.assertEqual(len(self.catalogo.instancias), 2)

    def test_catalogo_vacio_es_estado_vacio(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.catalogo.instancias[-1].entregar([], "")
        self.assertEqual(w.estado_pestana("ip")[0], "vacio")

    def test_abrir_detalle_infoplaza_desde_otras_vistas(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.con_catalogo(w)
        w.seleccionar_pestana("nac")
        w.abrir_detalle_infoplaza(4)
        self.assertEqual(w.pestana_actual(), "ip")
        self.assertEqual(w.infoplaza_seleccionada(), 4)
        self.assertEqual(w.combo_infoplaza.currentText(), "Alanje — Chiriquí")
        self.assertEqual(self.infoplaza.instancias[-1].args[0], 4)


class RefrescoSinDuplicadosTest(Metas2027ShellBase):
    def test_refrescar_con_una_carga_en_curso_no_crea_otro_hilo(self):
        w = self.crear()
        w.refrescar()
        w.refrescar()
        w.refrescar()
        self.assertEqual(len(self.infoplaza.instancias), 1)
        self.assertEqual(len(self.catalogo.instancias), 1)

    def test_mostrar_la_pagina_refresca_una_sola_vez_por_aparicion(self):
        w = self.crear()
        w.show()
        self.assertEqual(w.refrescos, 1)
        self.assertEqual(len(self.infoplaza.instancias), 1)
        w.hide()
        w.show()
        self.assertEqual(w.refrescos, 2)
        self.assertEqual(len(self.infoplaza.instancias), 1)       # la primera sigue en curso

    def test_lo_propio_se_vuelve_a_pedir_al_mostrarse_tras_terminar(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        w.refrescar()
        self.assertEqual(len(self.infoplaza.instancias), 2)       # puede haber ediciones nuevas en el Informe
        self.assertEqual(w.estado_pestana("mes")[0], "contenido")  # mientras tanto se sigue viendo lo anterior

    def test_lo_nacional_reciente_no_se_vuelve_a_descargar_pero_si_pasado_el_tiempo(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        datos = SimpleNamespace(infoplazas=list(CATALOGO), registros={}, periodos=[])
        self.nacional.instancias[0].entregar(datos, "")
        self.reloj.t += 60
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 1)
        self.reloj.t += modulo.VIGENCIA_REMOTO + 1
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 2)

    def test_un_error_se_reintenta_al_volver_a_mostrar(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        self.nacional.instancias[0].entregar(None, "sin red")
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 2)

    def test_cambiar_de_rol_con_la_pagina_visible_carga_la_nueva_pestana(self):
        w = self.crear()
        w.show()
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        w.actualizar_modo_facilitador(True)
        self.assertEqual(len(self.nacional.instancias), 1)

    def test_cambiar_de_rol_con_la_pagina_oculta_solo_precarga_lo_nacional(self):
        """T7b: con el Modo Guerrero recién activo se precarga lo nacional (una vez); nada más se descarga."""
        w = self.crear()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertEqual(self.infoplaza.instancias, [])
        w.actualizar_modo_facilitador(False)
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertEqual(self.infoplaza.instancias, [])

    def test_resultado_tardio_de_otra_infoplaza_no_pisa_la_vista_actual(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("ip")
        self.con_catalogo(w)
        w.combo_infoplaza.setCurrentIndex(w.combo_infoplaza.findText("Boquete — Chiriquí"))
        w.combo_infoplaza.setCurrentIndex(w.combo_infoplaza.findText("Alanje — Chiriquí"))
        primero, segundo, tercero = self.infoplaza.instancias[:3]
        self.assertEqual([h.args[0] for h in (primero, segundo, tercero)], [613, 273, 4])
        primero.entregar(REMOTO, "")
        self.assertEqual(w.estado_pestana("ip")[0], "cargando")     # sigue esperando a la 4
        tercero.entregar(LOCAL, "")
        self.assertEqual(w.estado_pestana("ip")[0], "contenido")


class TemaTest(Metas2027ShellBase):
    def test_cambiar_de_tema_cambia_el_estilo_y_el_contexto(self):
        w = self.crear(oscuro=False)
        w.refrescar()
        self.infoplaza.instancias[0].entregar(REMOTO, "")
        claro = w.styleSheet()
        self.assertIn("#0f172a", claro)
        recibido = []
        with patch.object(Metas2027Widget, "_render_mi_cumplimiento", autospec=True,
                          side_effect=lambda self_, ctx: recibido.append(ctx) or QLabel("v")):
            w.update_theme(True)
        self.assertTrue(w.is_dark_mode)
        self.assertNotEqual(w.styleSheet(), claro)
        self.assertTrue(recibido[-1].oscuro)
        w.update_theme(False)
        self.assertEqual(w.styleSheet(), claro)

    def test_tema_inicial_sale_de_la_ventana_principal(self):
        self.assertTrue(self.crear(oscuro=True).is_dark_mode)
        self.assertFalse(self.crear(oscuro=MagicMock()).is_dark_mode)

    def test_controles_de_38_px(self):
        w = self.crear(guerrero=True)
        self.assertEqual(w.combo_mes.minimumHeight(), 38)
        self.assertEqual(w.combo_infoplaza.minimumHeight(), 38)


class PreservaPlaceholderTest(Metas2027ShellBase):
    """PRESERVE: lo que ADA_Nova ya usa del marcador (T4) sigue funcionando."""

    def test_funciona_sin_ventana_principal(self):
        w = Metas2027Widget()
        w.refrescar()
        w.actualizar_modo_facilitador(True)
        w.update_theme(True)
        self.assertEqual(self.nombres(w), GUERRERO)
        self.assertEqual(w.estado_pestana("ip")[0], "cargando")

    def test_refrescar_cuenta_y_actualizar_modo_guarda_el_rol(self):
        w = self.crear()
        antes = w.refrescos
        w.refrescar()
        self.assertEqual(w.refrescos, antes + 1)
        w.actualizar_modo_facilitador(True)
        self.assertIs(w.modo_guerrero_activo, True)
        w.actualizar_modo_facilitador(MagicMock())
        self.assertIs(w.modo_guerrero_activo, False)

    def test_el_modulo_no_escribe_en_supabase_ni_importa_lo_pesado(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for prohibido in ("upsert", "POST", "PATCH", "DELETE", "requests", "urlopen"):
            self.assertNotIn(prohibido, fuente)
        lineas = [l for l in fuente.splitlines() if l.startswith(("import ", "from "))]
        self.assertFalse([l for l in lineas if "metas2027_datos" in l or "supabase" in l], lineas)


class AcumuladoDinamizadorTest(Metas2027ShellBase):
    """L11: "Acumulado también para el Dinamizador" (only its own Infoplaza)."""

    def test_dinamizador_acumulado_usa_su_infoplaza(self):
        w = self.crear(guerrero=False)
        self.assertEqual(w._fuentes_de("acu"), w._fuentes_de("mes"))
        self.assertNotIn(("nacional",), w._fuentes_de("acu"))

    def test_guerrero_acumulado_sigue_siendo_nacional(self):
        w = self.crear(guerrero=True)
        self.assertEqual(w._fuentes_de("acu"), [("nacional",)])


if __name__ == "__main__":
    unittest.main()
