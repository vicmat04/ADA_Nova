"""Captura offscreen (QWidget.grab) de las tres pestañas del Informe Cuatrimestral con registros de muestra.

Genera en esta carpeta, en tema oscuro (con --claro, tema claro y sufijo «-claro»):
  impl-cap.png, impl-act.png, impl-cv.png, impl-cap-filtro-sep.png, impl-cap-aviso.png,
  impl-srv.png (III. Servicios), impl-est.png (IV. Estadísticas), impl-header.png (encabezado superior) e
  impl-cap-edicion.png / impl-act-edicion.png / impl-cv-edicion.png (modo edición: CANCELAR y ✔ ACTUALIZAR)

No toca la red ni la base real: `db` y `supabase_manager` del módulo se reemplazan por mocks, el APPDATA es
temporal y no se lee supabase_credentials.json. Uso (desde la raíz del proyecto):

    timeout 150 python design/informe-layout-2027/impl/render_impl.py [--claro] [--ancho 1650]
"""
import argparse
import builtins
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# la plataforma offscreen no trae tipografías: sin esto las capturas salen sin texto
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ))
DESTINO = Path(__file__).resolve().parent

_APPDATA_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


def importar_modulo():
    previo = os.environ.get("APPDATA")
    os.environ["APPDATA"] = _APPDATA_TMP.name
    abrir_real = builtins.open

    def abrir_sin_credenciales(file, *args, **kwargs):
        if str(file).endswith("supabase_credentials.json"):
            raise FileNotFoundError(file)
        return abrir_real(file, *args, **kwargs)

    try:
        with patch.object(builtins, "open", abrir_sin_credenciales):
            import informe_cuatrimestral_module as modulo
    finally:
        if previo is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = previo
    return modulo


informe = importar_modulo()
import metas2027_reglas as reglas  # noqa: E402
from PyQt5.QtGui import QFont  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

HOY = date(2026, 12, 10)
TEC, REFUERZO, COMPUTACION = reglas.CATEGORIAS_CAPACITACION[0], "Refuerzo Escolar", "Computación Básica"
ACT = reglas.CATEGORIAS_ACTIVIDAD
CATALOGO = (
    [{"tipo": "CAPACITACION", "nombre": n, "descripcion": "", "activo": True, "orden": i, "vigente_desde": "2026-09"}
     for i, n in enumerate(reglas.CATEGORIAS_CAPACITACION)]
    + [{"tipo": "ACTIVIDAD", "nombre": n, "descripcion": "", "activo": True, "orden": i, "vigente_desde": "2026-09"}
       for i, n in enumerate(reglas.CATEGORIAS_ACTIVIDAD)])


def cap(mes, categoria, tema, imparte, part, horas, obs=""):
    return {"mes": mes, "categoria": categoria, "tema": tema, "participantes": part, "horas": horas,
            "observaciones": obs, "imparte": imparte}


CAPS = [
    cap("Septiembre", TEC, "Crear Correo Para Jóvenes", "Dinamizador", 7, 2, "Dictado Por La Dinamizadora Maribel"),
    cap("Septiembre", REFUERZO, "Trabajando En Exsamenes Del Trimetre", None, 4, 4, "Asesoria De La Dinamizadora"),
    cap("Septiembre", REFUERZO, "Trabajos Para Los Exsamenes Del Trimetre", None, 5, 4, "Con Asesoria"),
    cap("Septiembre", "Plataformas Virtuales Para La Educación", "En La Plataforma De Pruebate", None, 1, 2, "Tomado Por Mi Persona"),
    cap("Octubre", COMPUTACION, "De Los Viros Que Afectan En La Computadora", None, 4, 2, "Fue Capacitacion Donde Investigamos"),
    cap("Octubre", REFUERZO, "Trabajo Para Colegiuo", None, 6, 2, "Un Grupo De Estudiantes"),
    cap("Octubre", TEC, "Excel Para Principiantes", "Institución aliada", 12, 3, "Con la alcaldía"),
    cap("Noviembre", TEC, "Uso Basico De Hojas De Calculo", None, 6, 2, "Dictado Por La Dinamizadora Maribel"),
    cap("Noviembre", REFUERZO, "Tareas Y Proyectos Del Cuarto Trimestre", None, 4, 2, "Con Asesoria"),
    cap("Diciembre", TEC, "Robótica Educativa", "Dinamizador", 10, 5, "Taller de fin de año"),
    cap("Diciembre", TEC, "Inteligencia Artificial Para Todos", "Dinamizador", 14, 4, ""),
    cap("Diciembre", reglas.CATEGORIAS_CAPACITACION[5], "Inglés Básico", "Institución aliada", 9, 3, ""),
    cap("", TEC, "Capacitación Sin Mes", "Dinamizador", 3, 1, ""),
]
ACTS = [
    {"mes": "Diciembre", "categoria": ACT[0], "actividad": "Feria Del Libro", "participantes": 40, "horas": 4,
     "observaciones": "Con la escuela", "responsable": "Dinamizador"},
    {"mes": "Diciembre", "categoria": ACT[1], "actividad": "Tarde De Cine", "participantes": 25, "horas": 2,
     "observaciones": "", "responsable": "Institución aliada"},
    {"mes": None, "categoria": "Reuniones", "actividad": "Reunion Del Acueducto", "participantes": 12, "horas": None,
     "observaciones": "", "responsable": None},
    {"mes": "Noviembre", "categoria": ACT[0], "actividad": "Día De Las Buenas Acciones", "participantes": 18, "horas": 3,
     "observaciones": "", "responsable": "Dinamizador"},
]
CVS = [
    {"mes": "Septiembre", "categoria": TEC, "curso": "Excel Intermedio", "plataforma": "PruébaT", "horas": 12,
     "participante": "Dinamizador", "observaciones": ""},
    {"mes": "Octubre", "categoria": reglas.CATEGORIAS_CAPACITACION[5], "curso": "Ingles A1", "plataforma": "Academia Coca-Cola",
     "horas": 8, "participante": "Usuario de la Infoplaza", "observaciones": ""},
    {"mes": "Diciembre", "categoria": TEC, "curso": "Introducción A La Programación", "plataforma": None, "horas": 20,
     "participante": "Usuario de la Infoplaza", "observaciones": ""},
]


def crear_widget(oscuro: bool, ancho: int):
    db = MagicMock()
    db.get_catalogo_categorias_local.side_effect = (
        lambda tipo=None: [dict(c) for c in CATALOGO if tipo is None or c["tipo"] == tipo])
    db.get_informe_cuatrimestral_local.return_value = {
        "header": None, "capacitaciones": [dict(c) for c in CAPS], "servicios": [],
        "otras_actividades": [dict(a) for a in ACTS], "cursos_virtuales": [dict(c) for c in CVS]}
    db.execute_query.return_value = []
    supabase = MagicMock()
    supabase.get_infoplaza.return_value = (None, "sin red")
    supabase.pull_informe_full.return_value = (None, "sin red")
    parches = [
        patch.object(informe, "db", db), patch.object(informe, "supabase_manager", supabase),
        patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 3)),
        patch.object(informe, "hoy_actual", lambda: HOY),
        patch.object(informe.InformeCuatrimestralTiraMesesThread, "start", lambda hilo: None),
        patch.object(informe.InformeCuatrimestralSyncThread, "start", lambda hilo: None),
        patch.object(informe.QTimer, "singleShot", staticmethod(lambda *a, **k: None)),
    ]
    for clase in (informe.InfoplazasTabWidget, informe.RegionalesTabWidget):
        if hasattr(clase, "load_data"):
            parches.append(patch.object(clase, "load_data", lambda *a, **k: None))
    for p in parches:
        p.start()
    w = informe.InformeCuatrimestralWidget()
    w.infoplaza_id = "613"
    w.infoplaza_info = {"numero": 613, "nombre": "El Carate", "distrito": "Las Tablas", "provincia": "Los Santos"}
    w.actualizar_encabezado_titulo()
    w.cargar_informe_actual()
    w.update_theme(oscuro)
    w.resize(ancho, 950)
    w.show()
    return w, parches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claro", action="store_true")
    ap.add_argument("--ancho", type=int, default=1650)
    ap.add_argument("--fuente", default="Segoe UI")
    args = ap.parse_args()
    app = QApplication.instance() or QApplication([])
    app.setFont(QFont(args.fuente, 9))
    w, parches = crear_widget(not args.claro, args.ancho)
    sufijo = "-claro" if args.claro else ""

    def pausa():
        for _ in range(3):
            app.processEvents()

    def foto(nombre):
        pausa()
        ruta = DESTINO / f"{nombre}{sufijo}.png"
        w.grab().save(str(ruta))
        print("guardado", ruta)

    def foto_encabezado(nombre):
        pausa()
        ruta = DESTINO / f"{nombre}{sufijo}.png"
        w.header_card.grab().save(str(ruta))
        print("guardado", ruta)

    def foto_edicion(nombre, pestana, tabla, columna, manejador, cancelar):
        w.tabs.setCurrentWidget(pestana)
        manejador(tabla.model().index(0, columna))
        foto(nombre)
        cancelar.click()

    pausa()
    foto_encabezado("impl-header")
    w.tabs.setCurrentWidget(w.tab_capacitaciones)
    foto("impl-cap")
    w.tira_capacitaciones.tarjetas()[0].click()
    foto("impl-cap-filtro-sep")
    w.tira_capacitaciones.btn_aviso.click()
    foto("impl-cap-aviso")
    w.tabs.setCurrentWidget(w.tab_actividades)
    foto("impl-act")
    w.tabs.setCurrentWidget(w.tab_cursos_virtuales)
    foto("impl-cv")
    foto_edicion("impl-cap-edicion", w.tab_capacitaciones, w.table_cap, w._cap_cols["tema"],
                 w._on_table_cap_double_clicked, w.btn_cancelar_edit_cap)
    foto_edicion("impl-act-edicion", w.tab_actividades, w.table_act, w._act_cols["actividad"],
                 w._on_table_act_double_clicked, w.btn_cancelar_edit_act)
    foto_edicion("impl-cv-edicion", w.tab_cursos_virtuales, w.table_cv, w._cv_cols["curso"],
                 w._on_table_cv_double_clicked, w.btn_cancelar_edit_cv)
    w.tabs.setCurrentWidget(w.tab_servicios)
    foto("impl-srv")
    w.tabs.setCurrentWidget(w.tab_rendimiento)
    foto("impl-est")
    print("ancho de la ventana:", w.width(), "| barra en dos filas:", w.tira_capacitaciones.dos_filas)
    w.hide()
    for p in parches:
        p.stop()


if __name__ == "__main__":
    main()
