"""Capa de evaluación: métricas por lote y backtests (sin mirar el futuro)."""
from __future__ import annotations

import logging

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from . import nivel as nv
from .agregacion import calibrar
from .config import Config
from .datos import Preprocesador, tasas_mensuales
from .modelo import ModeloPropension, desplazamiento_mensual

log = logging.getLogger(__name__)


def error_lotes(y, p, n_lotes: int, repeticiones: int = 300, semilla: int = 0) -> tuple[float, float]:
    """Reparte en `n_lotes` lotes al azar `repeticiones` veces. Devuelve MAE medio por lote y sesgo medio."""
    rng = np.random.default_rng(semilla)
    y, p = np.asarray(y, float), np.asarray(p, float)
    mae, sesgo = [], []
    for _ in range(repeticiones):
        L = rng.permutation(np.arange(len(y)) % n_lotes)
        e = np.bincount(L, weights=p) - np.bincount(L, weights=y)
        mae.append(np.abs(e).mean()); sesgo.append(e.mean())
    return float(np.mean(mae)), float(np.mean(sesgo))


def piso_azar(p: np.ndarray, n_lotes: int) -> float:
    """Error por lote que queda aunque las probabilidades sean perfectas (varianza binomial)."""
    return float(np.sqrt((p * (1 - p)).sum() / n_lotes))


def lotes_son_aleatorios(prob: np.ndarray, lotes: np.ndarray, repeticiones: int = 300, semilla: int = 0) -> dict:
    """Compara la dispersión de la propensión media entre lotes reales vs lotes al azar."""
    rng = np.random.default_rng(semilla)
    d = pd.DataFrame({'p': prob, 'L': lotes})
    real = d.groupby('L').p.mean().std()
    azar = np.mean([d.assign(L=rng.permutation(lotes)).groupby('L').p.mean().std() for _ in range(repeticiones)])
    return {'dispersion_real': float(real), 'dispersion_azar': float(azar), 'cociente': float(real / azar)}


class Validador:
    """Backtests con meses del entrenamiento. Cada mes se predice con un modelo que no lo vio."""

    def __init__(self, cfg: Config, tr: pd.DataFrame, n_lotes: int = 20):
        self.cfg, self.tr, self.n = cfg, tr, n_lotes
        c = cfg.datos.columnas
        self.c = c
        self.pre = Preprocesador().ajustar(tr, cfg.datos)
        self.X = self.pre.transformar(tr)
        self.tasas = tasas_mensuales(tr, cfg.datos)
        self.meses = list(self.tasas.index)

    def _modelo(self, mascara, rondas=None, semillas=None) -> ModeloPropension:
        m = self.cfg.modelo
        return ModeloPropension(m.parametros, rondas or m.rondas, semillas or (m.semilla_composicion,)) \
            .ajustar(self.X[mascara], self.tr.loc[mascara, self.c.objetivo], self.tr.loc[mascara, self.c.fecha])

    def elegir_rondas(self) -> tuple[int, list[int]]:
        """Early stopping dejando cada mes fuera; se usa la mediana (con tope = rondas configuradas)."""
        e, mejores = self.cfg.evaluacion, []
        y, f = self.tr[self.c.objetivo], self.tr[self.c.fecha]
        for h in self.meses:
            a, b = (f != h).to_numpy(), (f == h).to_numpy()
            ds = lambda m: lgb.Dataset(self.X[m], y[m], init_score=desplazamiento_mensual(f[m], y[m]))
            bst = lgb.train({**self.cfg.modelo.parametros, 'seed': self.cfg.modelo.semilla_composicion}, ds(a),
                            e.max_rondas_busqueda, valid_sets=[ds(b)],
                            callbacks=[lgb.early_stopping(e.paciencia, verbose=False)])
            mejores.append(int(bst.best_iteration))
        return int(min(np.median(mejores), self.cfg.modelo.rondas)), mejores

    def backtest_modelo(self) -> pd.DataFrame:
        """A: ¿sabe el modelo QUIÉN? Cada mes con su tasa real; compara contra dar a todos la misma prob."""
        e, filas = self.cfg.evaluacion, []
        for h in self.meses:
            fuera = (self.tr[self.c.fecha] == h).to_numpy()
            s = self._modelo(~fuera).puntaje(self.X[fuera])
            y = self.tr.loc[fuera, self.c.objetivo].to_numpy(); real = y.mean(); p = calibrar(s, real)
            err = lambda q: error_lotes(y, q, self.n, e.repeticiones, e.semilla)[0]
            filas.append(dict(mes_corte=h, tasa_real=real, auc=roc_auc_score(y, s),
                              MAE_uniforme=err(np.full(len(y), real)), MAE_modelo=err(p),
                              MAE_corte_0_5=err((p > 0.5).astype(float)), piso_azar=piso_azar(p, self.n)))
        return pd.DataFrame(filas)

    def backtest_regla(self) -> pd.DataFrame:
        """B: ¿acierta la regla de nivel usando solo meses ANTERIORES?"""
        e, filas, f = self.cfg.evaluacion, [], self.tr[self.c.fecha]
        for i, h in enumerate(self.meses):
            previos = self.tasas.iloc[:i]
            previos = previos[nv.es_normal(self.tasas, self.cfg.umbral_atipico).iloc[:i]]
            if previos.empty:
                continue
            base = previos.index[-1]; tasa_base = float(self.tasas[base])
            aux = self._modelo(~f.isin([h, base]).to_numpy())
            nivel = nv.Nivel(str(base), tasa_base,
                             nv.propension_media(aux.puntaje(self.X[(f == base).to_numpy()]), tasa_base), None)
            fuera = (f == h).to_numpy()
            factor = nv.factor_composicion(aux.puntaje(self.X[fuera]), nivel)
            s = self._modelo(~fuera).puntaje(self.X[fuera]); y = self.tr.loc[fuera, self.c.objetivo].to_numpy()
            for regla, tasa in [('solo_ultimo_normal', tasa_base), ('regla_completa', nv.tasa_estimada(nivel, factor))]:
                mae, sesgo = error_lotes(y, calibrar(s, tasa), self.n, e.repeticiones, e.semilla)
                filas.append(dict(mes_corte=h, base=base, regla=regla, tasa_usada=tasa, tasa_real=y.mean(),
                                  error_pts=(tasa - y.mean()) * 100, MAE_lote=mae, sesgo_lote=sesgo))
        return pd.DataFrame(filas)
