"""Exportación ÚNICA del histórico de Metas 2025-26 (Google Sheets «ResultadoMetas») para Supabase.

Metas 2027 · Etapa 2 · T3 (decisiones D9 «Google Sheets (ResultadoMetas)» y D10 «Vos corrés el SQL»).

Qué hace
    1. LEE (solo lectura) las hojas «ResultadoMetas» y «Metas» del libro de metas, con las mismas
       credenciales (`credentials.json`) y el mismo libro que usa la app (`metas_card_module.py`,
       `GoogleSheetsWorker._download_from_sheets`). No usa ese método completo porque también escribe
       en el libro (crea «NovedadesConfig» si falta) y guarda fechas locales; aquí solo se piden los valores.
    2. Calcula el resultado final por meta igual que `MetasCalculator` (cumplimiento = valor / meta total,
       con tope en el 100 %, por el peso de la meta).
    3. Valida (cantidad de filas, `infoplaza_numero` único, rangos numéricos, pesos de la hoja «Metas»
       iguales a los del cierre) y escribe un CSV (UTF-8) y/o un archivo SQL de INSERT listo para el
       editor SQL de Supabase.

Qué NO hace
    * No toca Supabase (no hay ninguna llamada de red a Supabase) ni modifica el libro de Google.
    * No exporta datos de personas (Dinamizador, Enlace, correos): solo número, nombre de la Infoplaza,
      regional, provincia/comarca, valores por meta, meses con reporte y el avance calculado.

Uso (desde la carpeta del proyecto):
    python scripts/exportar_historico_2025_2026.py                       # -> backups/ (ignorada por git)
    python scripts/exportar_historico_2025_2026.py --salida C:\\ruta --formato sql

Pasos para cargar en Supabase: ver el encabezado de `migrations/2026-12-28_metas2027_etapa2_historico.sql`.
"""
import argparse
import csv
import io
import math
import os
import sys
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from metas2027_datos import HISTORICO_MESES, HISTORICO_METAS, HISTORICO_TABLA  # noqa: E402

# Libro de metas que lee la app (metas_card_module.py, `_download_from_sheets`).
URL_LIBRO = ("https://docs.google.com/spreadsheets/d/1xqHRJU-tH82PU1jY57Zt3S5fCgmigy2X9rF5x9CvbFI/"
             "edit?usp=sharing")
ALCANCE_SOLO_LECTURA = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

MAXIMO_AVANCE = sum(m.peso for m in HISTORICO_METAS)      # 100 de las 10 metas + 10 del bono = 110
_AFIRMATIVOS = {"SÍ", "SI", "YES", "Y"}                   # igual que MetasCalculator.obtener_estado_mes

COLUMNAS: Tuple[str, ...] = (
    ("infoplaza_numero", "nombre_infoplaza", "regional", "provincia_comarca")
    + tuple(c for m in HISTORICO_METAS for c in (f"{m.clave}_valor", f"{m.clave}_logrado"))
    + tuple(f"reporte_{sufijo}" for sufijo, _ in HISTORICO_MESES)
    + ("avance_final", "puesto_regional", "total_regional")
)
_COLUMNAS_TEXTO = ("nombre_infoplaza", "regional", "provincia_comarca")
_COLUMNAS_REPORTE = tuple(f"reporte_{sufijo}" for sufijo, _ in HISTORICO_MESES)


# ---------------------------------------------------------------------------
# Lectura (única parte con red: Google Sheets, solo lectura)
# ---------------------------------------------------------------------------
def normalizar_encabezado(nombre: Any) -> str:
    """Igual que `GoogleSheetsWorker._normalizar_nombre_columna`: sin saltos de línea ni espacios extra."""
    if not nombre:
        return nombre or ""
    return " ".join(str(nombre).replace("\n", " ").replace("\r", " ").split())


def leer_hoja() -> Tuple[List[List[str]], List[List[str]]]:
    """(filas de «ResultadoMetas», filas de «Metas»), con el encabezado en la primera fila. Solo lectura."""
    import gspread
    from oauth2client.service_account import ServiceAccountCredentials

    ruta = os.path.join(RAIZ, "credentials.json")
    if not os.path.exists(ruta):
        raise FileNotFoundError("No se encontró credentials.json junto a la app")
    credenciales = ServiceAccountCredentials.from_json_keyfile_name(ruta, ALCANCE_SOLO_LECTURA)
    libro = gspread.authorize(credenciales).open_by_url(URL_LIBRO)
    return libro.worksheet("ResultadoMetas").get_all_values(), libro.worksheet("Metas").get_all_values()


def filas_como_diccionarios(filas: Sequence[Sequence[str]]) -> List[Dict[str, str]]:
    """Convierte la hoja (encabezado + filas) a diccionarios con encabezados normalizados."""
    if not filas:
        return []
    encabezados = [normalizar_encabezado(h) for h in filas[0]]
    return [dict(zip(encabezados, fila)) for fila in filas[1:] if len(fila) > 0]


# ---------------------------------------------------------------------------
# Transformación (pura)
# ---------------------------------------------------------------------------
def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor).strip()


def _numero_hoja(valor: Any, columna: str, numero: int):
    """Número de la hoja: vacío = 0; entero si es entero. El mensaje de error no incluye el valor."""
    texto = _texto(valor).replace(",", ".")
    if texto == "":
        return 0
    try:
        numerico = float(texto)
    except ValueError:
        raise ValueError(f"Infoplaza {numero}: valor no numérico en «{columna}»") from None
    if not math.isfinite(numerico) or numerico < 0:
        raise ValueError(f"Infoplaza {numero}: valor fuera de rango en «{columna}»")
    return int(numerico) if numerico == int(numerico) else numerico


def _numero_infoplaza(fila: Dict[str, Any]) -> Optional[int]:
    texto = _texto(fila.get("# Info"))
    if texto == "":
        return None
    if not texto.isdigit():
        raise ValueError("Fila con «# Info» que no es un número de Infoplaza")
    return int(texto)


def _puntos(meta, valor) -> float:
    """Puntos ganados de una meta: igual que `MetasCalculator` (porcentaje a 1 decimal, tope 100 %)."""
    porcentaje = round((valor / meta.meta_total * 100), 1) if meta.meta_total > 0 else 0.0
    return (min(100.0, porcentaje) / 100.0) * meta.peso


def transformar(filas_hoja: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Filas de «ResultadoMetas» (diccionarios con encabezados normalizados) -> filas de la tabla.

    Una fila por Infoplaza, solo con las columnas de `COLUMNAS` (nada de datos de personas). Vacío = 0 / No.
    No muta la entrada. Lanza ValueError ante filas sin número de Infoplaza o con valores no numéricos.
    """
    filas: List[Dict[str, Any]] = []
    requeridas = [m.columna_hoja for m in HISTORICO_METAS] + [encabezado for _, encabezado in HISTORICO_MESES]
    for original in filas_hoja:
        if all(_texto(v) == "" for v in original.values()):
            continue
        # A renamed or missing sheet header must fail loudly, never export silent zeros.
        faltantes = [c for c in requeridas if c not in original]
        if faltantes:
            raise ValueError("La hoja no tiene las columnas: " + ", ".join(f"«{c}»" for c in faltantes))
        numero = _numero_infoplaza(original)
        if numero is None:
            raise ValueError("Fila con datos pero sin «# Info» (número de Infoplaza)")
        fila: Dict[str, Any] = {
            "infoplaza_numero": numero,
            "nombre_infoplaza": _texto(original.get("Nombre de la Infoplaza")),
            "regional": _texto(original.get("Regional")),
            "provincia_comarca": _texto(original.get("Provincia / Comarca")),
        }
        total = 0.0
        for meta in HISTORICO_METAS:
            valor = _numero_hoja(original.get(meta.columna_hoja), meta.columna_hoja, numero)
            puntos = _puntos(meta, valor)
            total += puntos
            fila[f"{meta.clave}_valor"] = valor
            fila[f"{meta.clave}_logrado"] = round(puntos, 4)
        for sufijo, encabezado in HISTORICO_MESES:
            fila[f"reporte_{sufijo}"] = _texto(original.get(encabezado)).upper() in _AFIRMATIVOS
        fila["avance_final"] = round(total, 1)
        fila["puesto_regional"] = 0
        fila["total_regional"] = 0
        filas.append(fila)
    _asignar_puestos(filas)
    return filas


def _asignar_puestos(filas: List[Dict[str, Any]]) -> None:
    """Puesto dentro de la regional por avance final (mayor primero); desempate por N.º ascendente (D4)."""
    por_regional: Dict[str, List[Dict[str, Any]]] = {}
    for fila in filas:
        por_regional.setdefault(fila["regional"], []).append(fila)
    for grupo in por_regional.values():
        grupo.sort(key=lambda f: (-f["avance_final"], f["infoplaza_numero"]))
        for puesto, fila in enumerate(grupo, 1):
            fila["puesto_regional"] = puesto
            fila["total_regional"] = len(grupo)
    filas.sort(key=lambda f: f["infoplaza_numero"])


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------
def _es_numero(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def validar(filas: Sequence[Dict[str, Any]], esperadas: Optional[int] = None) -> List[str]:
    """Lista de problemas (vacía si todo está bien). No incluye valores de texto de las filas."""
    errores: List[str] = []
    if not filas:
        return ["No hay filas para exportar"]
    if esperadas is not None and len(filas) != esperadas:
        errores.append(f"Se esperaban {esperadas} filas y hay {len(filas)}")
    vistos = set()
    for fila in filas:
        numero = fila.get("infoplaza_numero")
        if set(fila) != set(COLUMNAS):
            errores.append(f"Infoplaza {numero}: columnas distintas a las de la tabla")
            continue
        if not isinstance(numero, int) or isinstance(numero, bool) or numero <= 0:
            errores.append(f"Número de Infoplaza inválido: {numero!r}")
            continue
        if numero in vistos:
            errores.append(f"Infoplaza {numero}: número duplicado")
        vistos.add(numero)
        for columna in _COLUMNAS_TEXTO:
            if not isinstance(fila[columna], str):
                errores.append(f"Infoplaza {numero}: «{columna}» no es texto")
        if not fila["nombre_infoplaza"]:
            errores.append(f"Infoplaza {numero}: sin nombre")
        for meta in HISTORICO_METAS:
            valor, logrado = fila[f"{meta.clave}_valor"], fila[f"{meta.clave}_logrado"]
            if not _es_numero(valor) or valor < 0:
                errores.append(f"Infoplaza {numero}: «{meta.clave}_valor» fuera de rango")
            if not _es_numero(logrado) or logrado < 0 or logrado > meta.peso + 1e-9:
                errores.append(f"Infoplaza {numero}: «{meta.clave}_logrado» fuera de rango (0 a {meta.peso})")
        for columna in _COLUMNAS_REPORTE:
            if not isinstance(fila[columna], bool):
                errores.append(f"Infoplaza {numero}: «{columna}» no es verdadero/falso")
        if not _es_numero(fila["avance_final"]) or not 0 <= fila["avance_final"] <= MAXIMO_AVANCE:
            errores.append(f"Infoplaza {numero}: «avance_final» fuera de rango (0 a {MAXIMO_AVANCE})")
        puesto, total = fila["puesto_regional"], fila["total_regional"]
        if not (isinstance(puesto, int) and isinstance(total, int) and 1 <= puesto <= total):
            errores.append(f"Infoplaza {numero}: puesto regional fuera de rango")
    return errores


def _numero_texto(valor: Any) -> Optional[float]:
    texto = _texto(valor).replace("%", "").replace(",", ".").strip()
    try:
        return float(texto)
    except ValueError:
        return None


def comparar_metas(filas_metas: Sequence[Sequence[str]]) -> List[str]:
    """Compara la hoja «Metas» (Meta, Total por mes, Total, Porcentaje) con los pesos congelados al cierre."""
    hoja: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    for fila in filas_metas:
        if len(fila) < 4:
            continue
        nombre = normalizar_encabezado(fila[0])
        if nombre.lower() == "meta":
            continue
        hoja[nombre] = (_numero_texto(fila[2]), _numero_texto(fila[3]))
    errores: List[str] = []
    for meta in HISTORICO_METAS:
        if meta.columna_hoja not in hoja:
            errores.append(f"La hoja «Metas» no tiene la meta «{meta.columna_hoja}»")
            continue
        total, peso = hoja[meta.columna_hoja]
        if total != meta.meta_total or peso != meta.peso:
            errores.append(f"La hoja «Metas» cambió «{meta.columna_hoja}»: total {total} / peso {peso}, "
                           f"el cierre 2025-26 tiene {meta.meta_total} / {meta.peso}")
    return errores


# ---------------------------------------------------------------------------
# Salidas
# ---------------------------------------------------------------------------
def _formato_csv(valor: Any) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return "" if valor is None else str(valor)


def a_csv(filas: Sequence[Dict[str, Any]]) -> str:
    """CSV con encabezado en el orden de `COLUMNAS` (para el importador de la tabla de Supabase)."""
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(COLUMNAS)
    for fila in filas:
        escritor.writerow([_formato_csv(fila[c]) for c in COLUMNAS])
    return salida.getvalue()


def _literal_sql(valor: Any) -> str:
    if valor is None:
        return "NULL"
    if isinstance(valor, bool):
        return "TRUE" if valor else "FALSE"
    if isinstance(valor, (int, float)):
        return str(valor)
    return "'" + str(valor).replace("'", "''") + "'"


def a_sql(filas: Sequence[Dict[str, Any]]) -> str:
    """INSERT para el editor SQL de Supabase: idempotente (solo agrega las Infoplazas que faltan)."""
    columnas = ", ".join(COLUMNAS)
    valores = ",\n".join("(" + ", ".join(_literal_sql(f[c]) for c in COLUMNAS) + ")" for f in filas)
    return (
        f"-- Histórico de Metas 2025-26: {len(filas)} filas para {HISTORICO_TABLA}.\n"
        "-- Ejecutar DESPUÉS de la migración (migrations/*_metas2027_etapa2_historico.sql) y de un respaldo.\n"
        "-- Seguro de repetir: solo inserta las Infoplazas que aún no están en la tabla; no borra ni\n"
        "-- modifica filas existentes. Sin upsert: la tabla real puede no tener la restricción de unicidad.\n"
        "BEGIN;\n\n"
        f"CREATE TEMP TABLE _historico_import (LIKE {HISTORICO_TABLA}) ON COMMIT DROP;\n\n"
        f"INSERT INTO _historico_import ({columnas})\nVALUES\n{valores};\n\n"
        f"INSERT INTO {HISTORICO_TABLA} ({columnas})\n"
        f"SELECT {columnas}\nFROM _historico_import i\n"
        f"WHERE NOT EXISTS (SELECT 1 FROM {HISTORICO_TABLA} t WHERE t.infoplaza_numero = i.infoplaza_numero);\n\n"
        "COMMIT;\n\n"
        "-- Verificación (ejecutar aparte):\n"
        f"-- SELECT count(*), count(DISTINCT infoplaza_numero), round(avg(avance_final), 2) FROM {HISTORICO_TABLA};\n"
    )


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def _resumen(filas: Sequence[Dict[str, Any]]) -> str:
    avances = [f["avance_final"] for f in filas]
    regionales: Dict[str, int] = {}
    for fila in filas:
        regionales[fila["regional"]] = regionales.get(fila["regional"], 0) + 1
    lineas = [
        f"{len(filas)} filas ({len({f['infoplaza_numero'] for f in filas})} Infoplazas distintas)",
        "Por regional: " + ", ".join(f"{r}: {n}" for r, n in sorted(regionales.items())),
        f"Avance final: mínimo {min(avances)}, máximo {max(avances)}, promedio {sum(avances) / len(avances):.2f}, "
        f"suma {sum(avances):.1f}",
        f"Con reporte en algún mes: {sum(any(f[c] for c in _COLUMNAS_REPORTE) for f in filas)}",
    ]
    return "\n".join(lineas)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Exporta el histórico de Metas 2025-26 (solo lectura de la hoja).")
    parser.add_argument("--salida", default=os.path.join(RAIZ, "backups"),
                        help="carpeta de salida (por defecto backups/, ignorada por git)")
    parser.add_argument("--formato", choices=("csv", "sql", "ambos"), default="ambos")
    args = parser.parse_args(argv)

    try:
        resultado, metas = leer_hoja()
    except Exception as exc:       # sin detalles: el mensaje de una credencial no debe llegar a la consola
        print(f"No se pudo leer la hoja de Google ({exc.__class__.__name__}).", file=sys.stderr)
        return 2

    diccionarios = filas_como_diccionarios(resultado)
    no_vacias = [d for d in diccionarios if any(_texto(v) for v in d.values())]
    try:
        filas = transformar(diccionarios)
    except ValueError as exc:
        print(f"Datos inválidos: {exc}", file=sys.stderr)
        return 1
    errores = validar(filas, esperadas=len(no_vacias)) + comparar_metas(metas)
    if errores:
        print("No se escribió ningún archivo. Problemas:", file=sys.stderr)
        for error in errores[:30]:
            print(f"  - {error}", file=sys.stderr)
        return 1

    os.makedirs(args.salida, exist_ok=True)
    base = os.path.join(args.salida, f"historico_2025_2026_{date.today().isoformat()}")
    escritos = []
    for extension, generar in (("csv", a_csv), ("sql", a_sql)):
        if args.formato in (extension, "ambos"):
            ruta = f"{base}.{extension}"
            with open(ruta, "w", encoding="utf-8", newline="\n") as archivo:
                archivo.write(generar(filas))
            escritos.append(ruta)
    print(_resumen(filas))
    for ruta in escritos:
        print(f"Escrito: {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
