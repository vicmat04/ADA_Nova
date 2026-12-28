"""Metas 2027 Etapa 2 (T2): acceso de solo lectura a los datos nacionales.

Todo es simulado: nunca se usa la red ni la base real. `fetch_all`, `_request` y `urlopen` se
reemplazan por dobles que registran las peticiones, para comprobar que solo se hacen GET.
"""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import metas2027_datos as datos
import metas2027_evaluacion as ev
from cuatrimestral_supabase_manager import (
    COLUMNAS_METAS2027, TABLAS_METAS2027, CuatrimestralSupabaseManager)


def nuevo_manager() -> CuatrimestralSupabaseManager:
    return CuatrimestralSupabaseManager("https://example.invalid", "key")


class Response:
    def __init__(self, rows, content_range):
        self.rows = rows
        self.headers = {"Content-Range": content_range}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps(self.rows).encode()


class NubeFalsa:
    """Doble de `fetch_all` y `_request`: devuelve filas por tabla y registra cada petición."""

    def __init__(self, filas=None, catalogo=None, errores=None):
        self.filas = filas or {}
        self.catalogo = catalogo if catalogo is not None else []
        self.errores = errores or {}
        self.fetch = []        # (tabla, consulta)
        self.requests = []     # (endpoint, método)

    def fetch_all(self, tabla, consulta=""):
        self.fetch.append((tabla, consulta))
        if tabla in self.errores:
            return [], self.errores[tabla]
        return [dict(f) for f in self.filas.get(tabla, [])
                if self._coincide(f, consulta)], None

    @staticmethod
    def _coincide(fila, consulta):
        partes = dict(p.split("=", 1) for p in consulta.split("&") if "=" in p)
        anio, cuat, num = partes.get("anio"), partes.get("cuatrimestre"), partes.get("infoplaza_numero")
        return ((anio is None or fila.get("anio") == int(anio.split(".")[1]))
                and (cuat is None or fila.get("cuatrimestre") == int(cuat.split(".")[1]))
                and (num is None or fila.get("infoplaza_numero") == int(num.split(".")[1])))

    def request(self, endpoint, method="GET", data=None, prefer=None):
        self.requests.append((endpoint, method))
        return list(self.catalogo), None

    def aplicar(self, manager):
        return (patch.object(manager, "fetch_all", side_effect=self.fetch_all),
                patch.object(manager, "_request", side_effect=self.request))


def cap(num, anio=2026, cuat=3, mes="Septiembre", **extra):
    return {"infoplaza_numero": num, "anio": anio, "cuatrimestre": cuat, "mes": mes,
            "categoria": "Fortalecimiento Digital", "tema": "Excel", "horas": 2, "imparte": "Dinamizador", **extra}


def vir(num, anio=2026, cuat=3, mes="Septiembre", **extra):
    return {"infoplaza_numero": num, "anio": anio, "cuatrimestre": cuat, "mes": mes,
            "categoria": "PruébaT", "curso": "Python", "horas": 10, "participante": "Dinamizador", **extra}


def act(num, anio=2026, cuat=3, mes="Septiembre", **extra):
    return {"infoplaza_numero": num, "anio": anio, "cuatrimestre": cuat, "mes": mes,
            "categoria": "Institución aliada", "actividad": "Feria", "horas": 3, "responsable": "Dinamizador", **extra}


CATALOGO = [
    {"numero": 1, "nombre": "Infoplaza Uno", "regional": "Panamá", "estado": "Activa"},
    {"numero": 2, "nombre": "Infoplaza Dos", "regional": "Chiriquí", "estado": "Cerrada definitivamente"},
    {"numero": 3, "nombre": "Infoplaza Tres (cerrada)", "regional": "Veraguas", "estado": "Activa"},
    {"numero": 4, "nombre": "Infoplaza Cuatro", "regional": "Colón", "estado": "Inactiva"},
    {"numero": 5, "nombre": "Infoplaza Cinco", "regional": "Colón"},
]


# ---------------------------------------------------------------------------
# Manager: lectura paginada con columnas mínimas
# ---------------------------------------------------------------------------
class LecturaPaginadaTests(unittest.TestCase):
    def test_get_all_cursos_virtuales_usa_fetch_all_y_columnas_minimas(self):
        manager = nuevo_manager()
        nube = NubeFalsa({"informe_cursos_virtuales": [vir(1), vir(2, cuat=2)]})
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            filas, err = manager.get_all_cursos_virtuales(2026, 3)
        self.assertIsNone(err)
        self.assertEqual([f["infoplaza_numero"] for f in filas], [1])
        (tabla, consulta), = nube.fetch
        self.assertEqual(tabla, "informe_cursos_virtuales")
        self.assertIn("anio=eq.2026", consulta)
        self.assertIn("cuatrimestre=eq.3", consulta)
        self.assertNotIn("select=*", consulta)
        self.assertEqual(nube.requests, [])      # no pasa por _request: va paginado

    def test_columnas_por_tabla(self):
        self.assertEqual(TABLAS_METAS2027, {"capacitaciones": "informe_capacitaciones",
                                            "virtuales": "informe_cursos_virtuales",
                                            "actividades": "informe_otras_actividades"})
        comunes = ("infoplaza_numero", "anio", "cuatrimestre", "mes", "categoria", "horas")
        quien = {"capacitaciones": ("tema", "imparte"), "virtuales": ("curso", "participante"),
                 "actividades": ("actividad", "responsable")}
        for clave, extra in quien.items():
            self.assertEqual(COLUMNAS_METAS2027[clave], comunes + extra)

    def test_get_registros_selecciona_solo_esas_columnas_y_ordena(self):
        manager = nuevo_manager()
        nube = NubeFalsa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            for clave in TABLAS_METAS2027:
                manager.get_registros_metas2027(clave, [(2026, 3)])
        self.assertEqual([t for t, _ in nube.fetch], list(TABLAS_METAS2027.values()))
        for (tabla, consulta), clave in zip(nube.fetch, TABLAS_METAS2027):
            partes = dict(p.split("=", 1) for p in consulta.split("&"))
            self.assertEqual(partes["select"], ",".join(COLUMNAS_METAS2027[clave]))
            self.assertEqual(partes["order"], "infoplaza_numero.asc,orden.asc")

    def test_varios_periodos_se_concatenan_en_orden(self):
        manager = nuevo_manager()
        nube = NubeFalsa({"informe_capacitaciones": [cap(1), cap(1, anio=2027, cuat=1, mes="Enero"),
                                                     cap(2, anio=2027, cuat=2, mes="Mayo")]})
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            filas, err = manager.get_registros_metas2027("capacitaciones", [(2026, 3), (2027, 1), (2027, 2)])
        self.assertIsNone(err)
        self.assertEqual([(f["anio"], f["cuatrimestre"]) for f in filas], [(2026, 3), (2027, 1), (2027, 2)])
        self.assertEqual(len(nube.fetch), 3)

    def test_filtro_por_infoplaza(self):
        manager = nuevo_manager()
        nube = NubeFalsa({"informe_capacitaciones": [cap(1), cap(2)]})
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            filas, err = manager.get_registros_metas2027("capacitaciones", [(2026, 3)], infoplaza_numero=2)
        self.assertIsNone(err)
        self.assertEqual([f["infoplaza_numero"] for f in filas], [2])
        self.assertIn("infoplaza_numero=eq.2", nube.fetch[0][1])

    def test_un_periodo_fallido_rechaza_todo(self):
        manager = nuevo_manager()
        nube = NubeFalsa({"informe_capacitaciones": [cap(1)]},
                         errores={"informe_cursos_virtuales": "informe_cursos_virtuales: descargadas 5 de 9 filas"})
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            filas, err = manager.get_registros_metas2027("virtuales", [(2026, 3), (2027, 1)])
        self.assertEqual(filas, [])
        self.assertIn("descargadas 5 de 9", err)
        self.assertEqual(len(nube.fetch), 1)      # se detiene en el primer fallo

    def test_clave_desconocida(self):
        with self.assertRaises(KeyError):
            nuevo_manager().get_registros_metas2027("formacion", [(2026, 3)])

    def test_sin_periodos_no_consulta(self):
        manager = nuevo_manager()
        nube = NubeFalsa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            self.assertEqual(manager.get_registros_metas2027("capacitaciones", []), ([], None))
        self.assertEqual(nube.fetch, [])


class PaginacionRealTests(unittest.TestCase):
    """Con `fetch_all` real y `urlopen` simulado: paginación, rechazo de incompletos y solo GET."""

    def test_pagina_y_solo_get(self):
        manager = nuevo_manager()
        paginas = [Response([vir(i) for i in range(1000)], "0-999/1001"),
                   Response([vir(1000)], "1000-1000/1001")]
        with patch("urllib.request.urlopen", side_effect=paginas) as abrir:
            filas, err = manager.get_all_cursos_virtuales(2026, 3)
        self.assertIsNone(err)
        self.assertEqual(len(filas), 1001)
        pedidos = [c.args[0] for c in abrir.call_args_list]
        self.assertEqual([p.get_header("Range") for p in pedidos], ["0-999", "1000-1999"])
        self.assertEqual({p.get_method() for p in pedidos}, {"GET"})
        self.assertTrue(all(p.data is None for p in pedidos))

    def test_resultado_incompleto_se_rechaza(self):
        manager = nuevo_manager()
        paginas = [Response([vir(i) for i in range(1000)], "0-999/1500"), Response([], "1000-1000/1500")]
        with patch("urllib.request.urlopen", side_effect=paginas):
            filas, err = manager.get_all_cursos_virtuales(2026, 3)
        self.assertEqual(filas, [])
        self.assertIn("descargadas 1000 de 1500 filas", err)

    def test_sin_total_se_rechaza(self):
        manager = nuevo_manager()
        with patch("urllib.request.urlopen", return_value=Response([vir(1)], "")):
            filas, err = manager.get_registros_metas2027("virtuales", [(2026, 3)])
        self.assertEqual(filas, [])
        self.assertIn("no se recibió el total", err)


# ---------------------------------------------------------------------------
# metas2027_datos: meses, catálogo, agrupación
# ---------------------------------------------------------------------------
class PeriodosTests(unittest.TestCase):
    def test_mapeo_de_meses_a_cuatrimestres(self):
        self.assertEqual(datos.periodos_hasta(date(2026, 8, 31)), [])
        self.assertEqual(datos.periodos_hasta(date(2026, 9, 1)), [(2026, 3)])
        self.assertEqual(datos.periodos_hasta(date(2026, 12, 28)), [(2026, 3)])
        self.assertEqual(datos.periodos_hasta(date(2027, 1, 5)), [(2026, 3), (2027, 1)])
        self.assertEqual(datos.periodos_hasta(date(2027, 5, 10)), [(2026, 3), (2027, 1), (2027, 2)])
        self.assertEqual(datos.periodos_hasta(date(2027, 10, 1)),
                         [(2026, 3), (2027, 1), (2027, 2), (2027, 3)])


class CatalogoTests(unittest.TestCase):
    def test_cerradas_marcadas_igual_que_el_consolidado(self):
        import export_consolidado_nacional as consolidado
        manager = nuevo_manager()
        nube = NubeFalsa(catalogo=CATALOGO)
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            lista, err = datos.catalogo_infoplazas(manager)
        self.assertIsNone(err)
        self.assertEqual([i["numero"] for i in lista], [1, 2, 3, 4, 5])
        self.assertEqual({i["numero"]: i["cerrada"] for i in lista},
                         {1: False, 2: True, 3: True, 4: True, 5: False})
        for entrada, info in zip(lista, CATALOGO):
            self.assertEqual(entrada["cerrada"], bool(consolidado.motivo_cierre(info)))
            self.assertEqual((entrada["nombre"], entrada["regional"]), (info["nombre"], info["regional"]))
            self.assertIsInstance(entrada["cerrada"], bool)

    def test_solo_get_y_usa_la_cache(self):
        manager = nuevo_manager()
        nube = NubeFalsa(catalogo=CATALOGO)
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            datos.catalogo_infoplazas(manager)
            datos.catalogo_infoplazas(manager)
        self.assertEqual(len(nube.requests), 1)
        self.assertEqual({m for _, m in nube.requests}, {"GET"})

    def test_error_del_catalogo(self):
        manager = nuevo_manager()
        with patch.object(manager, "_request", return_value=(None, "HTTP 500")):
            lista, err = datos.catalogo_infoplazas(manager)
        self.assertEqual(lista, [])
        self.assertEqual(err, "HTTP 500")

    def test_compatible_con_t1(self):
        """El catálogo entra tal cual en `evaluar_infoplazas`: las cerradas no cuentan."""
        manager = nuevo_manager()
        nube = NubeFalsa(catalogo=CATALOGO)
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            lista, _ = datos.catalogo_infoplazas(manager)
        filas = ev.evaluar_infoplazas(lista, {}, 2026, 9, date(2026, 12, 28))
        self.assertEqual([f.numero for f in filas], [1, 5])


class AgrupacionTests(unittest.TestCase):
    def test_agrupa_por_infoplaza_con_las_tres_claves(self):
        grupos = datos.agrupar_por_infoplaza({
            "capacitaciones": [cap(1), cap(2), cap(1, mes="Octubre")],
            "virtuales": [vir(2)],
            "actividades": [act(3)]})
        self.assertEqual(sorted(grupos), [1, 2, 3])
        for g in grupos.values():
            self.assertEqual(sorted(g), ["actividades", "capacitaciones", "virtuales"])
        self.assertEqual([r["mes"] for r in grupos[1]["capacitaciones"]], ["Septiembre", "Octubre"])
        self.assertEqual(grupos[1]["virtuales"], [])
        self.assertEqual(len(grupos[2]["virtuales"]), 1)
        self.assertEqual(len(grupos[3]["actividades"]), 1)

    def test_filas_sin_numero_valido_se_omiten_y_el_numero_se_normaliza(self):
        grupos = datos.agrupar_por_infoplaza({
            "capacitaciones": [cap("7"), {**cap(1), "infoplaza_numero": None}, {**cap(1), "infoplaza_numero": "x"}],
            "virtuales": [], "actividades": []})
        self.assertEqual(list(grupos), [7])

    def test_vacio(self):
        self.assertEqual(datos.agrupar_por_infoplaza({}), {})

    def test_compatible_con_t1(self):
        grupos = datos.agrupar_por_infoplaza({"capacitaciones": [cap(1, horas=2)], "virtuales": [vir(1)],
                                              "actividades": [act(1)]})
        evaluacion = ev.evaluar_mes(grupos[1], 2026, 9, date(2026, 12, 28))
        self.assertGreater(evaluacion.total_decimas, 0)


# ---------------------------------------------------------------------------
# Cargadores
# ---------------------------------------------------------------------------
def nube_completa():
    return NubeFalsa(
        filas={"informe_capacitaciones": [cap(1), cap(2), cap(1, anio=2027, cuat=1, mes="Enero")],
               "informe_cursos_virtuales": [vir(1)],
               "informe_otras_actividades": [act(5)]},
        catalogo=CATALOGO)


class CargarNacionalTests(unittest.TestCase):
    def test_carga_catalogo_y_registros_agrupados(self):
        manager = nuevo_manager()
        nube = nube_completa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            resultado, err = datos.cargar_nacional(date(2027, 1, 5), manager)
        self.assertIsNone(err)
        self.assertEqual(resultado.periodos, [(2026, 3), (2027, 1)])
        self.assertEqual([i["numero"] for i in resultado.infoplazas], [1, 2, 3, 4, 5])
        self.assertEqual(sorted(resultado.registros), [1, 2, 5])
        self.assertEqual(len(resultado.registros[1]["capacitaciones"]), 2)
        self.assertEqual(len(resultado.registros[1]["virtuales"]), 1)
        self.assertEqual(len(resultado.registros[5]["actividades"]), 1)
        # tres tablas × dos períodos, ninguna con select=*
        self.assertEqual(len(nube.fetch), 6)
        self.assertTrue(all("select=*" not in q for _, q in nube.fetch))

    def test_se_evalua_con_t1(self):
        manager = nuevo_manager()
        nube = nube_completa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            resultado, _ = datos.cargar_nacional(date(2026, 12, 28), manager)
        filas = ev.evaluar_infoplazas(resultado.infoplazas, resultado.registros, 2026, 9, date(2026, 12, 28))
        self.assertEqual([f.numero for f in filas], [1, 5])      # 2, 3, 4 cerradas
        self.assertGreater(filas[0].evaluacion.total_decimas, 0)

    def test_antes_de_septiembre_no_descarga_registros(self):
        manager = nuevo_manager()
        nube = nube_completa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            resultado, err = datos.cargar_nacional(date(2026, 8, 31), manager)
        self.assertIsNone(err)
        self.assertEqual(resultado.registros, {})
        self.assertEqual(nube.fetch, [])

    def test_descarga_incompleta_no_devuelve_datos_parciales(self):
        manager = nuevo_manager()
        nube = nube_completa()
        nube.errores["informe_otras_actividades"] = "informe_otras_actividades: descargadas 3 de 9 filas"
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            resultado, err = datos.cargar_nacional(date(2026, 12, 28), manager)
        self.assertIsNone(resultado)
        self.assertIn("descargadas 3 de 9", err)

    def test_error_de_catalogo_no_devuelve_datos(self):
        manager = nuevo_manager()
        nube = nube_completa()
        p1, p2 = nube.aplicar(manager)
        with p1, patch.object(manager, "_request", return_value=(None, "HTTP 503")):
            resultado, err = datos.cargar_nacional(date(2026, 12, 28), manager)
        self.assertIsNone(resultado)
        self.assertEqual(err, "HTTP 503")

    def test_solo_lectura_extremo_a_extremo(self):
        """Con `fetch_all` real y `urlopen` simulado, y `_request` registrado: solo GET y sin cuerpo."""
        manager = nuevo_manager()
        pedidos = []

        def abrir(request, timeout=None):
            pedidos.append(request)
            return Response([cap(1)], "0-0/1")

        llamadas = []

        def solicitud(endpoint, method="GET", data=None, prefer=None):
            llamadas.append((endpoint, method, data))
            return list(CATALOGO), None

        with patch("urllib.request.urlopen", side_effect=abrir), \
                patch.object(manager, "_request", side_effect=solicitud):
            resultado, err = datos.cargar_nacional(date(2027, 1, 5), manager)
        self.assertIsNone(err)
        self.assertEqual(len(pedidos), 6)
        self.assertEqual({p.get_method() for p in pedidos}, {"GET"})
        self.assertTrue(all(p.data is None for p in pedidos))
        self.assertEqual({m for _, m, _ in llamadas}, {"GET"})
        self.assertTrue(all(d is None for _, _, d in llamadas))
        self.assertIsNotNone(resultado)


class CargarInfoplazaTests(unittest.TestCase):
    def test_nube_y_locales(self):
        manager = nuevo_manager()
        nube = nube_completa()
        local = {"capacitaciones": [cap(1, mes="Octubre")], "virtuales": [], "actividades": []}
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            res, err = datos.cargar_infoplaza(1, date(2027, 1, 5), locales={(2026, 3): local}, manager=manager)
        self.assertIsNone(err)
        # 2026-3 viene de lo local (no se descarga); 2027-1 de Supabase
        self.assertEqual([r["mes"] for r in res["capacitaciones"]], ["Octubre", "Enero"])
        self.assertTrue(all("anio=eq.2027" in q for _, q in nube.fetch))
        self.assertTrue(all("infoplaza_numero=eq.1" in q for _, q in nube.fetch))
        self.assertEqual(sorted(res), ["actividades", "capacitaciones", "virtuales"])

    def test_sin_locales_todo_de_supabase(self):
        manager = nuevo_manager()
        nube = nube_completa()
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            res, err = datos.cargar_infoplaza(5, date(2026, 12, 28), manager=manager)
        self.assertIsNone(err)
        self.assertEqual(len(res["actividades"]), 1)
        self.assertEqual(res["capacitaciones"], [])

    def test_error(self):
        manager = nuevo_manager()
        nube = nube_completa()
        nube.errores["informe_capacitaciones"] = "informe_capacitaciones: error"
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            res, err = datos.cargar_infoplaza(1, date(2026, 12, 28), manager=manager)
        self.assertIsNone(res)
        self.assertEqual(err, "informe_capacitaciones: error")


class DbFalsa:
    def __init__(self, informe):
        self.informe = informe
        self.llamadas = []

    def get_informe_cuatrimestral_local(self, infoplaza_id, anio, cuatrimestre):
        self.llamadas.append((infoplaza_id, anio, cuatrimestre))
        return self.informe


class RegistrosLocalesTests(unittest.TestCase):
    def test_forma_y_anio_rellenado(self):
        sin_anio = {"mes": "Septiembre", "categoria": "x", "horas": 1}
        con_otro = {"mes": "Enero", "anio": 2027, "categoria": "x", "horas": 1}
        informe = {"header": {"anio": 2026}, "servicios": [{"nombre": "x"}],
                   "capacitaciones": [sin_anio], "otras_actividades": [dict(sin_anio)],
                   "cursos_virtuales": [con_otro]}
        db = DbFalsa(informe)
        res = datos.registros_locales(12, 2026, 3, db=db)
        self.assertEqual(db.llamadas, [("12", 2026, 3)])
        self.assertEqual(sorted(res), ["actividades", "capacitaciones", "virtuales"])
        self.assertEqual(res["capacitaciones"][0]["anio"], 2026)
        self.assertEqual(res["actividades"][0]["anio"], 2026)
        self.assertEqual(res["virtuales"][0]["anio"], 2027)       # un año ya presente se respeta
        self.assertNotIn("anio", sin_anio)                        # no muta lo leído
        evaluacion = ev.evaluar_mes(res, 2026, 9, date(2026, 12, 28))
        self.assertIsNotNone(evaluacion)

    def test_sin_informe_local(self):
        res = datos.registros_locales("12", 2026, 3, db=DbFalsa({"capacitaciones": [], "otras_actividades": None,
                                                                  "cursos_virtuales": []}))
        self.assertEqual(res, {"capacitaciones": [], "virtuales": [], "actividades": []})

    def test_solo_lee_de_la_base_local(self):
        class DbSoloLectura(DbFalsa):
            def __getattr__(self, nombre):
                raise AssertionError(f"acceso no permitido: {nombre}")
        db = DbSoloLectura({"capacitaciones": [], "otras_actividades": [], "cursos_virtuales": []})
        datos.registros_locales(1, 2026, 3, db=db)
        self.assertEqual(db.llamadas, [("1", 2026, 3)])


# ---------------------------------------------------------------------------
# Hilos
# ---------------------------------------------------------------------------
class HilosTests(unittest.TestCase):
    def test_hilo_nacional_emite_datos(self):
        manager = nuevo_manager()
        nube = nube_completa()
        recibidos = []
        hilo = datos.CargaNacionalThread(date(2026, 12, 28), manager)
        hilo.datos_listos.connect(lambda d, e: recibidos.append((d, e)))
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            hilo.run()
        (resultado, error), = recibidos
        self.assertEqual(error, "")
        self.assertEqual(sorted(resultado.registros), [1, 2, 5])

    def test_hilo_nacional_emite_error(self):
        manager = nuevo_manager()
        recibidos = []
        hilo = datos.CargaNacionalThread(date(2026, 12, 28), manager)
        hilo.datos_listos.connect(lambda d, e: recibidos.append((d, e)))
        with patch.object(manager, "_request", return_value=(None, "sin red")):
            hilo.run()
        self.assertEqual(recibidos, [(None, "sin red")])

    def test_hilo_captura_excepciones(self):
        manager = nuevo_manager()
        recibidos = []
        hilo = datos.CargaNacionalThread(date(2026, 12, 28), manager)
        hilo.datos_listos.connect(lambda d, e: recibidos.append((d, e)))
        with patch.object(manager, "_request", side_effect=RuntimeError("boom")):
            hilo.run()
        self.assertEqual(recibidos, [(None, "boom")])

    def test_hilo_infoplaza(self):
        manager = nuevo_manager()
        nube = nube_completa()
        recibidos = []
        hilo = datos.CargaInfoplazaThread(5, date(2026, 12, 28), None, manager)
        hilo.datos_listos.connect(lambda d, e: recibidos.append((d, e)))
        p1, p2 = nube.aplicar(manager)
        with p1, p2:
            hilo.run()
        (resultado, error), = recibidos
        self.assertEqual(error, "")
        self.assertEqual(len(resultado["actividades"]), 1)


# ---------------------------------------------------------------------------
# PRESERVE: lo existente no cambia (mismas peticiones y mismos resultados)
# ---------------------------------------------------------------------------
class PreservarComportamientoTests(unittest.TestCase):
    def test_get_all_existentes_siguen_igual(self):
        manager = nuevo_manager()
        with patch.object(manager, "_request", return_value=([{"x": 1}], None)) as req:
            self.assertEqual(manager.get_all_capacitaciones(2026, 3), ([{"x": 1}], None))
            self.assertEqual(manager.get_all_otras_actividades(2026, 3), ([{"x": 1}], None))
            self.assertEqual(manager.get_all_servicios(2026, 3), ([{"x": 1}], None))
        self.assertEqual([c.args[0] for c in req.call_args_list], [
            "informe_capacitaciones?anio=eq.2026&cuatrimestre=eq.3",
            "informe_otras_actividades?anio=eq.2026&cuatrimestre=eq.3",
            "informe_servicios?anio=eq.2026&cuatrimestre=eq.3"])
        self.assertTrue(all(c.kwargs == {"method": "GET"} for c in req.call_args_list))

    def test_get_all_existente_propaga_error(self):
        manager = nuevo_manager()
        with patch.object(manager, "_request", return_value=(None, "HTTP 500")):
            self.assertEqual(manager.get_all_capacitaciones(2026, 3), ([], "HTTP 500"))

    def test_catalogo_por_regional_sigue_igual(self):
        manager = nuevo_manager()
        with patch.object(manager, "_request", return_value=(list(CATALOGO), None)) as req:
            todas, err = manager.get_infoplazas_by_regional()
            colon, _ = manager.get_infoplazas_by_regional("Colon")
        self.assertIsNone(err)
        self.assertEqual(len(todas), 5)
        self.assertEqual([i["numero"] for i in colon], [4, 5])
        req.assert_called_once_with("infoplazas?select=*&order=numero.asc", method="GET")

    def test_pull_informe_full_sigue_igual(self):
        manager = nuevo_manager()
        with patch.object(manager, "_request", return_value=([], None)) as req:
            res, err = manager.pull_informe_full(1, 2026, 3)
        self.assertIsNone(err)
        self.assertEqual(sorted(res), ["capacitaciones", "cursos_virtuales", "header", "otras_actividades", "servicios"])
        self.assertEqual(len(req.call_args_list), 5)
        self.assertEqual({c.kwargs["method"] for c in req.call_args_list}, {"GET"})

    def test_fetch_all_sigue_igual(self):
        manager = nuevo_manager()
        with patch("urllib.request.urlopen", return_value=Response([{"id": 1}], "0-0/1")) as abrir:
            self.assertEqual(manager.fetch_all("tabla", "select=*"), ([{"id": 1}], None))
        self.assertEqual(abrir.call_args.args[0].full_url, "https://example.invalid/rest/v1/tabla?select=*")


class RevisionIndependienteT2Tests(unittest.TestCase):
    """Probes from the independent T2 verification (S14 no partial data, threads, D3)."""

    def test_fallo_en_segundo_periodo_no_devuelve_parciales(self):
        manager = nuevo_manager()
        llamadas = []

        def fetch(tabla, consulta=""):
            llamadas.append(consulta)
            return ([{"infoplaza_numero": 1}], None) if len(llamadas) == 1 else ([], "falla")

        with patch.object(manager, "fetch_all", side_effect=fetch):
            self.assertEqual(manager.get_registros_metas2027("capacitaciones", [(2026, 3), (2027, 1)]),
                             ([], "falla"))

    def test_hilo_sin_datos_y_excepcion_sin_mensaje(self):
        class SinDatos(datos.CargaNacionalThread):
            def _cargar(self):
                return None, None

        class Vacia(datos.CargaNacionalThread):
            def _cargar(self):
                raise ValueError()

        for cls, esperado in ((SinDatos, (None, "sin datos")), (Vacia, (None, "ValueError"))):
            salida = []
            hilo = cls(date(2026, 12, 28))
            hilo.datos_listos.connect(lambda d, e: salida.append((d, e)))
            hilo.run()
            self.assertEqual(salida, [esperado])

    def test_cerrada_por_nombre_y_estado_vacio(self):
        m = nuevo_manager()
        with patch.object(m, "_request", return_value=([{"numero": 4, "nombre": "Baja del sistema"},
                                                        {"numero": 3, "nombre": "Tres", "estado": None}], None)):
            lista, _ = datos.catalogo_infoplazas(m)
        self.assertEqual({i["numero"]: i["cerrada"] for i in lista}, {4: True, 3: False})


if __name__ == "__main__":
    unittest.main()
