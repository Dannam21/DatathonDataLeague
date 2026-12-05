from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from reto3.config import cargar_config

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg():
    return cargar_config(RAIZ / 'configs/reto3.yaml')


@pytest.fixture
def datos_sinteticos(tmp_path, cfg):
    """Mini reto con 3 meses (uno con pico) y 4 lotes: corre en segundos."""
    rng = np.random.default_rng(7)
    filas = []
    for mes, nivel in [('2025-01-31', -1.5), ('2025-02-28', -0.6), ('2025-03-31', -1.4)]:
        n = 2000
        x = rng.normal(size=n)
        y = (rng.random(n) < 1 / (1 + np.exp(-(nivel + 1.2 * x)))).astype(int)
        filas.append(pd.DataFrame({'ID_REGISTRO': [f'C{i}' for i in range(n)], 'FECHA': mes, 'X1': x,
                                   'GENERO': rng.choice(['F', 'M', None], n), 'TARGET': y}))
    tr = pd.concat(filas, ignore_index=True)
    te = pd.DataFrame({'ID_REGISTRO': [f'T{i}' for i in range(800)], 'FECHA': '2025-04-30',
                       'X1': rng.normal(size=800), 'GENERO': rng.choice(['F', 'M'], 800)})
    mp = pd.DataFrame({'ID_REGISTRO': te.ID_REGISTRO, 'ID_LOTE': [f'L{i % 4 + 1:02d}' for i in range(800)]})
    pl = pd.DataFrame({'ID_LOTE': [f'L{i:02d}' for i in range(1, 5)], 'TOTAL_ESTIMADO': 0})
    for df, f in [(tr, 'entrenamiento.csv'), (te, 'prueba.csv'), (mp, 'mapa_lotes_reto3.csv'),
                  (pl, 'plantilla_envio_reto3.csv')]:
        df.to_csv(tmp_path / f, index=False)
    return tmp_path


@pytest.fixture
def cfg_sintetico(datos_sinteticos, tmp_path):
    c = cargar_config(RAIZ / 'configs/reto3.yaml', datos=str(datos_sinteticos),
                      artefactos=str(tmp_path / 'art'), resultados=str(tmp_path / 'res'),
                      corridas=str(tmp_path / 'corridas'))
    from dataclasses import replace
    return replace(c, modelo=replace(c.modelo, rondas=30))
