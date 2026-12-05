"""Línea de comandos.

  reto3 entrenar                 ajusta y guarda artefactos (solo usa entrenamiento.csv)
  reto3 predecir [-e medio2]     envíos por escenario + detalle por cliente
  reto3 validar [--sin-rondas]   backtests A y B
  reto3 todo                     entrenar + predecir (+ validar con --validar)
  reto3 exportar                 instantánea JSON para el frontend sin servidor
  reto3 servir [--cors ...]      API REST para el dashboard (y la carga de datos desde el navegador)
  reto3 corrida --modo completo --prueba ... --mapa ... [--plantilla ...] [--entrenamiento ...]
                                 lo mismo que subir los archivos en el navegador, desde la terminal
  reto3 corridas                 historial de corridas
  reto3 informe [--corrida ID] [--formato pdf [--lote L07]]
                                 vuelve a generar el informe HTML y el Excel de una corrida (o el PDF general o de un lote)
Opciones comunes: --config, --datos, --artefactos, --resultados, --corridas
"""
from __future__ import annotations

import argparse
import logging
import sys

from .config import ErrorConfig, cargar_config
from .corridas import ErrorValidacion
from .datos import ErrorDatos


def _cfg(a):
    return cargar_config(a.config, datos=a.datos, artefactos=a.artefactos, resultados=a.resultados, corridas=a.corridas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='reto3', description='Reto 3: desembolsos por lote.')
    ap.add_argument('--config', default='configs/reto3.yaml')
    ap.add_argument('--datos', help='carpeta con los CSV (sobrescribe la config)')
    ap.add_argument('--artefactos', help='carpeta de artefactos')
    ap.add_argument('--resultados', help='carpeta de resultados')
    ap.add_argument('--corridas', help='carpeta de corridas (cargas desde el navegador)')
    ap.add_argument('-v', '--verboso', action='store_true')
    sub = ap.add_subparsers(dest='comando', required=True)
    sub.add_parser('entrenar')
    p = sub.add_parser('predecir'); p.add_argument('-e', '--escenario', action='append', help='repetible; por defecto todos')
    v = sub.add_parser('validar'); v.add_argument('--sin-rondas', action='store_true', help='omite el early stopping')
    t = sub.add_parser('todo'); t.add_argument('--validar', action='store_true')
    x = sub.add_parser('exportar', help='instantánea JSON para el frontend (modo sin servidor)')
    x.add_argument('--incluir-clientes', action='store_true', help='incluye hasta 5.000 clientes; solo para uso local autorizado')
    x.add_argument('--salida', default='frontend/src/datos/instantanea.json')
    s = sub.add_parser('servir'); s.add_argument('--host', default='127.0.0.1'); s.add_argument('--puerto', type=int, default=8000)
    s.add_argument('--cors', help='orígenes permitidos separados por coma (por defecto *, o la variable RETO3_CORS)')
    co = sub.add_parser('corrida', help='procesa una carga de datos como si se subiera desde el navegador')
    co.add_argument('--modo', choices=['solo_prediccion', 'completo'], required=True)
    co.add_argument('--prueba', required=True); co.add_argument('--mapa', required=True)
    co.add_argument('--plantilla'); co.add_argument('--entrenamiento')
    co.add_argument('--buscar-rondas', action='store_true', help='en modo completo, también el early stopping (diagnóstico)')
    sub.add_parser('corridas', help='historial de corridas')
    inf = sub.add_parser('informe', help='genera el informe HTML y el Excel de una corrida')
    inf.add_argument('--corrida', help='id de la corrida (por defecto, la última terminada)')
    inf.add_argument('--formato', choices=['html', 'pdf'], default='html', help='html = HTML + Excel (por defecto); pdf = informe para imprimir')
    inf.add_argument('--lote', help='con --formato pdf: el informe de ese lote (por ejemplo L07)')
    inf.add_argument('--escenario', help='con --formato pdf: escenario (por defecto, el oficial)')
    inf.add_argument('--tasa', type=float, help='con --formato pdf: una tasa fija, por ejemplo 0.21')
    a = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if a.verboso else logging.INFO,
                        format='%(asctime)s %(levelname)-7s %(name)s · %(message)s', datefmt='%H:%M:%S')
    logging.getLogger('lightgbm').setLevel(logging.WARNING)
    from . import pipeline
    try:
        cfg = _cfg(a)
        if a.comando == 'entrenar':
            pipeline.entrenar(cfg)
        elif a.comando == 'predecir':
            if a.escenario and (malos := set(a.escenario) - set(cfg.escenarios)):
                raise ErrorConfig(f'Escenarios desconocidos: {sorted(malos)}. Disponibles: {list(cfg.escenarios)}')
            pipeline.predecir(cfg, a.escenario)
        elif a.comando == 'validar':
            pipeline.validar(cfg, buscar_rondas=not a.sin_rondas)
        elif a.comando == 'todo':
            art = pipeline.entrenar(cfg)
            pipeline.predecir(cfg, art=art)
            if a.validar:
                pipeline.validar(cfg)
        elif a.comando == 'exportar':
            import json
            from pathlib import Path
            from .servicio import Servicio
            destino = Path(a.salida); destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(Servicio(cfg).instantanea(incluir_clientes=a.incluir_clientes), ensure_ascii=False, separators=(',', ':')))
            logging.getLogger('reto3').info('Instantánea escrita en %s (%.0f KB)', destino, destino.stat().st_size / 1024)
        elif a.comando == 'servir':
            import uvicorn
            from .api import crear_app
            cors = [o.strip() for o in a.cors.split(',')] if a.cors else None
            uvicorn.run(crear_app(cfg, cors=cors), host=a.host, port=a.puerto)
        elif a.comando in ('corrida', 'corridas', 'informe'):
            return _corridas(a, cfg)
    except ErrorValidacion as e:
        log = logging.getLogger('reto3')
        for h in e.reporte.hallazgos:
            if h.nivel != 'info':
                log.error('[%s] %s: %s', h.nivel, h.archivo, h.mensaje)
        log.error('%s', e)
        return 2
    except (ErrorConfig, ErrorDatos, FileNotFoundError, KeyError) as e:
        logging.getLogger('reto3').error('%s', e)
        return 2
    return 0


def _corridas(a, cfg) -> int:
    import shutil
    import tempfile
    from pathlib import Path
    from .corridas import ArchivoSubido, GestorCorridas
    log = logging.getLogger('reto3')
    g = GestorCorridas(cfg, buscar_rondas=getattr(a, 'buscar_rondas', False))
    if a.comando == 'corridas':
        for e in g.listar():
            total = f"{e['total_oficial']:,}".replace(',', '.') if e['total_oficial'] is not None else '—'
            print(f"{e['id']}  {e['estado']:<10} {e['modo']:<16} total {total:>7}  {e['creada']}")
        return 0
    if a.comando == 'informe':
        id = a.corrida or g.ultima_terminada()
        if not id:
            log.error('No hay corridas terminadas'); return 2
        if a.formato == 'pdf':
            destino = (g.raiz / id / 'informe') if id != 'base' else Path(cfg.salida.resultados)
            destino.mkdir(parents=True, exist_ok=True)
            if a.lote:
                from . import informe_pdf
                contenido, nombre, _ = informe_pdf.pdf_lote(g.servicio(id), a.lote, a.escenario, a.tasa, id)
            else:
                contenido, nombre = g.informe_pdf(id, a.escenario, a.tasa)
            (destino / nombre).write_bytes(contenido)
            log.info('Informe PDF: %s', (destino / nombre).resolve())
            return 0
        rutas = g.generar_informe(id)
        for k, r in rutas.items():
            log.info('Informe %s: %s', k.upper(), r.resolve())
        return 0
    rutas = {'prueba': a.prueba, 'mapa_lotes': a.mapa, 'plantilla': a.plantilla, 'entrenamiento': a.entrenamiento}
    with tempfile.TemporaryDirectory(prefix='reto3-cli-') as tmp:     # copia: la corrida nunca toca los originales
        archivos = {}
        for rol, r in rutas.items():
            if r:
                destino = Path(tmp) / rol
                shutil.copyfile(r, destino)
                archivos[rol] = ArchivoSubido(rol, Path(r).name, destino)
        estado = g.crear(archivos, a.modo, procesar=False)
    log.info('Corrida %s creada; procesando...', estado['id'])
    e = g.ejecutar(estado['id'])
    c = g.raiz / e['id']
    log.info('Corrida %s terminada en %.0f s · total oficial %s (%s, tasa %.2f %%)', e['id'], e['segundos'],
             f"{e['total_oficial']:,}".replace(',', '.'), e['escenario_oficial'], e['tasa_oficial'] * 100)
    log.info('Informe HTML: %s', (c / 'informe' / 'informe.html').resolve())
    log.info('Informe Excel: %s', (c / 'informe' / 'informe.xlsx').resolve())
    return 0


if __name__ == '__main__':
    sys.exit(main())
