"""Capa de agregación: de puntajes por cliente a conteos enteros por lote."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit

from .config import Columnas


def calibrar(puntaje: np.ndarray, tasa: float) -> np.ndarray:
    """Desplaza el logit para que la probabilidad media sea `tasa`. No cambia el orden de los clientes."""
    if not 0 < tasa < 1:
        raise ValueError(f'tasa fuera de rango: {tasa}')
    return expit(puntaje + brentq(lambda d: expit(puntaje + d).mean() - tasa, -10, 10))


def redondear_mayor_resto(esperado: pd.Series) -> pd.Series:
    """Enteros que conservan el total: piso + 1 a los de mayor parte decimal.
    El resto se redondea a 6 decimales para que el ruido numérico no decida empates;
    los empates se resuelven por el orden de los lotes (orden estable)."""
    piso = np.floor(esperado)
    k = int(round(esperado.sum() - piso.sum()))
    resto = (esperado - piso).round(6)
    piso[resto.sort_values(ascending=False, kind='mergesort').index[:k]] += 1
    return piso.astype(int)


def conteos_por_lote(prob: np.ndarray, ids: pd.Series, mapa: pd.DataFrame, plantilla: pd.DataFrame,
                     col: Columnas) -> pd.DataFrame:
    """Tabla por lote: clientes, esperado (suma de probabilidades) y TOTAL_ESTIMADO (entero),
    en el orden de la plantilla."""
    d = pd.DataFrame({col.id: ids.to_numpy(), 'p': prob}).merge(mapa, on=col.id, how='inner')
    if len(d) != len(ids):
        raise ValueError('Hay clientes sin lote asignado')
    lot = d.groupby(col.lote).p.agg(clientes='size', esperado='sum')
    lot[col.salida] = redondear_mayor_resto(lot.esperado)
    out = plantilla[[col.lote]].merge(lot.reset_index(), on=col.lote, how='left')
    if out[col.salida].isna().any():
        raise ValueError('La plantilla tiene lotes sin clientes')
    return out


def envio(tabla_lotes: pd.DataFrame, col: Columnas) -> pd.DataFrame:
    """Solo las dos columnas que pide Kaggle."""
    return tabla_lotes[[col.lote, col.salida]].astype({col.salida: int})
