"""Capturas offscreen (QWidget.grab) de «Histórico 2025–2026» (T9) con datos de muestra inventados.

Genera en esta carpeta, en tema oscuro y claro (sufijos «-oscuro» / «-claro»):
  hist-dinamizador-*.png         Dinamizador: su resultado (avance final, metas, reportes por mes)
  hist-guerrero-*.png            Modo Guerrero sin Infoplaza elegida («Seleccione una Infoplaza…») y el cuadro nacional
                                 (el «Cuadro de Metas»: ID, Infoplaza, Regional, Provincia, Progreso (%), Estado, Meses
                                 Subidos, Metas al 100%; filtros Regional / Provincia / Buscar y «Exportar Metas a Excel»)
  hist-guerrero-seleccion-*.png  ... regional «Chiriquí», provincia «Bocas del Toro», búsqueda «a» y una fila elegida

También imprime cuánto tarda en pintarse y en filtrarse el cuadro de 431 Infoplazas.

No toca la red, Supabase ni la base real: los hilos de carga de `metas2027_datos` y el del catálogo se
reemplazan por dobles que entregan filas de muestra con la forma de `metas_historico_2025_2026`. Uso (desde la
raíz del proyecto):

    timeout 180 python design/metas2027-t9/render_t9.py [--ancho 1500] [--alto 1500]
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

import metas2027_datos as datos_  # noqa: E402
import metas2027_module as modulo  # noqa: E402

HOY = date(2026, 12, 30)
REGIONALES = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]
PROVINCIAS = {"Chiriquí": ("Chiriquí", "Bocas del Toro"), "Los Santos": ("Los Santos", "Herrera"),
              "Panamá": ("Panamá", "Panamá Oeste"), "Veraguas": ("Veraguas", "Coclé")}
NOMBRES = ["Alanje", "Boquete", "El Carate", "Tonosí", "Soná Norte", "Las Tablas", "Macaracas", "Chitré", "Penonomé",
           "La Chorrera", "Capira", "Tolé", "David Este", "Bugaba", "Santiago", "Atalaya", "Pedasí", "Guararé",
           "Los Pozos", "Natá"]
LOGRADO_613 = {"pv_usuario": 9.2, "pv_dinamizador": 10, "virtuales": 13.5, "otras_capacit": 12, "otras_actividades": 8,
               "rs_publicar": 7.5, "rs_compartir": 6, "mesas": 10, "buenas_acciones": 5, "dia_internet": 5}
VALOR_613 = {"pv_usuario": 92, "pv_dinamizador": 20, "virtuales": 45, "otras_capacit": 16, "otras_actividades": 16,
             "rs_publicar": 150, "rs_compartir": 120, "mesas": 2, "buenas_acciones": 1, "dia_internet": 1}
REPORTES_613 = ("2025_11", "2025_12", "2026_02", "2026_03", "2026_04", "2026_05", "2026_06", "2026_08")


def fila(numero, nombre, regional, logrado=None, valores=None, reportes=(), puesto=1, total=1, avance=None, provincia=None):
    f = {"infoplaza_numero": numero, "nombre_infoplaza": nombre, "regional": regional,
         "provincia_comarca": provincia or regional}
    for m in datos_.HISTORICO_METAS:
        f[f"{m.clave}_valor"] = (valores or {}).get(m.clave, 0)
        f[f"{m.clave}_logrado"] = (logrado or {}).get(m.clave, 0)
    for sufijo, _ in datos_.HISTORICO_MESES:
        f[f"reporte_{sufijo}"] = sufijo in reportes
    f["avance_final"] = avance if avance is not None else round(sum((logrado or {}).values()), 1)
    f["puesto_regional"], f["total_regional"] = puesto, total
    return f


def muestra(n):
    """n Infoplazas (la 613 es la propia); los avances se reparten de 0 a 110 con empates, como en el cierre real."""
    filas = [fila(613, "El Carate", "Los Santos", LOGRADO_613, VALOR_613, REPORTES_613, puesto=8, total=27)]
    for i in range(1, n):
        numero = i if i != 613 else 614
        nombre = NOMBRES[i % len(NOMBRES)] if n < 60 else f"Infoplaza {i:03d}"
        avance = ((i * 37) % 111) + (0.5 if i % 3 == 0 else 0.0)
        reportes = tuple(s for k, (s, _) in enumerate(datos_.HISTORICO_MESES) if (i + k) % 3)
        logrado = {m.clave: m.peso * min(avance, 100) / 100 for m in datos_.HISTORICO_METAS if not m.bonus}
        logrado["bonus"] = max(0.0, avance - 100)
        valores = {m.clave: round(logrado[m.clave] / m.peso * m.meta_total, 1) if not m.bonus else int(logrado["bonus"] > 0)
                   for m in datos_.HISTORICO_METAS}
        regional = REGIONALES[i % 4]
        filas.append(fila(numero, nombre, regional, logrado, valores, reportes, 1 + i % 9, 9, avance,
                          provincia=PROVINCIAS[regional][(i // 4) % 2]))
    return filas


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
    nacional, infoplaza, catalogo, historico = hilo("Nacional"), hilo("Infoplaza"), hilo("Catalogo"), hilo("Historico")
    datos = SimpleNamespace(CargaNacionalThread=nacional, CargaInfoplazaThread=infoplaza, CargaHistoricoThread=historico,
                            registros_locales=lambda *a: {})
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
    return w, SimpleNamespace(historico=historico, catalogo=catalogo), parches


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

    filas = muestra(24)
    for oscuro in (True, False):
        sufijo = "oscuro" if oscuro else "claro"

        # Dinamizador (solo su Infoplaza)
        w, hilos, parches = crear(oscuro, False, args.ancho, 900)
        w.seleccionar_pestana("hist")
        hilos.historico.pendientes[-1].entregar([filas[0]], "")
        foto(w, "hist-dinamizador", sufijo)
        w.close()
        for p in parches:
            p.stop()

        # Modo Guerrero: sin elegir y con una fila elegida
        w, hilos, parches = crear(oscuro, True, args.ancho, args.alto)
        w.seleccionar_pestana("hist")
        hilos.historico.pendientes[-1].entregar(filas, "")
        foto(w, "hist-guerrero", sufijo)
        v = w.pagina("hist").cuerpo()
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.combo_provincia.setCurrentIndex(v.combo_provincia.findText("Bocas del Toro"))
        v.buscador.setText("a")
        v.seleccionar(v.numeros[1])
        foto(w, "hist-guerrero-seleccion", sufijo)
        w.close()
        for p in parches:
            p.stop()

    # Tiempo del cuadro nacional del tamaño real (431 Infoplazas)
    w, hilos, parches = crear(False, True, args.ancho, args.alto)
    w.seleccionar_pestana("hist")
    grande = muestra(431)
    t0 = time.perf_counter()
    hilos.historico.pendientes[-1].entregar(grande, "")
    app.processEvents()
    pintado = time.perf_counter() - t0
    v = w.pagina("hist").cuerpo()
    filas_n = v.tabla.rowCount()
    t0 = time.perf_counter()
    v.buscador.setText("1")
    app.processEvents()
    buscado = time.perf_counter() - t0
    t0 = time.perf_counter()
    v.combo_regional.setCurrentIndex(v.combo_regional.findText("Panamá"))
    app.processEvents()
    regional = time.perf_counter() - t0
    t0 = time.perf_counter()
    v.seleccionar(v.numeros[0])
    app.processEvents()
    elegido = time.perf_counter() - t0
    print(f"431 Infoplazas: filas={filas_n} pintado={pintado:.3f} s búsqueda={buscado:.3f} s regional={regional:.3f} s "
          f"elegir={elegido:.3f} s")
    w.close()
    for p in parches:
        p.stop()


if __name__ == "__main__":
    main()
