"""
Módulo de Gestión y Sincronización Supabase para Informe Cuatrimestral
======================================================================
Maneja la conexión REST con Supabase utilizando el Service Role Key.
Proporciona:
1. Formateo automático a Mayúscula Inicial para nombres y textos.
2. Consulta y actualización de la tabla 'infoplazas' en Supabase.
3. Sincronización bidireccional (subida y descarga tras formateo) de informes cuatrimestrales.
"""

import json
import urllib.request
import urllib.parse
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

import metas2027_reglas

# Las credenciales de Supabase ahora se cargan desde supabase_credentials.json
# para evitar exponer la clave service_role en el código fuente.


def _normalize_text(val: Optional[str]) -> str:
    """Normaliza texto removiendo tildes y pasando a mayúsculas para comparaciones insensibles a acentos."""
    if not val:
        return ""
    import unicodedata
    s = unicodedata.normalize('NFKD', str(val))
    return "".join(c for c in s if not unicodedata.combining(c)).strip().upper()


def format_title_case(val: Optional[str]) -> str:
    """
    Convierte una cadena a formato Mayúscula Inicial (Capitalizada por palabra),
    respetando espacios y valores nulos/vacíos.
    Ej: "ludovina prado" -> "Ludovina Prado"
        "taller de chatgpt" -> "Taller De Chatgpt"
    """
    if not val:
        return ""
    val_str = str(val).strip()
    if not val_str:
        return ""
    # Capitalizar cada palabra respetando palabras compuestas
    return " ".join([word.capitalize() for word in val_str.split()])


def _texto_opcional(val: Any) -> Optional[str]:
    """Campos de opción cerrada (Metas 2027): None si falta o está vacío; si no, el texto exacto.

    No se aplica Mayúscula Inicial: «Institución aliada» o «PruébaT» deben volver iguales
    a como se eligieron para que los puntajes y los filtros sigan coincidiendo.
    """
    if val is None:
        return None
    texto = str(val).strip()
    return texto or None


# Metas 2027 (Etapa 2): tablas y columnas que necesita la evaluación mensual (metas2027_evaluacion).
# Solo se piden estas columnas; `anio` y `cuatrimestre` permiten ubicar cada registro en su mes.
TABLAS_METAS2027 = {
    "capacitaciones": "informe_capacitaciones",
    "virtuales": "informe_cursos_virtuales",
    "actividades": "informe_otras_actividades",
}
_COLUMNAS_COMUNES_METAS2027 = ("infoplaza_numero", "anio", "cuatrimestre", "mes", "categoria", "horas")
COLUMNAS_METAS2027 = {
    "capacitaciones": _COLUMNAS_COMUNES_METAS2027 + ("tema", "imparte"),
    "virtuales": _COLUMNAS_COMUNES_METAS2027 + ("curso", "participante"),
    "actividades": _COLUMNAS_COMUNES_METAS2027 + ("actividad", "responsable"),
}

COLUMNAS_NUEVAS_CAPACITACIONES = ("imparte",)
COLUMNAS_NUEVAS_ACTIVIDADES = ("mes", "horas", "responsable")


def _omitir_columnas_vacias(rows: List[Dict[str, Any]], columnas) -> None:
    """Quita de todas las filas las columnas nuevas que vienen vacías en todas ellas.

    Un informe anterior a septiembre 2026 no usa esas columnas; así su envío es igual
    al de siempre y no depende de que la migración de Metas 2027 esté aplicada.
    PostgREST exige las mismas claves en cada fila de un insert masivo, por eso se
    quita la columna completa o ninguna.
    """
    for col in columnas:
        if all(r.get(col) is None for r in rows):
            for r in rows:
                r.pop(col, None)


def _horas_opcional(val: Any) -> Optional[float]:
    """Horas nuevas (Metas 2027): None si falta o está vacío; si no, float."""
    if val is None or (isinstance(val, str) and not val.strip()):
        return None
    return float(val)


def _formatear_categoria(val: Optional[str]) -> str:
    """Mayúscula Inicial, salvo que sea una categoría oficial 2027 (se conserva tal cual).

    Las categorías anteriores a septiembre 2026 no cambian: format_title_case.
    """
    texto = str(val).strip() if val else ""
    if texto in metas2027_reglas.CATEGORIAS_CAPACITACION or texto in metas2027_reglas.CATEGORIAS_ACTIVIDAD:
        return texto
    return format_title_case(val)


class CuatrimestralSupabaseManager:
    """Gestor de API REST de Supabase para el Informe Cuatrimestral."""
    
    def __init__(self, url: str = None, key: str = None):
        import os, sys
        # Soporte correcto para PyInstaller: __file__ no funciona en .exe frozen
        if getattr(sys, 'frozen', False):
            _base = sys._MEIPASS
        else:
            _base = os.path.dirname(os.path.abspath(__file__))
        cred_path = os.path.join(_base, 'supabase_credentials.json')
        
        if not url or not key:
            try:
                with open(cred_path, 'r', encoding='utf-8') as f:
                    creds = json.load(f)
                    url = url or creds.get('SUPABASE_URL', '')
                    key = key or creds.get('SUPABASE_KEY', '')
            except Exception as e:
                print(f"[SUPABASE] Error leyendo {cred_path}: {e}")
                
        self.url = (url or "").rstrip('/')
        self.key = key or ""
        self._infoplazas_cache: Optional[List[Dict[str, Any]]] = None
        
    def _headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json"
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def fetch_all(self, table: str, query: str = "") -> Tuple[List[Dict], Optional[str]]:
        """Descarga todas las páginas y rechaza resultados incompletos."""
        rows = []
        total = None
        try:
            while True:
                headers = self._headers()
                headers.update({"Range-Unit": "items", "Range": f"{len(rows)}-{len(rows) + 999}",
                                "Prefer": "count=exact"})
                request = urllib.request.Request(f"{self.url}/rest/v1/{table}?{query}", headers=headers)
                with urllib.request.urlopen(request, timeout=30) as response:
                    chunk = json.loads(response.read() or b"[]")
                    content_range = response.headers.get("Content-Range", "")
                count = content_range.rsplit("/", 1)[-1]
                if not count.isdigit():
                    return [], f"{table}: no se recibió el total de filas del servidor"
                page_total = int(count)
                if total is not None and total != page_total:
                    return [], f"{table}: cambió el total de filas durante la descarga"
                total = page_total
                if not isinstance(chunk, list):
                    return [], f"{table}: respuesta inválida del servidor"
                rows.extend(chunk)
                if not chunk or len(chunk) < 1000 or len(rows) >= total:
                    break
            if len(rows) != total:
                return [], f"{table}: descargadas {len(rows)} de {total} filas"
            return rows, None
        except Exception as exc:
            return [], f"{table}: error al descargar datos: {exc}"

    def _request(self, endpoint: str, method: str = "GET", data: Optional[Any] = None, prefer: Optional[str] = None) -> Tuple[Optional[Any], Optional[str]]:
        """Realiza una petición HTTP a la API REST de Supabase."""
        full_url = f"{self.url}/rest/v1/{endpoint}"
        body = json.dumps(data).encode('utf-8') if data is not None else None
        
        try:
            req = urllib.request.Request(full_url, data=body, headers=self._headers(prefer), method=method)
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode('utf-8')
                if raw:
                    return json.loads(raw), None
                return [], None
        except urllib.error.HTTPError as e:
            err_body = e.read().decode('utf-8') if e.fp else str(e)
            print(f"[SUPABASE_ERROR] HTTP {e.code} en {endpoint}: {err_body}")
            return None, f"HTTP {e.code}: {err_body}"
        except Exception as e:
            print(f"[SUPABASE_ERROR] Excepción en {endpoint}: {e}")
            return None, str(e)

    # =========================================================================
    # TABLA PRINCIPAL: INFOPLAZAS
    # =========================================================================

    def get_infoplaza(self, numero: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Obtiene la información oficial de una Infoplaza desde Supabase."""
        endpoint = f"infoplazas?numero=eq.{numero}&select=*"
        res, err = self._request(endpoint, method="GET")
        if err:
            return None, err
        if res and isinstance(res, list) and len(res) > 0:
            return res[0], None
        return None, f"Infoplaza #{numero} no encontrada en Supabase"

    def invalidate_infoplazas_cache(self):
        """Invalida la caché en memoria del catálogo de infoplazas."""
        self._infoplazas_cache = None

    def get_infoplazas_by_regional(self, regional: str = "", force_refresh: bool = False) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Obtiene la lista de Infoplazas para una regional específica (o todas si regional='').
        Utiliza caché en memoria (RAM) para responder en 0 ms en cambios de pestaña o filtros.
        Aplica comparación normalizada e insensible a tildes (ej: Chiriqui == Chiriquí).
        """
        # 1. Si no hay caché o se fuerza recarga, descargamos todo el catálogo maestro una sola vez
        if self._infoplazas_cache is None or force_refresh:
            endpoint = "infoplazas?select=*&order=numero.asc"
            res, err = self._request(endpoint, method="GET")
            if err:
                if self._infoplazas_cache is not None:
                    res = self._infoplazas_cache
                else:
                    return [], err
            else:
                if isinstance(res, list):
                    self._infoplazas_cache = res
                else:
                    self._infoplazas_cache = []

        # 2. Filtrado instantáneo en memoria (0 ms, 0 llamadas de red)
        all_data = self._infoplazas_cache or []
        if regional and regional.strip():
            reg_clean = _normalize_text(regional)
            # Manejo especial para Azuero / Los Santos / Herrera
            if reg_clean == "AZUERO":
                filtered = [
                    ip for ip in all_data
                    if _normalize_text(ip.get('regional')) in ("LOS SANTOS", "HERRERA", "AZUERO")
                    or _normalize_text(ip.get('provincia')) in ("LOS SANTOS", "HERRERA")
                ]
            else:
                filtered = [
                    ip for ip in all_data 
                    if _normalize_text(ip.get('regional')) == reg_clean
                    or _normalize_text(ip.get('provincia')) == reg_clean
                ]
                # Fallback por contención si no hubo match exacto
                if not filtered:
                    filtered = [
                        ip for ip in all_data
                        if reg_clean in _normalize_text(ip.get('regional'))
                        or reg_clean in _normalize_text(ip.get('provincia'))
                    ]
            return list(filtered), None
        return list(all_data), None

    def update_infoplaza_master(
        self,
        numero: int,
        provincia: str,
        distrito: str,
        corregimiento: str
    ) -> Tuple[bool, Optional[str]]:
        """Actualiza provincia, distrito y corregimiento de una Infoplaza en Supabase (Catálogo Maestro)."""
        endpoint = f"infoplazas?numero=eq.{numero}"
        data = {
            "provincia": format_title_case(provincia),
            "distrito": format_title_case(distrito),
            "corregimiento": format_title_case(corregimiento)
        }
        res, err = self._request(endpoint, method="PATCH", data=data)
        if err:
            return False, err
        if self._infoplazas_cache:
            for ip in self._infoplazas_cache:
                if ip.get('numero') == numero:
                    ip.update(data)
                    break
        return True, None

    def update_infoplaza_config(
        self,
        numero: int,
        cant_computadoras: int,
        asociado_nombre: str = "",
        asociado_cedula: str = "",
        dinamizador_nombre: str = "",
        dinamizador_cedula: str = ""
    ) -> Tuple[bool, Optional[str]]:
        """Actualiza la configuración centralizada de la Infoplaza en Supabase."""
        endpoint = f"infoplazas?numero=eq.{numero}"
        data = {
            "cant_computadoras": int(cant_computadoras),
            "asociado_nombre": format_title_case(asociado_nombre),
            "asociado_cedula": asociado_cedula.strip().upper(),
            "dinamizador_nombre": format_title_case(dinamizador_nombre),
            "dinamizador_cedula": dinamizador_cedula.strip().upper()
        }
        res, err = self._request(endpoint, method="PATCH", data=data, prefer="return=minimal")
        if err:
            return False, err
        if self._infoplazas_cache:
            for ip in self._infoplazas_cache:
                if ip.get('numero') == numero:
                    ip.update(data)
                    break
        return True, None

    def es_periodo_mas_reciente(self, numero: int, anio: int, cuatrimestre: int) -> bool:
        """True si la Infoplaza no tiene ningún informe registrado en un período POSTERIOR al indicado.

        Ante un error de consulta devuelve False (no se toca el catálogo si no hay certeza).
        """
        endpoint = (
            f"informe_cuatrimestral_header?infoplaza_numero=eq.{int(numero)}"
            f"&or=(anio.gt.{int(anio)},and(anio.eq.{int(anio)},cuatrimestre.gt.{int(cuatrimestre)}))"
            f"&select=anio&limit=1"
        )
        res, err = self._request(endpoint, method="GET")
        if err or res is None:
            return False
        return len(res) == 0

    def get_ultimo_pc_registrado(self, numero: int, anio: int, cuatrimestre: int) -> Optional[int]:
        """Devuelve la cantidad de PC del último informe registrado ANTES del período indicado.

        Cada período guarda su propio número de PC; un período nuevo debe arrancar con el
        último número real reportado, no con un valor por defecto.
        """
        endpoint = (
            f"informe_cuatrimestral_header?infoplaza_numero=eq.{int(numero)}"
            f"&cant_computadoras=gt.0"
            f"&or=(anio.lt.{int(anio)},and(anio.eq.{int(anio)},cuatrimestre.lt.{int(cuatrimestre)}))"
            f"&select=anio,cuatrimestre,cant_computadoras"
            f"&order=anio.desc,cuatrimestre.desc&limit=1"
        )
        res, err = self._request(endpoint, method="GET")
        if err or not res:
            return None
        try:
            return int(res[0].get('cant_computadoras') or 0) or None
        except (TypeError, ValueError):
            return None

    # =========================================================================
    # INFORME CUATRIMESTRAL: SUBIDA Y SINCRONIZACIÓN (UPSERT)
    # =========================================================================

    def push_informe_full(
        self,
        infoplaza_numero: int,
        anio: int,
        cuatrimestre: int,
        header_data: Dict[str, Any],
        capacitaciones: List[Dict[str, Any]],
        servicios: List[Dict[str, Any]],
        otras_actividades: List[Dict[str, Any]],
        cursos_virtuales: Optional[List[Dict[str, Any]]] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Sincroniza/sube un informe cuatrimestral completo a Supabase.
        Aplica formateo de Mayúscula Inicial en todos los nombres y textos.

        `cursos_virtuales=None` no toca la tabla de cursos virtuales; una lista (incluso
        vacía) reemplaza los del período, igual que las demás tablas del informe.
        """
        # 1. Upsert Header
        header_payload = {
            "infoplaza_numero": int(infoplaza_numero),
            "anio": int(anio),
            "cuatrimestre": int(cuatrimestre),
            "cant_computadoras": int(header_data.get('cant_computadoras', 6)),
            "asociado_nombre": format_title_case(header_data.get('asociado_nombre', '')),
            "asociado_cedula": str(header_data.get('asociado_cedula', '')).strip().upper(),
            "dinamizador_nombre": format_title_case(header_data.get('dinamizador_nombre', '')),
            "dinamizador_cedula": str(header_data.get('dinamizador_cedula', '')).strip().upper(),
            "observaciones_generales": format_title_case(header_data.get('observaciones_generales', ''))
        }

        # 1. Upsert Header (Atómico)
        ep_upsert = "informe_cuatrimestral_header?on_conflict=infoplaza_numero,anio,cuatrimestre"
        res_upsert, err_upsert = self._request(
            ep_upsert, 
            method="POST", 
            data=header_payload, 
            prefer="return=representation,resolution=merge-duplicates"
        )
        
        if err_upsert:
            return False, f"Error upsert en cabecera de Supabase: {err_upsert}"
            
        informe_id = None
        if res_upsert and isinstance(res_upsert, list) and len(res_upsert) > 0:
            informe_id = res_upsert[0].get('id')

        # Actualizar el catálogo de la Infoplaza SOLO si este es su período más reciente;
        # guardar un período viejo no debe pisar los datos actuales del catálogo.
        if self.es_periodo_mas_reciente(infoplaza_numero, anio, cuatrimestre):
            self.update_infoplaza_config(
                numero=infoplaza_numero,
                cant_computadoras=header_payload['cant_computadoras'],
                asociado_nombre=header_payload['asociado_nombre'],
                asociado_cedula=header_payload['asociado_cedula'],
                dinamizador_nombre=header_payload['dinamizador_nombre'],
                dinamizador_cedula=header_payload['dinamizador_cedula']
            )

        if not informe_id:
            return False, "No se pudo obtener la ID de la cabecera en Supabase"

        # 2. Borrar e insertar Capacitaciones del cuatrimestre
        self._request(f"informe_capacitaciones?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}", method="DELETE")
        if capacitaciones:
            cap_rows = []
            for idx, item in enumerate(capacitaciones, start=1):
                cap_rows.append({
                    "informe_id": informe_id,
                    "infoplaza_numero": int(infoplaza_numero),
                    "anio": int(anio),
                    "cuatrimestre": int(cuatrimestre),
                    "mes": format_title_case(item.get('mes', '')),
                    "categoria": _formatear_categoria(item.get('categoria', '')),
                    "tema": format_title_case(item.get('tema', '')),
                    "participantes": int(item.get('participantes', 0)),
                    "horas": float(item.get('horas', 0)),
                    "observaciones": format_title_case(item.get('observaciones', '')),
                    "orden": idx,
                    "imparte": _texto_opcional(item.get('imparte'))
                })
            _omitir_columnas_vacias(cap_rows, COLUMNAS_NUEVAS_CAPACITACIONES)
            _, err = self._request("informe_capacitaciones", method="POST", data=cap_rows, prefer="return=minimal")
            if err:
                return False, f"Error guardando capacitaciones en Supabase: {err}"

        # 3. Borrar e insertar Servicios
        self._request(f"informe_servicios?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}", method="DELETE")
        if servicios:
            srv_rows = []
            for item in servicios:
                srv_rows.append({
                    "informe_id": informe_id,
                    "infoplaza_numero": int(infoplaza_numero),
                    "anio": int(anio),
                    "cuatrimestre": int(cuatrimestre),
                    "servicio_nombre": format_title_case(item.get('servicio_nombre', '')),
                    "ofrecido": bool(item.get('ofrecido', True)),
                    "es_personalizado": bool(item.get('es_personalizado', False)),
                    "observaciones": format_title_case(item.get('observaciones', ''))
                })
            self._request("informe_servicios", method="POST", data=srv_rows, prefer="return=minimal")

        # 4. Borrar e insertar Otras Actividades
        self._request(f"informe_otras_actividades?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}", method="DELETE")
        if otras_actividades:
            act_rows = []
            for idx, item in enumerate(otras_actividades, start=1):
                act_rows.append({
                    "informe_id": informe_id,
                    "infoplaza_numero": int(infoplaza_numero),
                    "anio": int(anio),
                    "cuatrimestre": int(cuatrimestre),
                    "categoria": _formatear_categoria(item.get('categoria', '')),
                    "actividad": format_title_case(item.get('actividad', '')),
                    "participantes": int(item.get('participantes', 0)),
                    "observaciones": format_title_case(item.get('observaciones', '')),
                    "orden": idx,
                    "mes": format_title_case(item.get('mes')) or None,
                    "horas": _horas_opcional(item.get('horas')),
                    "responsable": _texto_opcional(item.get('responsable'))
                })
            _omitir_columnas_vacias(act_rows, COLUMNAS_NUEVAS_ACTIVIDADES)
            _, err = self._request("informe_otras_actividades", method="POST", data=act_rows, prefer="return=minimal")
            if err:
                return False, f"Error guardando actividades en Supabase: {err}"

        # 5. Borrar e insertar Cursos Virtuales (solo si el llamador los envía)
        if cursos_virtuales is not None:
            self._request(f"informe_cursos_virtuales?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}", method="DELETE")
            if cursos_virtuales:
                cv_rows = []
                for idx, item in enumerate(cursos_virtuales, start=1):
                    cv_rows.append({
                        "informe_id": informe_id,
                        "infoplaza_numero": int(infoplaza_numero),
                        "anio": int(anio),
                        "cuatrimestre": int(cuatrimestre),
                        "mes": format_title_case(item.get('mes', '')),
                        "categoria": _formatear_categoria(item.get('categoria', '')),
                        "curso": format_title_case(item.get('curso', '')),
                        "plataforma": _texto_opcional(item.get('plataforma')),
                        "horas": float(item.get('horas') or 0),
                        "participante": _texto_opcional(item.get('participante')),
                        "observaciones": format_title_case(item.get('observaciones', '')),
                        "orden": idx
                    })
                _, err = self._request("informe_cursos_virtuales", method="POST", data=cv_rows, prefer="return=minimal")
                if err:
                    return False, f"Error guardando cursos virtuales en Supabase: {err}"

        return True, None

    # =========================================================================
    # CATÁLOGO DE CATEGORÍAS EN SUPABASE
    # =========================================================================

    def cargar_catalogo_categorias(self, tipo: Optional[str] = None) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Descarga la lista de categorías del catálogo desde Supabase."""
        try:
            endpoint = "catalogo_categorias?order=orden.asc,nombre.asc"
            if tipo:
                endpoint = f"catalogo_categorias?tipo=eq.{tipo}&order=orden.asc,nombre.asc"
            res, err = self._request(endpoint, method="GET")
            if err:
                return [], err
            return (res if isinstance(res, list) else []), None
        except Exception as e:
            return [], str(e)

    def guardar_categoria_catalogo(self, cat_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Crea o actualiza una categoría en Supabase de forma segura e inteligente por (tipo, nombre)."""
        try:
            tipo = cat_data.get('tipo', 'CAPACITACION')
            nombre = _formatear_categoria(cat_data.get('nombre', ''))
            desc = format_title_case(cat_data.get('descripcion', ''))
            activo = bool(cat_data.get('activo', True))
            orden = int(cat_data.get('orden', 0))

            payload = {
                "tipo": tipo,
                "nombre": nombre,
                "descripcion": desc,
                "activo": activo,
                "orden": orden
            }
            # Vigencia (Metas 2027): solo se envía cuando la categoría la trae, para no
            # exigir la columna en la nube a las categorías anteriores a septiembre 2026.
            vigente_desde = _texto_opcional(cat_data.get('vigente_desde'))
            if vigente_desde:
                payload["vigente_desde"] = vigente_desde

            # Buscar primero en Supabase si ya existe la categoría con ese tipo y nombre
            nombre_encoded = urllib.parse.quote(nombre)
            check_ep = f"catalogo_categorias?tipo=eq.{tipo}&nombre=eq.{nombre_encoded}&select=id"
            existing, check_err = self._request(check_ep, method="GET")

            if existing and isinstance(existing, list) and len(existing) > 0:
                found_id = existing[0].get('id')
                # Si existe en Supabase, hacer PATCH
                _, err = self._request(f"catalogo_categorias?id=eq.{found_id}", method="PATCH", data=payload, prefer="return=representation")
            else:
                # Si no existe en Supabase, hacer POST de inserción limpia
                _, err = self._request("catalogo_categorias", method="POST", data=[payload], prefer="return=representation")
            
            if err:
                return False, err
            return True, None
        except Exception as e:
            return False, str(e)

    def eliminar_categoria_catalogo(self, tipo: str, nombre: str) -> Tuple[bool, Optional[str]]:
        """Elimina una categoría de Supabase filtrando por (tipo, nombre)."""
        try:
            nombre_encoded = urllib.parse.quote(nombre)
            ep = f"catalogo_categorias?tipo=eq.{tipo}&nombre=eq.{nombre_encoded}"
            _, err = self._request(ep, method="DELETE", prefer="return=minimal")
            if err:
                return False, err
            return True, None
        except Exception as e:
            return False, str(e)


    def sincronizar_catalogo_categorias(self) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Sincroniza el catálogo de categorías entre Supabase y SQLite local:
        1. Consulta Supabase.
        2. Si Supabase tiene categorías -> Actualiza SQLite local (duplicidad espejo).
        3. Si Supabase está vacía -> Sube masivamente las categorías de SQLite local a Supabase.
        4. Retorna la lista de categorías actualizada desde SQLite local.
        """
        from database_manager import db
        cats_cloud, err = self.cargar_catalogo_categorias()
        
        if cats_cloud and len(cats_cloud) > 0 and not err:
            # Supabase tiene datos -> actualizar SQLite local
            db.save_catalogo_categorias_batch_local(cats_cloud)
            return db.get_catalogo_categorias_local(), None
        elif not err and isinstance(cats_cloud, list) and len(cats_cloud) == 0:
            # Supabase está vacía -> Poblar Supabase desde las categorías locales
            cats_local = db.get_catalogo_categorias_local()
            if cats_local:
                print(f"[SUPABASE_CATALOGO] Supabase vacía. Poblando {len(cats_local)} categorías desde SQLite local...")
                for c in cats_local:
                    self.guardar_categoria_catalogo(c)
                # Recargar desde Supabase para obtener los registros consolidados asignados en la nube
                cats_reloaded, err_reloaded = self.cargar_catalogo_categorias()
                if cats_reloaded and not err_reloaded:
                    db.save_catalogo_categorias_batch_local(cats_reloaded)
            return db.get_catalogo_categorias_local(), None
        else:
            # Si hay error de red o timeout, retorna fallback de SQLite local
            return db.get_catalogo_categorias_local(), err



    # =========================================================================
    # INFORME CUATRIMESTRAL: DESCARGA Y RESTAURACIÓN POST-FORMATEO
    # =========================================================================

    def pull_informe_full(self, infoplaza_numero: int, anio: int, cuatrimestre: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Descarga desde Supabase el informe cuatrimestral completo (header, capacitaciones,
        servicios y otras actividades) para recuperarlo tras un formateo de equipo.
        """
        # 1. Obtenemos la cabecera
        ep_hdr = f"informe_cuatrimestral_header?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}&select=*"
        res_hdr, err_hdr = self._request(ep_hdr, method="GET")
        
        if err_hdr:
            return None, f"Error descargando cabecera: {err_hdr}"
            
        header = res_hdr[0] if (res_hdr and isinstance(res_hdr, list) and len(res_hdr) > 0) else None

        # 2. Descargamos capacitaciones
        ep_cap = f"informe_capacitaciones?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}&order=orden.asc"
        res_cap, _ = self._request(ep_cap, method="GET")
        capacitaciones = res_cap if isinstance(res_cap, list) else []

        # 3. Descargamos servicios
        ep_srv = f"informe_servicios?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}"
        res_srv, _ = self._request(ep_srv, method="GET")
        servicios = res_srv if isinstance(res_srv, list) else []

        # 4. Descargamos otras actividades
        ep_act = f"informe_otras_actividades?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}&order=orden.asc"
        res_act, _ = self._request(ep_act, method="GET")
        otras_actividades = res_act if isinstance(res_act, list) else []

        # 5. Descargamos cursos virtuales (si la nube aún no tiene la tabla, queda vacío)
        ep_cv = f"informe_cursos_virtuales?infoplaza_numero=eq.{infoplaza_numero}&anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}&order=orden.asc"
        res_cv, _ = self._request(ep_cv, method="GET")
        cursos_virtuales = res_cv if isinstance(res_cv, list) else []

        return {
            "header": header,
            "capacitaciones": capacitaciones,
            "servicios": servicios,
            "otras_actividades": otras_actividades,
            "cursos_virtuales": cursos_virtuales
        }, None

    # =========================================================================
    # CONTROL DE ENTREGA DE INFORMES CUATRIMESTRALES (SINCRONIZACIÓN SUPABASE)
    # =========================================================================

    def pull_control_entrega(self, anio: int, cuatrimestre: int) -> Tuple[Dict[int, Dict[str, str]], Optional[str]]:
        """
        Descarga los registros de control de entrega de todas las Infoplazas para un año y cuatrimestre desde Supabase.
        Retorna {infoplaza_numero: {'estado': estado, 'motivo': motivo, 'updated_at': updated_at}}.
        """
        endpoint = f"control_entrega_informes?anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}&select=infoplaza_numero,estado,motivo,updated_at"
        res, err = self._request(endpoint, method="GET")
        if err:
            return {}, err
        data_map = {}
        if res and isinstance(res, list):
            for row in res:
                num = row.get('infoplaza_numero')
                if num is not None:
                    data_map[int(num)] = {
                        'estado': row.get('estado', 'Pendiente'),
                        'motivo': row.get('motivo', '') or '',
                        'updated_at': row.get('updated_at', '')
                    }
        return data_map, None

    def push_control_entrega(
        self,
        infoplaza_numero: int,
        anio: int,
        cuatrimestre: int,
        estado: str,
        motivo: str = ""
    ) -> Tuple[bool, Optional[str]]:
        """
        Guarda / actualiza el estado y motivo de entrega de una Infoplaza en Supabase (upsert en control_entrega_informes).
        """
        now_iso = datetime.now().isoformat()
        payload = {
            "infoplaza_numero": int(infoplaza_numero),
            "anio": int(anio),
            "cuatrimestre": int(cuatrimestre),
            "estado": str(estado),
            "motivo": str(motivo).strip(),
            "updated_at": now_iso
        }
        endpoint = "control_entrega_informes?on_conflict=infoplaza_numero,anio,cuatrimestre"
        _, err = self._request(
            endpoint,
            method="POST",
            data=payload,
            prefer="return=minimal,resolution=merge-duplicates"
        )
        if err:
            return False, err
        return True, None

    # =========================================================================
    # ESTADÍSTICAS MASIVAS (DASHBOARD)
    # =========================================================================

    def get_all_capacitaciones(self, anio: int, cuatrimestre: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Descarga todas las capacitaciones de un cuatrimestre a nivel nacional."""
        endpoint = f"informe_capacitaciones?anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}"
        res, err = self._request(endpoint, method="GET")
        if err:
            return [], err
        return res if isinstance(res, list) else [], None

    def get_all_servicios(self, anio: int, cuatrimestre: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Descarga todos los servicios de un cuatrimestre a nivel nacional."""
        endpoint = f"informe_servicios?anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}"
        res, err = self._request(endpoint, method="GET")
        if err:
            return [], err
        return res if isinstance(res, list) else [], None

    def get_all_otras_actividades(self, anio: int, cuatrimestre: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Descarga todas las otras actividades de un cuatrimestre a nivel nacional."""
        endpoint = f"informe_otras_actividades?anio=eq.{anio}&cuatrimestre=eq.{cuatrimestre}"
        res, err = self._request(endpoint, method="GET")
        if err:
            return [], err
        return res if isinstance(res, list) else [], None

    # =========================================================================
    # METAS 2027 · ETAPA 2: LECTURA NACIONAL (SOLO GET, PAGINADA)
    # =========================================================================

    def get_registros_metas2027(self, clave: str, periodos, infoplaza_numero: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Registros de un compromiso («capacitaciones», «virtuales» o «actividades») de varios períodos.

        `periodos`: iterable de (año, cuatrimestre). Descarga paginada con `fetch_all`, solo las columnas
        que usa la evaluación (`COLUMNAS_METAS2027`); si un período falla o llega incompleto devuelve
        ([], error) y nunca datos parciales. `infoplaza_numero` limita la consulta a una Infoplaza.
        Solo lee: nunca escribe en Supabase.
        """
        tabla = TABLAS_METAS2027[clave]
        columnas = ",".join(COLUMNAS_METAS2027[clave])
        filas: List[Dict[str, Any]] = []
        for anio, cuatrimestre in periodos:
            query = f"select={columnas}&anio=eq.{int(anio)}&cuatrimestre=eq.{int(cuatrimestre)}"
            if infoplaza_numero is not None:
                query += f"&infoplaza_numero=eq.{int(infoplaza_numero)}"
            query += "&order=infoplaza_numero.asc,orden.asc"
            parcial, err = self.fetch_all(tabla, query)
            if err:
                return [], err
            filas.extend(parcial)
        return filas, None

    def get_all_cursos_virtuales(self, anio: int, cuatrimestre: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Descarga (paginada) los cursos virtuales de un cuatrimestre a nivel nacional."""
        return self.get_registros_metas2027("virtuales", [(anio, cuatrimestre)])

# Instancia global por defecto
supabase_manager = CuatrimestralSupabaseManager()
