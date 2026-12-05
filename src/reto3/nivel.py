"""Capa de nivel: cuántos desembolsarán en total (el CUÁNTO).

Regla: tasa del último mes normal x factor de composición.
  - Mes normal: tasa < umbral x mediana de las tasas (excluye picos como julio, 28.4%).
  - Factor de composición: propensión media de los clientes a predecir / la del mes base,
    medida con un modelo que NO vio el mes base (para no favorecerlo).
Los escenarios mueven esa tasa (ajuste en puntos o tasa fija).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from .config import Escenario


@dataclass(frozen=True)
class Nivel:
    mes_base: str
    tasa_base: float
    propension_base: float      # media de expit(puntaje_sin_base + logit(tasa_base)) en el mes base
    pico_historico: float | None

    def a_dict(self) -> dict:
        return asdict(self)


def es_normal(tasas: pd.Series, umbral: float) -> pd.Series:
    return tasas < umbral * tasas.median()


def mes_base(tasas: pd.Series, umbral: float) -> str:
    normales = tasas[es_normal(tasas, umbral)]
    return str((normales if len(normales) else tasas).index[-1])


def pico_historico(tasas: pd.Series, umbral: float) -> float | None:
    atipicos = tasas[~es_normal(tasas, umbral)]
    return float(atipicos.max()) if len(atipicos) else None


def propension_media(puntaje_sin_base: np.ndarray, tasa_base: float) -> float:
    return float(expit(puntaje_sin_base + logit(tasa_base)).mean())


def factor_composicion(puntaje_objetivo: np.ndarray, nivel: Nivel) -> float:
    """> 1 si los clientes a predecir son, en promedio, más propensos que los del mes base."""
    return propension_media(puntaje_objetivo, nivel.tasa_base) / nivel.propension_base


def tasa_estimada(nivel: Nivel, factor: float) -> float:
    return nivel.tasa_base * factor


def tasa_escenario(escenario: Escenario, estimada: float, nivel: Nivel) -> float:
    if escenario.tasa == 'pico_historico':
        if nivel.pico_historico is None:
            raise ValueError('No hay mes atípico en el entrenamiento para el escenario pico')
        return nivel.pico_historico
    if escenario.tasa is not None:
        return float(escenario.tasa)
    return estimada + escenario.ajuste_pts / 100
