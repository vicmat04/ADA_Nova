"""Metas 2027 Etapa 1 (T2): capa de datos local (SQLite) y payloads de Supabase.

Solo usa archivos SQLite temporales y mocks; nunca la red ni la base real.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# `database_manager` crea una instancia global al importarse: se redirige a un
# directorio temporal para que ese import nunca toque la base real del usuario.
_APPDATA_TMP = None
if "database_manager" not in sys.modules:
    _APPDATA_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    _appdata_previo = os.environ.get("APPDATA")
    os.environ["APPDATA"] = _APPDATA_TMP.name
    try:
        import database_manager  # noqa: F401
    finally:
        if _appdata_previo is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = _appdata_previo

import metas2027_reglas
from database_manager import DatabaseManager
from cuatrimestral_supabase_manager import CuatrimestralSupabaseManager


def nuevo_manager(db_path: str) -> DatabaseManager:
    """DatabaseManager independiente (sin singleton) sobre un archivo SQLite temporal."""
    manager = object.__new__(DatabaseManager)
    manager.db_path = db_path
    manager._initialized = True
    manager.init_db()
    return manager


def columnas(db_path: str, tabla: str):
    conn = sqlite3.connect(db_path)
    try:
        return [r[1] for r in conn.execute(f"PRAGMA table_info({tabla})")]
    finally:
        conn.close()


HEADER = {"cant_computadoras": 8, "asociado_nombre": "A", "asociado_cedula": "1",
          "dinamizador_nombre": "D", "dinamizador_cedula": "2", "observaciones_generales": "o"}


class MigracionSqliteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "viejo.db")

    def _crear_esquema_viejo(self):
        conn = sqlite3.connect(self.path)
        conn.executescript("""
            CREATE TABLE informe_capacitaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT, infoplaza_id TEXT NOT NULL,
                anio INTEGER NOT NULL, cuatrimestre INTEGER NOT NULL, mes TEXT NOT NULL,
                tema TEXT NOT NULL, participantes INTEGER DEFAULT 0, horas REAL DEFAULT 0,
                observaciones TEXT, orden INTEGER DEFAULT 0, categoria TEXT);
            CREATE TABLE informe_otras_actividades (
                id INTEGER PRIMARY KEY AUTOINCREMENT, infoplaza_id TEXT NOT NULL,
                anio INTEGER NOT NULL, cuatrimestre INTEGER NOT NULL, categoria TEXT,
                actividad TEXT NOT NULL, participantes INTEGER DEFAULT 0,
                observaciones TEXT, orden INTEGER DEFAULT 0);
            CREATE TABLE catalogo_categorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, nombre TEXT NOT NULL,
                descripcion TEXT, activo INTEGER DEFAULT 1, orden INTEGER DEFAULT 0,
                UNIQUE(tipo, nombre));
            INSERT INTO informe_capacitaciones (infoplaza_id, anio, cuatrimestre, mes, tema, participantes, horas, observaciones, orden, categoria)
                VALUES ('5', 2026, 2, 'Mayo', 'Excel', 12, 3.5, 'obs', 1, 'Ofimática');
            INSERT INTO informe_otras_actividades (infoplaza_id, anio, cuatrimestre, categoria, actividad, participantes, observaciones, orden)
                VALUES ('5', 2026, 2, 'Ferias y Exposiciones', 'Feria', 40, '', 1);
            INSERT INTO catalogo_categorias (tipo, nombre, descripcion, activo, orden)
                VALUES ('CAPACITACION', 'Ofimática', 'Word', 1, 1);
        """)
        conn.commit()
        conn.close()

    def test_agrega_columnas_y_tabla_sin_perder_filas(self):
        self._crear_esquema_viejo()
        nuevo_manager(self.path)

        self.assertIn("imparte", columnas(self.path, "informe_capacitaciones"))
        for col in ("mes", "horas", "responsable"):
            self.assertIn(col, columnas(self.path, "informe_otras_actividades"))
        self.assertIn("vigente_desde", columnas(self.path, "catalogo_categorias"))
        self.assertEqual(
            columnas(self.path, "informe_cursos_virtuales"),
            ["id", "infoplaza_id", "anio", "cuatrimestre", "mes", "categoria", "curso",
             "plataforma", "horas", "participante", "observaciones", "orden"])

        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        cap = conn.execute("SELECT * FROM informe_capacitaciones").fetchall()
        act = conn.execute("SELECT * FROM informe_otras_actividades").fetchall()
        conn.close()
        self.assertEqual(len(cap), 1)
        self.assertEqual((cap[0]["tema"], cap[0]["participantes"], cap[0]["horas"], cap[0]["categoria"]),
                         ("Excel", 12, 3.5, "Ofimática"))
        self.assertIsNone(cap[0]["imparte"])
        self.assertEqual(len(act), 1)
        self.assertEqual((act[0]["actividad"], act[0]["participantes"]), ("Feria", 40))
        self.assertEqual((act[0]["mes"], act[0]["horas"], act[0]["responsable"]), (None, None, None))

    def test_migracion_es_idempotente(self):
        self._crear_esquema_viejo()
        nuevo_manager(self.path)
        m = nuevo_manager(self.path)  # segunda inicialización sobre el mismo archivo
        cats = m.get_catalogo_categorias_local()
        oficiales = [c for c in cats if c["vigente_desde"] == "2026-09"]
        self.assertEqual(len(oficiales), 22)
        self.assertEqual(len(cats), 23)  # 22 oficiales + la antigua 'Ofimática'

    def test_catalogo_siembra_22_oficiales_y_deja_antiguas_sin_vigencia(self):
        self._crear_esquema_viejo()
        m = nuevo_manager(self.path)
        cap = m.get_catalogo_categorias_local("CAPACITACION")
        act = m.get_catalogo_categorias_local("ACTIVIDAD")
        vig_cap = [c["nombre"] for c in cap if c["vigente_desde"] == "2026-09"]
        vig_act = [c["nombre"] for c in act if c["vigente_desde"] == "2026-09"]
        self.assertEqual(sorted(vig_cap), sorted(metas2027_reglas.CATEGORIAS_CAPACITACION))
        self.assertEqual(sorted(vig_act), sorted(metas2027_reglas.CATEGORIAS_ACTIVIDAD))
        antigua = [c for c in cap if c["nombre"] == "Ofimática"][0]
        self.assertIn("vigente_desde", antigua)
        self.assertIsNone(antigua["vigente_desde"])

    def test_instalacion_nueva_conserva_catalogo_inicial_y_agrega_oficiales(self):
        m = nuevo_manager(os.path.join(self.tmp.name, "nuevo.db"))
        nombres = {(c["tipo"], c["nombre"]): c["vigente_desde"] for c in m.get_catalogo_categorias_local()}
        self.assertIn(("CAPACITACION", "Computación Básica"), nombres)
        self.assertIsNone(nombres[("CAPACITACION", "Computación Básica")])
        self.assertEqual(sum(1 for v in nombres.values() if v == "2026-09"), 22)

    def test_batch_local_respeta_vigente_desde_solo_si_viene_en_los_datos(self):
        m = nuevo_manager(os.path.join(self.tmp.name, "lote.db"))
        # Nube sin migrar: la fila no trae la clave -> no pisa la vigencia local.
        m.save_catalogo_categorias_batch_local([{"tipo": "CAPACITACION", "nombre": "Idiomas", "orden": 3}])
        idiomas = [c for c in m.get_catalogo_categorias_local("CAPACITACION") if c["nombre"] == "Idiomas"][0]
        self.assertEqual(idiomas["vigente_desde"], "2026-09")
        # Nube migrada: la clave viene (incluso NULL) y manda.
        m.save_catalogo_categorias_batch_local([
            {"tipo": "CAPACITACION", "nombre": "Idiomas", "orden": 3, "vigente_desde": "2026-09"},
            {"tipo": "CAPACITACION", "nombre": "Ofimática", "orden": 20, "vigente_desde": None},
        ])
        cats = {c["nombre"]: c["vigente_desde"] for c in m.get_catalogo_categorias_local("CAPACITACION")}
        self.assertEqual(cats["Idiomas"], "2026-09")
        self.assertIsNone(cats["Ofimática"])


class RoundTripLocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.m = nuevo_manager(os.path.join(self.tmp.name, "rt.db"))

    def test_periodo_con_campos_nuevos_y_cursos_virtuales(self):
        caps = [{"mes": "Septiembre", "categoria": "Tecnología", "tema": "IA", "participantes": 5,
                 "horas": 2.0, "observaciones": "x", "imparte": "Dinamizador"},
                {"mes": "Octubre", "categoria": "Idiomas", "tema": "Inglés", "participantes": 7,
                 "horas": 1.5, "observaciones": "", "imparte": "Institución aliada"}]
        acts = [{"mes": "Octubre", "categoria": "Cívica y Ciudadana", "actividad": "Charla",
                 "participantes": 30, "horas": 2.5, "responsable": "Institución aliada", "observaciones": ""}]
        cursos = [{"mes": "Noviembre", "categoria": "Tecnología", "curso": "Python", "plataforma": "PruébaT",
                   "horas": 12.0, "participante": "Usuario de la Infoplaza", "observaciones": "ok"},
                  {"mes": "Noviembre", "categoria": "Idiomas", "curso": "Inglés A1", "plataforma": "Otra plataforma",
                   "horas": 60, "participante": "Dinamizador", "observaciones": ""}]

        self.assertTrue(self.m.save_informe_cuatrimestral_local(
            "12", 2026, 3, HEADER, caps, [], acts, cursos_virtuales=cursos))
        data = self.m.get_informe_cuatrimestral_local("12", 2026, 3)

        self.assertEqual([c["imparte"] for c in data["capacitaciones"]], ["Dinamizador", "Institución aliada"])
        self.assertEqual([c["orden"] for c in data["capacitaciones"]], [1, 2])
        self.assertEqual(data["capacitaciones"][0]["categoria"], "Tecnología")
        a = data["otras_actividades"][0]
        self.assertEqual((a["mes"], a["horas"], a["responsable"]), ("Octubre", 2.5, "Institución aliada"))
        self.assertEqual(len(data["cursos_virtuales"]), 2)
        c0 = data["cursos_virtuales"][0]
        self.assertEqual((c0["infoplaza_id"], c0["anio"], c0["cuatrimestre"], c0["mes"], c0["categoria"],
                          c0["curso"], c0["plataforma"], c0["horas"], c0["participante"],
                          c0["observaciones"], c0["orden"]),
                         ("12", 2026, 3, "Noviembre", "Tecnología", "Python", "PruébaT", 12.0,
                          "Usuario de la Infoplaza", "ok", 1))
        self.assertEqual(data["cursos_virtuales"][1]["orden"], 2)

        # Guardar de nuevo reemplaza (no duplica) los cursos del período.
        self.m.save_informe_cuatrimestral_local("12", 2026, 3, HEADER, caps, [], acts, cursos_virtuales=cursos[:1])
        self.assertEqual(len(self.m.get_informe_cuatrimestral_local("12", 2026, 3)["cursos_virtuales"]), 1)
        # Otro período no se mezcla.
        self.assertEqual(self.m.get_informe_cuatrimestral_local("12", 2026, 2)["cursos_virtuales"], [])

    def test_fila_antigua_sin_campos_nuevos_se_guarda_y_carga_igual(self):
        caps = [{"mes": "Mayo", "categoria": "Ofimática", "tema": "Excel", "participantes": 12,
                 "horas": 3.5, "observaciones": "obs"}]
        acts = [{"categoria": "Ferias y Exposiciones", "actividad": "Feria", "participantes": 40,
                 "observaciones": "o"}]
        srv = [{"servicio_nombre": "Internet", "ofrecido": True, "es_personalizado": False, "observaciones": ""}]

        # Llamada con la firma anterior (sin cursos_virtuales).
        self.assertTrue(self.m.save_informe_cuatrimestral_local("3", 2026, 2, HEADER, caps, srv, acts))
        data = self.m.get_informe_cuatrimestral_local("3", 2026, 2)

        cap = data["capacitaciones"][0]
        self.assertEqual((cap["mes"], cap["categoria"], cap["tema"], cap["participantes"], cap["horas"],
                          cap["observaciones"], cap["orden"]),
                         ("Mayo", "Ofimática", "Excel", 12, 3.5, "obs", 1))
        self.assertIsNone(cap["imparte"])
        act = data["otras_actividades"][0]
        self.assertEqual((act["categoria"], act["actividad"], act["participantes"], act["observaciones"], act["orden"]),
                         ("Ferias y Exposiciones", "Feria", 40, "o", 1))
        self.assertEqual((act["mes"], act["horas"], act["responsable"]), (None, None, None))
        self.assertEqual(data["servicios"][0]["servicio_nombre"], "Internet")
        self.assertEqual(data["header"]["cant_computadoras"], 8)
        self.assertEqual(data["cursos_virtuales"], [])

    def test_cursos_none_conserva_y_lista_vacia_borra(self):
        cursos = [{"mes": "Octubre", "curso": "X", "horas": 4}]
        self.m.save_informe_cuatrimestral_local("3", 2026, 3, HEADER, [], [], [], cursos_virtuales=cursos)
        # Llamador antiguo (sin el parámetro) no borra los cursos ya guardados.
        self.m.save_informe_cuatrimestral_local("3", 2026, 3, HEADER, [], [], [])
        self.assertEqual(len(self.m.get_informe_cuatrimestral_local("3", 2026, 3)["cursos_virtuales"]), 1)
        self.m.save_informe_cuatrimestral_local("3", 2026, 3, HEADER, [], [], [], cursos_virtuales=[])
        self.assertEqual(self.m.get_informe_cuatrimestral_local("3", 2026, 3)["cursos_virtuales"], [])

    def test_horas_vacias_o_ausentes_en_actividad_quedan_null(self):
        acts = [{"actividad": "A", "horas": ""}, {"actividad": "B", "horas": 0}, {"actividad": "C"}]
        self.m.save_informe_cuatrimestral_local("3", 2026, 3, HEADER, [], [], acts)
        horas = [a["horas"] for a in self.m.get_informe_cuatrimestral_local("3", 2026, 3)["otras_actividades"]]
        self.assertEqual(horas, [None, 0.0, None])


class FakeRequests:
    """Sustituye CuatrimestralSupabaseManager._request: registra llamadas, sin red."""

    def __init__(self, get_responses=None):
        self.calls = []
        self.get_responses = get_responses or {}

    def __call__(self, endpoint, method="GET", data=None, prefer=None):
        self.calls.append((method, endpoint, data))
        if method == "GET":
            for fragmento, respuesta in self.get_responses.items():
                if endpoint.startswith(fragmento):
                    return respuesta, None
            return [{"id": 99}], None  # es_periodo_mas_reciente -> False (no toca el catálogo)
        if method == "POST" and endpoint.startswith("informe_cuatrimestral_header"):
            return [{"id": 99}], None
        return [], None

    def posts(self, tabla):
        return [c for c in self.calls if c[0] == "POST" and c[1] == tabla]

    def deletes(self, tabla):
        return [c for c in self.calls if c[0] == "DELETE" and c[1].startswith(tabla + "?")]


class PayloadsSupabaseTests(unittest.TestCase):
    def setUp(self):
        self.mgr = CuatrimestralSupabaseManager("https://example.invalid", "key")
        self.fake = FakeRequests()
        patcher = patch.object(self.mgr, "_request", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_push_incluye_campos_nuevos_y_cursos_virtuales(self):
        caps = [{"mes": "octubre", "categoria": "Tecnología", "tema": "ia", "participantes": 5, "horas": 2,
                 "observaciones": "", "imparte": "Institución aliada"}]
        acts = [{"mes": "noviembre", "categoria": "Cívica y Ciudadana", "actividad": "charla", "participantes": 3,
                 "horas": 1.5, "responsable": "Dinamizador", "observaciones": ""}]
        cursos = [{"mes": "noviembre", "categoria": "Tecnología", "curso": "python básico",
                   "plataforma": "PruébaT", "horas": 12, "participante": "Usuario de la Infoplaza",
                   "observaciones": ""}]
        ok, err = self.mgr.push_informe_full(12, 2026, 3, HEADER, caps, [], acts, cursos_virtuales=cursos)
        self.assertTrue(ok, err)

        cap = self.fake.posts("informe_capacitaciones")[0][2][0]
        self.assertEqual(cap["imparte"], "Institución aliada")  # opción cerrada: sin Title Case
        act = self.fake.posts("informe_otras_actividades")[0][2][0]
        self.assertEqual((act["mes"], act["horas"], act["responsable"]), ("Noviembre", 1.5, "Dinamizador"))
        self.assertEqual(self.fake.deletes("informe_cursos_virtuales")[0][1],
                         "informe_cursos_virtuales?infoplaza_numero=eq.12&anio=eq.2026&cuatrimestre=eq.3")
        cv = self.fake.posts("informe_cursos_virtuales")[0][2]
        self.assertEqual(len(cv), 1)
        self.assertEqual(cv[0], {
            "informe_id": 99, "infoplaza_numero": 12, "anio": 2026, "cuatrimestre": 3,
            "mes": "Noviembre", "categoria": "Tecnología", "curso": "Python Básico",
            "plataforma": "PruébaT", "horas": 12.0, "participante": "Usuario de la Infoplaza",
            "observaciones": "", "orden": 1})

    def test_categorias_oficiales_no_se_deforman_con_title_case(self):
        caps = [{"mes": "Octubre", "categoria": "Tecnología e Inteligencia Artificial (IA)", "tema": "t"}]
        acts = [{"actividad": "a", "categoria": "Feria, Exposición y Emprendimiento Comunitario"}]
        self.mgr.push_informe_full(12, 2026, 3, HEADER, caps, [], acts)
        self.assertEqual(self.fake.posts("informe_capacitaciones")[0][2][0]["categoria"],
                         "Tecnología e Inteligencia Artificial (IA)")
        self.assertEqual(self.fake.posts("informe_otras_actividades")[0][2][0]["categoria"],
                         "Feria, Exposición y Emprendimiento Comunitario")

    def test_push_fila_antigua_envia_el_mismo_payload_que_antes(self):
        caps = [{"mes": "mayo", "categoria": "ofimática básica", "tema": "excel", "participantes": 12,
                 "horas": 3.5, "observaciones": "obs"}]
        acts = [{"categoria": "ferias", "actividad": "feria", "participantes": 40, "observaciones": ""}]
        self.mgr.push_informe_full(12, 2026, 2, HEADER, caps, [], acts)

        cap = self.fake.posts("informe_capacitaciones")[0][2][0]
        self.assertEqual(cap, {
            "informe_id": 99, "infoplaza_numero": 12, "anio": 2026, "cuatrimestre": 2,
            "mes": "Mayo", "categoria": "Ofimática Básica", "tema": "Excel", "participantes": 12,
            "horas": 3.5, "observaciones": "Obs", "orden": 1})
        act = self.fake.posts("informe_otras_actividades")[0][2][0]
        self.assertEqual(act, {
            "informe_id": 99, "infoplaza_numero": 12, "anio": 2026, "cuatrimestre": 2,
            "categoria": "Ferias", "actividad": "Feria", "participantes": 40, "observaciones": "",
            "orden": 1})

    def test_push_mezcla_quita_solo_columnas_vacias_en_todas_las_filas(self):
        caps = [{"mes": "Octubre", "categoria": "Tecnología", "tema": "a", "imparte": "Dinamizador"},
                {"mes": "Octubre", "categoria": "Tecnología", "tema": "b"}]
        self.mgr.push_informe_full(12, 2026, 3, HEADER, caps, [], [])
        filas = self.fake.posts("informe_capacitaciones")[0][2]
        self.assertEqual([f["imparte"] for f in filas], ["Dinamizador", None])

    def test_push_devuelve_error_si_falla_el_insert(self):
        def falla_post(endpoint, method="GET", data=None, prefer=None):
            if method == "POST" and endpoint == "informe_capacitaciones":
                return None, "PGRST204 column imparte not found"
            return self.fake(endpoint, method, data, prefer)
        caps = [{"mes": "Octubre", "categoria": "Tecnología", "tema": "a", "imparte": "Dinamizador"}]
        with patch.object(self.mgr, "_request", falla_post):
            ok, err = self.mgr.push_informe_full(12, 2026, 3, HEADER, caps, [], [])
        self.assertFalse(ok)
        self.assertIn("PGRST204", err)

    def test_push_sin_cursos_no_toca_la_tabla_de_cursos(self):
        self.mgr.push_informe_full(12, 2026, 2, HEADER, [], [], [])
        self.assertEqual([c for c in self.fake.calls if "informe_cursos_virtuales" in c[1]], [])

    def test_push_con_lista_vacia_borra_los_cursos_del_periodo(self):
        self.mgr.push_informe_full(12, 2026, 3, HEADER, [], [], [], cursos_virtuales=[])
        self.assertEqual(len(self.fake.deletes("informe_cursos_virtuales")), 1)
        self.assertEqual(self.fake.posts("informe_cursos_virtuales"), [])

    def test_pull_descarga_cursos_virtuales(self):
        fila = {"id": 1, "mes": "Octubre", "curso": "Python", "orden": 1}
        self.fake.get_responses = {"informe_cursos_virtuales?": [fila]}
        data, err = self.mgr.pull_informe_full(12, 2026, 3)
        self.assertIsNone(err)
        self.assertEqual(data["cursos_virtuales"], [fila])
        eps = [c[1] for c in self.fake.calls if c[1].startswith("informe_cursos_virtuales")]
        self.assertEqual(eps, ["informe_cursos_virtuales?infoplaza_numero=eq.12&anio=eq.2026&cuatrimestre=eq.3&order=orden.asc"])
        # Las otras listas siguen presentes (informes anteriores a Metas 2027).
        for clave in ("header", "capacitaciones", "servicios", "otras_actividades"):
            self.assertIn(clave, data)

    def test_pull_antes_de_migrar_la_nube_devuelve_cursos_vacios(self):
        original = self.fake.__call__

        def con_error_en_cursos(endpoint, method="GET", data=None, prefer=None):
            if endpoint.startswith("informe_cursos_virtuales"):
                return None, "HTTP 404: tabla inexistente"
            return original(endpoint, method, data, prefer)

        with patch.object(self.mgr, "_request", con_error_en_cursos):
            data, err = self.mgr.pull_informe_full(12, 2026, 2)
        self.assertIsNone(err)
        self.assertEqual(data["cursos_virtuales"], [])

    def test_guardar_categoria_incluye_vigente_desde(self):
        self.fake.get_responses = {"catalogo_categorias?": []}  # la categoría aún no existe en la nube
        self.mgr.guardar_categoria_catalogo(
            {"tipo": "CAPACITACION", "nombre": "Tecnología e Inteligencia Artificial (IA)",
             "descripcion": "", "activo": True, "orden": 1, "vigente_desde": "2026-09"})
        payload = self.fake.posts("catalogo_categorias")[0][2][0]
        self.assertEqual(payload["vigente_desde"], "2026-09")
        self.assertEqual(payload["nombre"], "Tecnología e Inteligencia Artificial (IA)")

    def test_guardar_categoria_antigua_no_envia_vigente_desde(self):
        self.fake.get_responses = {"catalogo_categorias?": []}  # la categoría aún no existe en la nube
        self.mgr.guardar_categoria_catalogo(
            {"tipo": "CAPACITACION", "nombre": "ofimática", "descripcion": "d", "activo": True, "orden": 2,
             "vigente_desde": None})
        payload = self.fake.posts("catalogo_categorias")[0][2][0]
        self.assertNotIn("vigente_desde", payload)
        self.assertEqual(payload["nombre"], "Ofimática")

    def test_sincronizar_catalogo_trae_vigente_desde_de_la_nube(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        local = nuevo_manager(os.path.join(tmp.name, "sync.db"))
        nube = [{"tipo": "CAPACITACION", "nombre": "Idiomas", "descripcion": None, "activo": True,
                 "orden": 3, "vigente_desde": "2026-09"},
                {"tipo": "CAPACITACION", "nombre": "Ofimática", "descripcion": "", "activo": True,
                 "orden": 2, "vigente_desde": None}]
        self.fake.get_responses = {"catalogo_categorias": nube}
        with patch("database_manager.db", local):
            cats, err = self.mgr.sincronizar_catalogo_categorias()
        self.assertIsNone(err)
        por_nombre = {c["nombre"]: c for c in cats if c["tipo"] == "CAPACITACION"}
        self.assertEqual(por_nombre["Idiomas"]["vigente_desde"], "2026-09")
        self.assertIsNone(por_nombre["Ofimática"]["vigente_desde"])


if __name__ == "__main__":
    unittest.main()
