"""Orquestación de casos de uso. Cada función es un paso que se puede ejecutar por separado:

  entrenar  -> lee SOLO entrenamiento, ajusta modelos y nivel, guarda artefactos
  predecir  -> carga artefactos, lee prueba + lotes, aplica escenarios, escribe envíos y detalle por cliente
  validar   -> backtests A y B con meses del entrenamiento
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import nivel as nv
from .agregacion import calibrar, conteos_por_lote, envio
from .artefactos import Artefactos, huella_archivo
from .config import Config
from .datos import Preprocesador, leer_entrenamiento, leer_prediccion, resumen, tasas_mensuales
from .evaluacion import Validador, lotes_son_aleatorios, piso_azar
from .modelo import ModeloPropension

log = logging.getLogger(__name__)


# ================================================================== entrenar
def entrenar(cfg: Config) -> Artefactos:
    t0 = time.time()
    c, m = cfg.datos.columnas, cfg.modelo
    tr = leer_entrenamiento(cfg.datos)
    log.info('Entrenamiento: %s filas, cortes:\n%s', f'{len(tr):,}', resumen(tr, cfg.datos).round(4))

    pre = Preprocesador().ajustar(tr, cfg.datos)
    X, y, f = pre.transformar(tr), tr[c.objetivo], tr[c.fecha]
    tasas = tasas_mensuales(tr, cfg.datos)

    log.info('Modelo de propensión: %d rondas x semillas %s', m.rondas, m.semillas)
    modelo = ModeloPropension(m.parametros, m.rondas, m.semillas).ajustar(X, y, f)

    base = nv.mes_base(tasas, cfg.umbral_atipico); tasa_base = float(tasas[base])
    sin = (f != base).to_numpy()
    log.info('Mes base = %s (tasa %.4f). Modelo auxiliar sin ese mes para el factor de composición', base, tasa_base)
    sin_base = ModeloPropension(m.parametros, m.rondas, (m.semilla_composicion,)).ajustar(X[sin], y[sin], f[sin])
    nivel = nv.Nivel(mes_base=str(base), tasa_base=tasa_base,
                     propension_base=nv.propension_media(sin_base.puntaje(X[~sin]), tasa_base),
                     pico_historico=nv.pico_historico(tasas, cfg.umbral_atipico))

    art = Artefactos(pre, modelo, sin_base, nivel, {str(k): float(v) for k, v in tasas.items()}, {})
    destino = art.guardar(Path(cfg.salida.artefactos), cfg, extra={
        'datos_entrenamiento': {'archivo': cfg.datos.archivos['entrenamiento'], 'filas': len(tr),
                                'huella': huella_archivo(cfg.datos.ruta('entrenamiento'))}})
    log.info('Artefactos guardados en %s (%.0f s)', destino.resolve(), time.time() - t0)
    return art


# ================================================================== predecir
@dataclass
class Prediccion:
    """Resultado en memoria: lo usan la CLI, la API y el dashboard."""
    ids: pd.Series
    puntaje: np.ndarray
    factor: float
    tasa_estimada: float
    nivel: nv.Nivel
    mapa: pd.DataFrame
    plantilla: pd.DataFrame
    cfg: Config
    X: pd.DataFrame | None = None            # variables del modelo (para explicar motivos)
    corte: str | None = None                 # fecha de corte de la prueba (el mes a predecir es el siguiente)
    lotes: dict[str, pd.DataFrame] = field(default_factory=dict)

    def tasa(self, escenario: str) -> float:
        return nv.tasa_escenario(self.cfg.escenarios[escenario], self.tasa_estimada, self.nivel)

    def probabilidades(self, tasa: float) -> np.ndarray:
        return calibrar(self.puntaje, tasa)

    def por_lote(self, tasa: float) -> pd.DataFrame:
        return conteos_por_lote(self.probabilidades(tasa), self.ids, self.mapa, self.plantilla, self.cfg.datos.columnas)


def puntuar(cfg: Config, art: Artefactos | None = None) -> Prediccion:
    art = art or Artefactos.cargar(Path(cfg.salida.artefactos))
    te, mp, pl = leer_prediccion(cfg.datos)
    X = art.preprocesador.transformar(te)
    factor = nv.factor_composicion(art.modelo_sin_base.puntaje(X), art.nivel)
    tasa = nv.tasa_estimada(art.nivel, factor)
    log.info('Prueba: %s clientes, %d lotes. Tasa base %.4f x composición %.4f = %.4f',
             f'{len(te):,}', len(pl), art.nivel.tasa_base, factor, tasa)
    return Prediccion(te[cfg.datos.columnas.id], art.modelo.puntaje(X), factor, tasa, art.nivel, mp, pl, cfg, X,
                      str(te[cfg.datos.columnas.fecha].max()) if cfg.datos.columnas.fecha in te.columns else None)


def predecir(cfg: Config, escenarios: list[str] | None = None, art: Artefactos | None = None) -> Prediccion:
    t0 = time.time()
    c, out = cfg.datos.columnas, Path(cfg.salida.resultados)
    out.mkdir(parents=True, exist_ok=True)
    pred = puntuar(cfg, art)
    escenarios = escenarios or list(cfg.escenarios)

    filas = []
    for nombre in escenarios:
        tasa = pred.tasa(nombre)
        tabla = pred.por_lote(tasa)
        pred.lotes[nombre] = tabla
        envio(tabla, c).to_csv(out / f'{cfg.salida.prefijo_envio}_{nombre}.csv', index=False)
        filas.append(dict(escenario=nombre, regla=cfg.escenarios[nombre].describir(), tasa=tasa,
                          total=int(tabla[c.salida].sum()), oficial=nombre == cfg.escenario_oficial))
    tabla_esc = pd.DataFrame(filas)
    tabla_esc.to_csv(out / 'escenarios.csv', index=False)

    # detalle por cliente con la tasa oficial (para el analista y el dashboard)
    tasa_of = pred.tasa(cfg.escenario_oficial)
    p = pred.probabilidades(tasa_of)
    cli = pd.DataFrame({c.id: pred.ids.to_numpy(), 'probabilidad': p}).merge(pred.mapa, on=c.id)
    cli['ranking'] = cli.probabilidad.rank(ascending=False, method='first').astype(int)
    cli['decil'] = pd.qcut(cli.ranking, 10, labels=range(1, 11)).astype(int)
    cli.sort_values('ranking').to_csv(out / 'clientes_priorizados.csv', index=False)

    aleat = lotes_son_aleatorios(p, cli[c.lote].to_numpy())
    resumen_json = {
        'escenario_oficial': cfg.escenario_oficial, 'tasa_oficial': tasa_of,
        'total_oficial': int(pred.lotes.get(cfg.escenario_oficial, pred.por_lote(tasa_of))[c.salida].sum()),
        'nivel': {**pred.nivel.a_dict(), 'factor_composicion': pred.factor, 'tasa_estimada': pred.tasa_estimada},
        'error_azar_por_lote': piso_azar(p, len(pred.plantilla)),
        'lotes_aleatorios': aleat,
        'escenarios': filas,
        'datos_prueba': {'filas': len(pred.ids), 'huella': huella_archivo(cfg.datos.ruta('prueba'))},
    }
    (out / 'resumen.json').write_text(json.dumps(resumen_json, ensure_ascii=False, indent=1, default=float))
    log.info('Escenarios:\n%s', tabla_esc.to_string(index=False))
    log.info('Resultados en %s (%.0f s)', out.resolve(), time.time() - t0)
    return pred


# ================================================================== validar
def validar(cfg: Config, buscar_rondas: bool = True) -> dict[str, pd.DataFrame]:
    out = Path(cfg.salida.resultados); out.mkdir(parents=True, exist_ok=True)
    tr = leer_entrenamiento(cfg.datos)
    n_lotes = len(pd.read_csv(cfg.datos.ruta('plantilla'))) if cfg.datos.ruta('plantilla').exists() else 20
    v = Validador(cfg, tr, n_lotes)
    res = {}
    if buscar_rondas:
        r, mejores = v.elegir_rondas()
        log.info('Early stopping por mes fuera: %s -> %d rondas (configurado: %d)', mejores, r, cfg.modelo.rondas)
        res['rondas'] = pd.DataFrame({'mes_fuera': v.meses, 'mejor_iteracion': mejores})
    res['backtest_modelo'] = v.backtest_modelo()
    log.info('BACKTEST A · el modelo con el nivel real:\n%s', res['backtest_modelo'].round(4).to_string(index=False))
    res['backtest_regla'] = v.backtest_regla()
    log.info('BACKTEST B · la regla de nivel con meses anteriores:\n%s', res['backtest_regla'].round(4).to_string(index=False))
    for k, df in res.items():
        df.to_csv(out / f'{k}.csv', index=False)
    return res
