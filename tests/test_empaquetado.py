"""Empaquetado (PyInstaller): ícono de la ventana/barra de tareas y splash.

Sin construir el .exe: se leen el .spec (AST) y los archivos que referencia, se prueba el resolvedor
de ruta del ícono con un `sys._MEIPASS` falso y que el QApplication quede con un ícono no nulo.
"""
import ast
import contextlib
import faulthandler
import importlib
import os
import shutil
import ssl
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PyQt5.QtWidgets import QApplication  # noqa: E402

SPEC = RAIZ / "ADA_Nova_4.0.5.1.spec"
ICONO = "iconBDVicTor_D.ico"
LIMITE_PYI = (760, 480)  # max_img_size por defecto de PyInstaller.building.splash.Splash

M = None
_TMP_IMPORT = None


def setUpModule():
    global M, _TMP_IMPORT
    _TMP_IMPORT = tempfile.mkdtemp(prefix="ada_empaq_import_")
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


def _llamada(arbol, nombre):
    """Primera llamada `nombre(...)` del .spec (Analysis, Splash, EXE)."""
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Call) and getattr(nodo.func, "id", None) == nombre:
            return nodo
    raise AssertionError(f"el .spec no llama a {nombre}(...)")


def _kw(llamada, nombre):
    for k in llamada.keywords:
        if k.arg == nombre:
            return ast.literal_eval(k.value)
    return None


def _tam_png(ruta):
    with open(ruta, "rb") as f:
        cab = f.read(24)
    assert cab[:8] == b"\x89PNG\r\n\x1a\n", f"{ruta} no es PNG"
    return struct.unpack("!II", cab[16:24])


class SpecEmpaquetado(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fuente = SPEC.read_text(encoding="utf-8")
        cls.arbol = ast.parse(cls.fuente)

    def test_datas_incluyen_el_ico(self):
        datas = _kw(_llamada(self.arbol, "Analysis"), "datas")
        self.assertIn((ICONO, "."), datas)
        self.assertTrue((RAIZ / ICONO).is_file())

    def test_preserve_datas_previos_siguen(self):
        datas = _kw(_llamada(self.arbol, "Analysis"), "datas")
        for par in [("ada_nova.qss", "."), ("manualADA4.html", "."), ("manualGuerrero.html", "."), ("icons", "icons")]:
            self.assertIn(par, datas)
        self.assertEqual(_kw(_llamada(self.arbol, "EXE"), "icon"), [ICONO])

    def test_splash_existe_y_respeta_el_limite_sin_reescalar(self):
        splash = _llamada(self.arbol, "Splash")
        archivo = ast.literal_eval(splash.args[0])
        ruta = RAIZ / archivo
        self.assertTrue(ruta.is_file(), archivo)
        limite = _kw(splash, "max_img_size") or LIMITE_PYI
        w, h = _tam_png(ruta)
        # PyInstaller compara tuplas: reescala si (w, h) > max_img_size
        self.assertFalse((w, h) > tuple(limite), f"{archivo} {w}x{h} sería reescalada por PyInstaller")
        self.assertLessEqual(w, limite[0])
        self.assertLessEqual(h, limite[1])

    def test_splash_conserva_la_proporcion_de_splash_png(self):
        archivo = ast.literal_eval(_llamada(self.arbol, "Splash").args[0])
        w, h = _tam_png(RAIZ / archivo)
        W, H = _tam_png(RAIZ / "splash.png")
        self.assertLess(abs(w / h - W / H), 0.01)

    def test_splash_sin_fondo_blanco(self):
        """El script Tcl generado pone fondo azul a la ventana raíz: el spec lo parchea y el parche aplica."""
        self.assertRegex(self.fuente, r"_FONDO_SPLASH = '#[0-9a-fA-F]{6}'")
        self.assertIn("'. configure -background ' + _FONDO_SPLASH", self.fuente)
        self.assertIn("'.root configure -background ' + _FONDO_SPLASH", self.fuente)
        self.assertIn("splash.script = splash.script.replace(", self.fuente)
        # El marcador que el spec busca debe existir en el script minificado de PyInstaller instalado.
        try:
            from PyInstaller.building import splash_templates
        except ImportError:  # pragma: no cover
            self.skipTest("PyInstaller no instalado")
        script = splash_templates.build_script(text_options={}, always_on_top=True)
        lineas = [ln.strip() for ln in script.splitlines()]
        marcador = ast.literal_eval(next(
            n.value for n in ast.walk(self.arbol)
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_MARCADOR_SPLASH"))
        self.assertIn(marcador, lineas)


class IconoDeLaApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.meipass = tempfile.mkdtemp(prefix="ada_meipass_")
        self.addCleanup(shutil.rmtree, self.meipass, True)

    def _congelado(self):
        for p in (patch.object(sys, "frozen", True, create=True),
                  patch.object(sys, "_MEIPASS", self.meipass, create=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_resuelve_el_ico_bajo_meipass(self):
        shutil.copy(RAIZ / ICONO, Path(self.meipass) / ICONO)
        self._congelado()
        self.assertEqual(M.ruta_icono_app(), os.path.join(self.meipass, ICONO))

    def test_sin_el_ico_en_meipass_devuelve_none(self):
        self._congelado()
        self.assertIsNone(M.ruta_icono_app())

    def test_preserve_sin_congelar_usa_la_carpeta_del_codigo(self):
        self.assertEqual(M.ruta_icono_app(), str(RAIZ / ICONO))

    def test_qapplication_recibe_un_icono_no_nulo_desde_meipass(self):
        shutil.copy(RAIZ / ICONO, Path(self.meipass) / ICONO)
        self._congelado()
        previo = self.app.windowIcon()
        self.addCleanup(self.app.setWindowIcon, previo)
        self.app.setWindowIcon(type(previo)())
        self.assertTrue(self.app.windowIcon().isNull())
        self.assertTrue(M.aplicar_icono_app(self.app))
        self.assertFalse(self.app.windowIcon().isNull())

    def test_sin_ico_no_toca_el_icono_del_qapplication(self):
        self._congelado()
        previo = self.app.windowIcon()
        self.addCleanup(self.app.setWindowIcon, previo)
        self.app.setWindowIcon(type(previo)())
        self.assertFalse(M.aplicar_icono_app(self.app))
        self.assertTrue(self.app.windowIcon().isNull())

    def test_main_aplica_el_icono_justo_despues_de_crear_el_qapplication(self):
        fuente = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
        principal = fuente[fuente.index('if __name__ == "__main__":'):]
        i_app = principal.index("app = QApplication(sys.argv)")
        i_icono = principal.index("aplicar_icono_app(app)")
        i_qss = principal.index("qss_path = ")
        self.assertLess(i_app, i_icono)
        self.assertLess(i_icono, i_qss)


if __name__ == "__main__":
    unittest.main()
