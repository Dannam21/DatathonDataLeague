"""Pruebas de punta a punta: con datos sintéticos (rápidas) y con los datos del reto (lentas)."""
import shutil
from pathlib import Path

import pandas as pd
import pytest

from reto3 import pipeline
from reto3.config import cargar_config

RAIZ = Path(__file__).resolve().parents[1]


def test_flujo_completo_sintetico(cfg_sintetico):
    pipeline.entrenar(cfg_sintetico)
    pred = pipeline.predecir(cfg_sintetico)
    res = Path(cfg_sintetico.salida.resultados)
    esc = pd.read_csv(res / 'escenarios.csv').set_index('escenario')
    assert esc.loc['bajo', 'total'] <= esc.loc['principal', 'total'] <= esc.loc['alto', 'total']
    sub = pd.read_csv(res / 'submission_reto3_medio2.csv')
    assert list(sub.columns) == ['ID_LOTE', 'TOTAL_ESTIMADO'] and len(sub) == 4
    assert sub.TOTAL_ESTIMADO.sum() == esc.loc['medio2', 'total']
    assert pred.nivel.mes_base == '2025-03-31' and pred.nivel.pico_historico is not None


def test_api_sintetica(cfg_sintetico):
    from fastapi.testclient import TestClient
    from reto3.api import crear_app
    pipeline.entrenar(cfg_sintetico)
    cli = TestClient(crear_app(cfg_sintetico))
    assert cli.get('/salud').json()['estado'] == 'ok'
    assert len(cli.get('/escenarios').json()) == 6
    assert len(cli.get('/cobertura').json()['curva']) > 10
    assert cli.get('/clientes/prioridad', params={'top': 3}).json()['clientes'][0]['motivos'] is not None
    assert cli.get('/lotes', params={'tasa': 0.3}).json()['total'] == 240
    assert cli.get('/lotes', params={'escenario': 'nada'}).status_code == 404
    assert cli.get('/envio.csv').text.startswith('ID_LOTE,TOTAL_ESTIMADO')
    assert len(cli.get('/clientes/prioridad', params={'top': 5}).json()['clientes']) == 5


@pytest.mark.lento
@pytest.mark.skipif(not (RAIZ / 'data/entrenamiento.csv').exists(), reason='faltan los datos del reto en ./data')
def test_reproduce_los_envios_de_kaggle(tmp_path):
    """Regresión: los 6 envíos deben ser idénticos byte a byte a los subidos a Kaggle (carpeta referencia/)."""
    cfg = cargar_config(RAIZ / 'configs/reto3.yaml', datos=str(RAIZ / 'data'),
                        artefactos=str(tmp_path / 'art'), resultados=str(tmp_path / 'res'))
    pipeline.entrenar(cfg)
    pipeline.predecir(cfg)
    for f in sorted((RAIZ / 'referencia').glob('submission_reto3_*.csv')):
        assert (tmp_path / 'res' / f.name).read_bytes() == f.read_bytes(), f'{f.name} no coincide con Kaggle'


def test_servicio_e_instantanea(cfg_sintetico):
    from reto3.servicio import EscenarioDesconocido, Servicio
    pipeline.entrenar(cfg_sintetico)
    sv = Servicio(cfg_sintetico)
    inst = sv.instantanea()
    assert set(inst) >= {'salud', 'nivel', 'escenarios', 'lotes', 'cobertura', 'prioridad', 'rejilla', 'validacion'}
    assert inst['lotes']['medio2']['total'] == next(e['total'] for e in inst['escenarios'] if e['escenario'] == 'medio2')
    curva = inst['cobertura']['curva']
    assert curva[-1]['pct_desembolsos'] == pytest.approx(1) and all(a['pct_desembolsos'] <= b['pct_desembolsos'] for a, b in zip(curva, curva[1:]))
    cli = inst['prioridad']['todos']['clientes']
    assert cli[0]['ranking'] == 1 and cli[0]['probabilidad'] >= cli[-1]['probabilidad']
    assert all(c['lote'] == 'L02' for c in sv.prioridad(10, lote='L02')['clientes'])
    assert inst['salud']['corte_prueba'] == '2025-04-30'
    with pytest.raises(EscenarioDesconocido):
        sv.lotes('nada')
