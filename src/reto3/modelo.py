"""Capa de modelo: propensión individual a desembolsar (el QUIÉN).

Cada fila entra con un punto de partida = logit(tasa de su mes) (init_score). Así el modelo aprende
qué clientes son más propensos y no qué tan alto fue cada mes; el nivel se decide aparte (nivel.py).
El puntaje que devuelve es el logit SIN ese punto de partida.
"""
from __future__ import annotations

from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.special import logit


def desplazamiento_mensual(fechas: pd.Series, objetivo: pd.Series) -> np.ndarray:
    """logit de la tasa del mes de cada fila."""
    tasa = objetivo.groupby(fechas).transform('mean')
    return logit(tasa.to_numpy(dtype=float))


class ModeloPropension:
    def __init__(self, parametros: dict, rondas: int, semillas: tuple[int, ...]):
        self.parametros, self.rondas, self.semillas = dict(parametros), int(rondas), tuple(semillas)
        self.boosters: list[lgb.Booster] = []

    def ajustar(self, X: pd.DataFrame, y: pd.Series, fechas: pd.Series) -> 'ModeloPropension':
        off = desplazamiento_mensual(fechas, y)
        self.boosters = [lgb.train({**self.parametros, 'seed': s}, lgb.Dataset(X, y, init_score=off), self.rondas)
                         for s in self.semillas]
        return self

    def puntaje(self, X: pd.DataFrame) -> np.ndarray:
        """Logit de propensión (sin nivel del mes), promedio de las semillas."""
        if not self.boosters:
            raise RuntimeError('El modelo no está entrenado')
        return np.mean([b.predict(X, raw_score=True) for b in self.boosters], axis=0)

    def importancia(self) -> pd.Series:
        nombres = self.boosters[0].feature_name()
        imp = pd.Series(np.mean([b.feature_importance('gain') for b in self.boosters], axis=0), index=nombres)
        return (imp / imp.sum() * 100).sort_values(ascending=False).rename('importancia_pct')

    def contribuciones(self, X: pd.DataFrame) -> pd.DataFrame:
        """Aporte de cada variable al puntaje de cada cliente (SHAP de LightGBM), para explicar motivos."""
        c = np.mean([b.predict(X, pred_contrib=True) for b in self.boosters], axis=0)
        return pd.DataFrame(c[:, :-1], columns=self.boosters[0].feature_name(), index=X.index)

    # ---------------------------------------------------------- persistencia
    def guardar(self, carpeta: Path, nombre: str) -> list[str]:
        carpeta.mkdir(parents=True, exist_ok=True)
        archivos = []
        for s, b in zip(self.semillas, self.boosters):
            f = f'{nombre}_semilla{s}.txt'
            b.save_model(str(carpeta / f))
            archivos.append(f)
        return archivos

    @classmethod
    def cargar(cls, carpeta: Path, archivos: list[str], parametros: dict, rondas: int,
               semillas: tuple[int, ...]) -> 'ModeloPropension':
        m = cls(parametros, rondas, semillas)
        m.boosters = [lgb.Booster(model_file=str(carpeta / f)) for f in archivos]
        return m
