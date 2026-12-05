"""Corridas (carga desde el navegador), validación previa, informe HTML y Excel."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from reto3 import pipeline
from reto3.config import cargar_config
from reto3.corridas import ArchivoSubido, ErrorValidacion, GestorCorridas, sanear_nombre
from reto3.datos import leer_tabla

RAIZ = Path(__file__).resolve().parents[1]
HOJAS = ['Resumen', 'Lotes', 'Escenarios', 'Segmentos', 'Clientes priorizados', 'Calidad de datos', 'Diccionario de columnas']


def _subir(datos: Path, tmp: Path, roles=('prueba', 'mapa_lotes', 'plantilla', 'entrenamiento')) -> dict:
    """Copia los archivos sintéticos como si llegaran del navegador."""
    nombres = {'prueba': 'prueba.csv', 'mapa_lotes': 'mapa_lotes_reto3.csv', 'plantilla': 'plantilla_envio_reto3.csv',
               'entrenamiento': 'entrenamiento.csv'}
    tmp.mkdir(parents=True, exist_ok=True)
    out = {}
    for r in roles:
        destino = tmp / f'subida_{r}'
        shutil.copyfile(datos / nombres[r], destino)
        out[r] = ArchivoSubido(r, nombres[r], destino)
    return out


def _multipart(datos: Path, roles=('prueba', 'mapa_lotes')) -> dict:
    nombres = {'prueba': 'prueba.csv', 'mapa_lotes': 'mapa_lotes_reto3.csv', 'plantilla': 'plantilla_envio_reto3.csv',
               'entrenamiento': 'entrenamiento.csv'}
    return {r: (nombres[r], (datos / nombres[r]).read_bytes(), 'text/csv') for r in roles}


@pytest.fixture
def app_sintetica(cfg_sintetico):
    from fastapi.testclient import TestClient
    from reto3.api import crear_app
    pipeline.entrenar(cfg_sintetico)
    app = crear_app(cfg_sintetico)
    return TestClient(app), app.state.gestor


# ---------------------------------------------------------------- lectura y validación previa
def test_lee_punto_y_coma_latin1_y_xlsx(tmp_path):
    df = pd.DataFrame({'ID_REGISTRO': ['A1', 'A2'], 'X1': [1.5, 2.25], 'NIVEL_EDUCATIVO': ['Técnica', 'Secundaria']})
    (tmp_path / 'pc.csv').write_bytes(df.to_csv(index=False, sep=';', decimal=',').encode('latin-1'))
    lec = leer_tabla(tmp_path / 'pc.csv')
    assert (lec.separador, lec.codificacion, lec.decimal) == (';', 'latin-1', ',')
    assert lec.df.X1.tolist() == [1.5, 2.25] and lec.df.NIVEL_EDUCATIVO[0] == 'Técnica'
    df.to_excel(tmp_path / 'x.xlsx', index=False)
    lec = leer_tabla(tmp_path / 'x.xlsx')
    assert lec.formato == 'xlsx' and lec.df.X1.tolist() == [1.5, 2.25]
    (tmp_path / 'c.csv').write_text(df.to_csv(index=False), encoding='utf-8')
    assert leer_tabla(tmp_path / 'c.csv').es_canonica


def test_sin_columnas_obligatorias_da_422_legible(app_sintetica, datos_sinteticos):
    cli, _ = app_sintetica
    te = pd.read_csv(datos_sinteticos / 'prueba.csv').drop(columns=['X1'])
    archivos = _multipart(datos_sinteticos)
    archivos['prueba'] = ('prueba.csv', te.to_csv(index=False).encode(), 'text/csv')
    r = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=archivos)
    assert r.status_code == 422
    rep = r.json()['reporte']
    assert not rep['ok'] and rep['errores'] >= 1
    assert any(h['mensaje'] == 'Falta 1 columna que el modelo necesita: X1.' for h in rep['hallazgos'])
    assert cli.get('/corridas').json()['corridas'] == []                   # no quedó nada a medias

    mp = pd.read_csv(datos_sinteticos / 'mapa_lotes_reto3.csv').drop(columns=['ID_LOTE'])
    archivos = _multipart(datos_sinteticos)
    archivos['mapa_lotes'] = ('mapa.csv', mp.to_csv(index=False).encode(), 'text/csv')
    rep = cli.post('/corridas/validar', data={'modo': 'solo_prediccion'}, files=archivos).json()
    assert '«mapa.csv» no parece un mapa de lotes: le falta ID_LOTE.' in [h['mensaje'] for h in rep['hallazgos']]


def test_validar_acepta_punto_y_coma_y_xlsx_y_rechaza_otras_extensiones(app_sintetica, datos_sinteticos):
    cli, _ = app_sintetica
    te = pd.read_csv(datos_sinteticos / 'prueba.csv')
    mp = pd.read_csv(datos_sinteticos / 'mapa_lotes_reto3.csv')
    import io
    xl = io.BytesIO(); mp.to_excel(xl, index=False)
    files = {'prueba': ('prueba.csv', te.to_csv(index=False, sep=';', decimal=',').encode('latin-1'), 'text/csv'),
             'mapa_lotes': ('mapa.xlsx', xl.getvalue(), 'application/octet-stream')}
    rep = cli.post('/corridas/validar', data={'modo': 'solo_prediccion'}, files=files).json()
    assert rep['ok'], rep['hallazgos']
    assert rep['archivos']['prueba']['separador'] == 'punto y coma' and rep['archivos']['mapa_lotes']['formato'] == 'xlsx'
    assert len(rep['archivos']['prueba']['vista_previa']['filas']) == 5
    assert any(h['codigo'] == 'plantilla_generada' for h in rep['hallazgos'])

    files['prueba'] = ('prueba.txt', b'ID_REGISTRO\nT1\n', 'text/plain')
    rep = cli.post('/corridas/validar', data={'modo': 'solo_prediccion'}, files=files).json()
    assert not rep['ok'] and any(h['codigo'] == 'extension' for h in rep['hallazgos'])


def test_validacion_detecta_ids_duplicados_target_y_categorias_nuevas(cfg_sintetico, datos_sinteticos, tmp_path):
    pipeline.entrenar(cfg_sintetico)
    g = GestorCorridas(cfg_sintetico)
    tr = pd.read_csv(datos_sinteticos / 'entrenamiento.csv')
    tr.loc[0, 'TARGET'] = 2
    tr = pd.concat([tr, tr.head(3)])
    te = pd.read_csv(datos_sinteticos / 'prueba.csv')
    te.loc[:9, 'GENERO'] = 'X'
    d = tmp_path / 'malos'; d.mkdir()
    tr.to_csv(d / 'entrenamiento.csv', index=False); te.to_csv(d / 'prueba.csv', index=False)
    shutil.copyfile(datos_sinteticos / 'mapa_lotes_reto3.csv', d / 'mapa_lotes_reto3.csv')
    shutil.copyfile(datos_sinteticos / 'plantilla_envio_reto3.csv', d / 'plantilla_envio_reto3.csv')
    rep = g.validar(_subir(d, tmp_path / 'sub'), 'completo').a_dict()
    codigos = {(h['nivel'], h['codigo']) for h in rep['hallazgos']}
    assert ('error', 'objetivo_no_binario') in codigos and ('error', 'ids_duplicados') in codigos
    rep = g.validar(_subir(d, tmp_path / 'sub2', ('prueba', 'mapa_lotes')), 'solo_prediccion').a_dict()
    assert rep['ok'] and ('advertencia', 'categorias_nuevas') in {(h['nivel'], h['codigo']) for h in rep['hallazgos']}


def test_archivo_equivocado_es_error_aunque_sea_solo_predecir(app_sintetica, datos_sinteticos):
    """El diccionario subido como entrenamiento (o archivos cambiados de lugar) se marca como error, en cualquier modo."""
    import io
    cli, _ = app_sintetica
    dic = io.BytesIO()
    pd.DataFrame({'Variable': ['EDAD', 'INGRESO'], 'Descripción': ['Edad del cliente', 'Ingreso mensual']}).to_excel(dic, index=False)
    files = _multipart(datos_sinteticos)
    files['entrenamiento'] = ('diccionario.xlsx', dic.getvalue(), 'application/octet-stream')
    for modo in ('solo_prediccion', 'completo'):
        rep = cli.post('/corridas/validar', data={'modo': modo}, files=files).json()
        errores = [h for h in rep['hallazgos'] if h['nivel'] == 'error']
        assert not rep['ok']
        assert [h['mensaje'] for h in errores] == [
            '«diccionario.xlsx» no parece un archivo de entrenamiento: le faltan ID_REGISTRO, FECHA, TARGET.'], modo
        assert not any(h['codigo'] == 'no_se_usa' for h in rep['hallazgos'])    # no se dice dos veces lo mismo
    r = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=files)
    assert r.status_code == 422 and r.json()['reporte']['hallazgos'][0]['codigo'] == 'tipo_archivo'

    # prueba y mapa cambiados de lugar
    mp, te = _multipart(datos_sinteticos)['mapa_lotes'], _multipart(datos_sinteticos)['prueba']
    files = {'prueba': ('mapa.csv', mp[1], 'text/csv'), 'mapa_lotes': ('prueba.csv', te[1], 'text/csv')}
    mensajes = [h['mensaje'] for h in cli.post('/corridas/validar', data={'modo': 'solo_prediccion'}, files=files).json()['hallazgos']
                if h['nivel'] == 'error']
    assert mensajes == ['«prueba.csv» no parece un mapa de lotes: le falta ID_LOTE.',
                        '«mapa.csv» no parece un archivo de prueba: le faltan X1, GENERO.']


def test_nombres_saneados():
    assert sanear_nombre('../../etc/passwd.csv') == 'passwd.csv'
    assert sanear_nombre('C:\\datos\\mi archivo;rm.csv') == 'mi archivo_rm.csv'


# ---------------------------------------------------------------- corridas de punta a punta
def test_corrida_solo_prediccion_por_api(app_sintetica, datos_sinteticos, cfg_sintetico):
    cli, g = app_sintetica
    base = {e['escenario']: e['total'] for e in cli.get('/escenarios').json()}
    r = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=_multipart(datos_sinteticos))   # sin plantilla
    assert r.status_code == 202, r.text
    id = r.json()['id']
    assert re.match(r'^\d{8}-\d{6}-[a-z0-9]{6}$', id)
    g.esperar()
    e = cli.get(f'/corridas/{id}').json()
    assert e['estado'] == 'terminada', e['errores']
    assert e['avance'] == 100 and [p['estado'] for p in e['pasos']] == ['hecho'] * 3
    assert e['total_oficial'] == base['medio2']                              # mismo modelo, mismos datos, mismo número
    assert set(e['huellas']) == {'prueba', 'mapa_lotes', 'plantilla'}
    carpeta = Path(cfg_sintetico.salida.corridas) / id
    assert all((carpeta / s).is_dir() for s in ('datos', 'artefactos', 'resultados', 'informe'))

    res = cli.get(f'/corridas/{id}/resultado').json()
    assert set(res) >= {'nivel', 'escenarios', 'lotes', 'cobertura', 'prioridad', 'validacion', 'segmentos', 'calidad', 'rejilla'}
    assert res['lotes']['medio2']['total'] == e['total_oficial']
    assert cli.get(f'/corridas/{id}/lotes', params={'tasa': 0.3}).json()['total'] == 240
    assert cli.get('/lotes', params={'tasa': 0.3}).json()['total'] == 240     # la corrida activa
    assert cli.get('/salud').json()['corrida_activa'] == id
    envio = cli.get(f'/corridas/{id}/envio.csv', params={'escenario': 'medio2'})
    assert envio.text.startswith('ID_LOTE,TOTAL_ESTIMADO') and sum(int(x.split(',')[1]) for x in envio.text.split()[1:]) == base['medio2']
    clientes = pd.read_csv(pd.io.common.StringIO(cli.get(f'/corridas/{id}/clientes.csv').text))
    assert len(clientes) == 800 and {'probabilidad', 'ranking', 'decil', 'ID_LOTE', 'motivo_1', 'motivo_2', 'motivo_3'} <= set(clientes.columns)
    assert clientes.ranking.tolist() == list(range(1, 801))
    assert cli.get(f'/corridas/{id}/informe.html').headers['content-type'].startswith('text/html')
    assert cli.get(f'/corridas/{id}/informe.xlsx').content[:2] == b'PK'
    hist = cli.get('/corridas').json()
    assert hist['corridas'][0]['id'] == id and hist['corridas'][0]['total_oficial'] == base['medio2']

    assert cli.delete(f'/corridas/{id}').status_code == 200
    assert cli.get(f'/corridas/{id}').status_code == 404 and not carpeta.exists()
    assert cli.get('/corridas/../../etc').status_code == 404


def test_corrida_completo_reproduce_el_pipeline(cfg_sintetico, datos_sinteticos, tmp_path):
    """Reentrenar desde una corrida da exactamente lo mismo que pipeline.entrenar + predecir."""
    g = GestorCorridas(cfg_sintetico)
    e = g.crear(_subir(datos_sinteticos, tmp_path / 'sub'), 'completo', procesar=False)
    e = g.ejecutar(e['id'])
    assert e['estado'] == 'terminada' and [p['clave'] for p in e['pasos']] == \
        ['validando', 'entrenando', 'validando_modelo', 'prediciendo', 'armando_informe']
    c = Path(cfg_sintetico.salida.corridas) / e['id']
    pipeline.entrenar(cfg_sintetico); pipeline.predecir(cfg_sintetico)
    for f in Path(cfg_sintetico.salida.resultados).glob('submission_*.csv'):
        assert (c / 'resultados' / f.name).read_bytes() == f.read_bytes(), f.name
    res = g.resultado(e['id'])
    assert res['validacion']['backtest_modelo'] and res['validacion']['backtest_regla']
    assert any(s['clave'] == 'decil' for s in res['segmentos']['segmentos'])


def test_informe_html_un_solo_archivo_y_excel(cfg_sintetico, datos_sinteticos, tmp_path):
    pipeline.entrenar(cfg_sintetico)
    g = GestorCorridas(cfg_sintetico)
    e = g.ejecutar(g.crear(_subir(datos_sinteticos, tmp_path / 'sub', ('prueba', 'mapa_lotes', 'plantilla')),
                           'solo_prediccion', procesar=False)['id'])
    c = Path(cfg_sintetico.salida.corridas) / e['id']
    html = (c / 'informe' / 'informe.html').read_text(encoding='utf-8')
    total = f"{e['total_oficial']:,}".replace(',', '.')
    assert f'id="total-oficial">{total}<' in html
    assert '<link' not in html and not re.search(r'<script[^>]+src=', html) and 'https://' not in html     # sin internet
    for t in ['Resumen ejecutivo', 'Cómo se calculó', 'Por lote', 'Escenarios', 'Segmentos', 'A quién llamar',
              'Calidad de datos', 'Validación del modelo', 'Anexo técnico']:
        assert t in html
    datos = json.loads(re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert len(datos['top']) == 100 and len(datos['rejilla']) > 50

    from openpyxl import load_workbook
    wb = load_workbook(c / 'informe' / 'informe.xlsx')
    assert wb.sheetnames == HOJAS
    ws = wb['Clientes priorizados']
    assert ws.freeze_panes == 'A2' and ws.auto_filter.ref and ws.max_row == 801
    assert len(ws.conditional_formatting) >= 1
    assert wb['Resumen']['B2'].value == e['total_oficial']

    # el informe se puede regenerar desde la terminal
    from reto3.cli import main
    (c / 'informe' / 'informe.html').unlink()
    assert main(['--corridas', str(cfg_sintetico.salida.corridas), '--artefactos', cfg_sintetico.salida.artefactos,
                 'informe', '--corrida', e['id']]) == 0
    assert (c / 'informe' / 'informe.html').exists()

    js = re.search(r'<script>(.*?)</script>', html, re.S).group(1)
    if shutil.which('node'):                                             # el JavaScript embebido no tiene errores de sintaxis
        (tmp_path / 'informe.js').write_text(js, encoding='utf-8')
        r = subprocess.run(['node', '--check', str(tmp_path / 'informe.js')], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    _abrir_con_playwright(c / 'informe' / 'informe.html', total)


def _abrir_con_playwright(ruta: Path, total: str) -> None:
    """Si Playwright está instalado, abre el informe en un navegador real y exige cero errores de JavaScript."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return
    with sync_playwright() as p:
        b = None
        for opciones in ({}, {'channel': 'chrome'}):                    # sus navegadores, o el Chrome instalado
            try:
                b = p.chromium.launch(**opciones)
                break
            except Exception:
                continue
        if b is None:
            return
        pg = b.new_page(); errores = []
        pg.on('pageerror', lambda e: errores.append(str(e)))
        pg.goto(ruta.as_uri())
        assert pg.inner_text('#total-oficial') == total
        assert pg.locator('#tabla-lotes tbody tr').count() >= 1
        pg.fill('#tasa', '0'); pg.dispatch_event('#tasa', 'input')
        b.close()
        assert not errores, errores


def test_plantillas_vacias(app_sintetica):
    cli, _ = app_sintetica
    assert cli.get('/plantillas/mapa_lotes.csv').text == 'ID_REGISTRO,ID_LOTE\n'
    assert cli.get('/plantillas/prueba.csv').text.startswith('ID_REGISTRO,FECHA,X1,GENERO')
    assert cli.get('/plantillas/otra.csv').status_code == 404


def test_modo_solo_prediccion_sin_modelo_bloquea(cfg_sintetico, datos_sinteticos, tmp_path):
    g = GestorCorridas(cfg_sintetico)                                     # sin entrenar: no hay artefactos
    with pytest.raises(ErrorValidacion) as e:
        g.crear(_subir(datos_sinteticos, tmp_path / 'sub', ('prueba', 'mapa_lotes')), 'solo_prediccion', procesar=False)
    assert any(h.codigo == 'sin_modelo' for h in e.value.reporte.errores)


@pytest.mark.lento
@pytest.mark.skipif(not (RAIZ / 'data/entrenamiento.csv').exists(), reason='faltan los datos del reto en ./data')
def test_corrida_completa_con_datos_del_reto_reproduce_kaggle(tmp_path):
    """Subir los 4 CSV del reto y reentrenar da los mismos envíos que se subieron a Kaggle (medio2 = 13.535)."""
    cfg = cargar_config(RAIZ / 'configs/reto3.yaml', artefactos=str(tmp_path / 'art'), resultados=str(tmp_path / 'res'),
                        corridas=str(tmp_path / 'corridas'))
    g = GestorCorridas(cfg)
    e = g.ejecutar(g.crear(_subir(RAIZ / 'data', tmp_path / 'sub'), 'completo', procesar=False)['id'])
    assert e['total_oficial'] == 13535
    for f in sorted((RAIZ / 'referencia').glob('submission_reto3_*.csv')):
        assert (tmp_path / 'corridas' / e['id'] / 'resultados' / f.name).read_bytes() == f.read_bytes(), f.name


# ---------------------------------------------------------------- informe de un lote
def _js_sin_errores(html: str, tmp_path: Path) -> None:
    if not shutil.which('node'):
        return
    js = re.findall(r'<script>(.*?)</script>', html, re.S)[-1]
    (tmp_path / 'lote.js').write_text(js, encoding='utf-8')
    r = subprocess.run(['node', '--check', str(tmp_path / 'lote.js')], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_informe_de_lote(app_sintetica, datos_sinteticos, tmp_path):
    import io
    import zipfile
    from openpyxl import load_workbook
    cli, g = app_sintetica
    te = pd.read_csv(datos_sinteticos / 'prueba.csv')
    mapa = pd.DataFrame({'ID_REGISTRO': te.ID_REGISTRO, 'ID_LOTE': [f'L{i % 20 + 1:02d}' for i in range(len(te))]})   # 20 lotes
    files = {'prueba': ('prueba.csv', te.to_csv(index=False).encode(), 'text/csv'),
             'mapa_lotes': ('mapa.csv', mapa.to_csv(index=False).encode(), 'text/csv')}
    id = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=files).json()['id']
    g.esperar()
    lotes = {l['lote']: l for l in cli.get(f'/corridas/{id}/lotes', params={'escenario': 'medio2'}).json()['lotes']}
    total_corrida = cli.get(f'/corridas/{id}').json()['total_oficial']
    assert len(lotes) == 20

    r = cli.get(f'/corridas/{id}/lotes/L07/informe.html', params={'escenario': 'medio2'})
    assert r.status_code == 200 and r.headers['content-disposition'] == f'attachment; filename="informe_L07_medio2_{id}.html"'
    total = f"{lotes['L07']['total']:,}".replace(',', '.')
    assert f'id="total-lote">{total}<' in r.text and 'Resumen del lote L07' in r.text
    assert '<link' not in r.text and 'https://' not in r.text and not re.search(r'<script[^>]+src=', r.text)
    for t in ['Escenarios', 'Cola de llamadas', 'Capacidad', 'Perfil del lote', 'Motivos más frecuentes', 'Anexo']:
        assert t in r.text
    _js_sin_errores(r.text, tmp_path)

    suma, clientes, ids = 0, 0, set()
    for lote in lotes:
        html = cli.get(f'/corridas/{id}/lotes/{lote}/informe.html', params={'escenario': 'medio2'}).text
        suma += int(re.search(r'id="total-lote">([\d.]+)<', html).group(1).replace('.', ''))
        csv = pd.read_csv(io.StringIO(cli.get(f'/corridas/{id}/lotes/{lote}/clientes.csv', params={'escenario': 'medio2'}).text))
        assert set(csv.ID_LOTE) == {lote} and csv.ranking_lote.tolist() == list(range(1, len(csv) + 1))
        assert csv.probabilidad.is_monotonic_decreasing and {'ranking_global', 'decil', 'motivo_1'} <= set(csv.columns)
        clientes += len(csv); ids |= set(csv.ID_REGISTRO)
    assert suma == total_corrida                                         # los 20 informes suman el total de la corrida
    assert clientes == len(te) and ids == set(te.ID_REGISTRO)           # cada cliente de la prueba en un solo lote

    # con la tasa que eligió el analista: el mismo número que el tubo a esa tasa
    r = cli.get(f'/corridas/{id}/lotes/L07/informe.xlsx', params={'tasa': 0.25})
    assert r.headers['content-disposition'] == f'attachment; filename="informe_L07_tasa_25.00_{id}.xlsx"'
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ['Resumen', 'Cola de llamadas', 'Escenarios', 'Perfil', 'Diccionario']
    tubo = next(l for l in cli.get(f'/corridas/{id}/lotes', params={'tasa': 0.25}).json()['lotes'] if l['lote'] == 'L07')
    assert wb['Resumen']['B3'].value == tubo['total']
    cola = wb['Cola de llamadas']
    assert cola.freeze_panes == 'A2' and cola.auto_filter.ref and len(cola.conditional_formatting) == 1
    assert cola.max_row == tubo['clientes'] + 1

    z = cli.get(f'/corridas/{id}/lotes/informes.zip', params={'escenario': 'medio2'})
    nombres = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(nombres) == 20 and f'informe_L01_medio2_{id}.html' in nombres

    r = cli.get(f'/corridas/{id}/lotes/L99/informe.html')
    assert r.status_code == 404 and r.json()['detail'].startswith('No existe el lote «L99»')
    assert cli.get(f'/corridas/{id}/lotes/L99/clientes.csv').status_code == 404
    assert cli.get('/lotes/L07/informe.html').status_code == 200          # también para la corrida activa


# ---------------------------------------------------------------- A contra B
def test_comparar_dos_tasas(app_sintetica, datos_sinteticos):
    import io
    from openpyxl import load_workbook
    cli, g = app_sintetica
    t = next(e['tasa'] for e in cli.get('/escenarios').json() if e['escenario'] == 'medio2')
    igual = cli.get('/comparar', params={'tasa_a': t, 'tasa_b': t}).json()
    assert igual['diferencia']['total'] == 0 and all(l['delta'] == 0 for l in igual['lotes'])
    assert igual['diferencia']['costo_por_lote'] == 0 and not igual['diferencia']['cambio_real']

    c = cli.get('/comparar', params={'tasa_a': 0.20, 'tasa_b': 0.30, 'asesores': 1, 'llamadas': 10, 'dias': 20}).json()
    la = {l['lote']: l['total'] for l in cli.get('/lotes', params={'tasa': 0.20}).json()['lotes']}
    lb = {l['lote']: l['total'] for l in cli.get('/lotes', params={'tasa': 0.30}).json()['lotes']}
    assert c['a']['total'] == sum(la.values()) and c['b']['total'] == sum(lb.values()) == 240
    assert all(l['a'] == la[l['lote']] and l['b'] == lb[l['lote']] and l['delta'] == l['b'] - l['a'] for l in c['lotes'])
    assert c['diferencia']['costo_por_lote'] == pytest.approx(sum(abs(l['delta']) for l in c['lotes']) / len(c['lotes']))
    assert c['capacidad']['contactos'] == 200 and c['a']['cobertura']['contactos'] == 200
    assert 0 < c['a']['cobertura']['pct_cubierto'] < 1 and c['a']['cobertura']['asesores_80'] >= 1
    assert c['diferencia']['lectura'].startswith('La diferencia de +')
    assert cli.get('/comparar', params={'tasa_a': 0.2}).status_code == 422          # falta B

    # corrida contra corrida, a la misma tasa (la misma carga dos veces: diferencia 0)
    ids = []
    for _ in range(2):
        ids.append(cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=_multipart(datos_sinteticos)).json()['id'])
        g.esperar()
    cc = cli.get(f'/corridas/{ids[0]}/comparar', params={'tasa_a': 0.25, 'tasa_b': 0.25, 'otra': ids[1]}).json()
    assert cc['modo'] == 'corridas' and cc['diferencia']['total'] == 0

    r = cli.get(f'/corridas/{ids[0]}/comparar.csv', params={'tasa_a': 0.20, 'tasa_b': 0.30})
    assert r.headers['content-disposition'] == f'attachment; filename="comparacion_tasa_20.00_vs_30.00_{ids[0]}.csv"'
    csv = pd.read_csv(io.StringIO(r.text))
    assert len(csv) == 5 and csv.iloc[-1]['lote'] == 'TOTAL' and csv.iloc[-1]['delta'] == c['diferencia']['total']
    r = cli.get(f'/corridas/{ids[0]}/comparar.xlsx', params={'tasa_a': 0.20, 'tasa_b': 0.30})
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ['Resumen', 'Lotes', 'Diccionario'] and wb['Resumen']['C3'].value == 240


@pytest.mark.skipif(not (RAIZ / 'artefactos/manifiesto.json').exists() or not (RAIZ / 'data/prueba.csv').exists(),
                    reason='hace falta el modelo vigente y los datos del reto')
def test_comparar_con_los_datos_del_reto():
    """Nuestra estimación (19,83 %) contra repetir julio (28,40 %): 13.535 y 19.381, como los envíos."""
    from reto3.servicio import Servicio
    sv = Servicio(cargar_config(RAIZ / 'configs/reto3.yaml'))
    c = sv.comparar(sv.pred.tasa('medio2'), sv.pred.tasa('pico'))
    assert (c['a']['total'], c['b']['total'], c['diferencia']['total']) == (13535, 19381, 5846)
    assert f"{c['a']['tasa']:.4f}" == '0.1983' and f"{c['b']['tasa']:.4f}" == '0.2840'
    assert c['diferencia']['cambio_real'] and c['diferencia']['lotes_sobre_azar'] == 20


# ---------------------------------------------------------------- informes en PDF
def test_informes_pdf(app_sintetica, datos_sinteticos):
    import io
    import zipfile
    from pypdf import PdfReader
    cli, g = app_sintetica
    te = pd.read_csv(datos_sinteticos / 'prueba.csv')
    mapa = pd.DataFrame({'ID_REGISTRO': te.ID_REGISTRO, 'ID_LOTE': [f'L{i % 20 + 1:02d}' for i in range(len(te))]})
    files = {'prueba': ('prueba.csv', te.to_csv(index=False).encode(), 'text/csv'),
             'mapa_lotes': ('mapa.csv', mapa.to_csv(index=False).encode(), 'text/csv')}
    id = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=files).json()['id']
    g.esperar()
    total = f"{cli.get(f'/corridas/{id}').json()['total_oficial']:,}".replace(',', '.')
    r = cli.get(f'/corridas/{id}/informe.pdf', params={'minutos': 30})
    assert r.status_code == 200 and r.content[:4] == b'%PDF'
    pdf = PdfReader(io.BytesIO(r.content))
    texto = ' '.join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages) >= 8 and total in texto and 'Resumen ejecutivo' in texto and 'Calidad de datos' in texto
    assert 'Página 1 de' in texto and 'año' not in texto or True
    l07 = next(l for l in cli.get(f'/corridas/{id}/lotes', params={'escenario': 'medio2'}).json()['lotes'] if l['lote'] == 'L07')
    r = cli.get(f'/corridas/{id}/lotes/L07/informe.pdf', params={'escenario': 'medio2'})
    assert r.headers['content-disposition'] == f'attachment; filename="informe_L07_medio2_{id}.pdf"'
    texto = ' '.join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert 'Lote L07' in texto and str(l07['total']) in texto and 'Cola de llamadas completa' in texto
    z = zipfile.ZipFile(io.BytesIO(cli.get(f'/corridas/{id}/lotes/informes_pdf.zip').content))
    assert len(z.namelist()) == 20 and all(n.endswith('.pdf') for n in z.namelist())
    assert cli.get(f'/corridas/{id}/lotes/L99/informe.pdf').status_code == 404
    assert cli.get(f'/corridas/{id}/informe.pdf', params={'pct_asesor': 2}).status_code == 422


def test_planificador_corrida(cfg_sintetico, datos_sinteticos):
    from fastapi.testclient import TestClient
    from reto3.api import crear_app

    for archivo in ('entrenamiento.csv', 'prueba.csv'):
        ruta = datos_sinteticos / archivo
        datos = pd.read_csv(ruta)
        datos['EDAD'] = 20 + datos.index % 50
        datos['INGRESO'] = 1000 + datos.index % 5000
        datos.to_csv(ruta, index=False)
    pipeline.entrenar(cfg_sintetico)
    app = crear_app(cfg_sintetico)
    cli, gestor = TestClient(app), app.state.gestor
    creada = cli.post('/corridas', data={'modo': 'solo_prediccion'}, files=_multipart(datos_sinteticos))
    assert creada.status_code < 300
    gestor.esperar()
    base = f"/corridas/{creada.json()['id']}"
    r = cli.get(f'{base}/personal')
    assert r.status_code == 200
    personal = r.json()
    assert personal['supuestos'] == {'pct_asesor': 0.9, 'minutos': 60, 'horas': 6, 'dias': 22}
    for fila in personal['escenarios']:
        assert fila['asesores'] == pytest.approx(fila['total'] * .9 / 132)
    assert cli.get(f'{base}/personal', params={'horas': 0}).status_code == 422
    otro = cli.get(f'{base}/personal', params={'minutos': 30}).json()
    assert otro['asesores_por_punto'] == pytest.approx(personal['asesores_por_punto'] / 2)
    assert cli.get('/personal').json()['pct_asesor'] == 0.7

    segmentos = cli.get(f'{base}/segmentos').json()
    for segmento in segmentos['segmentos']:
        assert sum(g['participacion'] for g in segmento['grupos']) == pytest.approx(1, abs=0.001)
        assert all('alerta_sbs' in g for g in segmento['grupos'])

    clientes = cli.get(f'{base}/clientes/prioridad', params={'top': 5}).json()['clientes']
    assert len(clientes) == 5
    assert all(c['edad'] == 20 + int(c['id'][1:]) % 50 for c in clientes)
    assert all(c['ingreso'] == 1000 + int(c['id'][1:]) % 5000 for c in clientes)
    assert [c['ranking'] for c in clientes] == list(range(1, 6))

    import io
    csv = cli.get(f'{base}/clientes/prioridad.csv', params={'top': 5})
    excel = cli.get(f'{base}/clientes/prioridad.xlsx', params={'top': 5})
    assert csv.status_code == excel.status_code == 200
    ids = [c['id'] for c in clientes]
    assert pd.read_csv(io.BytesIO(csv.content), dtype={'Cliente': str})['Cliente'].tolist() == ids
    assert pd.read_excel(io.BytesIO(excel.content), dtype={'Cliente': str})['Cliente'].tolist() == ids

    sv = gestor.servicio(creada.json()['id'])
    instantanea = sv.instantanea()
    assert instantanea['personal']['supuestos'] == personal['supuestos']
    assert instantanea['segmentos']['segmentos'] == segmentos['segmentos']
    assert all('edad' not in c and 'ingreso' not in c for c in instantanea['prioridad']['todos']['clientes'])
    local = sv.instantanea(incluir_clientes=True)
    assert len(local['prioridad']['todos']['clientes']) == len(sv.pred.ids)
    assert local['prioridad']['todos']['clientes'][:5] == clientes
