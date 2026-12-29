"""Capturas offscreen (QWidget.grab) de «Vista nacional» (T7) con datos de muestra.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  nac-completa-*.png    Modo Guerrero, «Vista nacional» de diciembre 2026: KPI, promedios y ranking completo
  nac-filtro-*.png      ... con el filtro «Chiriquí» y la búsqueda «a» (puestos renumerados)
  nac-mes-*.png         ... noviembre 2026 (otro ranking; casi todas sin registros)

También imprime cuánto tarda en pintarse y en filtrarse un ranking de ~430 Infoplazas.

No toca la red, Supabase ni la base real: los hilos de carga de `metas2027_datos` y el del catálogo se
reemplazan por dobles que entregan datos de muestra. Uso (desde la raíz del proyecto):

    timeout 180 python design/metas2027-t7/render_t7.py [--ancho 1500] [--alto 1700]
"""
import argparse
import os
import sys
import time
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
import metas2027_reglas as reglas  # noqa: E402

HOY = date(2026, 12, 10)
TEC, OTRA = reglas.CATEGORIAS_CAPACITACION[0], reglas.CATEGORIAS_CAPACITACION[-1]
ACT_CAT = reglas.CATEGORIAS_ACTIVIDAD[0]
REGIONALES = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]
NOMBRES = ["Alanje", "Boquete", "El Carate", "Tonosí", "Soná Norte", "Las Tablas", "Macaracas", "Chitré", "Penonomé",
           "La Chorrera", "Capira", "Tolé", "David Este", "Bugaba", "Santiago", "Atalaya", "Pedasí", "Guararé",
           "Los Pozos", "Natá"]


def cap(mes, tema, horas=3, imparte="Dinamizador", categoria=TEC):
    return {"anio": 2026, "mes": mes, "categoria": categoria, "tema": tema, "horas": horas, "imparte": imparte}


def cv(mes, curso, horas=60, participante="Dinamizador", categoria=TEC):
    return {"anio": 2026, "mes": mes, "categoria": categoria, "curso": curso, "plataforma": "PruébaT", "horas": horas,
            "participante": participante}


def act(mes, actividad, horas=3, responsable="Dinamizador"):
    return {"anio": 2026, "mes": mes, "categoria": ACT_CAT, "actividad": actividad, "horas": horas,
            "responsable": responsable}


def muestra(n: int):
    """Catálogo de n Infoplazas (cada 25.ª cerrada) y sus registros (deterministas; la 3.ª parte sin informe)."""
    catalogo, registros = [], {}
    for i in range(1, n + 1):
        nombre = NOMBRES[i % len(NOMBRES)] if n < 60 else f"Infoplaza {i:03d}"
        catalogo.append({"numero": i * 7 % 700 + 1 if n < 60 else i, "nombre": nombre, "regional": REGIONALES[i % 4],
                         "cerrada": i % 25 == 0})
        numero = catalogo[-1]["numero"]
        if i % 5 == 3:
            continue                                     # sin informe
        caps = [cap("Diciembre", f"Taller {k}") for k in range(i % 5)]
        cvs = [cv("Diciembre", f"Curso {k}") for k in range(i % 4)]
        acts = [act("Diciembre", f"Actividad {k}") for k in range(i % 3)]
        if i % 4 == 0:
            caps.append(cap("Noviembre", "Taller de noviembre"))
        registros[numero] = {"capacitaciones": caps, "virtuales": cvs, "actividades": acts}
    return catalogo, registros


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


def crear(oscuro: bool, ancho: int, alto: int):
    nacional, infoplaza, catalogo = hilo("Nacional"), hilo("Infoplaza"), hilo("Catalogo")
    datos = SimpleNamespace(CargaNacionalThread=nacional, CargaInfoplazaThread=infoplaza,
                            registros_locales=lambda *a: {})
    parches = [patch.object(modulo, "_datos", lambda: datos), patch.object(modulo, "CatalogoThread", catalogo),
               patch.object(modulo, "hoy_actual", lambda: HOY)]
    for p in parches:
        p.start()
    main = MagicMock(spec=[])
    main.current_username = "613@infoplazas.org.pa"
    main.modo_guerrero_activo = True
    main.is_dark_mode = oscuro
    w = modulo.Metas2027Widget(main_app=main)
    # el fondo lo da la ventana principal en la app; aquí se simula con el de cada tema
    paleta = w.palette()
    paleta.setColor(QPalette.Window, QColor("#0f172a" if oscuro else "#f8fafc"))
    w.setPalette(paleta)
    w.setAutoFillBackground(True)
    w.resize(ancho, alto)
    w.show()
    return w, SimpleNamespace(nacional=nacional), parches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=int, default=1500)
    ap.add_argument("--alto", type=int, default=1700)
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

    catalogo, registros = muestra(18)
    for oscuro in (True, False):
        sufijo = "oscuro" if oscuro else "claro"
        w, hilos, parches = crear(oscuro, args.ancho, args.alto)
        hilos.nacional.pendientes[-1].entregar(
            SimpleNamespace(infoplazas=catalogo, registros=registros, periodos=[]), "")
        foto(w, "nac-completa", sufijo)

        v = w.pagina("nac").cuerpo()
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.buscador.setText("a")
        foto(w, "nac-filtro", sufijo)

        w.combo_mes.setCurrentIndex(w._meses.index((2026, 11)))
        foto(w, "nac-mes", sufijo)
        w.close()
        for p in parches:
            p.stop()

    # Tiempo de un ranking del tamaño real (~430 Infoplazas)
    grande, regs_grande = muestra(430)
    w, hilos, parches = crear(False, args.ancho, args.alto)
    t0 = time.perf_counter()
    hilos.nacional.pendientes[-1].entregar(SimpleNamespace(infoplazas=grande, registros=regs_grande, periodos=[]), "")
    app.processEvents()
    pintado = time.perf_counter() - t0
    v = w.pagina("nac").cuerpo()
    filas = len(v.numeros)
    t0 = time.perf_counter()
    v.buscador.setText("1")
    v.combo_regional.setCurrentIndex(v.combo_regional.findText("Panamá"))
    app.processEvents()
    filtrado = time.perf_counter() - t0
    print(f"430 Infoplazas: filas={filas} pintado={pintado:.3f} s filtrado(2 cambios)={filtrado:.3f} s")
    w.close()
    for p in parches:
        p.stop()


if __name__ == "__main__":
    main()
