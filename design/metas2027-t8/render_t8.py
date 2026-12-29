"""Capturas offscreen (QWidget.grab) de «Acumulado» (T8) con datos de muestra.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  acu-guerrero-*.png      Modo Guerrero, rango completo (sep 2026 – feb 2027): KPI y una fila por Infoplaza
  acu-guerrero-filtro-*.png  ... rango nov–feb, regional «Chiriquí» y búsqueda «a»
  acu-dinamizador-*.png   Dinamizador: solo su Infoplaza (un mes por fila), rango completo
  acu-dinamizador-rango-*.png  ... rango oct–dic

También imprime cuánto tarda en pintarse y en recalcularse un acumulado de ~430 Infoplazas × 12 meses.

No toca la red, Supabase ni la base real: los hilos de carga de `metas2027_datos` y el del catálogo se
reemplazan por dobles que entregan datos de muestra. Uso (desde la raíz del proyecto):

    timeout 180 python design/metas2027-t8/render_t8.py [--ancho 1500] [--alto 1500]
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

HOY = date(2027, 2, 10)                                  # meses evaluados: sep 2026 … feb 2027 (6)
HOY_LARGO = date(2027, 8, 15)                            # 12 meses: sep 2026 … ago 2027
TEC, OTRA = reglas.CATEGORIAS_CAPACITACION[0], reglas.CATEGORIAS_CAPACITACION[-1]
ACT_CAT = reglas.CATEGORIAS_ACTIVIDAD[0]
REGIONALES = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]
NOMBRES = ["Alanje", "Boquete", "El Carate", "Tonosí", "Soná Norte", "Las Tablas", "Macaracas", "Chitré", "Penonomé",
           "La Chorrera", "Capira", "Tolé", "David Este", "Bugaba", "Santiago", "Atalaya", "Pedasí", "Guararé",
           "Los Pozos", "Natá"]


def meses_hasta(hoy):
    return reglas.meses_evaluados(hoy)


def cap(anio, mes, tema, horas=3, imparte="Dinamizador", categoria=TEC):
    return {"anio": anio, "mes": reglas.MESES[mes - 1], "categoria": categoria, "tema": tema, "horas": horas,
            "imparte": imparte}


def cv(anio, mes, curso, horas=60, participante="Dinamizador", categoria=TEC):
    return {"anio": anio, "mes": reglas.MESES[mes - 1], "categoria": categoria, "curso": curso, "plataforma": "PruébaT",
            "horas": horas, "participante": participante}


def act(anio, mes, actividad, horas=3, responsable="Dinamizador"):
    return {"anio": anio, "mes": reglas.MESES[mes - 1], "categoria": ACT_CAT, "actividad": actividad, "horas": horas,
            "responsable": responsable}


def registros_de(i, hoy):
    """Registros deterministas de la Infoplaza i en cada mes evaluado (algunos meses vacíos, uno al máximo)."""
    caps, cvs, acts = [], [], []
    for k, (anio, mes) in enumerate(meses_hasta(hoy)):
        if (i + k) % 4 == 0:
            continue                                    # mes sin registros
        n = (i + k) % 5
        caps += [cap(anio, mes, f"Taller {j}") for j in range(n)]
        cvs += [cv(anio, mes, f"Curso {j}") for j in range((i + k) % 3 * 2)]
        acts += [act(anio, mes, f"Actividad {j}") for j in range((i + k) % 4)]
        if (i + k) % 7 == 0:                            # un mes completo: 65.0 %
            caps += [cap(anio, mes, f"Extra {j}") for j in range(3)]
            cvs += [cv(anio, mes, f"Extra {j}") for j in range(6)]
            acts += [act(anio, mes, f"Extra {j}") for j in range(2)]
    return {"capacitaciones": caps, "virtuales": cvs, "actividades": acts}


def muestra(n: int, hoy):
    """Catálogo de n Infoplazas (cada 25.ª cerrada) y sus registros (la 3.ª parte, sin informe)."""
    catalogo, registros = [], {}
    for i in range(1, n + 1):
        nombre = NOMBRES[i % len(NOMBRES)] if n < 60 else f"Infoplaza {i:03d}"
        numero = i * 7 % 700 + 1 if n < 60 else i
        catalogo.append({"numero": numero, "nombre": nombre, "regional": REGIONALES[i % 4], "cerrada": i % 25 == 0})
        if i % 5 == 3:
            continue                                     # sin informe
        registros[numero] = registros_de(i, hoy)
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


def crear(oscuro: bool, guerrero: bool, hoy, ancho: int, alto: int):
    nacional, infoplaza, catalogo = hilo("Nacional"), hilo("Infoplaza"), hilo("Catalogo")
    datos = SimpleNamespace(CargaNacionalThread=nacional, CargaInfoplazaThread=infoplaza,
                            registros_locales=lambda *a: {})
    parches = [patch.object(modulo, "_datos", lambda: datos), patch.object(modulo, "CatalogoThread", catalogo),
               patch.object(modulo, "hoy_actual", lambda: hoy)]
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


def elegir_mes(combo, mes):
    for i in range(combo.count()):
        if tuple(combo.itemData(i)) == mes:
            combo.setCurrentIndex(i)
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=int, default=1500)
    ap.add_argument("--alto", type=int, default=1500)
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

    catalogo, registros = muestra(18, HOY)
    propios = registros_de(3, HOY)
    for oscuro in (True, False):
        sufijo = "oscuro" if oscuro else "claro"

        # Modo Guerrero
        w, hilos, parches = crear(oscuro, True, HOY, args.ancho, args.alto)
        hilos.nacional.pendientes[-1].entregar(SimpleNamespace(infoplazas=catalogo, registros=registros, periodos=[]), "")
        w.seleccionar_pestana("acu")
        foto(w, "acu-guerrero", sufijo)
        v = w.pagina("acu").cuerpo()
        elegir_mes(v.combo_desde, (2026, 11))
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.buscador.setText("a")
        foto(w, "acu-guerrero-filtro", sufijo)
        w.close()
        for p in parches:
            p.stop()

        # Dinamizador (solo su Infoplaza)
        w, hilos, parches = crear(oscuro, False, HOY, args.ancho, 1000)
        hilos.infoplaza.pendientes[-1].entregar(propios, "")
        hilos.catalogo.pendientes[-1].entregar(catalogo, "")
        w.seleccionar_pestana("acu")
        foto(w, "acu-dinamizador", sufijo)
        v = w.pagina("acu").cuerpo()
        elegir_mes(v.combo_desde, (2026, 10))
        elegir_mes(v.combo_hasta, (2026, 12))
        foto(w, "acu-dinamizador-rango", sufijo)
        w.close()
        for p in parches:
            p.stop()

    # Tiempo de un acumulado del tamaño real (~430 Infoplazas × 12 meses)
    grande, regs_grande = muestra(430, HOY_LARGO)
    w, hilos, parches = crear(False, True, HOY_LARGO, args.ancho, args.alto)
    hilos.nacional.pendientes[-1].entregar(SimpleNamespace(infoplazas=grande, registros=regs_grande, periodos=[]), "")
    t0 = time.perf_counter()
    w.seleccionar_pestana("acu")
    app.processEvents()
    pintado = time.perf_counter() - t0
    v = w.pagina("acu").cuerpo()
    filas, columnas = v.tabla.rowCount(), v.tabla.columnCount()
    t0 = time.perf_counter()
    v.buscador.setText("1")
    app.processEvents()
    buscado = time.perf_counter() - t0
    t0 = time.perf_counter()
    v.combo_regional.setCurrentIndex(v.combo_regional.findText("Panamá"))
    app.processEvents()
    regional = time.perf_counter() - t0
    t0 = time.perf_counter()
    elegir_mes(v.combo_hasta, (2027, 6))
    app.processEvents()
    rango = time.perf_counter() - t0
    print(f"430 Infoplazas × 12 meses: filas={filas} columnas={columnas} pintado={pintado:.3f} s "
          f"búsqueda={buscado:.3f} s regional={regional:.3f} s rango={rango:.3f} s")
    w.close()
    for p in parches:
        p.stop()


if __name__ == "__main__":
    main()
