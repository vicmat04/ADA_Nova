"""Metas 2027 Etapa 2 (T12, S5, S14): pruebas de regresión que salen de las sondas del verificador independiente.

Todo contra la API pública de `metas2027_module` con un manager falso (sin red, sin Supabase, sin base local):
* S14: construir la página no toca la red (ni como Dinamizador ni como Guerrero).
* S5: el Dinamizador solo descarga y ve su Infoplaza (también el histórico); cambiar de rol conserva la pestaña
  si existe en el nuevo rol o va a la primera.
* S14: el histórico (copia fija) no se vuelve a bajar al reabrir la página; un error se reintenta desde la página.

Los hilos de carga (QThread) se registran y se esperan antes de cerrar cada widget: destruir un QThread en marcha
aborta el proceso (L17), así que ninguna prueba deja uno vivo.
"""
import os
import sys
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel  # noqa: E402

import metas2027_datos as D  # noqa: E402
import metas2027_module as M  # noqa: E402

CAT = [{"numero": n, "nombre": nom, "regional": "Chiriquí", "estado": "Abierta"}
       for n, nom in ((613, "El Carate"), (273, "Boquete Zeta"), (4, "Alanje Omega"))]


class Fake:
    """Manager falso: registra cada pedido y responde con datos mínimos (o con error si `fail`)."""
    fail = False

    def __init__(self):
        self.log = []

    def get_infoplazas_by_regional(self, regional):
        self.log.append(("cat",))
        return ([dict(i) for i in CAT], None) if not self.fail else ([], "boom")

    def get_registros_metas2027(self, clave, periodos, infoplaza_numero=None):
        self.log.append(("reg", clave, infoplaza_numero))
        if self.fail:
            return [], "boom"
        nums = [infoplaza_numero] if infoplaza_numero else [613, 273, 4]
        if clave != "capacitaciones":
            return [], None
        return [{"infoplaza_numero": n, "anio": 2026, "cuatrimestre": 3, "mes": "Octubre", "categoria": "Tecnología",
                 "horas": 3, "tema": f"TEMA{n}", "imparte": "Dinamizador"} for n in nums], None

    def fetch_all(self, tabla, consulta):
        self.log.append(("fetch", consulta))
        n = consulta.split("eq.")[1] if "eq." in consulta else None
        return [{"infoplaza_numero": c["numero"], "nombre_infoplaza": c["nombre"], "regional": "Chiriquí",
                 "avance_final": 50.0, "puesto_regional": 1, "total_regional": 3}
                for c in CAT if n is None or str(c["numero"]) == n], None


def esperar(cond, t=10):
    fin = time.time() + t
    while time.time() < fin and not cond():
        QCoreApplication.processEvents()
        time.sleep(0.01)
    return cond()


class T12(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.f = Fake()
        self.hilos = []
        original = M.Metas2027Widget._crear_hilo
        hilos = self.hilos

        def registrar(this, llave):
            hilo = original(this, llave)
            hilos.append(hilo)
            return hilo

        for p in (patch.object(D, "_manager", lambda m=None: self.f),
                  patch.object(D, "registros_locales",
                               lambda *a, **k: {"capacitaciones": [], "virtuales": [], "actividades": []}),
                  patch.object(M, "hoy_actual", lambda: date(2027, 2, 10)),
                  patch.object(M.Metas2027Widget, "_crear_hilo", registrar)):
            p.start()
            self.addCleanup(p.stop)

    def _esperar_hilos(self):
        """Espera a todos los hilos de carga creados (sin procesar eventos: deleteLater no los destruye aún)."""
        for hilo in self.hilos:
            try:
                hilo.wait(10000)
            except RuntimeError:       # el objeto C++ ya lo eliminó deleteLater: terminó
                pass

    def _cerrar(self, w):
        w._timer_precarga.stop()
        self._esperar_hilos()
        QCoreApplication.processEvents()
        w.close()

    def crear(self, guerrero=False):
        main = SimpleNamespace(modo_guerrero_activo=guerrero, is_dark_mode=False,
                               current_username="613@infoplazas.org.pa")
        w = M.Metas2027Widget(main_app=main)
        self.addCleanup(self._cerrar, w)
        return w, main

    def textos(self, w):
        return " ".join(label.text() for label in w.tabs.currentWidget().findChildren(QLabel))

    def test_S14_constructor_sin_red(self):
        self.crear()
        self.crear(guerrero=True)
        self.assertEqual(self.f.log, [])
        self.assertEqual(self.hilos, [])

    def test_S5_dinamizador_solo_su_infoplaza_y_su_historico(self):
        w, _ = self.crear()
        w.show()
        self.assertEqual(w.claves_pestanas(), ["mes", "acu", "hist", "reglas"])
        for clave in ("mes", "acu", "hist"):
            w.seleccionar_pestana(clave)
            self.assertTrue(esperar(lambda c=clave: w.estado_pestana(c)[0] == "contenido"), clave)
            self.assertNotIn("Boquete", self.textos(w), clave)
            self.assertNotIn("Alanje", self.textos(w), clave)
        registros = [e for e in self.f.log if e[0] == "reg"]
        pedidos = [e for e in self.f.log if e[0] == "fetch"]
        self.assertTrue(registros)
        self.assertTrue(pedidos)
        self.assertTrue(all(e[2] == 613 for e in registros))
        self.assertTrue(all("infoplaza_numero=eq.613" in e[1] for e in pedidos))

    def test_S5_cambio_de_rol_mantiene_o_va_a_la_primera(self):
        w, _ = self.crear()
        w.show()
        w.seleccionar_pestana("acu")
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.pestana_actual(), "acu")              # «Acumulado» existe en los dos roles
        w.seleccionar_pestana("ip")
        w.actualizar_modo_facilitador(False)
        self.assertEqual(w.pestana_actual(), "mes")              # «Detalle por Infoplaza» ya no existe: la primera
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.pestana_actual(), "nac")              # «Mi cumplimiento» ya no existe: la primera

    def test_S14_historico_no_se_recarga_y_error_reintenta(self):
        w, _ = self.crear()
        w.show()
        w.seleccionar_pestana("hist")
        self.assertTrue(esperar(lambda: w.estado_pestana("hist")[0] == "contenido"))
        n = sum(e[0] == "fetch" for e in self.f.log)
        self.assertEqual(n, 1)
        w.combo_mes.setCurrentIndex(0)
        w.hide()
        w.show()
        w.seleccionar_pestana("hist")
        esperar(lambda: False, 0.3)
        self.assertEqual(sum(e[0] == "fetch" for e in self.f.log), n)     # copia fija: ni cambiar de mes ni reabrir la baja

        self.f.fail = True
        w2, _ = self.crear()
        w2.show()
        self.assertTrue(esperar(lambda: w2.estado_pestana("mes")[0] == "error"))
        self.f.fail = False
        w2.pagina("mes").reintentar_solicitado.emit("mes")
        self.assertTrue(esperar(lambda: w2.estado_pestana("mes")[0] == "contenido"))


if __name__ == "__main__":
    unittest.main()
