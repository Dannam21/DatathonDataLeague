"""Pruebas rápidas de cada capa (segundos)."""
import numpy as np
import pandas as pd
import pytest

from reto3 import nivel as nv
from reto3.agregacion import calibrar, conteos_por_lote, redondear_mayor_resto
from reto3.config import Escenario, ErrorConfig, cargar_config
from reto3.datos import ErrorDatos, Preprocesador, validar_entrenamiento, validar_prediccion
from reto3.evaluacion import error_lotes


# ---------------------------------------------------------------- agregación
def test_calibrar_fija_la_media_y_conserva_el_orden():
    s = np.random.default_rng(0).normal(size=5000)
    p = calibrar(s, 0.1983)
    assert abs(p.mean() - 0.1983) < 1e-10
    assert (np.argsort(s) == np.argsort(p)).all()


def test_calibrar_rechaza_tasas_imposibles():
    with pytest.raises(ValueError):
        calibrar(np.zeros(10), 1.2)


def test_mayor_resto_conserva_el_total_y_desempata_por_orden():
    e = pd.Series([10.5, 10.5, 10.0], index=['L01', 'L02', 'L03'])
    r = redondear_mayor_resto(e)
    assert r.sum() == 31 and r['L01'] == 11 and r['L02'] == 10


def test_conteos_por_lote_respeta_la_plantilla(cfg):
    c = cfg.datos.columnas
    ids = pd.Series(['a', 'b', 'c', 'd'])
    mapa = pd.DataFrame({c.id: ['a', 'b', 'c', 'd'], c.lote: ['L02', 'L01', 'L02', 'L01']})
    pl = pd.DataFrame({c.lote: ['L01', 'L02']})
    t = conteos_por_lote(np.array([.9, .4, .8, .3]), ids, mapa, pl, c)
    assert list(t[c.lote]) == ['L01', 'L02'] and t[c.salida].sum() == 2


# ---------------------------------------------------------------- nivel
def test_regla_de_nivel_excluye_el_pico():
    tasas = pd.Series([.1816, .1821, .2840, .1936], index=['may', 'jun', 'jul', 'ago'])
    assert nv.mes_base(tasas, 1.25) == 'ago'
    assert nv.pico_historico(tasas, 1.25) == pytest.approx(.2840)


def test_escenarios():
    n = nv.Nivel('ago', .1936, .19, .284)
    assert nv.tasa_escenario(Escenario('medio2', 0.25), .1958, n) == pytest.approx(.1983)
    assert nv.tasa_escenario(Escenario('pico', tasa='pico_historico'), .1958, n) == .284
    assert nv.tasa_escenario(Escenario('fija', tasa=0.2), .1958, n) == .2


# ---------------------------------------------------------------- datos
def test_preprocesador_trata_categorias_nuevas_como_faltante(cfg):
    tr = pd.DataFrame({'ID_REGISTRO': [1, 2], 'FECHA': 'm', 'TARGET': [0, 1], 'GENERO': ['F', None], 'X': [1., 2.]})
    pre = Preprocesador().ajustar(tr, cfg.datos)
    assert pre.variables == ['GENERO', 'X'] and pre.categorias['GENERO'] == ['F', 'NA']
    X = pre.transformar(pd.DataFrame({'GENERO': ['Z'], 'X': [3.]}))
    assert X.GENERO.isna().all()


def test_contrato_de_datos(cfg):
    malo = pd.DataFrame({'ID_REGISTRO': [1], 'FECHA': ['m'], 'TARGET': [2]})
    with pytest.raises(ErrorDatos):
        validar_entrenamiento(malo, cfg.datos)
    te = pd.DataFrame({'ID_REGISTRO': [1, 2]})
    with pytest.raises(ErrorDatos, match='mapa'):
        validar_prediccion(te, pd.DataFrame({'ID_REGISTRO': [1], 'ID_LOTE': ['L01']}),
                           pd.DataFrame({'ID_LOTE': ['L01']}), cfg.datos)


def test_config_invalida(tmp_path):
    (tmp_path / 'c.yaml').write_text(open('configs/reto3.yaml').read().replace('escenario_oficial: medio2',
                                                                              'escenario_oficial: inventado'))
    with pytest.raises(ErrorConfig):
        cargar_config(tmp_path / 'c.yaml')


# ---------------------------------------------------------------- evaluación
def test_error_lotes_es_cero_si_la_prediccion_es_exacta():
    y = np.random.default_rng(1).integers(0, 2, 400)
    assert error_lotes(y, y, 20, 10)[0] == 0
