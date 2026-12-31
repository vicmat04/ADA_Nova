"""Rotulado «ADA 4.2» derivado de VERSION, enlace «Manual Guerrero» y UI del Dinamizador sin Modo Guerrero.

Pruebas con Qt offscreen sobre la ventana principal REAL (`ADA_Nova.InfoplazaAnalyzer`) con las
dependencias externas sustituidas (pestañas pesadas, bitácora, hilos de red/Access, temporizadores,
BD y configuración en un APPDATA temporal). Sin red, sin Supabase, sin Access y sin tocar la BD ni la
configuración reales.
"""
import contextlib
import faulthandler
import importlib
import os
import shutil
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PyQt5.QtCore import QUrl, pyqtSignal  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QAbstractButton, QAction, QApplication, QComboBox, QGroupBox, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTabWidget, QTableWidget, QWidget,
)

M = None            # módulo ADA_Nova (se importa una vez, ver setUpModule)
_TMP_IMPORT = None


def setUpModule():
    """Importa ADA_Nova con APPDATA temporal y deshace sus efectos globales (stdout/stderr, faulthandler, SSL)."""
    global M, _TMP_IMPORT
    _TMP_IMPORT = tempfile.mkdtemp(prefix="ada_brand_import_")
    previo = {k: os.environ.get(k) for k in ("APPDATA", "LOCALAPPDATA")}
    so, se = sys.stdout, sys.stderr
    ssl_previo = ssl._create_default_https_context
    os.environ["APPDATA"] = _TMP_IMPORT
    os.environ["LOCALAPPDATA"] = _TMP_IMPORT
    try:
        M = importlib.import_module("ADA_Nova")
    finally:
        sys.stdout, sys.stderr = so, se
        ssl._create_default_https_context = ssl_previo
        for k, v in previo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        with contextlib.suppress(Exception):
            faulthandler.disable()
            faulthandler.enable()


def tearDownModule():
    if _TMP_IMPORT:
        shutil.rmtree(_TMP_IMPORT, ignore_errors=True)


class _PestanaFalsa(QWidget):
    """Sustituye a las pestañas pesadas: acepta cualquier llamada y emite las señales que la ventana conecta."""
    novedades_available = pyqtSignal(object)
    pdf_requested = pyqtSignal(object)

    def __init__(self, *args, **kwargs):
        super().__init__()

    def __getattr__(self, nombre):
        if nombre.startswith("__"):
            raise AttributeError(nombre)
        return MagicMock()


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.appdata = tempfile.mkdtemp(prefix="ada_brand_")
        self.addCleanup(shutil.rmtree, self.appdata, True)
        entorno = patch.dict(os.environ, {"APPDATA": self.appdata, "LOCALAPPDATA": self.appdata})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.ventanas = []

    def _parches(self):
        bitacora = MagicMock(name="bitacora")
        self.bitacora = bitacora
        return [
            patch.object(M, "log_to_file", lambda *a, **k: None),
            patch.object(M, "db", MagicMock()),
            patch.object(M, "BitacoraManager", MagicMock(return_value=bitacora)),
            patch.object(M, "RemoteConfigChecker", MagicMock()),
            patch.object(M, "NovedadesManager", MagicMock()),
            patch.object(M, "FacebookAnalyzerWidget", _PestanaFalsa),
            patch.object(M, "MetasCardWidget", _PestanaFalsa),
            patch.object(M, "MetasTableView", _PestanaFalsa),
            patch.object(M, "InformeCuatrimestralWidget", _PestanaFalsa),
            patch.object(M, "EstadisticasCuatrimestralesWidget", _PestanaFalsa),
            patch.object(M.InfoplazaAnalyzer, "trigger_access_sync", lambda self: None),
            patch.object(M.InfoplazaAnalyzer, "_limpiar_archivos_antiguos", lambda self: None),
            patch.object(M.QTimer, "singleShot", staticmethod(lambda *a, **k: None)),
        ]

    def crear_ventana(self, guerrero=False):
        """Ventana principal real; `guerrero` = estado persistido en la configuración al arrancar."""
        import json
        carpeta = Path(self.appdata) / "ADA_Nova"
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "configADA.json").write_text(json.dumps({"modo_guerrero_activo": guerrero}), encoding="utf-8")
        for p in self._parches():
            p.start()
            self.addCleanup(p.stop)
        ventana = M.InfoplazaAnalyzer()
        self.ventanas.append(ventana)
        self.addCleanup(self._cerrar, ventana)
        self.app.processEvents()
        return ventana

    def _cerrar(self, ventana):
        with contextlib.suppress(Exception):
            ventana.pulse_timer.stop()
            ventana.novedades_polling_timer.stop()
            ventana.close()
            ventana.deleteLater()

    @staticmethod
    def boton_soporte(ventana, texto):
        botones = [b for b in ventana.sidebar.findChildren(QPushButton)
                   if b.objectName() == "SupportLink" and b.text() == texto]
        return botones


def _visible(widget, raiz):
    return widget.isVisibleTo(raiz)


def textos_visibles(ventana):
    """Todo texto que el usuario puede ver o leer al pasar el ratón, página por página."""
    textos = [ventana.windowTitle()]
    pages = ventana.pages_widget
    actual = pages.currentIndex()
    try:
        for i in range(pages.count()):
            pages.setCurrentIndex(i)
            QApplication.processEvents()
            for w in ventana.findChildren(QWidget):
                if not _visible(w, ventana):
                    continue
                textos.extend([w.toolTip(), w.statusTip(), w.whatsThis(), w.accessibleName()])
                if isinstance(w, (QLabel, QAbstractButton)):
                    textos.append(w.text())
                if isinstance(w, QGroupBox):
                    textos.append(w.title())
                if isinstance(w, QLineEdit):
                    textos.extend([w.text(), w.placeholderText()])
                if isinstance(w, QComboBox):
                    textos.extend(w.itemText(k) for k in range(w.count()))
                if isinstance(w, QTabWidget):
                    for k in range(w.count()):
                        textos.extend([w.tabText(k), w.tabToolTip(k)])
                if isinstance(w, QTableWidget):
                    for c in range(w.columnCount()):
                        item = w.horizontalHeaderItem(c)
                        if item is not None:
                            textos.extend([item.text(), item.toolTip()])
                    for r in range(w.rowCount()):
                        for c in range(w.columnCount()):
                            item = w.item(r, c)
                            if item is not None:
                                textos.extend([item.text(), item.toolTip()])
            for accion in ventana.findChildren(QAction):
                textos.extend([accion.text(), accion.toolTip()])
    finally:
        pages.setCurrentIndex(actual)
    return [t for t in textos if t]


# ─────────────────────────── 1. Rotulado «ADA 4.2» ───────────────────────────

class RotuladoDeVersionTest(_Base):
    def _titulo_sidebar(self, sidebar):
        return next(l for l in sidebar.findChildren(QLabel) if l.objectName() == "SidebarTitle").text()

    def _splash(self):
        splash = M.PremiumSplashScreen()
        self.addCleanup(splash.deleteLater)
        splash.timer.stop()
        return splash

    def test_la_version_de_la_app_es_4_2(self):
        # Ancla del texto esperado: si VERSION cambia de línea, estos tests siguen a VERSION (ver abajo).
        self.assertEqual(".".join(M.VERSION.split(".")[:2]), "4.2")

    def test_pantalla_de_arranque_muestra_ada_4_2(self):
        self.assertEqual(self._splash().title_label.text(), "ADA 4.2")

    def test_logo_del_menu_lateral_muestra_ada_4_2(self):
        sidebar = M.Sidebar(MagicMock())
        self.addCleanup(sidebar.deleteLater)
        self.assertEqual(self._titulo_sidebar(sidebar), "ADA 4.2")

    def test_ambos_rotulos_siguen_a_VERSION(self):
        with patch.object(M, "VERSION", "5.3.1.0"):
            splash = self._splash()
            sidebar = M.Sidebar(MagicMock())
            self.addCleanup(sidebar.deleteLater)
            self.assertEqual(splash.title_label.text(), "ADA 5.3")
            self.assertEqual(self._titulo_sidebar(sidebar), "ADA 5.3")

    def test_ventana_real_no_muestra_ada_4_0_en_ningun_texto(self):
        ventana = self.crear_ventana()
        visibles = textos_visibles(ventana)
        self.assertIn("ADA 4.2", visibles)
        self.assertFalse([t for t in visibles if "4.0" in t], [t for t in visibles if "4.0" in t])

    def test_fuente_sin_rotulo_fijo_ada_4_0_en_etiquetas(self):
        fuente = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
        self.assertNotIn('QLabel("ADA 4.0"', fuente)

    # PRESERVE: lo demás del rotulado sigue igual.
    def test_preserve_subtitulo_titulo_de_ventana_y_pie(self):
        ventana = self.crear_ventana()
        self.assertEqual(ventana.windowTitle(), f"A.D.A. - Analizador de Datos y Actividades v{M.VERSION_UI}")
        textos = [l.text() for l in ventana.sidebar.findChildren(QLabel)]
        self.assertIn("Analizador de Datos y Actividades", textos)
        self.assertEqual(self._splash().slogan.text(), "Analizador de Datos y Actividades")
        self.assertIn(f"Versión: {M.VERSION_UI}", ventana.label_info.text())

    def test_preserve_identificadores_historicos_no_se_tocan(self):
        fuente = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
        self.assertEqual(fuente.count('"BitUsoADA4.0"'), 2)


# ─────────────────────────── 2. Enlace «Manual Guerrero» ───────────────────────────

class ManualGuerreroTest(_Base):
    def test_oculto_al_construir_el_menu_antes_de_restaurar_el_estado(self):
        sidebar = M.Sidebar(MagicMock())
        self.addCleanup(sidebar.deleteLater)
        botones = [b for b in sidebar.findChildren(QPushButton) if b.text() == "Manual Guerrero"]
        self.assertEqual(len(botones), 1)
        self.assertFalse(botones[0].isVisibleTo(sidebar))

    def test_oculto_al_arrancar_con_modo_guerrero_apagado(self):
        ventana = self.crear_ventana(guerrero=False)
        (boton,) = self.boton_soporte(ventana, "Manual Guerrero")
        self.assertFalse(boton.isVisibleTo(ventana))
        self.assertFalse(boton.isVisible())

    def test_visible_al_arrancar_si_el_modo_guerrero_estaba_activo(self):
        ventana = self.crear_ventana(guerrero=True)
        (boton,) = self.boton_soporte(ventana, "Manual Guerrero")
        self.assertTrue(boton.isVisibleTo(ventana))

    def test_aparece_al_activar_y_desaparece_al_desactivar(self):
        ventana = self.crear_ventana(guerrero=False)
        (boton,) = self.boton_soporte(ventana, "Manual Guerrero")
        ventana.toggle_guerrero_mode()
        self.assertTrue(ventana.modo_guerrero_activo)
        self.assertTrue(boton.isVisibleTo(ventana))
        ventana.toggle_guerrero_mode()
        self.assertFalse(ventana.modo_guerrero_activo)
        self.assertFalse(boton.isVisibleTo(ventana))

    def test_esta_en_la_seccion_soporte_justo_tras_el_manual_de_usuario(self):
        ventana = self.crear_ventana(guerrero=True)
        textos = [b.text() for b in ventana.sidebar.findChildren(QPushButton) if b.objectName() == "SupportLink"]
        self.assertEqual(textos, ["Manual de Usuario", "Manual Guerrero", "Acuerdo de Metas", "Padlet", "Formulario Registro"])

    def test_el_clic_abre_manualGuerrero_html_y_registra_la_actividad(self):
        ventana = self.crear_ventana(guerrero=True)
        (boton,) = self.boton_soporte(ventana, "Manual Guerrero")
        with patch.object(M, "QDesktopServices") as servicios:
            boton.click()
        self.assertEqual(servicios.openUrl.call_count, 1)
        url = servicios.openUrl.call_args[0][0]
        self.assertIsInstance(url, QUrl)
        self.assertEqual(Path(url.toLocalFile()), RAIZ / "manualGuerrero.html")
        self.assertTrue((RAIZ / "manualGuerrero.html").exists())
        self.bitacora.track_activity.assert_called_once_with("manual_guerrero")

    def test_si_falta_el_archivo_muestra_el_error_y_no_abre_nada(self):
        ventana = self.crear_ventana(guerrero=True)
        (boton,) = self.boton_soporte(ventana, "Manual Guerrero")
        ausente = str(Path(self.appdata) / "no_existe" / "manualGuerrero.html")
        with patch.object(M, "QDesktopServices") as servicios, \
                patch.object(M, "get_persistent_path", lambda ruta: ausente if ruta == "manualGuerrero.html" else ruta), \
                patch.object(M.InfoplazaAnalyzer, "_mostrar_mensaje") as mensaje:
            boton.click()
        servicios.openUrl.assert_not_called()
        mensaje.assert_called_once_with(
            "Error", f"No se pudo encontrar el archivo del manual del Guerrero en:\n{ausente}", QMessageBox.Warning)

    def test_preserve_manual_de_usuario_abre_manualADA4_en_ambos_modos(self):
        for guerrero in (False, True):
            with self.subTest(guerrero=guerrero):
                ventana = self.crear_ventana(guerrero=guerrero)
                (boton,) = self.boton_soporte(ventana, "Manual de Usuario")
                self.assertTrue(boton.isVisibleTo(ventana))
                with patch.object(M, "QDesktopServices") as servicios:
                    boton.click()
                url = servicios.openUrl.call_args[0][0]
                self.assertEqual(Path(url.toLocalFile()), RAIZ / "manualADA4.html")
                self.bitacora.track_activity.assert_called_once_with("manual")

    def test_preserve_el_resto_de_soporte_sigue_visible_sin_modo_guerrero(self):
        ventana = self.crear_ventana(guerrero=False)
        for texto in ("Manual de Usuario", "Acuerdo de Metas", "Padlet", "Formulario Registro"):
            (boton,) = self.boton_soporte(ventana, texto)
            self.assertTrue(boton.isVisibleTo(ventana), texto)

    def test_preserve_el_modo_guerrero_sigue_mostrando_sus_controles(self):
        ventana = self.crear_ventana(guerrero=False)
        self.assertFalse(ventana.sidebar.warrior_container.isVisibleTo(ventana))
        ventana.toggle_guerrero_mode()
        self.assertTrue(ventana.sidebar.warrior_container.isVisibleTo(ventana))
        # «Cuadro de Metas» ya no está en el menú (S19): ver SinCuadroDeMetasEnElMenuTest.
        self.assertFalse(ventana.sidebar.btn_cuadro_metas.isVisibleTo(ventana))


# ─────────────────────────── 3. Dinamizador sin menciones al Modo Guerrero ───────────────────────────

class SinMencionesParaElDinamizadorTest(_Base):
    PALABRAS = ("guerrero", "facilitador")

    def _ofensivos(self, textos):
        return sorted({t for t in textos if any(p in t.lower() for p in self.PALABRAS)})

    def test_con_guerrero_apagado_ningun_texto_visible_lo_menciona(self):
        ventana = self.crear_ventana(guerrero=False)
        visibles = textos_visibles(ventana)
        self.assertGreater(len(visibles), 30)          # el recolector sí ve la interfaz
        self.assertEqual(self._ofensivos(visibles), [])

    def test_el_recolector_no_es_vacuo_con_guerrero_encendido_aparece(self):
        ventana = self.crear_ventana(guerrero=True)
        ofensivos = self._ofensivos(textos_visibles(ventana))
        self.assertTrue(any("manual guerrero" in t.lower() for t in ofensivos), ofensivos)
        self.assertTrue(any("modo guerrero" in t.lower() for t in ofensivos), ofensivos)

    def test_tras_apagar_el_modo_vuelve_a_no_haber_menciones(self):
        ventana = self.crear_ventana(guerrero=True)
        ventana.toggle_guerrero_mode()
        self.assertEqual(self._ofensivos(textos_visibles(ventana)), [])

    def test_mensaje_del_bloqueo_y_novedades_no_lo_mencionan(self):
        """Los textos que la ventana principal compone al vuelo (mensajes/diálogos) fuera del modo tampoco."""
        fuente = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
        import ast
        arbol = ast.parse(fuente)
        # Literales de texto pasados a mensajes/etiquetas/tooltips/diálogos: ninguno menciona el modo
        # salvo los que viven dentro del bloque del Modo Guerrero (Sidebar.init_ui, WarriorHelpPopup),
        # el enlace «Manual Guerrero» y su mensaje de error, que solo existen con el modo activo.
        permitidos_clases = {"WarriorHelpPopup"}
        problemas = []
        revisados = []
        for clase in [n for n in arbol.body if isinstance(n, ast.ClassDef)]:
            if clase.name in permitidos_clases:
                continue
            for metodo in [n for n in clase.body if isinstance(n, ast.FunctionDef)]:
                if (clase.name, metodo.name) in {("Sidebar", "init_ui"), ("InfoplazaAnalyzer", "abrir_manual_guerrero")}:
                    continue
                for nodo in ast.walk(metodo):
                    if isinstance(nodo, ast.Call):
                        nombre = getattr(nodo.func, "attr", getattr(nodo.func, "id", ""))
                        if nombre in {"_mostrar_mensaje", "QLabel", "setToolTip", "setText", "setWindowTitle",
                                      "setPlaceholderText", "warning", "information", "critical", "question",
                                      "showMessage", "addItem", "setStatusTip"}:
                            for arg in nodo.args:
                                for sub in ast.walk(arg):
                                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                                        revisados.append(sub.value)
                                        if any(p in sub.value.lower() for p in self.PALABRAS):
                                            problemas.append((clase.name, metodo.name, nodo.lineno, sub.value))
        # Lo que queda está detrás de comprobaciones de modo (se documenta en odd/tasks/metas-2027-etapa2.md, L32).
        self.assertGreater(len(revisados), 100)   # el barrido sí recorre los textos de la ventana
        self.assertEqual(problemas, [])


# ─────────────────────────── 4. «Cuadro de Metas» ya no está en el menú (S19) ───────────────────────────

class SinCuadroDeMetasEnElMenuTest(_Base):
    """El Cuadro de Metas vive ahora en Metas 2027 → «Histórico 2025–2026»; el botón del menú no aparece nunca."""

    BOTONES = {"btn_visitas": ("Dashboard", 0), "btn_facebook": ("Redes Sociales", 1),
               "btn_metas": ("Metas Mensuales", 2), "btn_informe_cuatrimestral": ("Informe Cuatrimestral", 4),
               "btn_estadisticas": ("Estadísticas", 5), "btn_metas_2027": ("Metas 2027", 6)}

    @staticmethod
    def _botones_cuadro_visibles(ventana):
        return [b for b in ventana.sidebar.findChildren(QAbstractButton)
                if b.text() == "Cuadro de Metas" and b.isVisibleTo(ventana)]

    def test_con_guerrero_apagado_el_boton_no_aparece(self):
        ventana = self.crear_ventana(guerrero=False)
        self.assertEqual(self._botones_cuadro_visibles(ventana), [])
        self.assertFalse(ventana.sidebar.btn_cuadro_metas.isVisibleTo(ventana))

    def test_con_guerrero_persistido_encendido_el_boton_no_aparece(self):
        ventana = self.crear_ventana(guerrero=True)
        self.assertTrue(ventana.sidebar.warrior_container.isVisibleTo(ventana))   # el modo sí está activo
        self.assertEqual(self._botones_cuadro_visibles(ventana), [])
        self.assertFalse(ventana.sidebar.btn_cuadro_metas.isVisibleTo(ventana))

    def test_al_alternar_el_modo_el_boton_no_aparece_nunca(self):
        ventana = self.crear_ventana(guerrero=False)
        for esperado_modo in (True, False, True):
            ventana.toggle_guerrero_mode()
            self.app.processEvents()
            self.assertEqual(ventana.sidebar.warrior_container.isVisibleTo(ventana), esperado_modo)
            self.assertEqual(self._botones_cuadro_visibles(ventana), [])
        ventana.sidebar.toggle_warrior(True)
        ventana.sidebar.toggle_warrior(False)
        self.assertEqual(self._botones_cuadro_visibles(ventana), [])

    def test_ningun_texto_visible_del_menu_dice_cuadro_de_metas(self):
        for guerrero in (False, True):
            with self.subTest(guerrero=guerrero):
                ventana = self.crear_ventana(guerrero=guerrero)
                self.assertFalse([t for t in textos_visibles(ventana) if "cuadro de metas" in t.lower()])

    def test_preserve_los_demas_botones_conservan_texto_e_id(self):
        for guerrero in (False, True):
            ventana = self.crear_ventana(guerrero=guerrero)
            for nombre, (texto, ident) in self.BOTONES.items():
                boton = getattr(ventana.sidebar, nombre)
                self.assertEqual(boton.text(), texto, nombre)
                self.assertEqual(ventana.sidebar.nav_group.id(boton), ident, nombre)

    def test_preserve_visibilidad_de_los_demas_botones(self):
        ventana = self.crear_ventana(guerrero=False)
        for nombre in ("btn_visitas", "btn_facebook", "btn_metas", "btn_informe_cuatrimestral", "btn_metas_2027"):
            self.assertTrue(getattr(ventana.sidebar, nombre).isVisibleTo(ventana), nombre)
        ventana.toggle_guerrero_mode()
        for nombre in ("btn_visitas", "btn_facebook", "btn_metas", "btn_informe_cuatrimestral", "btn_metas_2027"):
            self.assertTrue(getattr(ventana.sidebar, nombre).isVisibleTo(ventana), nombre)
        self.assertFalse(ventana.sidebar.btn_estadisticas.isVisibleTo(ventana))

    def test_preserve_las_paginas_conservan_su_indice(self):
        ventana = self.crear_ventana(guerrero=False)
        self.assertEqual(ventana.pages_widget.count(), 7)
        for ident, nombre in ((0, "tab_visitas"), (1, "tab_facebook"), (2, "tab_metas"), (3, "tab_cuadro_metas"),
                              (4, "tab_informe_cuatrimestral"), (5, "tab_estadisticas"), (6, "tab_metas_2027")):
            self.assertIs(ventana.pages_widget.widget(ident), getattr(ventana, nombre), nombre)

    def test_preserve_navegar_con_los_botones_sigue_cambiando_de_pagina(self):
        ventana = self.crear_ventana(guerrero=False)
        for nombre, indice in (("btn_metas", 2), ("btn_informe_cuatrimestral", 4), ("btn_metas_2027", 6),
                               ("btn_visitas", 0)):
            getattr(ventana.sidebar, nombre).click()
            self.assertEqual(ventana.pages_widget.currentIndex(), indice, nombre)


class ManualGuerreroCuadroDeMetasTest(unittest.TestCase):
    HTML = (RAIZ / "manualGuerrero.html").read_text(encoding="utf-8")

    def test_dice_donde_vive_ahora_el_cuadro(self):
        self.assertIn("Histórico 2025–2026", self.HTML)
        self.assertIn("Cuadro final nacional 2025–2026", self.HTML)
        self.assertIn("Exportar Metas a Excel", self.HTML)          # el texto exacto del botón (`TEXTO_EXPORTAR_CUADRO`)
        self.assertNotIn("Exportar metas a Excel", self.HTML)

    def test_ya_no_describe_un_menu_cuadro_de_metas(self):
        import re
        plano = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", self.HTML))
        self.assertNotIn("el menú Cuadro de Metas", plano)
        self.assertNotIn("Cuadro de Metas: un menú", plano)
        self.assertNotIn("un menú que aparece solo con el modo encendido", plano)
        # Solo puede nombrarse para decir que ya no es un menú (donde está ahora).
        for m in re.finditer(r"Cuadro de Metas", plano):
            contexto = plano[max(0, m.start() - 120): m.end() + 200]
            self.assertIn("Histórico 2025–2026", contexto)

    def test_preserve_el_resto_del_manual(self):
        for texto in ("Manual del Guerrero", "Ctrl + F", "MODO GUERRERO", "Vista nacional", "Informe Cuatrimestral"):
            self.assertIn(texto, self.HTML)


if __name__ == "__main__":
    unittest.main()
