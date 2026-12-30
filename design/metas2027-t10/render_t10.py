"""Capturas offscreen (QWidget.grab) de «Reglas y datos» (T10) con los dobles de carga de los demás renders.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  reglas-dinamizador-*.png   Dinamizador (4 pestañas: Mi cumplimiento, Acumulado, Histórico, Reglas y datos)
  reglas-guerrero-*.png      Modo Guerrero (5 pestañas)

La vista no usa datos: no hay hilos que entregar. No toca la red, Supabase ni la base real (los hilos de
carga de `metas2027_datos` y el del catálogo se reemplazan por dobles que nunca arrancan). Uso (desde la raíz):

    timeout 120 python design/metas2027-t10/render_t10.py [--ancho 1500] [--alto 1250]
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# la plataforma offscreen no trae tipografías: sin esto las capturas salen sin texto
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
DESTINO = Path(__file__).resolve().parent

from PyQt5.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QColor, QFont, QPalette  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

import metas2027_module as modulo  # noqa: E402

HOY = date(2026, 12, 30)


class HiloFalso(QObject):
    datos_listos = pyqtSignal(object, str)

    def __init__(self, *args, parent=None, **kwargs):
        super().__init__(parent)

    def start(self):
        pass


def crear(oscuro: bool, guerrero: bool, ancho: int, alto: int):
    datos = SimpleNamespace(CargaNacionalThread=HiloFalso, CargaInfoplazaThread=HiloFalso, CargaHistoricoThread=HiloFalso,
                            registros_locales=lambda *a: {})
    parches = [patch.object(modulo, "_datos", lambda: datos), patch.object(modulo, "CatalogoThread", HiloFalso),
               patch.object(modulo, "hoy_actual", lambda: HOY)]
    for p in parches:
        p.start()
    main = MagicMock(spec=[])
    main.current_username = "613@infoplazas.org.pa"
    main.modo_guerrero_activo = guerrero
    main.is_dark_mode = oscuro
    w = modulo.Metas2027Widget(main_app=main)
    # el fondo lo da la ventana principal en la app; aquí se simula con el de cada tema
    paleta = w.palette()
    paleta.setColor(QPalette.Window, QColor("#0f172a" if oscuro else "#f8fafc"))
    w.setPalette(paleta)
    w.setAutoFillBackground(True)
    w.resize(ancho, alto)
    w.show()
    return w, parches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=int, default=1500)
    ap.add_argument("--alto", type=int, default=1250)
    ap.add_argument("--fuente", default="Segoe UI")
    args = ap.parse_args()
    app = QApplication.instance() or QApplication([])
    app.setFont(QFont(args.fuente, 9))

    for oscuro in (True, False):
        sufijo = "oscuro" if oscuro else "claro"
        for guerrero, nombre in ((False, "reglas-dinamizador"), (True, "reglas-guerrero")):
            w, parches = crear(oscuro, guerrero, args.ancho, args.alto)
            w.seleccionar_pestana("reglas")
            for _ in range(3):
                app.processEvents()
            ruta = DESTINO / f"{nombre}-{sufijo}.png"
            w.grab().save(str(ruta))
            print("guardado", ruta, "·", w.estado_pestana("reglas")[0], "·", type(w.pagina("reglas").cuerpo()).__name__)
            w.close()
            for p in parches:
                p.stop()


if __name__ == "__main__":
    main()
