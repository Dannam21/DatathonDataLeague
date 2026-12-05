"""Corridas: cada carga de datos hecha por la empresa, aislada en su propia carpeta.

corridas/<id>/                     id = AAAAMMDD-HHMMSS-xxxxxx
  datos/                           los archivos subidos, con los nombres que espera la configuración
  artefactos/                      el modelo usado (reentrenado, o copia del modelo vigente)
  resultados/                      envíos, escenarios, clientes, resumen.json, resultado.json
  informe/                         informe.html (un solo archivo) e informe.xlsx
  estado.json                      estado, paso, % de avance, errores, tiempos, huellas y totales
  validacion.json                  el reporte de la validación previa

Dos modos:
  solo_prediccion   prueba + mapa (+ plantilla): usa el modelo ya entrenado (se copia a la corrida)
  completo          además entrenamiento: valida, reentrena, corre los backtests y predice

Las corridas se procesan en un hilo, de a una (las demás esperan en cola). No hay lógica del método aquí:
se reutilizan pipeline.entrenar / validar / predecir con la misma configuración apuntando a la carpeta de la corrida.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import secrets
import shutil
import string
import tempfile
import threading
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import __version__, pipeline
from .artefactos import MANIFIESTO, Artefactos, huella_archivo
from .config import Config
from .datos import (EXTENSIONES, ErrorDatos, Hallazgo, Lectura, Preprocesador, ReporteValidacion, columnas_esperadas,
                    leer_tabla, perfil, plantilla_desde_mapa, revisar_entrenamiento, revisar_prediccion,
                    revisar_tipo_archivo)

log = logging.getLogger(__name__)

MODOS = {'solo_prediccion': 'Solo predecir con el modelo actual', 'completo': 'Reentrenar con mis datos'}
ROLES = ('prueba', 'mapa_lotes', 'plantilla', 'entrenamiento')
TOPE_BYTES = 500 * 1024 * 1024                                     # 500 MB por archivo
PASOS = {   # (clave, nombre para la pantalla, peso en el % de avance)
    'solo_prediccion': [('validando', 'Validando los datos', 5), ('prediciendo', 'Prediciendo', 45),
                        ('armando_informe', 'Armando el informe', 50)],
    'completo': [('validando', 'Validando los datos', 3), ('entrenando', 'Entrenando el modelo', 30),
                 ('validando_modelo', 'Validando el modelo', 37), ('prediciendo', 'Prediciendo', 10),
                 ('armando_informe', 'Armando el informe', 20)],
}
_ID = re.compile(r'^\d{8}-\d{6}-[a-z0-9]{6}$')
BASE = 'base'                     # pseudo-corrida: el modelo y los resultados vigentes (artefactos/ y resultados/)


class CorridaNoEncontrada(KeyError):
    pass


class CorridaOcupada(RuntimeError):
    pass


class ArchivoDemasiadoGrande(ValueError):
    pass


class ErrorValidacion(ValueError):
    """La validación previa encontró errores que impiden procesar."""

    def __init__(self, reporte: ReporteValidacion):
        super().__init__(reporte.resumen())
        self.reporte = reporte


@dataclass
class ArchivoSubido:
    """Un archivo recibido (ya en disco, en una ruta temporal) y el nombre con que lo subió la empresa."""
    rol: str
    nombre: str
    ruta: Path


def nuevo_id() -> str:
    return datetime.now().strftime('%Y%m%d-%H%M%S-') + ''.join(secrets.choice(string.ascii_lowercase + string.digits)
                                                               for _ in range(6))


def sanear_nombre(nombre: str | None) -> str:
    """Solo el nombre del archivo (sin carpetas) y sin caracteres raros."""
    base = Path((nombre or 'archivo').replace('\\', '/')).name
    base = re.sub(r'[^\w.\- ]', '_', base).strip(' .') or 'archivo'
    return base[:120]


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


def _escribir_json(ruta: Path, datos) -> None:
    tmp = ruta.with_suffix('.tmp')
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    tmp.replace(ruta)                                                    # escritura atómica


# ====================================================================== preparar y validar
def preparar_archivos(archivos: dict[str, ArchivoSubido], destino: Path, cfg: Config) -> tuple[dict, dict, list[Hallazgo]]:
    """Copia cada archivo a `destino` con el nombre que espera la configuración. Un CSV con coma y UTF-8 se copia
    tal cual (mismos bytes); uno con ';', Latin-1 o un XLSX se convierte a CSV estándar.
    Devuelve (tablas leídas, ficha de cada archivo, hallazgos de lectura)."""
    destino.mkdir(parents=True, exist_ok=True)
    tablas: dict[str, pd.DataFrame] = {}
    info: dict[str, dict] = {}
    hallazgos: list[Hallazgo] = []
    for rol, a in archivos.items():
        if rol not in ROLES:
            continue
        nombre = sanear_nombre(a.nombre)
        if Path(nombre).suffix.lower() not in EXTENSIONES:
            hallazgos.append(Hallazgo('error', rol, 'extension',
                                      f'El archivo «{nombre}» no es CSV ni Excel (.xlsx). Súbelo en uno de esos formatos.'))
            continue
        tam = a.ruta.stat().st_size
        if tam > TOPE_BYTES:
            hallazgos.append(Hallazgo('error', rol, 'tamano', f'El archivo «{nombre}» pesa más de 500 MB.'))
            continue
        # leer_tabla decide por la extensión: se le da la del nombre original
        tmp = a.ruta.with_name(a.ruta.name + Path(nombre).suffix.lower())
        a.ruta.rename(tmp); a.ruta = tmp
        try:
            lec: Lectura = leer_tabla(tmp)
        except (ErrorDatos, ValueError, UnicodeDecodeError, pd.errors.ParserError) as e:
            hallazgos.append(Hallazgo('error', rol, 'ilegible', f'No se pudo leer «{nombre}»: {e}'))
            continue
        df = lec.df
        f = cfg.datos.columnas.fecha
        if f in df.columns and pd.api.types.is_datetime64_any_dtype(df[f]):
            df[f] = df[f].dt.strftime('%Y-%m-%d')
        final = destino / cfg.datos.archivos[rol]
        if lec.es_canonica:
            shutil.copyfile(tmp, final)
        else:
            df.to_csv(final, index=False)
            hallazgos.append(Hallazgo('info', rol, 'convertido',
                                      f'«{nombre}» se leyó como {lec.formato.upper()}'
                                      + (f' con separador «{lec.separador}», codificación {lec.codificacion} y decimal «{lec.decimal}»'
                                         if lec.formato == 'csv' else '') + ' y se guardó como CSV estándar.'))
        tablas[rol] = df
        info[rol] = {'nombre': nombre, 'bytes': tam, 'huella': huella_archivo(final), 'lectura': lec}
    return tablas, info, hallazgos


def preprocesador_vigente(cfg: Config) -> Preprocesador | None:
    ruta = Path(cfg.salida.artefactos) / 'preprocesador.json'
    if not ruta.exists():
        return None
    return Preprocesador.desde_dict(json.loads(ruta.read_text(encoding='utf-8')))


def revisar(tablas: dict[str, pd.DataFrame], info: dict, hallazgos: list[Hallazgo], modo: str, cfg: Config) -> ReporteValidacion:
    """La validación previa completa: lectura + contrato de datos (datos.py) + lo propio del modo."""
    rep = ReporteValidacion(modo=modo, hallazgos=list(hallazgos))
    if modo not in MODOS:
        rep.hallazgos.append(Hallazgo('error', 'general', 'modo', f'Modo desconocido «{modo}». Usa: {", ".join(MODOS)}.'))
        return rep
    ilegibles = {h.archivo for h in hallazgos if h.nivel == 'error'}

    def tipo(rol: str, variables: list[str] | None = None) -> None:
        """Un archivo que no es del tipo esperado es un error en cualquier modo, y no sigue a las demás revisiones."""
        if rol in tablas and rol not in ilegibles:
            h = revisar_tipo_archivo(rol, tablas[rol], info[rol]['nombre'], cfg.datos, variables)
            if h:
                rep.hallazgos.append(h)
                ilegibles.add(rol)

    for rol in ('entrenamiento', 'mapa_lotes', 'plantilla'):
        tipo(rol)
    tr = tablas.get('entrenamiento') if 'entrenamiento' not in ilegibles else None
    pre, cortes_tr = None, None
    if modo == 'completo':
        if tr is None and 'entrenamiento' not in ilegibles:
            rep.hallazgos.append(Hallazgo('error', 'entrenamiento', 'falta_archivo',
                                          'Para reentrenar hace falta el archivo de entrenamiento (con la columna TARGET).'))
        elif tr is not None:
            h_tr = revisar_entrenamiento(tr, cfg.datos)
            rep.hallazgos += h_tr
            if not any(h.nivel == 'error' for h in h_tr):
                pre = Preprocesador().ajustar(tr, cfg.datos)
                cortes_tr = sorted(tr[cfg.datos.columnas.fecha].astype(str).unique())
    else:
        if tr is not None:
            rep.hallazgos.append(Hallazgo('advertencia', 'entrenamiento', 'no_se_usa',
                                          'Subiste entrenamiento, pero el modo «Solo predecir» no lo usa. '
                                          'Para reentrenar elige «Reentrenar con mis datos».'))
        pre = preprocesador_vigente(cfg)
        if pre is None:
            rep.hallazgos.append(Hallazgo('error', 'general', 'sin_modelo',
                                          'Todavía no hay un modelo entrenado. Elige «Reentrenar con mis datos» y sube el entrenamiento.'))
    tipo('prueba', pre.variables if pre else None)       # necesita saber qué variables usa el modelo
    faltan_lectura = {'prueba', 'mapa_lotes'} & ilegibles
    te = tablas.get('prueba') if 'prueba' not in faltan_lectura else None
    mp = tablas.get('mapa_lotes') if 'mapa_lotes' not in faltan_lectura else None
    if not faltan_lectura or te is not None or mp is not None:
        pl = tablas.get('plantilla') if 'plantilla' not in ilegibles else None
        h_pr = revisar_prediccion(te, mp, pl, cfg.datos, pre, cortes_tr)
        rep.hallazgos += [h for h in h_pr if h.archivo not in ilegibles]
    for rol, df in tablas.items():
        rep.archivos[rol] = perfil(df, info[rol]['lectura'], info[rol]['nombre'], cfg.datos,
                                   pre.variables if pre and rol in ('prueba', 'entrenamiento') else None)
        rep.archivos[rol]['huella'] = info[rol]['huella']
    return rep


# ====================================================================== gestor
class GestorCorridas:
    def __init__(self, cfg: Config, raiz: str | Path | None = None, buscar_rondas: bool = False, max_servicios: int = 3):
        self.cfg_base = cfg
        self.raiz = Path(raiz or cfg.salida.corridas)
        self.buscar_rondas = buscar_rondas            # el early stopping es un diagnóstico (no cambia el modelo): opcional
        self._cola: queue.Queue[str] = queue.Queue()
        self._lock = threading.RLock()
        self._hilo: threading.Thread | None = None
        self._servicios: OrderedDict = OrderedDict()
        self._max_servicios = max_servicios
        self._recuperar_interrumpidas()

    # ------------------------------------------------------------ rutas y configuración
    def carpeta(self, id: str) -> Path:
        if not _ID.match(id or ''):
            raise CorridaNoEncontrada(id)
        c = self.raiz / id
        if not (c / 'estado.json').exists():
            raise CorridaNoEncontrada(id)
        return c

    def cfg(self, id: str) -> Config:
        """La configuración de siempre, apuntando a las carpetas de la corrida."""
        if id == BASE:
            return self.cfg_base
        c = self.carpeta(id)
        cfg = self.cfg_base.con_carpetas(c / 'datos', c / 'artefactos', c / 'resultados')
        omitidos = self.estado(id).get('escenarios_omitidos') or []
        if omitidos:
            cfg = replace(cfg, escenarios={k: v for k, v in cfg.escenarios.items() if k not in omitidos})
        return cfg

    # ------------------------------------------------------------ validar y crear
    def validar(self, archivos: dict[str, ArchivoSubido], modo: str) -> ReporteValidacion:
        """Solo la validación previa: no guarda nada."""
        with tempfile.TemporaryDirectory(prefix='reto3-validar-') as tmp:
            tablas, info, h = preparar_archivos(archivos, Path(tmp), self.cfg_base)
            return revisar(tablas, info, h, modo, self.cfg_base)

    def crear(self, archivos: dict[str, ArchivoSubido], modo: str, procesar: bool = True) -> dict:
        """Guarda los archivos en una corrida nueva, valida y, si no hay errores, la pone en cola."""
        id = nuevo_id()
        carpeta = self.raiz / id
        for sub in ('datos', 'artefactos', 'resultados', 'informe'):
            (carpeta / sub).mkdir(parents=True, exist_ok=True)
        try:
            tablas, info, h = preparar_archivos(archivos, carpeta / 'datos', self.cfg_base)
            rep = revisar(tablas, info, h, modo, self.cfg_base)
        except Exception:
            shutil.rmtree(carpeta, ignore_errors=True)
            raise
        if not rep.ok:
            shutil.rmtree(carpeta, ignore_errors=True)
            raise ErrorValidacion(rep)
        if 'plantilla' not in tablas:
            ruta = carpeta / 'datos' / self.cfg_base.datos.archivos['plantilla']
            plantilla_desde_mapa(tablas['mapa_lotes'], self.cfg_base.datos).to_csv(ruta, index=False)
            info['plantilla'] = {'nombre': '(generada con los lotes del mapa)', 'bytes': ruta.stat().st_size,
                                 'huella': huella_archivo(ruta)}
        _escribir_json(carpeta / 'validacion.json', rep.a_dict())
        pasos = [{'clave': k, 'nombre': n, 'estado': 'pendiente', 'inicio': None, 'fin': None, 'segundos': None}
                 for k, n, _ in PASOS[modo]]
        estado = {
            'id': id, 'creada': _ahora(), 'modo': modo, 'modo_nombre': MODOS[modo], 'estado': 'en_cola',
            'paso': None, 'paso_nombre': 'En cola', 'avance': 0, 'pasos': pasos, 'errores': [],
            'advertencias': [h.mensaje for h in rep.hallazgos if h.nivel == 'advertencia'],
            'inicio': None, 'fin': None, 'segundos': None,
            'archivos': {r: {k: v for k, v in i.items() if k != 'lectura'} for r, i in info.items()},
            'huellas': {r: i['huella'] for r, i in info.items()},
            'filas': {r: int(len(df)) for r, df in tablas.items()},
            'version': __version__, 'huella_config': self.cfg_base.huella(),
            'escenario_oficial': self.cfg_base.escenario_oficial, 'tasa_oficial': None, 'total_oficial': None,
            'corte_prueba': (rep.archivos.get('prueba', {}).get('fechas') or [None])[-1],
        }
        _escribir_json(carpeta / 'estado.json', estado)
        log.info('Corrida %s creada (%s)', id, modo)
        if procesar:
            self._cola.put(id)
            self._asegurar_hilo()
        return estado

    # ------------------------------------------------------------ ejecución
    def _asegurar_hilo(self) -> None:
        with self._lock:
            if self._hilo is None or not self._hilo.is_alive():
                self._hilo = threading.Thread(target=self._trabajar, name='reto3-corridas', daemon=True)
                self._hilo.start()

    def _trabajar(self) -> None:
        while True:
            try:
                id = self._cola.get(timeout=5)
            except queue.Empty:
                return
            try:
                self.ejecutar(id)
            except Exception:                         # ejecutar ya registró el error en estado.json
                log.exception('Corrida %s falló', id)
            finally:
                self._cola.task_done()

    def esperar(self) -> None:
        """Bloquea hasta que la cola quede vacía (útil en pruebas y en la terminal)."""
        self._cola.join()

    def _actualizar(self, id: str, **cambios) -> dict:
        with self._lock:
            ruta = self.raiz / id / 'estado.json'
            e = json.loads(ruta.read_text(encoding='utf-8'))
            e.update(cambios)
            _escribir_json(ruta, e)
            return e

    def _paso(self, id: str, clave: str, estado: str) -> None:
        with self._lock:
            e = self.estado(id)
            pesos = {k: w for k, _, w in PASOS[e['modo']]}
            for p in e['pasos']:
                if p['clave'] == clave:
                    p['estado'] = estado
                    if estado == 'en_curso':
                        p['inicio'] = time.time()
                    else:
                        p['fin'] = time.time(); p['segundos'] = round(p['fin'] - (p['inicio'] or p['fin']), 1)
            hechos = sum(pesos[p['clave']] for p in e['pasos'] if p['estado'] == 'hecho')
            actual = next((p for p in e['pasos'] if p['estado'] == 'en_curso'), None)
            self._actualizar(id, pasos=e['pasos'], avance=round(100 * hechos / sum(pesos.values())),
                             paso=actual['clave'] if actual else None, paso_nombre=actual['nombre'] if actual else e['paso_nombre'])

    def ejecutar(self, id: str) -> dict:
        """Procesa una corrida de principio a fin (en el hilo de trabajo, o directamente desde la terminal)."""
        c = self.carpeta(id)
        e = self._actualizar(id, estado='procesando', inicio=time.time(), paso_nombre='Empezando')
        modo, t0 = e['modo'], time.time()
        cfg = self.cfg(id)
        try:
            self._paso(id, 'validando', 'en_curso')
            for rol, h in e['huellas'].items():          # los archivos no cambiaron desde que se validaron
                if huella_archivo(c / 'datos' / cfg.datos.archivos[rol]) != h:
                    raise ErrorDatos(f'El archivo {rol} cambió después de validarse')
            self._paso(id, 'validando', 'hecho')

            if modo == 'completo':
                self._paso(id, 'entrenando', 'en_curso')
                art = pipeline.entrenar(cfg)
                self._paso(id, 'entrenando', 'hecho')
            else:
                origen = Path(self.cfg_base.salida.artefactos)
                if not (origen / MANIFIESTO).exists():
                    raise ErrorDatos('No hay un modelo entrenado para predecir. Usa el modo «Reentrenar con mis datos».')
                shutil.copytree(origen, c / 'artefactos', dirs_exist_ok=True)
                art = Artefactos.cargar(c / 'artefactos')

            if art.nivel.pico_historico is None:          # sin mes atípico no existe el escenario «pico»
                omitidos = [n for n, esc in cfg.escenarios.items() if esc.tasa == 'pico_historico']
                cfg = replace(cfg, escenarios={k: v for k, v in cfg.escenarios.items() if k not in omitidos})
                adv = self.estado(id)['advertencias'] + [
                    f'No hay un mes atípico en el entrenamiento: se omite el escenario {", ".join(omitidos)}.']
                self._actualizar(id, escenarios_omitidos=omitidos, advertencias=adv)

            if modo == 'completo':
                self._paso(id, 'validando_modelo', 'en_curso')
                pipeline.validar(cfg, buscar_rondas=self.buscar_rondas)
                self._paso(id, 'validando_modelo', 'hecho')

            self._paso(id, 'prediciendo', 'en_curso')
            pred = pipeline.predecir(cfg, art=art)
            resumen = json.loads((c / 'resultados' / 'resumen.json').read_text(encoding='utf-8'))
            self._actualizar(id, tasa_oficial=resumen['tasa_oficial'], total_oficial=resumen['total_oficial'],
                             tasa_estimada=resumen['nivel']['tasa_estimada'], escenario_oficial=cfg.escenario_oficial)
            self._paso(id, 'prediciendo', 'hecho')

            self._paso(id, 'armando_informe', 'en_curso')
            from .servicio import Servicio
            sv = Servicio(cfg, art, pred)
            self._guardar_servicio(id, sv)
            self.generar_informe(id, sv)
            self._paso(id, 'armando_informe', 'hecho')
            return self._actualizar(id, estado='terminada', fin=time.time(), segundos=round(time.time() - t0, 1),
                                    paso=None, paso_nombre='Terminada', avance=100)
        except Exception as ex:
            legible = str(ex) if isinstance(ex, (ErrorDatos, ValueError, FileNotFoundError)) else \
                f'Error inesperado ({type(ex).__name__}): {ex}'
            (c / 'error.log').write_text(traceback.format_exc(), encoding='utf-8')
            e = self.estado(id)
            pasos = [{**p, 'estado': 'fallido'} if p['estado'] == 'en_curso' else p for p in e['pasos']]
            self._actualizar(id, estado='fallida', errores=e['errores'] + [legible], pasos=pasos, fin=time.time(),
                             segundos=round(time.time() - t0, 1), paso_nombre='Falló')
            raise

    def generar_informe(self, id: str, sv=None) -> dict[str, Path]:
        """resultado.json (lo que muestra el frontend), clientes con motivos, informe HTML y Excel."""
        from . import informe
        c = self.carpeta(id)
        sv = sv or self.servicio(id)
        estado = self.estado(id)
        validacion = json.loads((c / 'validacion.json').read_text(encoding='utf-8'))
        clientes = sv.clientes_detalle()
        clientes.to_csv(c / 'resultados' / 'clientes_con_motivos.csv', index=False)
        datos = informe.reunir(sv, estado, validacion, clientes)
        _escribir_json(c / 'resultados' / 'resultado.json', datos['resultado'])
        rutas = {'html': c / 'informe' / 'informe.html', 'xlsx': c / 'informe' / 'informe.xlsx'}
        rutas['html'].write_text(informe.html(datos), encoding='utf-8')
        informe.excel(datos, clientes, rutas['xlsx'])
        return rutas

    def informe_pdf(self, id: str, escenario: str | None = None, tasa: float | None = None, supuestos=None) -> tuple[bytes, str]:
        """PDF general de una corrida ('base' = el modelo vigente), con su reporte de calidad de datos."""
        from . import informe_pdf
        sv = self.servicio(id)
        estado = calidad = None
        if id != BASE:
            estado = self.estado(id)
            ruta = self.carpeta(id) / 'validacion.json'
            calidad = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else None
        d = informe_pdf.datos_general(sv, escenario, tasa, supuestos, corrida=id, estado=estado, calidad=calidad)
        return informe_pdf.pdf_general(d), informe_pdf.nombre_general(d)

    # ------------------------------------------------------------ consultas
    def estado(self, id: str) -> dict:
        return json.loads((self.carpeta(id) / 'estado.json').read_text(encoding='utf-8'))

    def listar(self) -> list[dict]:
        if not self.raiz.exists():
            return []
        out = []
        for c in sorted(self.raiz.iterdir(), reverse=True):
            if _ID.match(c.name) and (c / 'estado.json').exists():
                try:
                    e = json.loads((c / 'estado.json').read_text(encoding='utf-8'))
                except json.JSONDecodeError:
                    continue
                out.append({k: e.get(k) for k in ('id', 'creada', 'modo', 'modo_nombre', 'estado', 'avance', 'paso_nombre',
                                                  'total_oficial', 'tasa_oficial', 'escenario_oficial', 'corte_prueba',
                                                  'segundos', 'errores')})
        return out

    def ultima_terminada(self) -> str | None:
        return next((e['id'] for e in self.listar() if e['estado'] == 'terminada'), None)

    def activa(self) -> str:
        """La corrida a la que apuntan los endpoints de siempre: la última terminada o, si no hay, el modelo vigente."""
        return self.ultima_terminada() or BASE

    def _guardar_servicio(self, id: str, sv) -> None:
        with self._lock:
            self._servicios[id] = sv
            self._servicios.move_to_end(id)
            while len(self._servicios) > self._max_servicios + 1:          # +1: el modelo vigente
                viejo = next(k for k in self._servicios if k != BASE)
                self._servicios.pop(viejo)

    def servicio(self, id: str):
        """El Servicio (nivel, lotes, cobertura, prioridad...) de una corrida terminada, en memoria."""
        from .servicio import Servicio
        with self._lock:
            if id in self._servicios:
                self._servicios.move_to_end(id)
                return self._servicios[id]
        if id != BASE and self.estado(id)['estado'] != 'terminada':
            raise CorridaOcupada(f'La corrida {id} todavía no termina')
        sv = Servicio(self.cfg(id))
        self._guardar_servicio(id, sv)
        return sv

    def resultado(self, id: str) -> dict:
        """Todo lo que el frontend necesita de una corrida (misma forma que la instantánea, más segmentos y calidad)."""
        if id == BASE:
            from . import informe
            sv = self.servicio(BASE)
            if not hasattr(sv, '_resultado'):
                sv._resultado = informe.resultado_base(sv)
            return sv._resultado
        ruta = self.carpeta(id) / 'resultados' / 'resultado.json'
        if not ruta.exists():
            raise CorridaOcupada(f'La corrida {id} todavía no termina')
        return json.loads(ruta.read_text(encoding='utf-8'))

    def ruta_archivo(self, id: str, que: str) -> Path:
        c = self.carpeta(id)
        if self.estado(id)['estado'] != 'terminada':
            raise CorridaOcupada(f'La corrida {id} todavía no termina')
        return {'informe.html': c / 'informe' / 'informe.html', 'informe.xlsx': c / 'informe' / 'informe.xlsx',
                'clientes.csv': c / 'resultados' / 'clientes_con_motivos.csv'}[que]

    def eliminar(self, id: str) -> None:
        c = self.carpeta(id)
        if self.estado(id)['estado'] in ('en_cola', 'procesando'):
            raise CorridaOcupada('No se puede eliminar una corrida en cola o en proceso')
        with self._lock:
            self._servicios.pop(id, None)
        shutil.rmtree(c)

    def plantilla_vacia(self, archivo: str) -> str:
        """CSV vacío (solo encabezados) con las columnas que espera el modelo vigente."""
        if archivo not in ROLES:
            raise KeyError(archivo)
        pre = preprocesador_vigente(self.cfg_base)
        return ','.join(columnas_esperadas(archivo, self.cfg_base.datos, pre.variables if pre else None)) + '\n'

    def _recuperar_interrumpidas(self) -> None:
        """Si el servidor se apagó a mitad de una corrida, queda marcada como fallida (no se reintenta sola)."""
        for e in self.listar():
            if e['estado'] in ('en_cola', 'procesando'):
                self._actualizar(e['id'], estado='fallida', paso_nombre='Interrumpida',
                                 errores=(e.get('errores') or []) + ['Se interrumpió porque el servidor se reinició. Vuelve a subir los datos.'])
