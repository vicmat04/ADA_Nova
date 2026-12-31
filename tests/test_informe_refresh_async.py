"""Metas 2027 Etapa 2 (T14, S15): `refresh_infoplaza()` ya no congela la interfaz.

`ADA_Nova` llama a `refresh_infoplaza()` en el hilo de la interfaz cuando los registros de Access terminan
de cargarse y al sincronizar con el usuario real de la BD activa. Esa llamada hacía en el mismo hilo varias
consultas HTTP a Supabase (`get_infoplaza`, las 5 de `pull_informe_full`, `get_ultimo_pc_registrado`; cada una
con 15 s de espera) y la lectura/escritura de SQLite: con red lenta la ventana quedaba «No responde» minutos.
Ahora ese trabajo corre en un QThread y el resultado se aplica en el hilo de la interfaz.

Sin red ni base real: `db` y `supabase_manager` del módulo se reemplazan por falsos (el manager falso duerme
para medir cuánto tiempo queda bloqueado el hilo de la interfaz). Nada se escribe en Supabase, Access ni en la
BD local. Corre con QT_QPA_PLATFORM=offscreen.

Los valores de LINEA_BASE se capturaron ANTES del cambio con la implementación síncrona (la misma que sigue
disponible por `cargar_datos_infoplaza(force_cloud_pull=True)`): el estado final del widget no cambia.
"""
import builtins
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_APPDATA_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


def _importar_modulo_informe():
    """Importa el módulo sin tocar la BD real ni leer supabase_credentials.json."""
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


informe = _importar_modulo_informe()

from PyQt5.QtCore import QEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

import metas2027_reglas as reglas  # noqa: E402

CAT_TEC = reglas.CATEGORIAS_CAPACITACION[0]
CAT_ACT = reglas.CATEGORIAS_ACTIVIDAD[0]
HOY = date(2026, 12, 10)
HILO_PRINCIPAL = threading.get_ident()

CATALOGO_IP = {
    613: {"numero": 613, "nombre": "El Carate", "distrito": "Arraiján", "provincia": "Panamá Oeste",
          "cant_computadoras": 8, "asociado_nombre": "asociacion el carate", "asociado_cedula": "8-111-222",
          "dinamizador_nombre": "ana de la cruz", "dinamizador_cedula": "8-333-444"},
    700: {"numero": 700, "nombre": "La Mesa", "distrito": "La Mesa", "provincia": "Veraguas",
          "cant_computadoras": 5, "asociado_nombre": "asociacion la mesa", "asociado_cedula": "9-1-2",
          "dinamizador_nombre": "luis pérez", "dinamizador_cedula": "9-3-4"},
}


def cap(mes, tema="Taller"):
    return {"mes": mes, "categoria": CAT_TEC, "tema": tema, "participantes": 5, "horas": 2,
            "observaciones": "", "imparte": "Dinamizador"}


def act(mes, nombre="Feria"):
    return {"mes": mes, "categoria": CAT_ACT, "actividad": nombre, "participantes": 5, "horas": 2,
            "observaciones": "", "responsable": "Dinamizador"}


def cv(mes, curso="Excel"):
    return {"mes": mes, "categoria": CAT_TEC, "curso": curso, "plataforma": "PruébaT", "horas": 12,
            "participante": "Dinamizador", "observaciones": ""}


def informe_nube(pcs=9, caps=(), acts=(), cvs=(), con_header=True, tag=""):
    header = {"cant_computadoras": pcs, "asociado_nombre": "asoc nube" + tag, "asociado_cedula": "1-1-1",
              "dinamizador_nombre": "din nube" + tag, "dinamizador_cedula": "2-2-2",
              "observaciones_generales": "obs nube" + tag} if con_header else None
    return {"header": header, "capacitaciones": [dict(c) for c in caps], "servicios": [],
            "otras_actividades": [dict(a) for a in acts], "cursos_virtuales": [dict(c) for c in cvs]}


class NubeFalsa:
    """Manager de Supabase falso: registra cada llamada (con su hilo) y duerme `retardo` s en cada una."""

    def __init__(self):
        self.retardo = 0.0
        self.llamadas = []          # (nombre, argumentos)
        self.hilos = []             # ident del hilo de cada llamada
        self.activas = 0
        self.max_concurrentes = 0
        self._cerrojo = threading.Lock()
        self.catalogo = {k: dict(v) for k, v in CATALOGO_IP.items()}
        self.fallo_catalogo = None   # None | Exception | texto de error
        self.informes = {}           # (anio, cuatrimestre) -> (datos, error) | Exception
        self.pc_previo = None

    def _llamar(self, nombre, *args):
        with self._cerrojo:
            self.llamadas.append((nombre,) + args)
            self.hilos.append(threading.get_ident())
            self.activas += 1
            self.max_concurrentes = max(self.max_concurrentes, self.activas)
        try:
            if self.retardo:
                time.sleep(self.retardo)
        finally:
            with self._cerrojo:
                self.activas -= 1

    def get_infoplaza(self, numero):
        self._llamar("get_infoplaza", numero)
        if isinstance(self.fallo_catalogo, Exception):
            raise self.fallo_catalogo
        if self.fallo_catalogo:
            return None, self.fallo_catalogo
        info = self.catalogo.get(numero)
        return (dict(info), None) if info else (None, f"Infoplaza #{numero} no encontrada en Supabase")

    def pull_informe_full(self, infoplaza_numero, anio, cuatrimestre):
        self._llamar("pull_informe_full", infoplaza_numero, anio, cuatrimestre)
        res = self.informes.get((anio, cuatrimestre), (None, "sin datos"))
        if isinstance(res, Exception):
            raise res
        return res

    def get_ultimo_pc_registrado(self, numero, anio, cuatrimestre):
        self._llamar("get_ultimo_pc_registrado", numero, anio, cuatrimestre)
        return self.pc_previo


LOCAL = {"header": {"cant_computadoras": 7, "asociado_nombre": "asoc local", "asociado_cedula": "3-3-3",
                    "dinamizador_nombre": "din local", "dinamizador_cedula": "4-4-4",
                    "observaciones_generales": "obs local"},
         "capacitaciones": [cap("Octubre", "Local uno")], "servicios": [],
         "otras_actividades": [act("Noviembre", "Local act")], "cursos_virtuales": []}


# Escenarios: (usuario de Access, configuración de la nube falsa)
def _nube_completa(n):
    n.informes[(2026, 3)] = (informe_nube(caps=[cap("Septiembre", "Uno"), cap("Octubre", "Dos")],
                                          acts=[act("Noviembre")], cvs=[cv("Diciembre")]), None)


def _nube_sin_header(n):
    n.informes[(2026, 3)] = (informe_nube(con_header=False, caps=[cap("Septiembre", "Solo")]), None)
    n.pc_previo = 11


def _nube_sin_header_ni_pc(n):
    n.informes[(2026, 3)] = (informe_nube(con_header=False), None)
    n.pc_previo = None


def _sin_conexion(n):
    n.fallo_catalogo = "sin red"
    n.informes[(2026, 3)] = (None, "Error descargando cabecera: sin red")


def _con_excepciones(n):
    n.fallo_catalogo = RuntimeError("boom catálogo")
    n.informes[(2026, 3)] = RuntimeError("boom informe")


ESCENARIOS = {
    "nube_completa": ("613@infoplazas.org.pa", _nube_completa),
    "nube_sin_header": ("613@infoplazas.org.pa", _nube_sin_header),
    "nube_sin_header_ni_pc": ("613@infoplazas.org.pa", _nube_sin_header_ni_pc),
    "sin_conexion": ("613@infoplazas.org.pa", _sin_conexion),
    "con_excepciones": ("613@infoplazas.org.pa", _con_excepciones),
    "sin_infoplaza": (None, lambda n: None),
}


def instantanea(w, db, nube, aviso):
    """Estado observable del widget tras cargar (todo lo que el usuario ve o se guarda) + llamadas externas."""
    guardado = [
        {k: v for k, v in c.kwargs.items()} for c in db.save_informe_cuatrimestral_local.call_args_list]
    return json.loads(json.dumps({
        "infoplaza_id": w.infoplaza_id,
        "infoplaza_info": w.infoplaza_info,
        "pcs": w.spin_pcs.value(),
        "asociado": [w.txt_asociado_nombre.text(), w.txt_asociado_cedula.text()],
        "dinamizador": [w.txt_dinamizador_nombre.text(), w.txt_dinamizador_cedula.text()],
        "obs": w.txt_obs_generales.toPlainText() if hasattr(w.txt_obs_generales, "toPlainText")
        else w.txt_obs_generales.text(),
        "caps": w.obtener_capacitaciones_de_tabla(),
        "acts": w.obtener_actividades_de_tabla(),
        "cvs": w.obtener_cursos_virtuales_de_tabla(),
        "srvs": w.obtener_servicios_de_tabla(),
        "titulo": w.lbl_titulo.text(),
        "tooltip": w.lbl_titulo.toolTip(),
        "info_oculta": w.lbl_infoplaza_info.isHidden(),
        "info_texto": w.lbl_infoplaza_info.text(),
        "descargando": getattr(w, "_is_pulling_from_cloud", False),
        "avisos_sin_conexion": aviso.call_count,
        "guardado_local": guardado,
        "llamadas": [list(x) for x in nube.llamadas],
    }, default=str))


# Capturado con la implementación síncrona anterior al cambio (ver docstring del módulo)
LINEA_BASE = json.loads(r'''
{
 "con_excepciones": {
  "acts": [
   {
    "actividad": "Local Act",
    "categoria": "Cultural y Art\u00edstica",
    "horas": 2.0,
    "mes": "Noviembre",
    "observaciones": "",
    "participantes": 5,
    "responsable": "Dinamizador"
   }
  ],
  "asociado": [
   "Asoc Local",
   "3-3-3"
  ],
  "avisos_sin_conexion": 1,
  "caps": [
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "horas": 2.0,
    "imparte": "Dinamizador",
    "mes": "Octubre",
    "observaciones": "",
    "participantes": 5,
    "tema": "Local Uno"
   }
  ],
  "cvs": [],
  "descargando": false,
  "dinamizador": [
   "Din Local",
   "4-4-4"
  ],
  "guardado_local": [],
  "info_oculta": true,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": "613",
  "infoplaza_info": {},
  "llamadas": [
   [
    "get_infoplaza",
    613
   ],
   [
    "pull_informe_full",
    613,
    2026,
    3
   ],
   [
    "get_infoplaza",
    613
   ]
  ],
  "obs": "Obs Local",
  "pcs": 7,
  "srvs": [
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Impresiones a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Copias a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Capacitaciones presenciales y en l\u00ednea"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Tr\u00e1mites en l\u00ednea, becas, Panam\u00e1 Solidario, entre otras"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Scanner"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Levantamiento de texto"
   }
  ],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">Infoplaza #613</span>",
  "tooltip": ""
 },
 "nube_completa": {
  "acts": [
   {
    "actividad": "Feria",
    "categoria": "Cultural y Art\u00edstica",
    "horas": 2.0,
    "mes": "Noviembre",
    "observaciones": "",
    "participantes": 5,
    "responsable": "Dinamizador"
   }
  ],
  "asociado": [
   "Asoc Nube",
   "1-1-1"
  ],
  "avisos_sin_conexion": 0,
  "caps": [
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "horas": 2.0,
    "imparte": "Dinamizador",
    "mes": "Septiembre",
    "observaciones": "",
    "participantes": 5,
    "tema": "Uno"
   },
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "horas": 2.0,
    "imparte": "Dinamizador",
    "mes": "Octubre",
    "observaciones": "",
    "participantes": 5,
    "tema": "Dos"
   }
  ],
  "cvs": [
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "curso": "Excel",
    "horas": 12.0,
    "mes": "Diciembre",
    "observaciones": "",
    "participante": "Dinamizador",
    "plataforma": "Pru\u00e9baT"
   }
  ],
  "descargando": false,
  "dinamizador": [
   "Din Nube",
   "2-2-2"
  ],
  "guardado_local": [
   {
    "anio": 2026,
    "capacitaciones": [
     {
      "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
      "horas": 2,
      "imparte": "Dinamizador",
      "mes": "Septiembre",
      "observaciones": "",
      "participantes": 5,
      "tema": "Uno"
     },
     {
      "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
      "horas": 2,
      "imparte": "Dinamizador",
      "mes": "Octubre",
      "observaciones": "",
      "participantes": 5,
      "tema": "Dos"
     }
    ],
    "cuatrimestre": 3,
    "cursos_virtuales": [
     {
      "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
      "curso": "Excel",
      "horas": 12,
      "mes": "Diciembre",
      "observaciones": "",
      "participante": "Dinamizador",
      "plataforma": "Pru\u00e9baT"
     }
    ],
    "header_data": {
     "asociado_cedula": "1-1-1",
     "asociado_nombre": "asoc nube",
     "cant_computadoras": 9,
     "dinamizador_cedula": "2-2-2",
     "dinamizador_nombre": "din nube",
     "observaciones_generales": "obs nube"
    },
    "infoplaza_id": "613",
    "otras_actividades": [
     {
      "actividad": "Feria",
      "categoria": "Cultural y Art\u00edstica",
      "horas": 2,
      "mes": "Noviembre",
      "observaciones": "",
      "participantes": 5,
      "responsable": "Dinamizador"
     }
    ],
    "servicios": []
   }
  ],
  "info_oculta": true,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": "613",
  "infoplaza_info": {
   "asociado_cedula": "8-111-222",
   "asociado_nombre": "asociacion el carate",
   "cant_computadoras": 8,
   "dinamizador_cedula": "8-333-444",
   "dinamizador_nombre": "ana de la cruz",
   "distrito": "Arraij\u00e1n",
   "nombre": "El Carate",
   "numero": 613,
   "provincia": "Panam\u00e1 Oeste"
  },
  "llamadas": [
   [
    "get_infoplaza",
    613
   ],
   [
    "pull_informe_full",
    613,
    2026,
    3
   ]
  ],
  "obs": "Obs Nube",
  "pcs": 9,
  "srvs": [
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Impresiones a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Copias a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Capacitaciones presenciales y en l\u00ednea"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Tr\u00e1mites en l\u00ednea, becas, Panam\u00e1 Solidario, entre otras"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Scanner"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Levantamiento de texto"
   }
  ],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">613 - El Carate</span>",
  "tooltip": "Arraij\u00e1n, Panam\u00e1 Oeste"
 },
 "nube_sin_header": {
  "acts": [],
  "asociado": [
   "Asociacion El Carate",
   "8-111-222"
  ],
  "avisos_sin_conexion": 0,
  "caps": [
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "horas": 2.0,
    "imparte": "Dinamizador",
    "mes": "Septiembre",
    "observaciones": "",
    "participantes": 5,
    "tema": "Solo"
   }
  ],
  "cvs": [],
  "descargando": false,
  "dinamizador": [
   "Ana De La Cruz",
   "8-333-444"
  ],
  "guardado_local": [
   {
    "anio": 2026,
    "capacitaciones": [
     {
      "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
      "horas": 2,
      "imparte": "Dinamizador",
      "mes": "Septiembre",
      "observaciones": "",
      "participantes": 5,
      "tema": "Solo"
     }
    ],
    "cuatrimestre": 3,
    "cursos_virtuales": [],
    "header_data": {},
    "infoplaza_id": "613",
    "otras_actividades": [],
    "servicios": []
   }
  ],
  "info_oculta": true,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": "613",
  "infoplaza_info": {
   "asociado_cedula": "8-111-222",
   "asociado_nombre": "asociacion el carate",
   "cant_computadoras": 8,
   "dinamizador_cedula": "8-333-444",
   "dinamizador_nombre": "ana de la cruz",
   "distrito": "Arraij\u00e1n",
   "nombre": "El Carate",
   "numero": 613,
   "provincia": "Panam\u00e1 Oeste"
  },
  "llamadas": [
   [
    "get_infoplaza",
    613
   ],
   [
    "pull_informe_full",
    613,
    2026,
    3
   ],
   [
    "get_ultimo_pc_registrado",
    613,
    2026,
    3
   ]
  ],
  "obs": "",
  "pcs": 11,
  "srvs": [
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Impresiones a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Copias a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Capacitaciones presenciales y en l\u00ednea"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Tr\u00e1mites en l\u00ednea, becas, Panam\u00e1 Solidario, entre otras"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Scanner"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Levantamiento de texto"
   }
  ],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">613 - El Carate</span>",
  "tooltip": "Arraij\u00e1n, Panam\u00e1 Oeste"
 },
 "nube_sin_header_ni_pc": {
  "acts": [],
  "asociado": [
   "Asociacion El Carate",
   "8-111-222"
  ],
  "avisos_sin_conexion": 0,
  "caps": [],
  "cvs": [],
  "descargando": false,
  "dinamizador": [
   "Ana De La Cruz",
   "8-333-444"
  ],
  "guardado_local": [
   {
    "anio": 2026,
    "capacitaciones": [],
    "cuatrimestre": 3,
    "cursos_virtuales": [],
    "header_data": {},
    "infoplaza_id": "613",
    "otras_actividades": [],
    "servicios": []
   }
  ],
  "info_oculta": true,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": "613",
  "infoplaza_info": {
   "asociado_cedula": "8-111-222",
   "asociado_nombre": "asociacion el carate",
   "cant_computadoras": 8,
   "dinamizador_cedula": "8-333-444",
   "dinamizador_nombre": "ana de la cruz",
   "distrito": "Arraij\u00e1n",
   "nombre": "El Carate",
   "numero": 613,
   "provincia": "Panam\u00e1 Oeste"
  },
  "llamadas": [
   [
    "get_infoplaza",
    613
   ],
   [
    "pull_informe_full",
    613,
    2026,
    3
   ],
   [
    "get_ultimo_pc_registrado",
    613,
    2026,
    3
   ]
  ],
  "obs": "",
  "pcs": 8,
  "srvs": [
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Impresiones a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Copias a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Capacitaciones presenciales y en l\u00ednea"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Tr\u00e1mites en l\u00ednea, becas, Panam\u00e1 Solidario, entre otras"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Scanner"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Levantamiento de texto"
   }
  ],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">613 - El Carate</span>",
  "tooltip": "Arraij\u00e1n, Panam\u00e1 Oeste"
 },
 "sin_conexion": {
  "acts": [
   {
    "actividad": "Local Act",
    "categoria": "Cultural y Art\u00edstica",
    "horas": 2.0,
    "mes": "Noviembre",
    "observaciones": "",
    "participantes": 5,
    "responsable": "Dinamizador"
   }
  ],
  "asociado": [
   "Asoc Local",
   "3-3-3"
  ],
  "avisos_sin_conexion": 1,
  "caps": [
   {
    "categoria": "Tecnolog\u00eda e Inteligencia Artificial (IA)",
    "horas": 2.0,
    "imparte": "Dinamizador",
    "mes": "Octubre",
    "observaciones": "",
    "participantes": 5,
    "tema": "Local Uno"
   }
  ],
  "cvs": [],
  "descargando": false,
  "dinamizador": [
   "Din Local",
   "4-4-4"
  ],
  "guardado_local": [],
  "info_oculta": true,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": "613",
  "infoplaza_info": {},
  "llamadas": [
   [
    "get_infoplaza",
    613
   ],
   [
    "pull_informe_full",
    613,
    2026,
    3
   ],
   [
    "get_infoplaza",
    613
   ]
  ],
  "obs": "Obs Local",
  "pcs": 7,
  "srvs": [
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Impresiones a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Copias a color y blanco y negro"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Capacitaciones presenciales y en l\u00ednea"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Tr\u00e1mites en l\u00ednea, becas, Panam\u00e1 Solidario, entre otras"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Scanner"
   },
   {
    "es_personalizado": false,
    "observaciones": "",
    "ofrecido": true,
    "servicio_nombre": "Levantamiento de texto"
   }
  ],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">Infoplaza #613</span>",
  "tooltip": ""
 },
 "sin_infoplaza": {
  "acts": [],
  "asociado": [
   "",
   ""
  ],
  "avisos_sin_conexion": 0,
  "caps": [],
  "cvs": [],
  "descargando": false,
  "dinamizador": [
   "",
   ""
  ],
  "guardado_local": [],
  "info_oculta": false,
  "info_texto": "(Carga primero la base de datos)",
  "infoplaza_id": null,
  "infoplaza_info": {},
  "llamadas": [],
  "obs": "",
  "pcs": 6,
  "srvs": [],
  "titulo": "<span style=\"font-size: 18px; font-weight: bold; color: #0f172a;\">Cat\u00e1logo Infoplazas</span>",
  "tooltip": ""
 }
}
''')


class Base(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def crear(self, usuario="613@infoplazas.org.pa", configurar=None):
        self.nube = NubeFalsa()
        if configurar:
            configurar(self.nube)
        self.db = MagicMock()
        self.db.get_catalogo_categorias_local.return_value = []
        self.db.get_informe_cuatrimestral_local.side_effect = lambda **kw: json.loads(json.dumps(LOCAL))
        self.db.execute_query.return_value = []
        self.hilos_aviso = []
        self.aviso = MagicMock(side_effect=lambda *a, **k: self.hilos_aviso.append(threading.get_ident()))
        self.main_app = SimpleNamespace(current_username=usuario, is_dark_mode=False)
        patches = [
            patch.object(informe, "db", self.db),
            patch.object(informe, "supabase_manager", self.nube),
            patch.object(informe, "auto_determinar_cuatrimestre", lambda: (2026, 3)),
            patch.object(informe, "hoy_actual", lambda: HOY),
            patch.object(informe.QMessageBox, "warning", MagicMock()),
            patch.object(informe.QMessageBox, "information", self.aviso),
            # la precarga (QTimer de 200 ms tras construir) pinta una copia de lo local: otra función, otra prueba
            patch.object(informe.InformeCuatrimestralWidget, "iniciar_precarga_background", lambda w: None),
            # las consultas de la tira (otros cuatrimestres) no son parte de esta prueba
            patch.object(informe.InformeCuatrimestralTiraMesesThread, "start", lambda hilo: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.w = informe.InformeCuatrimestralWidget(main_app=self.main_app)
        self.addCleanup(self._cerrar)
        self.w.spin_anio.setRange(2020, 2035)
        # lo anterior (constructor) no cuenta
        self.nube.llamadas.clear()
        self.nube.hilos.clear()
        self.nube.max_concurrentes = 0
        self.db.reset_mock()
        self.aviso.reset_mock()
        self.hilos_aviso.clear()
        return self.w

    def _cerrar(self):
        """Ningún QThread puede seguir corriendo cuando el widget se destruye."""
        self.esperar()
        self.assertEqual([h for h in getattr(self.w, "_refresco_hilos", []) if h.isRunning()], [])
        # sin temporizadores ni widgets que sobrevivan a la prueba y guarden en el `db` falso de la siguiente
        self.w.debounce_sync_timer.stop()
        self.w.setParent(None)
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def esperar(self):
        """Espera el refresco en segundo plano y deja que su resultado se aplique en el hilo de la interfaz."""
        espera = getattr(self.w, "esperar_refresco", None)
        if espera is not None:
            self.assertTrue(espera(20000), "el refresco no terminó")
        self.app.processEvents()

    def refrescar_y_esperar(self):
        self.w.refresh_infoplaza()
        self.esperar()
        return instantanea(self.w, self.db, self.nube, self.aviso)

    def refrescar_sincrono(self):
        """Implementación síncrona (la de antes): sigue disponible por la API pública del widget."""
        self.w.infoplaza_id = None
        self.w.infoplaza_info = {}
        self.w.cargar_datos_infoplaza(force_cloud_pull=True)
        return instantanea(self.w, self.db, self.nube, self.aviso)


class ReferenciaSincronaTest(Base):
    """PRESERVE: la API síncrona (carga por período, `cargar_informe_actual`) sigue igual y en el hilo de la UI."""

    def test_cambiar_de_periodo_sigue_cargando_lo_local_sin_descargar_el_informe(self):
        self.crear("613@infoplazas.org.pa", _nube_completa)
        self.w.infoplaza_id = "613"
        self.w.spin_anio.setValue(2026)
        self.w.combo_cuat.setCurrentIndex(1)  # cuatrimestre 2
        self.assertEqual([x for x in self.nube.llamadas if x[0] == "pull_informe_full"], [])
        self.assertEqual([c["tema"] for c in self.w.obtener_capacitaciones_de_tabla()], ["Local Uno"])
        self.assertFalse(getattr(self.w, "_is_pulling_from_cloud", False))


class RefrescoSinBloquearTest(Base):
    def test_refresh_infoplaza_devuelve_enseguida_y_la_red_va_en_otro_hilo(self):
        self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.25   # 0.25 s por llamada: el refresco síncrono tardaba > 1 s
        t0 = time.perf_counter()
        self.w.refresh_infoplaza()
        bloqueo = time.perf_counter() - t0
        self.assertLess(bloqueo, 0.15, f"la interfaz quedó bloqueada {bloqueo:.2f} s")
        self.esperar()
        self.assertTrue(self.nube.llamadas)
        self.assertNotIn(HILO_PRINCIPAL, self.nube.hilos, "una consulta de red corrió en el hilo de la interfaz")
        self.assertEqual([c["tema"] for c in self.w.obtener_capacitaciones_de_tabla()], ["Uno", "Dos"])

    def test_mientras_carga_se_ve_cargando_y_no_se_permiten_subidas(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.2
        w.refresh_infoplaza()
        self.assertTrue(getattr(w, "_is_pulling_from_cloud", False))
        self.assertFalse(w.lbl_infoplaza_info.isHidden())
        self.assertIn("argando", w.lbl_infoplaza_info.text())
        self.assertEqual(w.obtener_capacitaciones_de_tabla(), [])
        self.esperar()
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))
        self.assertTrue(w.lbl_infoplaza_info.isHidden())
        self.assertNotIn("argando", w.lbl_infoplaza_info.text())
        # sin pérdida: lo editado antes de cargar no se sube como si fuera la carga (ver flag) y ahora sí se puede
        w.auto_sync_guardar_local_y_cloud()
        self.assertTrue(self.db.save_informe_cuatrimestral_local.called)


def _escenario_sincrono(nombre):
    def prueba(self):
        usuario, configurar = ESCENARIOS[nombre]
        self.crear(usuario, configurar)
        self.assertEqual(self.refrescar_sincrono(), LINEA_BASE[nombre])
        self.assertTrue(all(h == HILO_PRINCIPAL for h in self.nube.hilos))
    return prueba


def _escenario_asincrono(nombre):
    def prueba(self):
        usuario, configurar = ESCENARIOS[nombre]
        self.crear(usuario, configurar)
        self.nube.retardo = 0.01
        self.assertEqual(self.refrescar_y_esperar(), LINEA_BASE[nombre])
    return prueba


for _nombre in ESCENARIOS:
    setattr(ReferenciaSincronaTest, f"test_carga_sincrona_da_la_linea_base__{_nombre}", _escenario_sincrono(_nombre))
    setattr(RefrescoSinBloquearTest, f"test_estado_final_igual_a_la_linea_base__{_nombre}",
            _escenario_asincrono(_nombre))


class ErroresTest(Base):
    def test_sin_conexion_avisa_una_sola_vez_y_en_el_hilo_de_la_interfaz(self):
        w = self.crear(configurar=_sin_conexion)
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual(self.aviso.call_count, 1)
        self.assertEqual(self.aviso.call_args.args[1], "Modo Sin Conexión")
        self.assertEqual(self.hilos_aviso, [HILO_PRINCIPAL])
        # con los datos locales
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Local Uno"])
        self.assertEqual(w.spin_pcs.value(), 7)
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual(self.aviso.call_count, 1, "el aviso se muestra solo una vez por sesión")

    def test_excepciones_de_red_se_tratan_como_sin_conexion(self):
        w = self.crear(configurar=_con_excepciones)
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual(self.aviso.call_count, 1)
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Local Uno"])
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))

    def test_un_error_inesperado_no_rompe_la_interfaz_y_libera_el_bloqueo_de_subidas(self):
        w = self.crear(configurar=_nube_completa)
        self.db.save_informe_cuatrimestral_local.side_effect = RuntimeError("disco lleno")
        w.refresh_infoplaza()          # no propaga (corre en segundo plano)
        self.esperar()
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))
        self.assertEqual(w.obtener_capacitaciones_de_tabla(), [])
        # un refresco posterior funciona
        self.db.save_informe_cuatrimestral_local.side_effect = None
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Uno", "Dos"])


class RefrescosSeguidosTest(Base):
    def test_dos_refrescos_seguidos_dejan_un_solo_estado_final_coherente(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.05
        w.refresh_infoplaza()
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual(self.nube.max_concurrentes, 1, "dos refrescos corrieron a la vez")
        actual = instantanea(w, self.db, self.nube, self.aviso)
        for clave in ("infoplaza_id", "infoplaza_info", "pcs", "asociado", "dinamizador", "obs", "caps", "acts",
                      "cvs", "srvs", "titulo", "descargando", "avisos_sin_conexion"):
            self.assertEqual(actual[clave], LINEA_BASE["nube_completa"][clave], clave)
        # el segundo pedido reemplaza al primero: a lo sumo una repetición
        self.assertLessEqual(len([x for x in self.nube.llamadas if x[0] == "pull_informe_full"]), 2)
        self.assertEqual(w._refresco_hilos, [])

    def test_muchos_refrescos_seguidos_hacen_a_lo_sumo_dos_cargas(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.05
        for _ in range(10):
            w.refresh_infoplaza()
        self.esperar()
        self.assertLessEqual(len([x for x in self.nube.llamadas if x[0] == "pull_informe_full"]), 2)
        self.assertEqual(self.nube.max_concurrentes, 1)
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Uno", "Dos"])

    def test_gana_el_ultimo_pedido_si_cambia_el_usuario_de_la_bd(self):
        w = self.crear(configurar=lambda n: (
            n.informes.update({(2026, 3): (informe_nube(caps=[cap("Septiembre", "Del 613")], tag=" 613"), None)})))
        self.nube.retardo = 0.05
        w.refresh_infoplaza()
        # la BD activa cambia a otro usuario antes de que termine la primera carga
        self.main_app.current_username = "700@infoplazas.org.pa"
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual(w.infoplaza_id, "700")
        self.assertEqual(w.infoplaza_info.get("nombre"), "La Mesa")
        self.assertIn("700", w.lbl_titulo.text())
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))
        self.assertEqual(self.nube.max_concurrentes, 1)

    def test_si_cambia_el_periodo_durante_la_carga_se_descarta_y_se_vuelve_a_cargar_el_nuevo(self):
        def configurar(n):
            n.informes[(2026, 3)] = (informe_nube(caps=[cap("Septiembre", "C3")], tag=" c3"), None)
            n.informes[(2026, 2)] = (informe_nube(caps=[cap("Mayo", "C2")], tag=" c2"), None)
        w = self.crear(configurar=configurar)
        self.nube.retardo = 0.05
        w.refresh_infoplaza()
        w.spin_anio.setValue(2026)
        w.combo_cuat.setCurrentIndex(1)     # el usuario pasa al cuatrimestre 2 mientras carga
        self.esperar()
        self.assertEqual((w.current_anio, w.current_cuatrimestre), (2026, 2))
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["C2"])
        self.assertEqual(w.txt_obs_generales.toPlainText() if hasattr(w.txt_obs_generales, "toPlainText")
                         else w.txt_obs_generales.text(), "Obs Nube C2")
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))


class VisitasTest(Base):
    """Lo más lento del refresco con muchos registros: leer `registros_ventas_cache` y recorrerla con pandas."""

    def _espiar(self):
        """Cada lectura de visitas abre una conexión a SQLite: se anota el hilo y se tarda 0.2 s."""
        llamadas = []

        def conexion():
            llamadas.append(threading.get_ident())
            time.sleep(0.2)
            raise RuntimeError("sin base real en la prueba")   # `_obtener_dataframe_visitas` devuelve None
        self.db.get_connection.side_effect = conexion
        return llamadas

    def test_las_visitas_se_calculan_una_vez_y_fuera_del_hilo_de_la_interfaz(self):
        w = self.crear(configurar=_nube_completa)
        llamadas = self._espiar()
        t0 = time.perf_counter()
        w.refresh_infoplaza()
        self.assertLess(time.perf_counter() - t0, 0.15, "la lectura de visitas bloqueó la interfaz")
        self.esperar()
        # el cambio de PC al aplicar la cabecera (9) también recalcula el rendimiento: igual no relee nada
        self.assertEqual(len(llamadas), 1, llamadas)
        self.assertNotEqual(llamadas[0], HILO_PRINCIPAL)
        self.assertEqual(w.spin_pcs.value(), 9)

    def test_fuera_de_un_refresco_las_visitas_se_siguen_leyendo_donde_siempre(self):
        w = self.crear(configurar=_nube_completa)
        llamadas = self._espiar()
        w.actualizar_cuadro_visitas()
        w.actualizar_tarjeta_rendimiento()
        self.assertEqual(llamadas, [HILO_PRINCIPAL, HILO_PRINCIPAL])


class PrecargaTest(Base):
    def test_una_precarga_que_llega_mientras_se_carga_no_pisa_la_pagina_y_gana_el_refresco(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.1
        w.refresh_infoplaza()
        w._on_precarga_completada(json.loads(json.dumps(LOCAL)))   # llega durante la carga
        self.assertEqual(w.obtener_capacitaciones_de_tabla(), [])
        self.assertEqual(w.txt_asociado_nombre.text(), "")
        self.esperar()
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Uno", "Dos"])
        self.assertEqual(w.txt_asociado_nombre.text(), "Asoc Nube")

    def test_sin_refresco_en_curso_la_precarga_se_aplica_como_siempre(self):
        w = self.crear(configurar=_nube_completa)
        w._on_precarga_completada(json.loads(json.dumps(LOCAL)))
        self.assertEqual([c["tema"] for c in w.obtener_capacitaciones_de_tabla()], ["Local Uno"])
        self.assertEqual(w.txt_asociado_nombre.text(), "Asoc Local")


class HilosTest(Base):
    def test_los_hilos_terminan_y_se_liberan(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.02
        w.refresh_infoplaza()
        w.refresh_infoplaza()
        self.esperar()
        self.assertEqual([h for h in w._refresco_hilos if h.isRunning()], [])
        self.assertEqual(w._refresco_hilos, [])

    def test_sin_infoplaza_no_se_lanza_ningun_hilo(self):
        w = self.crear(None)
        w.refresh_infoplaza()
        self.assertEqual(getattr(w, "_refresco_hilos", []), [])
        self.assertEqual(self.nube.llamadas, [])
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))


class VerificadorGapsTest(Base):
    """Huecos que halló la verificación independiente de T14 (S15)."""

    def test_error_en_el_hilo_no_deja_cargando_visible(self):
        w = self.crear(configurar=_nube_completa)
        self.db.save_informe_cuatrimestral_local.side_effect = RuntimeError("disco lleno")
        w.refresh_infoplaza()
        self.esperar()
        # el encabezado queda como con la carga síncrona que falla después de leer el catálogo
        self.assertNotIn("argando", w.lbl_infoplaza_info.text())
        self.assertTrue(w.lbl_infoplaza_info.isHidden())
        self.assertIn("613 - El Carate", w.lbl_titulo.text())
        self.assertEqual(w.infoplaza_info.get("nombre"), "El Carate")
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))

    def test_error_inesperado_al_aplicar_tampoco_deja_cargando_visible(self):
        w = self.crear(configurar=_nube_completa)
        with patch.object(informe.InformeCuatrimestralWidget, "_pintar_informe",
                          side_effect=RuntimeError("tabla rota")):
            w.refresh_infoplaza()
            self.esperar()
        self.assertNotIn("argando", w.lbl_infoplaza_info.text())
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))

    def test_repetido_sin_infoplaza_libera_el_bloqueo_de_subidas(self):
        w = self.crear(configurar=_nube_completa)
        self.nube.retardo = 0.05
        w.refresh_infoplaza()
        self.main_app.current_username = None
        w.refresh_infoplaza()
        self.esperar()
        self.assertIsNone(w.infoplaza_id)
        self.assertFalse(getattr(w, "_is_pulling_from_cloud", False))
        self.assertEqual(getattr(w, "_refresco_hilos", []), [])


class EsperaAlSalirTest(Base):
    def test_el_modulo_registra_la_espera_de_los_hilos_vivos_al_salir(self):
        self.assertTrue(informe._ESPERA_AL_SALIR_REGISTRADA)
        registrados = []
        informe._registrar_espera_al_salir(registrados.append)
        self.assertEqual(registrados, [informe._esperar_hilos_refresco])

    def test_espera_a_los_hilos_vivos_y_vuelve_dentro_del_limite(self):
        from PyQt5.QtCore import QThread

        class Dormilon(QThread):
            def __init__(self, segundos):
                super().__init__()
                self.segundos = segundos

            def run(self):
                time.sleep(self.segundos)

        corto, largo = Dormilon(0.3), Dormilon(1.5)
        self.addCleanup(largo.wait)
        self.addCleanup(corto.wait)
        informe._HILOS_REFRESCO_VIVOS.update({corto, largo})
        self.addCleanup(informe._HILOS_REFRESCO_VIVOS.discard, corto)
        self.addCleanup(informe._HILOS_REFRESCO_VIVOS.discard, largo)
        corto.start()
        largo.start()
        t0 = time.perf_counter()
        informe._esperar_hilos_refresco(500)
        espera = time.perf_counter() - t0
        self.assertFalse(corto.isRunning(), "no esperó al hilo corto")
        self.assertTrue(largo.isRunning(), "el hilo largo no debía haber terminado")
        self.assertLess(espera, 1.0, f"superó el límite: {espera:.2f} s")
        self.assertGreaterEqual(espera, 0.25)

    def test_el_limite_por_defecto_es_de_15_segundos(self):
        self.assertEqual(informe.ESPERA_HILOS_REFRESCO_MS, 15000)

    def test_sin_hilos_vuelve_enseguida(self):
        t0 = time.perf_counter()
        informe._esperar_hilos_refresco()
        self.assertLess(time.perf_counter() - t0, 0.2)


class AnalizarItemnameCargadoTest(Base):
    """`analizar_itemname` se toma del módulo principal ya cargado: no se vuelve a ejecutar ADA_Nova.py en el hilo."""

    @staticmethod
    def _tabla():
        import pandas as pd
        return pd.DataFrame({"DATETIME": ["2026-09-03 10:00:00", "2026-10-04 11:00:00"],
                             "USERNAME": ["613", "613"], "ITEMNAME": ["a", "b"]})

    @staticmethod
    def _modulo(nombre, marca):
        import types
        modulo = types.ModuleType(nombre)

        def analizar(df):
            df["SEXO"] = marca
            df["TIPO U"] = "P"
            return df
        modulo.analizar_itemname = analizar
        return modulo

    def _visitas(self, w, modulos):
        with patch.dict(sys.modules, modulos), \
                patch("pandas.read_sql_query", lambda *a, **k: self._tabla()):
            return w._obtener_dataframe_visitas(2026)

    def test_usa_el_del_main_ya_cargado_sin_importar_ada_nova(self):
        w = self.crear(configurar=_nube_completa)
        importados = []
        real_import = builtins.__import__

        def espia(nombre, *a, **k):
            if nombre == "ADA_Nova":
                importados.append(nombre)
            return real_import(nombre, *a, **k)
        with patch.object(builtins, "__import__", espia):
            df = self._visitas(w, {"__main__": self._modulo("__main__", "DE_MAIN")})
        self.assertEqual(list(df["SEXO"]), ["DE_MAIN", "DE_MAIN"])
        self.assertEqual(importados, [])

    def test_si_main_no_lo_tiene_usa_el_modulo_ada_nova_ya_cargado(self):
        w = self.crear(configurar=_nube_completa)
        df = self._visitas(w, {"ADA_Nova": self._modulo("ADA_Nova", "DE_ADA_NOVA")})
        self.assertEqual(list(df["SEXO"]), ["DE_ADA_NOVA", "DE_ADA_NOVA"])

    def test_main_tiene_prioridad_sobre_ada_nova(self):
        w = self.crear(configurar=_nube_completa)
        df = self._visitas(w, {"__main__": self._modulo("__main__", "MAIN"),
                               "ADA_Nova": self._modulo("ADA_Nova", "OTRO")})
        self.assertEqual(list(df["SEXO"]), ["MAIN", "MAIN"])

    def test_sin_ninguno_cargado_importa_ada_nova_como_antes(self):
        w = self.crear(configurar=_nube_completa)
        importados = []
        real_import = builtins.__import__
        falso = self._modulo("ADA_Nova", "IMPORTADO")

        def espia(nombre, globs=None, locs=None, fromlist=(), level=0):
            if nombre == "ADA_Nova":
                importados.append(nombre)
                return falso
            return real_import(nombre, globs, locs, fromlist, level)
        principal = sys.modules.get("__main__")
        sin_attr = principal is None or not hasattr(principal, "analizar_itemname")
        self.assertTrue(sin_attr)
        with patch.dict(sys.modules), patch.object(builtins, "__import__", espia):
            sys.modules.pop("ADA_Nova", None)
            with patch("pandas.read_sql_query", lambda *a, **k: self._tabla()):
                df = w._obtener_dataframe_visitas(2026)
        self.assertEqual(importados, ["ADA_Nova"])
        self.assertEqual(list(df["SEXO"]), ["IMPORTADO", "IMPORTADO"])


if __name__ == "__main__":
    unittest.main()
