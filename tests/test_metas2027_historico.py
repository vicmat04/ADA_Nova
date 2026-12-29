"""Metas 2027 Etapa 2 (T3): histórico 2025-26 (migración, exportación única y lector).

Todo es simulado: ni la hoja de Google ni Supabase se tocan. Los datos de prueba son ficticios
(Infoplazas inventadas) y no contienen nombres de personas.
"""
import csv
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import metas2027_datos as datos
from cuatrimestral_supabase_manager import CuatrimestralSupabaseManager


def _cargar_script():
    ruta = RAIZ / "scripts" / "exportar_historico_2025_2026.py"
    spec = importlib.util.spec_from_file_location("exportar_historico_2025_2026", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


exportar = _cargar_script()
MIGRACION = next((RAIZ / "migrations").glob("*_metas2027_etapa2_historico.sql"))


def manager() -> CuatrimestralSupabaseManager:
    return CuatrimestralSupabaseManager("https://example.invalid", "key")


class Respuesta:
    def __init__(self, filas, content_range):
        self.filas = filas
        self.headers = {"Content-Range": content_range}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps(self.filas).encode()


def fila_hoja(numero, regional="Chiriquí", nombre="Infoplaza de prueba", **valores):
    """Fila de «ResultadoMetas» con los encabezados ya normalizados (como los entrega la app)."""
    fila = {"# Info": str(numero), "Nombre de la Infoplaza": nombre, "Regional": regional,
            "Provincia / Comarca": "Chiriquí"}
    for _, columna in datos.HISTORICO_MESES:
        fila[columna] = "No"
    for meta in datos.HISTORICO_METAS:
        fila[meta.columna_hoja] = "0"
    fila.update(valores)
    return fila


class Constantes(unittest.TestCase):
    def test_pesos_cierran_en_100_mas_bono(self):
        normales = [m for m in datos.HISTORICO_METAS if not m.bonus]
        self.assertEqual(len(normales), 10)
        self.assertEqual(sum(m.peso for m in normales), 100)
        self.assertEqual([m.peso for m in normales], [10, 10, 15, 15, 10, 7.5, 7.5, 15, 5, 5])
        self.assertEqual([m.clave for m in datos.HISTORICO_METAS if m.bonus], ["bonus"])
        self.assertEqual(len(datos.HISTORICO_MESES), 10)
        self.assertEqual(datos.HISTORICO_MESES[0], ("2025_11", "Noviembre"))
        self.assertEqual(datos.HISTORICO_MESES[-1], ("2026_08", "Agosto"))


class LectorHistorico(unittest.TestCase):
    def test_solo_get_a_la_tabla_y_devuelve_las_filas(self):
        filas = [{"infoplaza_numero": 2, "avance_final": 50.5}, {"infoplaza_numero": 1, "avance_final": 80.0}]
        pedidas = []

        def abrir(request, timeout=None):
            pedidas.append(request)
            return Respuesta(filas, "0-1/2")

        with patch("urllib.request.urlopen", side_effect=abrir):
            resultado, error = datos.cargar_historico(manager())
        self.assertIsNone(error)
        self.assertEqual(resultado, filas)
        self.assertEqual(len(pedidas), 1)
        self.assertEqual(pedidas[0].get_method(), "GET")
        self.assertIsNone(pedidas[0].data)
        self.assertIn("/rest/v1/metas_historico_2025_2026?", pedidas[0].full_url)
        self.assertIn("select=*", pedidas[0].full_url)
        self.assertIn("order=infoplaza_numero.asc", pedidas[0].full_url)

    def test_una_infoplaza_filtra_por_numero(self):
        fila = {"infoplaza_numero": 613}
        pedidas = []

        def abrir(request, timeout=None):
            pedidas.append(request)
            return Respuesta([fila], "0-0/1")

        with patch("urllib.request.urlopen", side_effect=abrir):
            resultado, error = datos.cargar_historico(manager(), infoplaza_numero="613")
        self.assertEqual((resultado, error), ([fila], None))
        self.assertIn("infoplaza_numero=eq.613", pedidas[0].full_url)
        self.assertEqual(pedidas[0].get_method(), "GET")

    def test_numero_invalido_no_consulta(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError("sin red")):
            resultado, error = datos.cargar_historico(manager(), infoplaza_numero="abc")
        self.assertIsNone(resultado)
        self.assertTrue(error)

    def test_error_de_red_devuelve_none_y_error(self):
        with patch("urllib.request.urlopen", side_effect=OSError("sin conexión")):
            resultado, error = datos.cargar_historico(manager())
        self.assertIsNone(resultado)
        self.assertIn("metas_historico_2025_2026", error)

    def test_descarga_incompleta_se_rechaza(self):
        with patch("urllib.request.urlopen", return_value=Respuesta([{"infoplaza_numero": 1}], "0-0/5")):
            resultado, error = datos.cargar_historico(manager())
        self.assertIsNone(resultado)
        self.assertTrue(error)

    def test_tabla_vacia_es_error_no_datos_en_blanco(self):
        with patch("urllib.request.urlopen", return_value=Respuesta([], "*/0")):
            resultado, error = datos.cargar_historico(manager())
        self.assertIsNone(resultado)
        self.assertIn("vacía", error)

    def test_una_infoplaza_sin_fila_no_es_error(self):
        with patch("urllib.request.urlopen", return_value=Respuesta([], "*/0")):
            resultado, error = datos.cargar_historico(manager(), infoplaza_numero=999)
        self.assertEqual((resultado, error), ([], None))

    def test_sin_manager_usa_el_global(self):
        falso = manager()
        with patch("cuatrimestral_supabase_manager.supabase_manager", falso), \
                patch.object(falso, "fetch_all", return_value=([{"infoplaza_numero": 1}], None)) as pedir:
            resultado, error = datos.cargar_historico()
        self.assertEqual((resultado, error), ([{"infoplaza_numero": 1}], None))
        self.assertEqual(pedir.call_args[0][0], "metas_historico_2025_2026")


class Transformacion(unittest.TestCase):
    def test_tipos_y_calculo_como_la_app(self):
        hoja = [fila_hoja(10, **{"P.V. USUARIO": "5", "RS-Publicar": "30", "Mesas": "3",
                                 "Noviembre": "Sí", "Agosto": "SI"})]
        (fila,) = exportar.transformar(hoja)
        self.assertIs(type(fila["infoplaza_numero"]), int)
        self.assertEqual(fila["infoplaza_numero"], 10)
        self.assertEqual(fila["nombre_infoplaza"], "Infoplaza de prueba")
        self.assertEqual(fila["regional"], "Chiriquí")
        self.assertEqual(fila["provincia_comarca"], "Chiriquí")
        self.assertEqual(fila["pv_usuario_valor"], 5)
        self.assertIs(type(fila["pv_usuario_valor"]), int)
        self.assertAlmostEqual(fila["pv_usuario_logrado"], 0.5)      # 5/100 × 10
        self.assertAlmostEqual(fila["rs_publicar_logrado"], 1.5)     # 30/150 × 7.5
        self.assertAlmostEqual(fila["mesas_logrado"], 15.0)          # 3/3 × 15
        self.assertEqual(fila["avance_final"], 17.0)                  # 0.5 + 1.5 + 15
        self.assertIs(fila["reporte_2025_11"], True)
        self.assertIs(fila["reporte_2026_08"], True)
        self.assertIs(fila["reporte_2026_01"], False)
        self.assertEqual((fila["puesto_regional"], fila["total_regional"]), (1, 1))

    def test_logrado_tiene_tope_en_el_peso_y_el_bono_suma(self):
        hoja = [fila_hoja(1, **{"P.V. USUARIO": "500", "Mesas": "6", "BONUS": "2"})]
        (fila,) = exportar.transformar(hoja)
        self.assertEqual(fila["pv_usuario_valor"], 500)              # el valor real se conserva
        self.assertAlmostEqual(fila["pv_usuario_logrado"], 10.0)     # tope: el peso
        self.assertAlmostEqual(fila["mesas_logrado"], 15.0)
        self.assertAlmostEqual(fila["bonus_logrado"], 10.0)
        self.assertEqual(fila["avance_final"], 35.0)                  # 10 + 15 + 10 (incluye el bono, como la app)

    def test_avance_final_redondea_como_la_app(self):
        # La app muestra round(suma, 1) de Python (mitad al par): 0.5 + 3.75 = 4.25 -> 4.2, no 4.3.
        (fila,) = exportar.transformar([fila_hoja(1, **{"P.V. USUARIO": "5", "RS-Publicar": "75"})])
        self.assertEqual(fila["avance_final"], 4.2)

    def test_valores_faltantes_son_cero_y_decimales_se_conservan(self):
        hoja = [fila_hoja(2, **{"P.V. USUARIO": "", "VIRTUALES": "2,5", "Marzo": "", "Otras CAPACIT.": "  "})]
        (fila,) = exportar.transformar(hoja)
        self.assertEqual(fila["pv_usuario_valor"], 0)
        self.assertEqual(fila["otras_capacit_valor"], 0)
        self.assertEqual(fila["virtuales_valor"], 2.5)
        self.assertIs(fila["reporte_2026_03"], False)
        self.assertEqual(set(fila), set(exportar.COLUMNAS))

    def test_columna_ausente_se_rechaza(self):
        """A renamed/missing sheet header must not export silent zeros (T3 verify advisory 1)."""
        for columna in ("Mesas", "Julio"):
            hoja = fila_hoja(3)
            del hoja[columna]
            with self.assertRaises(ValueError) as ctx:
                exportar.transformar([hoja])
            self.assertIn(columna, str(ctx.exception))

    def test_celda_vacia_sigue_contando_como_cero(self):
        (fila,) = exportar.transformar([fila_hoja(3, Mesas="", Julio="")])
        self.assertEqual(fila["mesas_valor"], 0)
        self.assertIs(fila["reporte_2026_07"], False)

    def test_alcance_solo_lectura_y_sin_escrituras(self):
        self.assertEqual(exportar.ALCANCE_SOLO_LECTURA,
                         ["https://www.googleapis.com/auth/spreadsheets.readonly"])
        fuente = (RAIZ / "scripts" / "exportar_historico_2025_2026.py").read_text(encoding="utf-8")
        for metodo in ("update_cell", "append_row", "add_worksheet", "batch_update", ".clear(", "_download_from_sheets("):
            self.assertNotIn(metodo, fuente)

    def test_texto_no_numerico_es_error_sin_valor_en_el_mensaje(self):
        with self.assertRaises(ValueError) as ctx:
            exportar.transformar([fila_hoja(4, **{"RS-Compartir": "mucho-secreto"})])
        self.assertIn("RS-Compartir", str(ctx.exception))
        self.assertIn("4", str(ctx.exception))
        self.assertNotIn("mucho-secreto", str(ctx.exception))

    def test_valor_negativo_es_error(self):
        with self.assertRaises(ValueError):
            exportar.transformar([fila_hoja(4, Mesas="-1")])

    def test_filas_vacias_se_omiten_y_sin_numero_es_error(self):
        vacia = {k: "" for k in fila_hoja(1)}
        self.assertEqual(len(exportar.transformar([fila_hoja(1), vacia])), 1)
        with self.assertRaises(ValueError):
            exportar.transformar([fila_hoja("", Regional="Chiriquí", Mesas="1")])
        with self.assertRaises(ValueError):
            exportar.transformar([fila_hoja("abc")])

    def test_puesto_regional_secuencial_con_desempate_por_numero(self):
        hoja = [fila_hoja(30, "Panamá", Mesas="3"),
                fila_hoja(20, "Panamá", Mesas="3"),
                fila_hoja(10, "Panamá", Mesas="1"),
                fila_hoja(5, "Chiriquí", Mesas="0")]
        filas = {f["infoplaza_numero"]: f for f in exportar.transformar(hoja)}
        self.assertEqual([filas[n]["puesto_regional"] for n in (20, 30, 10)], [1, 2, 3])
        self.assertTrue(all(filas[n]["total_regional"] == 3 for n in (20, 30, 10)))
        self.assertEqual((filas[5]["puesto_regional"], filas[5]["total_regional"]), (1, 1))

    def test_no_se_exportan_datos_de_personas(self):
        extra = {"Enlace ": "Persona Enlace Ficticia", "Dinamizador": "Persona Dinamizadora Ficticia",
                 "Correo": "ficticia@example.invalid"}
        filas = exportar.transformar([fila_hoja(7, **extra)])
        self.assertEqual(set(filas[0]), set(exportar.COLUMNAS))
        salida = exportar.a_csv(filas) + exportar.a_sql(filas)
        for texto in extra.values():
            self.assertNotIn(texto, salida)
        for columna in exportar.COLUMNAS:
            self.assertNotRegex(columna, r"enlace|correo|email|telefono|cedula|persona")

    def test_no_muta_la_entrada(self):
        hoja = [fila_hoja(1, Mesas="2")]
        copia = json.loads(json.dumps(hoja))
        exportar.transformar(hoja)
        self.assertEqual(hoja, copia)


class Validacion(unittest.TestCase):
    def _filas(self):
        return exportar.transformar([fila_hoja(1, Mesas="1"), fila_hoja(2, Mesas="2")])

    def test_filas_validas_sin_errores(self):
        self.assertEqual(exportar.validar(self._filas(), esperadas=2), [])

    def test_cantidad_esperada(self):
        self.assertTrue(exportar.validar(self._filas(), esperadas=3))

    def test_sin_filas(self):
        self.assertTrue(exportar.validar([], esperadas=0))

    def test_numero_duplicado(self):
        filas = self._filas()
        filas[1]["infoplaza_numero"] = 1
        errores = exportar.validar(filas)
        self.assertTrue(any("duplicad" in e for e in errores))

    def test_rangos_numericos(self):
        for campo, valor in (("mesas_logrado", 16), ("mesas_valor", -1), ("avance_final", 111),
                             ("avance_final", -0.1), ("puesto_regional", 0), ("puesto_regional", 9)):
            filas = self._filas()
            filas[0][campo] = valor
            self.assertTrue(exportar.validar(filas), campo)

    def test_tipo_incorrecto(self):
        filas = self._filas()
        filas[0]["reporte_2025_11"] = "Sí"
        self.assertTrue(exportar.validar(filas))

    def test_metas_de_la_hoja_deben_coincidir_con_el_cierre(self):
        hoja_metas = [[m.columna_hoja, "", str(m.meta_total), f"{m.peso}%"] for m in datos.HISTORICO_METAS]
        self.assertEqual(exportar.comparar_metas(hoja_metas), [])
        hoja_metas[0][3] = "12.0%"
        self.assertTrue(exportar.comparar_metas(hoja_metas))
        self.assertTrue(exportar.comparar_metas(hoja_metas[1:]))


class Salidas(unittest.TestCase):
    def setUp(self):
        self.filas = exportar.transformar([
            fila_hoja(1, nombre="Infoplaza D'Ñandú", Mesas="1", **{"Noviembre": "Sí"}),
            fila_hoja(2, regional="Panamá", Mesas="3")])

    def test_csv_utf8_con_encabezado_y_booleanos(self):
        texto = exportar.a_csv(self.filas)
        leidas = list(csv.DictReader(io.StringIO(texto)))
        self.assertEqual(list(leidas[0]), list(exportar.COLUMNAS))
        self.assertEqual(len(leidas), 2)
        self.assertEqual(leidas[0]["nombre_infoplaza"], "Infoplaza D'Ñandú")
        self.assertEqual(leidas[0]["reporte_2025_11"], "true")
        self.assertEqual(leidas[0]["reporte_2025_12"], "false")
        self.assertEqual(leidas[1]["infoplaza_numero"], "2")

    def test_sql_idempotente_sin_on_conflict_ni_borrados(self):
        sql = exportar.a_sql(self.filas)
        self.assertIn("BEGIN;", sql)
        self.assertIn("COMMIT;", sql)
        self.assertIn("WHERE NOT EXISTS", sql)
        self.assertIn("'Infoplaza D''Ñandú'", sql)
        self.assertIn("TEMP TABLE", sql)
        self.assertEqual(sql.count("\n("), 2)
        for prohibido in ("ON CONFLICT", "DELETE", "TRUNCATE", "DROP TABLE", "UPDATE "):
            self.assertNotIn(prohibido, sql.upper())

    def test_sql_lista_las_columnas_en_orden(self):
        sql = exportar.a_sql(self.filas)
        self.assertIn(", ".join(exportar.COLUMNAS), sql)


class Principal(unittest.TestCase):
    def _hoja(self, filas):
        encabezados = list(filas[0])
        return [encabezados] + [[f[h] for h in encabezados] for f in filas]

    def _metas(self):
        return [["Meta", "Total por mes", "Total", "Porcentaje"]] + \
            [[m.columna_hoja, "", str(m.meta_total), f"{m.peso}%"] for m in datos.HISTORICO_METAS]

    def _ejecutar(self, carpeta, filas, metas=None, extra=()):
        self.salida, self.errores = io.StringIO(), io.StringIO()
        with patch.object(exportar, "leer_hoja", return_value=(self._hoja(filas), metas or self._metas())), \
                patch("urllib.request.urlopen", side_effect=AssertionError("no debe usar la red")), \
                patch("sys.stdout", self.salida), patch("sys.stderr", self.errores):
            return exportar.main(["--salida", carpeta, *extra])

    def test_escribe_csv_y_sql_en_la_carpeta_pedida(self):
        with tempfile.TemporaryDirectory() as tmp:
            codigo = self._ejecutar(tmp, [fila_hoja(1), fila_hoja(2, Mesas="2")])
            self.assertEqual(codigo, 0)
            nombres = sorted(p.name for p in Path(tmp).iterdir())
            self.assertEqual(len(nombres), 2)
            self.assertTrue(any(n.endswith(".csv") for n in nombres))
            self.assertTrue(any(n.endswith(".sql") for n in nombres))
            self.assertTrue(all(n.startswith("historico_2025_2026") for n in nombres))
            texto = next(Path(tmp).glob("*.csv")).read_text(encoding="utf-8")
            self.assertEqual(len(list(csv.DictReader(io.StringIO(texto)))), 2)

    def test_formato_unico(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._ejecutar(tmp, [fila_hoja(1)], extra=("--formato", "sql")), 0)
            self.assertEqual([p.suffix for p in Path(tmp).iterdir()], [".sql"])

    def test_datos_invalidos_no_escriben_nada(self):
        with tempfile.TemporaryDirectory() as tmp:
            codigo = self._ejecutar(tmp, [fila_hoja(1), fila_hoja(1)])
            self.assertEqual(codigo, 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        self.assertIn("duplicado", self.errores.getvalue())

    def test_metas_distintas_no_escriben_nada(self):
        metas = self._metas()
        metas[1][3] = "99%"
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._ejecutar(tmp, [fila_hoja(1)], metas=metas), 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_resumen_sin_nombres(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._ejecutar(tmp, [fila_hoja(1, nombre="Nombre Unico Visible", Mesas="2")])
        self.assertIn("1 filas", self.salida.getvalue())
        self.assertNotIn("Nombre Unico Visible", self.salida.getvalue())


class Migracion(unittest.TestCase):
    def setUp(self):
        self.sql = MIGRACION.read_text(encoding="utf-8")

    def test_tabla_idempotente_con_clave_primaria(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS metas_historico_2025_2026", self.sql)
        self.assertRegex(self.sql, r"infoplaza_numero\s+INTEGER\s+PRIMARY KEY")

    def test_columnas_iguales_a_las_del_script(self):
        bloque = re.search(r"CREATE TABLE IF NOT EXISTS metas_historico_2025_2026 \((.*?)\n\);", self.sql, re.S).group(1)
        columnas = [m.group(1) for m in re.finditer(r"^\s{4}([a-z0-9_]+)\s+[A-Z]", bloque, re.M)]
        self.assertEqual([c for c in columnas if c != "exportado_en"], list(exportar.COLUMNAS))

    def test_rls_solo_lectura(self):
        self.assertIn("ALTER TABLE metas_historico_2025_2026 ENABLE ROW LEVEL SECURITY", self.sql)
        self.assertRegex(self.sql, r"CREATE POLICY \"[^\"]+\" ON metas_historico_2025_2026 FOR SELECT USING \(true\)")
        self.assertRegex(self.sql, r"DROP POLICY IF EXISTS")
        self.assertNotRegex(self.sql, r"FOR (ALL|INSERT|UPDATE|DELETE)")

    def test_seguro_de_repetir(self):
        mayus = self.sql.upper()
        for prohibido in ("ON CONFLICT", "DROP TABLE", "TRUNCATE", "DELETE FROM"):
            self.assertNotIn(prohibido, mayus)
        self.assertIn("BEGIN;", self.sql)
        self.assertIn("COMMIT;", self.sql)
        self.assertIn("NOTIFY pgrst, 'reload schema';", self.sql)

    def test_incluye_verificacion_comentada(self):
        self.assertRegex(self.sql, r"(?m)^-- +SELECT count\(\*\)")


if __name__ == "__main__":
    unittest.main()
