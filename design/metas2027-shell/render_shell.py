"""Capturas offscreen (QWidget.grab) del cascarón «Metas 2027» (T5) con datos de muestra.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  din-cumplimiento-*.png   Dinamizador, «Mi cumplimiento» con datos cargados
  din-cargando-*.png       ... mientras carga
  din-error-*.png          ... con un error de descarga y el botón «Reintentar»
  gue-nacional-*.png       Modo Guerrero, «Vista nacional»
  gue-detalle-*.png        Modo Guerrero, «Detalle por Infoplaza» (con el selector de Infoplaza)
  gue-reglas-*.png         Modo Guerrero, «Reglas y datos» (sin selectores)

No toca la red, Supabase ni la base real: los hilos de carga de `metas2027_datos` y el del catálogo se
reemplazan por dobles que entregan datos de muestra cuando el script lo decide. Uso (desde la raíz):

    timeout 120 python design/metas2027-shell/render_shell.py [--ancho 1500] [--alto 760]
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

HOY = date(2026, 12, 10)
CATALOGO = [
    {"numero": 613, "nombre": "El Carate", "regional": "Los Santos", "cerrada": False},
    {"numero": 273, "nombre": "Boquete", "regional": "Chiriquí", "cerrada": False},
    {"numero": 4, "nombre": "Alanje", "regional": "Chiriquí", "cerrada": False},
    {"numero": 88, "nombre": "Las Tablas", "regional": "Los Santos", "cerrada": False},
]
REGISTROS = {
    "capacitaciones": [{"mes": "Diciembre", "anio": 2026}] * 3,
    "virtuales": [{"mes": "Noviembre", "anio": 2026}],
    "actividades": [{"mes": "Diciembre", "anio": 2026}] * 5,
}
NACIONAL = SimpleNamespace(infoplazas=CATALOGO, registros={613: REGISTROS, 273: REGISTROS}, periodos=[(2026, 3)])


class HiloFalso(QObject):
    datos_listos = pyqtSignal(object, str)
    pendientes = None

    def __init__(self, *args, parent=None, **kwargs):
        super().__init__(parent)
        self.args = args
        type(self).pendientes.append(self)

    def start(self):
        pass

    def entregar(self, datos=None, error=""):
        self.datos_listos.emit(datos, error)


def hilo(nombre):
    return type(nombre, (HiloFalso,), {"pendientes": []})


def crear(oscuro: bool, guerrero: bool, ancho: int, alto: int):
    nacional, infoplaza, catalogo = hilo("Nacional"), hilo("Infoplaza"), hilo("Catalogo")
    datos = SimpleNamespace(CargaNacionalThread=nacional, CargaInfoplazaThread=infoplaza,
                            registros_locales=lambda *a: REGISTROS)
    parches = [patch.object(modulo, "_datos", lambda: datos), patch.object(modulo, "CatalogoThread", catalogo),
               patch.object(modulo, "hoy_actual", lambda: HOY)]
    for p in parches:
        p.start()
    main = MagicMock(spec=[])
    main.current_username = "613@infoplazas.org.pa"
    main.modo_guerrero_activo = guerrero
    main.is_dark_mode = oscuro
    w = Metas2027Widget(main_app=main)
    # el fondo lo da la ventana principal en la app; aquí se simula con el de cada tema
    paleta = w.palette()
    paleta.setColor(QPalette.Window, QColor("#0f172a" if oscuro else "#f8fafc"))
    w.setPalette(paleta)
    w.setAutoFillBackground(True)
    w.resize(ancho, alto)
    w.show()
    return w, SimpleNamespace(nacional=nacional, infoplaza=infoplaza, catalogo=catalogo), parches


Metas2027Widget = modulo.Metas2027Widget


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=int, default=1500)
    ap.add_argument("--alto", type=int, default=760)
    ap.add_argument("--fuente", default="Segoe UI")
    args = ap.parse_args()
    app = QApplication.instance() or QApplication([])
    app.setFont(QFont(args.fuente, 9))

    def foto(w, nombre, sufijo):
        for _ in range(3):
            app.processEvents()
        ruta = DESTINO / f"{nombre}-{sufijo}.png"
        w.grab().save(str(ruta))
        print("guardado", ruta)

    for oscuro in (True, False):
        sufijo = "oscuro" if oscuro else "claro"

        w, hilos, parches = crear(oscuro, False, args.ancho, args.alto)
        foto(w, "din-cargando", sufijo)
        hilos.catalogo.pendientes[-1].entregar(list(CATALOGO), "")
        hilos.infoplaza.pendientes[-1].entregar(REGISTROS, "")
        foto(w, "din-cumplimiento", sufijo)
        w.refrescar()
        hilos.infoplaza.pendientes[-1].entregar(None, "HTTP 503: Service Unavailable")
        foto(w, "din-error", sufijo)
        w.close()
        for p in parches:
            p.stop()

        w, hilos, parches = crear(oscuro, True, args.ancho, args.alto)
        hilos.nacional.pendientes[-1].entregar(NACIONAL, "")
        foto(w, "gue-nacional", sufijo)
        w.seleccionar_pestana("ip")
        hilos.infoplaza.pendientes[-1].entregar(REGISTROS, "")
        foto(w, "gue-detalle", sufijo)
        w.seleccionar_pestana("reglas")
        foto(w, "gue-reglas", sufijo)
        w.close()
        for p in parches:
            p.stop()


if __name__ == "__main__":
    main()
