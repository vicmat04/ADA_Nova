"""Capturas offscreen (QWidget.grab) de «Mi cumplimiento» / «Detalle por Infoplaza» (T6) con datos de muestra.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  din-cumplimiento-*.png   Dinamizador, «Mi cumplimiento» (diciembre 2026, detalle de presenciales)
  din-virtuales-*.png      ... eligiendo la tarjeta «Cursos virtuales» y un mes anterior (septiembre, el máximo)
  din-mes-vacio-*.png      ... un mes sin registros (octubre) con el aviso de registros sin mes
  gue-detalle-*.png        Modo Guerrero, «Detalle por Infoplaza» (con el selector de Infoplaza)

No toca la red, Supabase ni la base real: los hilos de carga de `metas2027_datos` y el del catálogo se
reemplazan por dobles que entregan datos de muestra. Uso (desde la raíz del proyecto):

    timeout 120 python design/metas2027-t6/render_t6.py [--ancho 1500] [--alto 1000]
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
import metas2027_reglas as reglas  # noqa: E402

HOY = date(2026, 12, 10)
TEC, OTRA = reglas.CATEGORIAS_CAPACITACION[0], reglas.CATEGORIAS_CAPACITACION[-1]
ACT_CAT = reglas.CATEGORIAS_ACTIVIDAD[0]
CATALOGO = [
    {"numero": 613, "nombre": "El Carate", "regional": "Los Santos", "cerrada": False},
    {"numero": 273, "nombre": "Boquete", "regional": "Chiriquí", "cerrada": False},
    {"numero": 4, "nombre": "Alanje", "regional": "Chiriquí", "cerrada": False},
]


def cap(mes, tema, horas=3, imparte="Dinamizador", categoria=TEC):
    return {"anio": 2026, "mes": mes, "categoria": categoria, "tema": tema, "horas": horas, "imparte": imparte}


def cv(mes, curso, horas=60, participante="Dinamizador", categoria=TEC):
    return {"anio": 2026, "mes": mes, "categoria": categoria, "curso": curso, "plataforma": "PruébaT", "horas": horas,
            "participante": participante}


def act(mes, actividad, horas=3, responsable="Dinamizador"):
    return {"anio": 2026, "mes": mes, "categoria": ACT_CAT, "actividad": actividad, "horas": horas,
            "responsable": responsable}


# sep 65.0 (máximo) · oct sin registros · nov 49.6 · dic 35.1; hay dos registros sin mes
REGISTROS = {
    "capacitaciones": [cap("Septiembre", f"Taller {i}") for i in range(3)]
    + [cap("Noviembre", "Excel intermedio"), cap("Noviembre", "Word para el hogar"), cap("Noviembre", "Presentaciones"),
       cap("Diciembre", "Programación básica"), cap("Diciembre", "Charla de ciberseguridad", horas=1,
                                                      imparte="Institución aliada", categoria=OTRA),
       {"anio": 2026, "mes": "", "categoria": TEC, "tema": "Taller sin mes", "horas": 3, "imparte": "Dinamizador"},
       {"anio": 2026, "mes": None, "categoria": TEC, "tema": "Otro sin mes", "horas": 2, "imparte": "Dinamizador"}],
    "virtuales": [cv("Septiembre", f"Curso {i}") for i in range(6)]
    + [cv("Noviembre", "Introducción a la IA"), cv("Diciembre", "Python desde cero"),
       cv("Diciembre", "Hojas de cálculo", horas=12, categoria=OTRA, participante="Usuario de la Infoplaza")],
    "actividades": [act("Septiembre", "Feria"), act("Septiembre", "Jornada")] + [act("Noviembre", "Charla comunitaria")]
    + [act("Diciembre", "Feria del libro"), act("Diciembre", "Jornada de limpieza")],
}
OTRA_INFOPLAZA = {
    "capacitaciones": [cap("Diciembre", "Taller de robótica"), cap("Diciembre", "Inglés básico", categoria="Idiomas")],
    "virtuales": [cv("Diciembre", "Curso de Excel", horas=20, categoria=OTRA)],
    "actividades": [act("Diciembre", "Día de la familia", horas=2, responsable="Institución aliada")],
}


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
    w = modulo.Metas2027Widget(main_app=main)
    # el fondo lo da la ventana principal en la app; aquí se simula con el de cada tema
    paleta = w.palette()
    paleta.setColor(QPalette.Window, QColor("#0f172a" if oscuro else "#f8fafc"))
    w.setPalette(paleta)
    w.setAutoFillBackground(True)
    w.resize(ancho, alto)
    w.show()
    return w, SimpleNamespace(nacional=nacional, infoplaza=infoplaza, catalogo=catalogo), parches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=int, default=1500)
    ap.add_argument("--alto", type=int, default=1000)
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
        hilos.catalogo.pendientes[-1].entregar(list(CATALOGO), "")
        hilos.infoplaza.pendientes[-1].entregar(REGISTROS, "")
        foto(w, "din-cumplimiento", sufijo)
        w.pagina("mes").cuerpo().tarjetas["virtuales"].clicked.emit()
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 9)))
        foto(w, "din-virtuales", sufijo)
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 10)))
        foto(w, "din-mes-vacio", sufijo)
        w.close()
        for p in parches:
            p.stop()

        w, hilos, parches = crear(oscuro, True, args.ancho, args.alto)
        w.seleccionar_pestana("ip")
        hilos.catalogo.pendientes[-1].entregar(list(CATALOGO), "")
        hilos.infoplaza.pendientes[-1].entregar(REGISTROS, "")
        w.combo_infoplaza.setCurrentIndex(w.combo_infoplaza.findData(273))
        hilos.infoplaza.pendientes[-1].entregar(OTRA_INFOPLAZA, "")
        foto(w, "gue-detalle", sufijo)
        w.close()
        for p in parches:
            p.stop()


if __name__ == "__main__":
    main()
