"""API REST (FastAPI). Capa delgada: traduce HTTP a llamadas del Servicio y del GestorCorridas.

  /salud, /nivel, /lotes, ...            la corrida activa (la última terminada o, si no hay, el modelo vigente)
  /corridas/{id}/salud, /lotes, ...      lo mismo para una corrida concreta ('base' = el modelo vigente)
  /corridas (POST, GET), /corridas/validar, /corridas/{id} (GET, DELETE), informe.html/.xlsx, clientes.csv
  /corridas/{id}/envio.csv?escenario=    el envío (lo arma el Servicio: también acepta ?tasa=)
  /corridas/{id}/comparar?tasa_a=&tasa_b=  A contra B (también ?otra=<corrida>), y comparar.csv / comparar.xlsx
  /corridas/{id}/lotes/{lote}/informe.html|.xlsx|clientes.csv, /corridas/{id}/lotes/informes.zip
  /corridas/{id}/informe.pdf, /corridas/{id}/lotes/{lote}/informe.pdf, /corridas/{id}/lotes/informes_pdf.zip
                                         PDF para imprimir (?escenario= o ?tasa=, y supuestos de personal)
                                         informe de un lote para su supervisor (?escenario= o ?tasa=)
  /plantillas/{archivo}.csv              encabezados que se esperan en cada archivo

Al iniciar carga el Servicio de la corrida activa (puntúa una vez); cada consulta solo recalibra (milisegundos).
Documentación interactiva en /docs.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable

import pandas as pd
from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from . import __version__
from .agregacion import envio
from .config import Config
from .corridas import (BASE, ROLES, TOPE_BYTES, ArchivoDemasiadoGrande, ArchivoSubido, CorridaNoEncontrada, CorridaOcupada,
                       ErrorValidacion, GestorCorridas)
from . import informe, informe_pdf
from .config import ConfigPersonal, ErrorConfig
from .servicio import EscenarioDesconocido, LoteDesconocido, Servicio, SUPUESTOS_CAMPANA

Tasa = Query(None, gt=0, lt=1, description='tasa del mes, por ejemplo 0.20')


def PctAsesor():                          # una instancia por parámetro (FastAPI les fija el nombre)
    return Query(None, gt=0, le=1, description='parte de los desembolsos que pasa por un asesor, por ejemplo 0.70')


def Minutos():
    return Query(None, gt=0, le=600, description='minutos de asesor por desembolso')


def Horas():
    return Query(None, gt=0, le=24, description='horas productivas por asesor y día')


def DiasPersonal():
    return Query(None, ge=1, le=31, description='días hábiles del mes')


def _supuestos(base: ConfigPersonal, pct_asesor, minutos, horas, dias) -> ConfigPersonal:
    try:
        return base.con(pct_asesor=pct_asesor, minutos=minutos, horas=horas, dias=dias)
    except ErrorConfig as e:
        raise HTTPException(422, str(e))


def _descarga(contenido: str | bytes, tipo: str, nombre: str) -> Response:
    return Response(contenido, media_type=tipo, headers={'Content-Disposition': f'attachment; filename="{nombre}"'})


XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _rutas_servicio(obtener: Callable[..., Servicio], id_de: Callable[..., str | None],
                    otro_de: Callable[[str], Servicio]) -> APIRouter:
    """Las consultas del Servicio. Se montan dos veces: para la corrida activa y bajo /corridas/{id}."""
    r = APIRouter()

    def manejar(sv: Servicio, f, *a, **k):
        try:
            return f(*a, **k)
        except EscenarioDesconocido:
            raise HTTPException(404, f'Escenario desconocido. Disponibles: {list(sv.cfg.escenarios)}')
        except LoteDesconocido as e:
            raise HTTPException(404, e.args[0])

    # ---- A contra B: dos tasas, o esta corrida contra otra a la misma tasa
    def TasaAB(d: str):
        return Query(..., gt=0, lt=1, description=d)

    def _comparar(sv: Servicio, tasa_a: float, tasa_b: float, asesores: int, llamadas: int, dias: int, otra: str | None) -> dict:
        return sv.comparar(tasa_a, tasa_b if otra is None else tasa_a, asesores, llamadas, dias,
                           otro=otro_de(otra) if otra else None)

    def Asesores():                       # una instancia por parámetro (FastAPI les fija el nombre)
        return Query(40, ge=1, le=5000, description='asesores (panel «A quién llamar»)')

    def Llamadas():
        return Query(30, ge=1, le=1000, description='llamadas por día y asesor')

    def Dias():
        return Query(20, ge=1, le=31, description='días hábiles')

    @r.get('/comparar')
    def comparar(tasa_a: float = TasaAB('tasa A, por ejemplo 0.1983'), tasa_b: float = TasaAB('tasa B (se ignora con otra=)'),
                 asesores: int = Asesores(), llamadas: int = Llamadas(), dias: int = Dias(),
                 otra: str | None = Query(None, description='otra corrida: compara esta (A) contra esa (B) a la tasa A'),
                 sv: Servicio = Depends(obtener)):
        return _comparar(sv, tasa_a, tasa_b, asesores, llamadas, dias, otra)

    @r.get('/comparar.csv')
    def comparar_csv(tasa_a: float = TasaAB('tasa A'), tasa_b: float = TasaAB('tasa B'), asesores: int = Asesores(), llamadas: int = Llamadas(),
                     dias: int = Dias(), otra: str | None = None, sv: Servicio = Depends(obtener), corrida: str | None = Depends(id_de)):
        c = _comparar(sv, tasa_a, tasa_b, asesores, llamadas, dias, otra)
        return _descarga(informe.comparacion_csv(c), 'text/csv; charset=utf-8', informe.nombre_comparacion(c, corrida, 'csv', otra))

    @r.get('/comparar.xlsx')
    def comparar_xlsx(tasa_a: float = TasaAB('tasa A'), tasa_b: float = TasaAB('tasa B'), asesores: int = Asesores(), llamadas: int = Llamadas(),
                      dias: int = Dias(), otra: str | None = None, sv: Servicio = Depends(obtener), corrida: str | None = Depends(id_de)):
        c = _comparar(sv, tasa_a, tasa_b, asesores, llamadas, dias, otra)
        ea, eb = (f'A · {corrida or "vigente"}', f'B · {otra}') if otra else (f'A · {informe.pct(c["a"]["tasa"])}', f'B · {informe.pct(c["b"]["tasa"])}')
        return _descarga(informe.comparacion_excel(c, ea, eb), XLSX, informe.nombre_comparacion(c, corrida, 'xlsx', otra))

    # ---- PDF por lote (para el supervisor) y todos en un zip
    @r.get('/lotes/informes_pdf.zip')
    def informes_pdf_zip(escenario: str | None = None, tasa: float | None = Tasa, pct_asesor: float | None = PctAsesor(),
                         minutos: float | None = Minutos(), horas: float | None = Horas(), dias: int | None = DiasPersonal(),
                         sv: Servicio = Depends(obtener), corrida: str | None = Depends(id_de)):
        sup = _supuestos(sv.cfg.personal, pct_asesor, minutos, horas, dias)
        contenido, nombre = manejar(sv, informe_pdf.zip_lotes_pdf, sv, escenario, tasa, corrida, sup)
        return _descarga(contenido, 'application/zip', nombre)

    @r.get('/lotes/{lote}/informe.pdf')
    def informe_lote_pdf(lote: str, escenario: str | None = None, tasa: float | None = Tasa, pct_asesor: float | None = PctAsesor(),
                         minutos: float | None = Minutos(), horas: float | None = Horas(), dias: int | None = DiasPersonal(),
                         filas_cola: int | None = Query(None, ge=1, description='solo las primeras N filas de la cola (por defecto, completa)'),
                         sv: Servicio = Depends(obtener), corrida: str | None = Depends(id_de)):
        sup = _supuestos(sv.cfg.personal, pct_asesor, minutos, horas, dias)
        contenido, nombre, _ = manejar(sv, informe_pdf.pdf_lote, sv, lote, escenario, tasa, corrida, sup, filas_cola)
        return _descarga(contenido, 'application/pdf', nombre)

    # ---- informe de un lote, a la tasa o el escenario que mira el analista
    @r.get('/lotes/informes.zip')
    def informes_zip(escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener),
                     corrida: str | None = Depends(id_de)):
        contenido, nombre = manejar(sv, informe.zip_lotes, sv, escenario, tasa, corrida)
        return _descarga(contenido, 'application/zip', nombre)

    @r.get('/lotes/{lote}/informe.html')
    def informe_lote_html(lote: str, escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener),
                          corrida: str | None = Depends(id_de)):
        inf = manejar(sv, sv.informe_lote, lote, escenario, tasa, corrida)
        return _descarga(inf.html(), 'text/html; charset=utf-8', inf.nombre('html'))

    @r.get('/lotes/{lote}/informe.xlsx')
    def informe_lote_xlsx(lote: str, escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener),
                          corrida: str | None = Depends(id_de)):
        inf = manejar(sv, sv.informe_lote, lote, escenario, tasa, corrida)
        return _descarga(inf.excel(), XLSX, inf.nombre('xlsx'))

    @r.get('/lotes/{lote}/clientes.csv')
    def clientes_lote(lote: str, escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener),
                      corrida: str | None = Depends(id_de)):
        inf = manejar(sv, sv.informe_lote, lote, escenario, tasa, corrida)
        return _descarga(inf.csv(), 'text/csv; charset=utf-8', inf.nombre('csv'))

    @r.get('/nivel')
    def nivel(sv: Servicio = Depends(obtener)):
        return sv.nivel()

    @r.get('/escenarios')
    def escenarios(sv: Servicio = Depends(obtener)):
        return sv.escenarios()

    @r.get('/lotes')
    def lotes(escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener)):
        return manejar(sv, sv.lotes, escenario, tasa)

    @r.get('/cobertura')
    def cobertura(escenario: str | None = None, tasa: float | None = Tasa, contactos: int | None = Query(None, ge=0), sv: Servicio = Depends(obtener)):
        return manejar(sv, sv.cobertura, escenario, tasa, contactos=contactos)

    @r.get('/clientes/prioridad')
    def prioridad(top: int = Query(50, ge=1, le=5000), lote: str | None = None, escenario: str | None = None,
                  tasa: float | None = Tasa,
                  sv: Servicio = Depends(obtener)):
        return manejar(sv, sv.prioridad, top, lote, escenario, tasa)

    @r.get('/clientes/prioridad.{formato}')
    def exportar_prioridad(formato: str, top: int = Query(50, ge=1, le=5000), tasa: float | None = Tasa,
                           sv: Servicio = Depends(obtener)):
        if formato not in ('csv', 'xlsx'):
            raise HTTPException(404, 'Formato no disponible')
        clientes = sv.prioridad(top, tasa=tasa)['clientes']
        filas = [[c['id'], c['probabilidad'], c['lote'], c['edad'], c['ingreso'],
                  '; '.join(f"{m['etiqueta']}: {m['valor']}" for m in c['motivos'])] for c in clientes]
        tabla = pd.DataFrame(filas, columns=['Cliente', 'Probabilidad', 'Lote', 'Edad', 'Ingreso (S/)', 'Motivos'])
        if formato == 'csv':
            # Avoid spreadsheet formula execution on untrusted text.
            for col in ('Cliente', 'Lote', 'Motivos'):
                tabla[col] = tabla[col].map(lambda v: "'" + v if v.lstrip().startswith(('=', '+', '-', '@')) else v)
            return _descarga(tabla.to_csv(index=False).encode('utf-8-sig'), 'text/csv', 'prioridad.csv')
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            tabla.to_excel(writer, index=False, sheet_name='Prioridad')
            for fila in writer.sheets['Prioridad'].iter_rows():
                for celda in fila:
                    if celda.data_type == 'f':
                        celda.data_type = 's'
        return _descarga(buf.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'prioridad.xlsx')

    @r.get('/segmentos')
    def segmentos(escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener)):
        return manejar(sv, sv.segmentos, escenario, tasa)

    @r.get('/variables')
    def variables(n: int = Query(12, ge=1, le=60), sv: Servicio = Depends(obtener)):
        return sv.variables(n)

    @r.get('/validacion')
    def validacion(sv: Servicio = Depends(obtener)):
        return sv.validacion()

    @r.get('/envio.csv', response_class=PlainTextResponse)
    def envio_csv(escenario: str | None = None, tasa: float | None = Tasa, sv: Servicio = Depends(obtener)):
        nombre, t = manejar(sv, sv.tasa, escenario, tasa)
        buf = io.StringIO(); envio(sv.pred.por_lote(t), sv.cfg.datos.columnas).to_csv(buf, index=False)
        archivo = f'{sv.cfg.salida.prefijo_envio}_{nombre if tasa is None else f"tasa_{t:.4f}"}.csv'
        return PlainTextResponse(buf.getvalue(), media_type='text/csv',
                                 headers={'Content-Disposition': f'attachment; filename="{archivo}"'})

    return r


def crear_app(cfg: Config, servicio: Servicio | None = None, gestor: GestorCorridas | None = None,
              cors: list[str] | None = None) -> FastAPI:
    app = FastAPI(title='Reto 3 · Tamaño de la oportunidad', version=__version__)
    origenes = cors or [o.strip() for o in os.environ.get('RETO3_CORS', '*').split(',') if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origenes, allow_methods=['GET', 'POST', 'DELETE'], allow_headers=['*'],
                       expose_headers=['Content-Disposition'])
    g = gestor or GestorCorridas(cfg)
    if servicio is not None:
        g._guardar_servicio(BASE, servicio)

    def sv_de(id: str) -> Servicio:
        try:
            return g.servicio(id)
        except CorridaNoEncontrada:
            raise HTTPException(404, f'No existe la corrida {id}')
        except CorridaOcupada as e:
            raise HTTPException(409, str(e))
        except FileNotFoundError as e:
            raise HTTPException(503, f'{e}. Sube datos en modo «Reentrenar con mis datos» o ejecuta: reto3 entrenar')

    def sv_activo() -> Servicio:
        return sv_de(g.activa())

    def sv_corrida(id: str) -> Servicio:
        return sv_de(id)

    try:                                   # como antes: el Servicio de la corrida activa queda listo al arrancar
        g.servicio(g.activa())
    except (FileNotFoundError, CorridaOcupada, CorridaNoEncontrada):
        pass

    # ------------------------------------------------------------ salud
    @app.get('/salud')
    def salud():
        try:
            s = sv_activo().salud()
        except HTTPException as e:
            s = {'estado': 'sin_modelo', 'version': __version__, 'detalle': e.detail, 'clientes': 0, 'lotes': 0}
        return {**s, 'corrida_activa': g.activa(), 'corridas': True}

    app.include_router(_rutas_servicio(sv_activo, lambda: g.activa(), sv_de))

    # ------------------------------------------------------------ carga
    async def recibir(subidos: dict[str, UploadFile | None], carpeta: Path) -> dict[str, ArchivoSubido]:
        """Copia cada archivo a disco por partes, con tope de tamaño. El nombre original solo se guarda saneado."""
        out = {}
        for rol, up in subidos.items():
            if up is None or not up.filename:
                continue
            destino, leidos = carpeta / rol, 0
            with open(destino, 'wb') as f:
                while bloque := await up.read(1 << 20):
                    leidos += len(bloque)
                    if leidos > TOPE_BYTES:
                        raise ArchivoDemasiadoGrande(f'El archivo «{up.filename}» supera el tope de 500 MB.')
                    f.write(bloque)
            out[rol] = ArchivoSubido(rol, up.filename, destino)
        return out

    def _archivos(prueba, mapa_lotes, plantilla, entrenamiento):
        return {'prueba': prueba, 'mapa_lotes': mapa_lotes, 'plantilla': plantilla, 'entrenamiento': entrenamiento}

    def Archivo():                        # una instancia por parámetro: FastAPI les fija el nombre del campo
        return File(None, description='CSV (coma o punto y coma) o XLSX')

    @app.post('/corridas/validar')
    async def validar(modo: str = Form('solo_prediccion'), prueba: UploadFile | None = Archivo(),
                      mapa_lotes: UploadFile | None = Archivo(), plantilla: UploadFile | None = Archivo(),
                      entrenamiento: UploadFile | None = Archivo()):
        tmp = Path(tempfile.mkdtemp(prefix='reto3-subida-'))
        try:
            archivos = await recibir(_archivos(prueba, mapa_lotes, plantilla, entrenamiento), tmp)
            return (await run_in_threadpool(g.validar, archivos, modo)).a_dict()
        except ArchivoDemasiadoGrande as e:
            raise HTTPException(413, str(e))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post('/corridas', status_code=202)
    async def crear(modo: str = Form(...), prueba: UploadFile | None = Archivo(), mapa_lotes: UploadFile | None = Archivo(),
                    plantilla: UploadFile | None = Archivo(), entrenamiento: UploadFile | None = Archivo()):
        tmp = Path(tempfile.mkdtemp(prefix='reto3-subida-'))
        try:
            archivos = await recibir(_archivos(prueba, mapa_lotes, plantilla, entrenamiento), tmp)
            estado = await run_in_threadpool(g.crear, archivos, modo)
            return {'id': estado['id'], 'estado': estado}
        except ArchivoDemasiadoGrande as e:
            raise HTTPException(413, str(e))
        except ErrorValidacion as e:
            return JSONResponse(status_code=422, content={'detail': str(e), 'reporte': e.reporte.a_dict()})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------ consultas de corridas
    @app.get('/corridas')
    def listar():
        return {'activa': g.activa(), 'corridas': g.listar()}

    def _estado(id: str) -> dict:
        try:
            return g.estado(id)
        except CorridaNoEncontrada:
            raise HTTPException(404, f'No existe la corrida {id}')

    @app.get('/corridas/{id}')
    def estado(id: str):
        if id == BASE:
            return {'id': BASE, 'estado': 'terminada', 'modo': 'base', 'avance': 100}
        return _estado(id)

    @app.get('/corridas/{id}/resultado')
    def resultado(id: str):
        try:
            return g.resultado(id)
        except CorridaNoEncontrada:
            raise HTTPException(404, f'No existe la corrida {id}')
        except CorridaOcupada as e:
            raise HTTPException(409, str(e))
        except FileNotFoundError as e:
            raise HTTPException(503, str(e))

    @app.get('/corridas/{id}/salud')
    def salud_corrida(sv: Servicio = Depends(sv_corrida)):
        return sv.salud()

    app.include_router(_rutas_servicio(sv_corrida, lambda id: id, sv_de), prefix='/corridas/{id}')

    def _archivo(id: str, que: str, tipo: str, nombre: str):
        _estado(id)
        try:
            ruta = g.ruta_archivo(id, que)
        except CorridaOcupada as e:
            raise HTTPException(409, str(e))
        if not ruta.exists():
            raise HTTPException(404, 'El archivo todavía no existe')
        return FileResponse(ruta, media_type=tipo, filename=nombre)

    @app.get('/corridas/{id}/informe.html')
    def informe_html(id: str, descargar: bool = False):
        r = _archivo(id, 'informe.html', 'text/html; charset=utf-8', f'informe_{id}.html')
        if not descargar:
            r.headers['Content-Disposition'] = f'inline; filename="informe_{id}.html"'
        return r

    @app.get('/corridas/{id}/informe.pdf')
    def informe_pdf_general(id: str, escenario: str | None = None, tasa: float | None = Tasa, pct_asesor: float | None = PctAsesor(),
                            minutos: float | None = Minutos(), horas: float | None = Horas(), dias: int | None = DiasPersonal()):
        sv = sv_de(id)
        sup = _supuestos(sv.cfg.personal, pct_asesor, minutos, horas, dias)
        try:
            contenido, nombre = g.informe_pdf(id, escenario, tasa, sup)
        except EscenarioDesconocido:
            raise HTTPException(404, f'Escenario desconocido. Disponibles: {list(sv.cfg.escenarios)}')
        return _descarga(contenido, 'application/pdf', nombre)

    @app.get('/corridas/{id}/personal')
    def personal_corrida(id: str, pct_asesor: float | None = PctAsesor(), minutos: float | None = Minutos(),
                         horas: float | None = Horas(), dias: int | None = DiasPersonal()):
        return sv_de(id).personal(_supuestos(SUPUESTOS_CAMPANA, pct_asesor, minutos, horas, dias))

    @app.get('/personal')
    def personal():
        """Supuestos de personal por defecto (configs/reto3.yaml): los muestra la pantalla para el PDF."""
        return cfg.personal.a_dict()

    @app.get('/corridas/{id}/informe.xlsx')
    def informe_xlsx(id: str):
        return _archivo(id, 'informe.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'informe_{id}.xlsx')

    @app.get('/corridas/{id}/clientes.csv')
    def clientes_corrida(id: str):
        return _archivo(id, 'clientes.csv', 'text/csv', f'clientes_{id}.csv')

    @app.delete('/corridas/{id}')
    def eliminar(id: str):
        try:
            g.eliminar(id)
        except CorridaNoEncontrada:
            raise HTTPException(404, f'No existe la corrida {id}')
        except CorridaOcupada as e:
            raise HTTPException(409, str(e))
        return {'eliminada': id}

    @app.get('/plantillas/{archivo}.csv', response_class=PlainTextResponse)
    def plantilla(archivo: str):
        if archivo not in ROLES:
            raise HTTPException(404, f'Plantillas disponibles: {", ".join(ROLES)}')
        return _descarga(g.plantilla_vacia(archivo), 'text/csv', f'{archivo}.csv')

    app.state.gestor = g
    return app
