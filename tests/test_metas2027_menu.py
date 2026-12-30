"""Metas 2027 Etapa 2 (T4, S4/S5/S14): entrada de menú «Metas 2027» y página marcador.

No se importa ADA_Nova (arranca la app real, usa la BD y necesita numpy/Selenium): el cableado de la
ventana principal se comprueba leyendo su código fuente con `ast` (ids de botones, orden de páginas,
propagación de rol y tema), y el comportamiento del widget se prueba con Qt offscreen. Sin red, sin
Supabase, sin Google y sin tocar la BD de producción.
"""
import ast
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PyQt5.QtWidgets import QApplication, QLabel, QStackedWidget, QWidget  # noqa: E402

FUENTE = (RAIZ / "ADA_Nova.py").read_text(encoding="utf-8")
ARBOL = ast.parse(FUENTE)

# Mapa vigente en v4.1.0.0 (id del botón del menú == índice en el QStackedWidget).
BOTONES_PREVIOS = {
    "btn_visitas": ("Dashboard", 0),
    "btn_facebook": ("Redes Sociales", 1),
    "btn_metas": ("Metas Mensuales", 2),
    "btn_cuadro_metas": ("Cuadro de Metas", 3),
    "btn_informe_cuatrimestral": ("Informe Cuatrimestral", 4),
    "btn_estadisticas": ("Estadísticas", 5),
}
PAGINAS_PREVIAS = [
    "tab_visitas", "tab_facebook", "tab_metas", "tab_cuadro_metas",
    "tab_informe_cuatrimestral", "tab_estadisticas",
]


def _metodo(clase, nombre):
    for nodo in ast.walk(ARBOL):
        if isinstance(nodo, ast.ClassDef) and nodo.name == clase:
            for item in nodo.body:
                if isinstance(item, ast.FunctionDef) and item.name == nombre:
                    return item
    raise AssertionError(f"No se encontró {clase}.{nombre}")


def _attr(nodo):
    """Nombre del último atributo (`self.x.y` -> 'y'); None si no es un Attribute."""
    return nodo.attr if isinstance(nodo, ast.Attribute) else None


def _botones_del_menu():
    """{atributo: (texto, id)} de los `self.btn_X = self.create_nav_button(texto, icono, id)`."""
    resultado = {}
    for nodo in ast.walk(_metodo("Sidebar", "init_ui")):
        if (isinstance(nodo, ast.Assign) and isinstance(nodo.value, ast.Call)
                and _attr(nodo.value.func) == "create_nav_button"):
            args = nodo.value.args
            resultado[_attr(nodo.targets[0])] = (args[0].value, args[2].value)
    return resultado


def _orden_en_layout():
    """Atributos pasados a `layout.addWidget(self.btn_X)` en init_ui, en orden de línea."""
    orden = []
    for nodo in ast.walk(_metodo("Sidebar", "init_ui")):
        if (isinstance(nodo, ast.Call) and _attr(nodo.func) == "addWidget"
                and nodo.args and (_attr(nodo.args[0]) or "").startswith("btn_")):
            orden.append((nodo.lineno, nodo.args[0].attr))
    return [n for _, n in sorted(orden)]


def _paginas_del_stack():
    """Atributos pasados a `self.pages_widget.addWidget(self.tab_X)`, en orden de línea."""
    paginas = []
    for nodo in ast.walk(ARBOL):
        if (isinstance(nodo, ast.Call) and _attr(nodo.func) == "addWidget"
                and _attr(nodo.func.value) == "pages_widget"):
            paginas.append((nodo.lineno, nodo.args[0].attr))
    return [n for _, n in sorted(paginas)]


class EntradaDeMenuTest(unittest.TestCase):
    def test_boton_nuevo_id_6_texto_metas_2027(self):
        self.assertEqual(_botones_del_menu()["btn_metas_2027"], ("Metas 2027", 6))

    def test_icono_del_boton_distinto_al_de_metas_mensuales(self):
        """T4 A1: «Metas 2027» no repite el icono estándar de «Metas Mensuales»."""
        iconos = {}
        for nodo in ast.walk(_metodo("Sidebar", "init_ui")):
            if (isinstance(nodo, ast.Assign) and isinstance(nodo.value, ast.Call)
                    and _attr(nodo.value.func) == "create_nav_button"):
                iconos[_attr(nodo.targets[0])] = nodo.value.args[1].attr
        self.assertNotEqual(iconos["btn_metas_2027"], iconos["btn_metas"])
        self.assertEqual(iconos["btn_metas"], "SP_FileDialogListView")
        self.assertEqual(iconos["btn_metas_2027"], "SP_DialogApplyButton")

    def test_boton_nuevo_en_layout_despues_del_informe_y_visible_para_todos(self):
        orden = _orden_en_layout()
        self.assertEqual(orden.count("btn_metas_2027"), 1)
        self.assertEqual(orden.index("btn_metas_2027"), orden.index("btn_informe_cuatrimestral") + 1)
        # Sin setVisible ni toggle por rol sobre el botón nuevo: lo ven todos los roles.
        self.assertNotIn("btn_metas_2027.setVisible", FUENTE)

    def test_pagina_nueva_es_la_septima_del_stack_indice_6(self):
        paginas = _paginas_del_stack()
        self.assertEqual(paginas, PAGINAS_PREVIAS + ["tab_metas_2027"])
        self.assertEqual(paginas.index("tab_metas_2027"), 6)

    def test_id_del_boton_coincide_con_indice_de_su_pagina(self):
        botones = _botones_del_menu()
        paginas = _paginas_del_stack()
        pares = {"btn_metas_2027": "tab_metas_2027", **dict(zip(BOTONES_PREVIOS, PAGINAS_PREVIAS))}
        for boton, pagina in pares.items():
            self.assertEqual(botones[boton][1], paginas.index(pagina), boton)

    def test_pagina_se_crea_con_import_perezoso_y_respaldo_si_falla(self):
        """El import del módulo nuevo va dentro de un try/except que deja una página de respaldo."""
        bloque = None
        for nodo in ast.walk(ARBOL):
            if isinstance(nodo, ast.Try):
                destinos = {_attr(t) for n in ast.walk(nodo) if isinstance(n, ast.Assign) for t in n.targets}
                if "tab_metas_2027" in destinos:
                    bloque = nodo
                    break
        self.assertIsNotNone(bloque, "tab_metas_2027 debe crearse dentro de un try/except")
        importa = [n for n in ast.walk(bloque) if isinstance(n, ast.ImportFrom) and n.module == "metas2027_module"]
        self.assertTrue(importa, "el import de metas2027_module debe estar dentro del try")
        self.assertTrue(bloque.handlers, "debe haber un except con página de respaldo")
        # El import no está a nivel de módulo (no retrasa ni rompe el arranque).
        for nodo in ARBOL.body:
            if isinstance(nodo, ast.ImportFrom):
                self.assertNotEqual(nodo.module, "metas2027_module")

    def test_modo_guerrero_notifica_a_la_pagina_nueva(self):
        fuente = ast.get_source_segment(FUENTE, _metodo("InfoplazaAnalyzer", "actualizar_visibilidad_guerrero"))
        self.assertIn("self.tab_metas_2027.actualizar_modo_facilitador(self.modo_guerrero_activo)", fuente)

    def test_tema_se_propaga_a_la_pagina_nueva(self):
        self.assertIn("self.tab_metas_2027.update_theme(self.is_dark_mode)", FUENTE)


class PreservaMapaPrevioTest(unittest.TestCase):
    """PRESERVE: lo que ya existía conserva ids, textos, índices y comportamiento de navegación."""

    def test_botones_previos_conservan_texto_e_id(self):
        botones = _botones_del_menu()
        for nombre, esperado in BOTONES_PREVIOS.items():
            self.assertEqual(botones[nombre], esperado, nombre)

    def test_paginas_previas_conservan_indice(self):
        self.assertEqual(_paginas_del_stack()[:6], PAGINAS_PREVIAS)

    def test_orden_previo_de_botones_en_layout(self):
        orden = [b for b in _orden_en_layout() if b in BOTONES_PREVIOS]
        self.assertEqual(orden, [
            "btn_visitas", "btn_facebook", "btn_metas", "btn_cuadro_metas",
            "btn_informe_cuatrimestral", "btn_estadisticas",
        ])

    def test_cambiar_pagina_sigue_registrando_solo_las_cuatro_primeras(self):
        fuente = ast.get_source_segment(FUENTE, _metodo("InfoplazaAnalyzer", "cambiar_pagina"))
        self.assertIn('nombres = ["Visitas", "Facebook", "Metas", "Cuadro de Metas"]', fuente)
        self.assertIn("self.pages_widget.setCurrentIndex(index)", fuente)

    def test_on_nav_clicked_conserva_rutas_especiales(self):
        fuente = ast.get_source_segment(FUENTE, _metodo("Sidebar", "on_nav_clicked"))
        self.assertIn("btn == self.btn_cuadro_metas", fuente)
        self.assertIn("self.main_app.cambiar_pagina(3)", fuente)
        self.assertIn("self.main_app.cambiar_pagina(index)", fuente)
        self.assertIn("btn == self.btn_estadisticas", fuente)
        self.assertNotIn("btn_metas_2027", fuente)

    def test_propagacion_previa_de_guerrero_y_tema_sigue_presente(self):
        guerrero = ast.get_source_segment(FUENTE, _metodo("InfoplazaAnalyzer", "actualizar_visibilidad_guerrero"))
        self.assertIn("self.tab_informe_cuatrimestral.actualizar_modo_facilitador(self.modo_guerrero_activo)", guerrero)
        self.assertIn("self.tab_metas.update_facilitator_mode_visibility(self.modo_guerrero_activo)", guerrero)
        self.assertIn("self.tab_informe_cuatrimestral.update_theme(self.is_dark_mode)", FUENTE)
        self.assertIn("self.tab_cuadro_metas.update_theme(self.is_dark_mode)", FUENTE)
        self.assertIn("self.tab_metas.update_theme(self.is_dark_mode)", FUENTE)


class Metas2027WidgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _crear(self, **atributos):
        from metas2027_module import Metas2027Widget
        main = MagicMock(spec=[])
        for k, v in atributos.items():
            setattr(main, k, v)
        return Metas2027Widget(main_app=main)

    @staticmethod
    def _textos(widget):
        return [lbl.text() for lbl in widget.findChildren(QLabel)]

    def test_titulo_de_la_pagina(self):
        # El contenido de las pestañas lo cubre tests/test_metas2027_module.py (T5).
        self.assertIn("Metas 2027", self._textos(self._crear()))

    def test_rol_inicial_sale_de_la_ventana_principal(self):
        self.assertFalse(self._crear().modo_guerrero_activo)
        self.assertTrue(self._crear(modo_guerrero_activo=True).modo_guerrero_activo)
        # Solo un True real activa el rol (mismo criterio que el Informe).
        self.assertFalse(self._crear(modo_guerrero_activo=MagicMock()).modo_guerrero_activo)

    def test_actualizar_modo_facilitador_guarda_el_rol(self):
        w = self._crear()
        w.actualizar_modo_facilitador(True)
        self.assertIs(w.modo_guerrero_activo, True)
        w.actualizar_modo_facilitador(False)
        self.assertIs(w.modo_guerrero_activo, False)

    def test_update_theme_guarda_y_cambia_estilo(self):
        w = self._crear(is_dark_mode=False)
        self.assertFalse(w.is_dark_mode)
        claro = w.styleSheet()
        w.update_theme(True)
        self.assertTrue(w.is_dark_mode)
        self.assertNotEqual(w.styleSheet(), claro)
        w.update_theme(False)
        self.assertFalse(w.is_dark_mode)
        self.assertEqual(w.styleSheet(), claro)

    def test_funciona_sin_ventana_principal(self):
        from metas2027_module import Metas2027Widget
        w = Metas2027Widget()
        w.refrescar()
        w.actualizar_modo_facilitador(True)
        w.update_theme(True)

    def test_refrescar_cuenta_y_no_falla(self):
        w = self._crear()
        antes = w.refrescos
        w.refrescar()
        self.assertEqual(w.refrescos, antes + 1)

    def test_se_refresca_al_mostrarse_en_el_stack(self):
        """Como en la ventana principal: seis páginas delante, la nueva en el índice 6."""
        stack = QStackedWidget()
        for _ in range(6):
            stack.addWidget(QWidget())
        w = self._crear()
        stack.addWidget(w)
        self.assertEqual(stack.indexOf(w), 6)
        stack.show()
        self.addCleanup(stack.close)
        antes = w.refrescos
        stack.setCurrentIndex(0)
        self.assertEqual(w.refrescos, antes)
        stack.setCurrentIndex(6)
        self.assertEqual(w.refrescos, antes + 1)
        stack.setCurrentIndex(2)
        stack.setCurrentIndex(6)
        self.assertEqual(w.refrescos, antes + 2)

    def test_el_modulo_no_importa_nada_pesado(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for pesado in ("cuatrimestral_supabase_manager", "informe_cuatrimestral_module", "requests", "database_manager"):
            self.assertNotIn(pesado, fuente)


class HilosDeDescargaTest(unittest.TestCase):
    """Un QThread hijo del widget se destruye con él: si la descarga sigue, Qt aborta el proceso
    («QThread: Destroyed while thread is still running», exit 127 intermitente al cerrar la suite)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_el_hilo_no_es_hijo_del_widget_y_se_retiene_hasta_terminar(self):
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        import metas2027_module as modulo

        liberar = []
        datos = SimpleNamespace(catalogo_infoplazas=lambda: (liberar.append(1) or time.sleep(0.3) or [], ""))
        with patch.object(modulo, "_datos", lambda: datos):
            w = modulo.Metas2027Widget(main_app=MagicMock(spec=[]))
            hilo = w._crear_hilo(("catalogo",))
            self.assertIsNone(hilo.parent())                       # no muere con el widget
            w._cargar(("catalogo",))
            vivo = w._fuentes[("catalogo",)].hilo
            self.assertIn(vivo, modulo._HILOS_VIVOS)                # referenciado aunque el widget desaparezca
            w.deleteLater()
            self.app.processEvents()
            vivo.wait(5000)
            for _ in range(50):                                     # `finished` llega por la cola de la UI
                self.app.processEvents()
                if vivo not in modulo._HILOS_VIVOS:
                    break
                time.sleep(0.02)
            self.assertNotIn(vivo, modulo._HILOS_VIVOS)             # se suelta al terminar
            self.assertEqual(liberar, [1])


if __name__ == "__main__":
    unittest.main()
