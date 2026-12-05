"""Informe para el analista: un HTML autocontenido (interactivo, sin internet) y un libro Excel.

No calcula nada del método: toma lo que ya dio el Servicio (lotes, escenarios, rejilla de tasas, cobertura,
segmentos, clientes con motivos) y lo presenta. `reunir` arma un solo diccionario que usan el HTML, el Excel y
el frontend (resultado.json).
"""
from __future__ import annotations

import html as _html
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import __version__
from typing import TYPE_CHECKING

from .explicacion import etiqueta

if TYPE_CHECKING:
    from .servicio import Servicio

MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre']
NOMBRE_ESCENARIO = {'principal': 'Regla pura', 'bajo': 'Prudente', 'medio': 'Medio', 'medio2': 'Nuestra estimación',
                    'alto': 'Optimista', 'pico': 'Repite el pico'}


# ---------------------------------------------------------------- formato (13.535 · 19,83 %)
def entero(x: float) -> str:
    return f'{int(round(x)):,}'.replace(',', '.')


def pct(x: float, d: int = 2) -> str:
    return f'{x * 100:.{d}f} %'.replace('.', ',')


def dec(x: float, d: int = 2) -> str:
    return f'{x:,.{d}f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def mes_corte(f: str | None) -> str:
    return MESES[int(f[5:7]) - 1] if f else ''


def mes_objetivo(f: str | None) -> str:
    return MESES[int(f[5:7]) % 12] if f else 'el próximo mes'


def nombre_escenario(e: str) -> str:
    return NOMBRE_ESCENARIO.get(e, e)


# ---------------------------------------------------------------- datos del informe
def _rejilla_informe(sv: Servicio, escenarios: list[dict]) -> list[dict]:
    """Rejilla de tasas (cada 0,25 pts) más las tasas exactas de cada escenario, ordenada."""
    rj = sv.rejilla()
    filas = [{'tasa': f['tasa'], 'totales': f['totales'], 'esperados': f['esperados'], 'inc': f['incertidumbre'],
              'escenario': None} for f in rj['filas']]
    for e in escenarios:
        ls = sv.lotes(e['escenario'])['lotes']
        filas = [f for f in filas if abs(f['tasa'] - e['tasa']) > 1e-6]
        filas.append({'tasa': e['tasa'], 'totales': [l['total'] for l in ls], 'esperados': [l['esperado'] for l in ls],
                      'inc': [l['incertidumbre'] for l in ls], 'escenario': e['escenario']})
    return sorted(filas, key=lambda f: f['tasa'])


def advertencias_modelo(sv: Servicio, validacion: dict, estado: dict | None, resumen: dict) -> list[str]:
    """Avisos para leer los resultados con cuidado (no cambian ningún número)."""
    out = []
    if estado and estado.get('modo') == 'solo_prediccion':
        out.append(f'Se usó el modelo vigente (entrenado el {str(sv.art.manifiesto.get("creado", ""))[:10]}); '
                   'en esta corrida no se volvió a validar con backtests.')
    for e in (estado or {}).get('advertencias', []):
        if 'escenario' in e and 'atípico' in e:
            out.append(e)
    la = validacion.get('lotes_aleatorios') or {}
    if la.get('cociente', 1) > 1.5:
        out.append(f'Los lotes no parecen armados al azar (diferencias {dec(la["cociente"], 1)} veces las esperadas): '
                   'el error por lote puede ser mayor que el margen por azar.')
    f = resumen.get('nivel', {}).get('factor_composicion') or sv.pred.factor
    if abs(f - 1) > 0.05:
        out.append(f'Los clientes de este corte son bastante distintos a los del mes base (factor de composición {dec(f, 3)}): '
                   'conviene revisar la tasa con el área comercial.')
    bm = validacion.get('backtest_modelo') or []
    flojos = [b['mes_corte'] for b in bm if b.get('auc', 1) < 0.65]
    if flojos:
        out.append(f'El modelo ordena poco a los clientes en {", ".join(flojos)} (AUC menor a 0,65).')
    peor = [b['mes_corte'] for b in bm if b.get('MAE_modelo', 0) > b.get('MAE_uniforme', 1e9)]
    if peor:
        out.append(f'En {", ".join(peor)} el modelo erró por lote más que dar a todos la misma probabilidad.')
    rg = [r for r in (validacion.get('backtest_regla') or []) if r.get('regla') == 'regla_completa' and abs(r.get('error_pts', 0)) > 2]
    if rg:
        out.append('La regla de nivel falló por más de 2 puntos en ' +
                   ', '.join(f'{mes_corte(r["mes_corte"])} ({"−" if r["error_pts"] < 0 else "+"}{dec(abs(r["error_pts"]), 1)} pts)' for r in rg) +
                   ': los meses atípicos no se pueden anticipar con el historial.')
    if sv.pred.nivel.pico_historico is None:
        out.append('No hubo un mes atípico en el entrenamiento: no hay escenario de pico como referencia.')
    return out


def resultado_base(sv: Servicio) -> dict:
    """Resultado del modelo vigente (artefactos/ y resultados/), para compararlo con las corridas."""
    inst = sv.instantanea()
    inst['salud']['origen'] = 'api'
    return {**inst, 'segmentos': sv.segmentos(), 'calidad': None, 'advertencias': [],
            'corrida': {'id': 'base', 'modo': 'base', 'modo_nombre': 'Modelo vigente (envío a Kaggle)',
                        'creada': sv.art.manifiesto.get('creado'), 'estado': 'terminada'}}


def reunir(sv: Servicio, estado: dict, validacion: dict, clientes: pd.DataFrame) -> dict:
    cfg = sv.cfg
    res = Path(cfg.salida.resultados)
    resumen = json.loads((res / 'resumen.json').read_text(encoding='utf-8')) if (res / 'resumen.json').exists() else {}
    inst = sv.instantanea()
    inst['salud']['origen'] = 'corrida'
    inst['validacion']['kaggle'] = []                    # el historial de Kaggle es del envío original, no de esta corrida
    segmentos = sv.segmentos()
    adv = advertencias_modelo(sv, inst['validacion'], estado, resumen)
    corrida = {k: estado.get(k) for k in ('id', 'creada', 'modo', 'modo_nombre', 'estado', 'segundos', 'huellas',
                                          'archivos', 'filas', 'version', 'huella_config', 'corte_prueba')}
    resultado = {**inst, 'segmentos': segmentos, 'calidad': validacion, 'advertencias': adv, 'corrida': corrida,
                 'resumen': {k: resumen.get(k) for k in ('error_azar_por_lote', 'lotes_aleatorios', 'tasa_oficial', 'total_oficial')}}
    of = next(e for e in inst['escenarios'] if e['oficial'])
    lotes = inst['lotes'][of['escenario']]
    cob = inst['cobertura']
    k20 = next((p for p in cob['curva'] if p['pct_clientes'] >= 0.2 - 1e-9), cob['curva'][-1])
    return {
        'resultado': resultado,
        'oficial': of, 'lotes': lotes, 'nivel': inst['nivel'], 'escenarios': inst['escenarios'],
        'rejilla': _rejilla_informe(sv, inst['escenarios']), 'cobertura': cob, 'segmentos': segmentos,
        'top': clientes.head(100).to_dict(orient='records'), 'calidad': validacion, 'validacion': inst['validacion'],
        'advertencias': adv, 'corrida': corrida, 'salud': inst['salud'], 'variables': inst['variables'],
        'manifiesto': {k: sv.art.manifiesto.get(k) for k in ('version_solucion', 'creado', 'huella_config', 'entorno',
                                                             'datos_entrenamiento')},
        'resumen': resumen, 'cobertura_20': k20, 'generado': datetime.now().astimezone().isoformat(timespec='seconds'),
        'columnas': {'id': cfg.datos.columnas.id, 'lote': cfg.datos.columnas.lote},
    }


def mensaje_principal(d: dict) -> list[str]:
    of, lotes, n = d['oficial'], d['lotes'], d['salud']
    normales = [e for e in d['escenarios'] if e['escenario'] != 'pico']
    lo, hi = min(normales, key=lambda e: e['total']), max(normales, key=lambda e: e['total'])
    inc_lote = sum(l['incertidumbre'] for l in lotes['lotes']) / max(len(lotes['lotes']), 1)
    mes = mes_objetivo(d['nivel'].get('corte_prueba'))
    k = d['cobertura_20']
    return [
        f'Estimamos que {entero(of["total"])} de {entero(n["clientes"])} clientes recibirán un desembolso de consumo en {mes} '
        f'(tasa de {pct(of["tasa"])}).',
        f'Según el escenario, el total va de {entero(lo["total"])} ({nombre_escenario(lo["escenario"]).lower()}) a '
        f'{entero(hi["total"])} ({nombre_escenario(hi["escenario"]).lower()}); solo por azar puede moverse '
        f'±{entero(lotes["incertidumbre_total"])} en total y ±{entero(inc_lote)} por lote.',
        f'Llamando primero al {pct(k["pct_clientes"], 0)} más propenso ({entero(k["clientes"])} clientes) se alcanza el '
        f'{pct(k["pct_desembolsos"], 0)} de los desembolsos esperados.',
    ]


# ---------------------------------------------------------------- HTML
def _e(x) -> str:
    return _html.escape(str(x), quote=True)


def _tabla(cab: list[str], filas: list[list], clase: str = '', num: set[int] | None = None) -> str:
    num = num or set()
    th = ''.join(f'<th scope="col"{" class=n" if i in num else ""}>{_e(c)}</th>' for i, c in enumerate(cab))
    tr = ''.join('<tr>' + ''.join(f'<td{" class=n" if i in num else ""}>{_e(v)}</td>' for i, v in enumerate(f)) + '</tr>'
                 for f in filas)
    return f'<div class="desliza"><table class="{clase}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def _seccion_calidad(cal: dict | None) -> str:
    if not cal:
        return '<p>Sin reporte de validación previa (resultado del modelo vigente).</p>'
    est = 'ok' if cal['ok'] and not cal['advertencias'] else ('adv' if cal['ok'] else 'err')
    h = [f'<p class="aviso {est}">{_e(cal["resumen"])}</p>']
    if cal['hallazgos']:
        h.append('<ul class="hallazgos">')
        for x in cal['hallazgos']:
            det = f'<details><summary>Detalle</summary><p>{_e(", ".join(x["detalle"][:40]))}</p></details>' \
                if x.get('detalle') and x['codigo'] == 'cortes' else ''
            if x['codigo'] == 'cortes':
                det = '<ul class="sub">' + ''.join(f'<li>{_e(t)}</li>' for t in x['detalle']) + '</ul>'
            h.append(f'<li class="{_e(x["nivel"])}"><b>{_e({"error": "Error", "advertencia": "Advertencia", "info": "Dato"}[x["nivel"]])}</b> · '
                     f'<span class="archivo">{_e(x["archivo"].replace("_", " "))}</span> — {_e(x["mensaje"])}{det}</li>')
        h.append('</ul>')
    filas = []
    for rol, a in cal.get('archivos', {}).items():
        top = ', '.join(f'{v["variable"]} {pct(v["pct"], 0)}' for v in a.get('vacios', [])[:4]) or 'ninguna'
        filas.append([rol.replace('_', ' '), a['nombre'], entero(a['filas']), entero(a['columnas']),
                      a['formato'].upper() + (f' ({a["separador"]}, {a["codificacion"]})' if a.get('separador') else ''), top])
    if filas:
        h.append('<h3>Archivos recibidos</h3>')
        h.append(_tabla(['Archivo', 'Nombre', 'Filas', 'Columnas', 'Formato', 'Variables con más vacíos'], filas, num={2, 3}))
    return ''.join(h)


def _seccion_validacion(d: dict) -> str:
    v, h = d['validacion'], []
    bm, br = v.get('backtest_modelo') or [], v.get('backtest_regla') or []
    if bm:
        h.append('<h3>A · ¿El modelo sabe quién? (cada mes, con un modelo que no lo vio)</h3>')
        h.append(_tabla(['Mes de corte', 'Tasa real', 'AUC', 'Error por lote: modelo', 'Misma prob. a todos', 'Contar > 50 %', 'Piso por azar'],
                        [[b['mes_corte'], pct(b['tasa_real']), dec(b['auc'], 3), dec(b['MAE_modelo'], 1), dec(b['MAE_uniforme'], 1),
                          entero(b['MAE_corte_0_5']), dec(b['piso_azar'], 1)] for b in bm], num={1, 2, 3, 4, 5, 6}))
    if br:
        h.append('<h3>B · ¿Acierta la regla de nivel usando solo meses anteriores?</h3>')
        h.append(_tabla(['Mes de corte', 'Mes base', 'Regla', 'Tasa usada', 'Tasa real', 'Error (pts)', 'Error por lote'],
                        [[r['mes_corte'], r['base'], 'regla completa' if r['regla'] == 'regla_completa' else 'solo último mes normal',
                          pct(r['tasa_usada']), pct(r['tasa_real']), dec(r['error_pts'], 2), dec(r['MAE_lote'], 1)] for r in br],
                        num={3, 4, 5, 6}))
    if not bm and not br:
        h.append('<p>Esta corrida usó el modelo vigente: no se corrieron backtests. Para validarlo con tus datos, '
                 'procesa una corrida en modo «Reentrenar con mis datos».</p>')
    k = v.get('kaggle') or []
    if k:
        h.append('<h3>Resultados en Kaggle</h3>' + _tabla(['Envío', 'Público', 'Privado'],
                 [[nombre_escenario(x['escenario']) + (' (seleccionado)' if x.get('seleccionado') else ''), dec(x['publico']), dec(x['privado'])]
                  for x in k], num={1, 2}))
    la = v.get('lotes_aleatorios') or {}
    if la:
        h.append(f'<p>Dispersión de la propensión entre lotes, real / al azar: <b>{dec(la["cociente"], 3)}</b> '
                 '(cerca de 1 = los lotes están armados al azar).</p>')
    h.append('<h3>Advertencias</h3>')
    h.append('<ul class="hallazgos">' + ''.join(f'<li class="advertencia">{_e(a)}</li>' for a in d['advertencias']) + '</ul>'
             if d['advertencias'] else '<p class="aviso ok">Sin advertencias sobre el modelo.</p>')
    return ''.join(h)


def _seccion_segmentos(seg: dict, intro: str | None = None) -> str:
    """Barras por grupo. La marca vertical es la tasa general o, si el grupo trae `tasa_total` (perfil de un lote),
    la tasa del mismo grupo en todos los lotes."""
    tg = seg['tasa_general']
    h = [intro or f'<p>Tasa esperada general: <b>{pct(tg)}</b>. Cada barra es la probabilidad media del grupo; '
                  'la línea marca la tasa general.</p>', '<div class="segmentos">']
    for s in seg['segmentos']:
        mx = max([g['tasa'] for g in s['grupos']] + [g.get('tasa_total', tg) for g in s['grupos']] + [tg]) * 1.1
        h.append(f'<figure class="segmento"><figcaption>{_e(s["titulo"])}</figcaption><ul>')
        for g in s['grupos']:
            ref = g.get('tasa_total', tg)
            comp = f'; en todos los lotes {pct(ref, 1)}' if 'tasa_total' in g else ''
            h.append(f'<li><span class="g">{_e(g["grupo"])}</span>'
                     f'<span class="pista" role="img" aria-label="{_e(g["grupo"])}: {pct(g["tasa"], 1)}{comp}">'
                     f'<span style="width:{g["tasa"] / mx * 100:.1f}%"></span><i style="left:{ref / mx * 100:.1f}%"></i></span>'
                     f'<span class="n">{pct(g["tasa"], 1)}</span><span class="c">{entero(g["clientes"])}</span></li>')
        h.append('</ul></figure>')
    return ''.join(h) + '</div>'


def _seccion_calculo(d: dict) -> str:
    n, of = d['nivel'], d['oficial']
    atip = [m for m in n['meses'] if not m['normal']]
    filas = [[m['mes'], mes_corte(m['mes']), pct(m['tasa']),
              'base' if m['mes'] == n['mes_base'] else ('atípico, excluido' if not m['normal'] else 'normal')] for m in n['meses']]
    ajuste = of['tasa'] - n['tasa_estimada']
    return (
        f'<p>El total sale de dos piezas separadas. <b>Quién</b>: un modelo LightGBM ordena a los clientes por su probabilidad '
        'de desembolsar. <b>Cuánto</b>: una regla fija el nivel del mes.</p>'
        f'<p class="formula">{pct(n["tasa_base"])} <small>tasa de {mes_corte(n["mes_base"])} (último mes normal)</small> × '
        f'{dec(n["factor_composicion"], 4)} <small>factor de composición</small> = <b>{pct(n["tasa_estimada"])}</b>'
        + (f' <small>+ {dec(ajuste * 100, 2)} pts del escenario «{_e(nombre_escenario(of["escenario"]))}»</small> = <b>{pct(of["tasa"])}</b>'
           if abs(ajuste) > 1e-9 else '') + '</p>'
        '<p>El factor de composición compara la propensión media de los clientes de este corte con la del mes base, '
        'medida con un modelo que no vio ese mes. Las probabilidades se calibran para que su media sea la tasa, se suman por lote '
        'y se redondean con el método de mayor resto (el total cuadra exacto).</p>'
        + (f'<p>Meses atípicos excluidos (superan {dec(n["umbral_atipico"])} veces la mediana de {pct(n["mediana"])}): '
           f'<b>{", ".join(f"{mes_corte(m["mes"])} ({pct(m["tasa"])})" for m in atip)}</b>.</p>' if atip else
           '<p>No hubo meses atípicos en el entrenamiento.</p>')
        + _tabla(['Corte', 'Mes', 'Tasa del mes siguiente', 'Uso'], filas, num={2})
    )


def _seccion_anexo(d: dict) -> str:
    c, m = d['corrida'] or {}, d['manifiesto']
    filas = [['Versión de la solución', m.get('version_solucion') or __version__],
             ['Corrida', c.get('id') or 'modelo vigente'], ['Modo', c.get('modo_nombre') or ''],
             ['Modelo entrenado el', str(m.get('creado') or '')], ['Huella de la configuración', m.get('huella_config') or ''],
             ['Entorno', ', '.join(f'{k} {v}' for k, v in (m.get('entorno') or {}).items())],
             ['Informe generado', d['generado']]]
    if m.get('datos_entrenamiento'):
        de = m['datos_entrenamiento']
        filas.append(['Datos de entrenamiento del modelo', f'{de.get("archivo")} · {entero(de.get("filas", 0))} filas · huella {de.get("huella")}'])
    for rol, h in (c.get('huellas') or {}).items():
        a = (c.get('archivos') or {}).get(rol, {})
        filas.append([f'Huella de {rol.replace("_", " ")}', f'{h} · {a.get("nombre", "")} · {entero((c.get("filas") or {}).get(rol, 0))} filas'])
    return _tabla(['Dato', 'Valor'], filas, clase='anexo')


def html(d: dict) -> str:
    of, n, lotes = d['oficial'], d['nivel'], d['lotes']
    mes = mes_objetivo(n.get('corte_prueba'))
    msg = mensaje_principal(d)
    datos_js = {
        'lotes': [{'lote': l['lote'], 'clientes': l['clientes']} for l in lotes['lotes']],
        'rejilla': d['rejilla'], 'oficial': of['tasa'],
        'escenarios': [{**e, 'nombre': nombre_escenario(e['escenario'])} for e in d['escenarios']],
        'cobertura': d['cobertura'],
        'top': [{'id': str(r[d['columnas']['id']]), 'lote': str(r[d['columnas']['lote']]), 'p': round(float(r['probabilidad']), 4),
                 'rk': int(r['ranking']), 'decil': int(r['decil']),
                 'motivos': [r[f'motivo_{i}'] for i in (1, 2, 3) if r.get(f'motivo_{i}')]} for r in d['top']],
    }
    corrida = d['corrida'] or {}
    titulo = f'Informe · {entero(of["total"])} desembolsos estimados en {mes}'
    nav = ['Resumen', 'Cómo se calculó', 'Por lote', 'Escenarios', 'Segmentos', 'A quién llamar', 'Calidad de datos',
           'Validación del modelo', 'Anexo técnico']
    rango = [e for e in d['escenarios'] if e['escenario'] != 'pico']
    meta = (f"Corrida {_e(corrida.get('id') or 'modelo vigente')} · {_e(corrida.get('modo_nombre') or '')} · "
            f"corte {_e(n.get('corte_prueba') or '')} · generado {_e(d['generado'][:16].replace('T', ' '))}")
    return _pagina(titulo, 'Informe para el analista', meta, nav, f'''<section id="s1" class="hero">
  <h2>1 · Resumen ejecutivo</h2>
  <p class="pregunta">¿Cuántos clientes recibirán un desembolso de consumo en {_e(mes)}?</p>
  <p class="cifra" id="total-oficial">{entero(of['total'])}</p>
  <dl class="kpis">
    <div><dt>Tasa estimada</dt><dd>{pct(of['tasa'])}</dd></div>
    <div><dt>Clientes evaluados</dt><dd>{entero(d['salud']['clientes'])}</dd></div>
    <div><dt>Rango por escenarios</dt><dd>{entero(min(e['total'] for e in rango))} – {entero(max(e['total'] for e in rango))}</dd></div>
    <div><dt>Margen por azar</dt><dd>±{entero(lotes['incertidumbre_total'])}</dd></div>
  </dl>
  <ol class="mensaje">{''.join(f'<li>{_e(m)}</li>' for m in msg)}</ol>
</section>

<section id="s2"><h2>2 · Cómo se calculó</h2>{_seccion_calculo(d)}</section>

<section id="s3"><h2>3 · Por lote</h2>
  <p>Totales a la tasa de <b data-tasa-actual>{pct(of['tasa'])}</b> (se mueve con el control de la sección 4). Toca un encabezado para ordenar.</p>
  <div class="filtros"><label>Buscar lote <input type="search" id="filtro-lote" placeholder="por ejemplo L05"></label>
    <span id="resumen-lotes" aria-live="polite"></span></div>
  <div class="desliza"><table id="tabla-lotes" class="ordenable"><caption class="oculto">Desembolsos estimados por lote</caption>
    <thead><tr>
      <th scope="col"><button data-col="lote" data-asc="1">Lote</button></th><th scope="col" class="n"><button data-col="clientes">Clientes</button></th>
      <th scope="col" class="n"><button data-col="esperado">Esperado</button></th><th scope="col" class="n"><button data-col="total">Entero</button></th>
      <th scope="col" class="n"><button data-col="inc">± Incertidumbre</button></th><th scope="col" class="n"><button data-col="tasa">Tasa del lote</button></th>
    </tr></thead><tbody></tbody><tfoot></tfoot></table></div>
  <noscript><p>Activa JavaScript para ver la tabla interactiva; los totales también están en el Excel.</p></noscript>
</section>

<section id="s4"><h2>4 · Escenarios</h2>
  <p>Cada escenario es el mismo modelo con otra tasa del mes. Mueve el control para probar cualquier tasa entre 15 % y 30 %: los totales por lote se toman de una rejilla precalculada.</p>
  <div class="control">
    <label for="tasa">Tasa del mes <output id="tasa-valor" for="tasa">{pct(of['tasa'])}</output></label>
    <input type="range" id="tasa" min="0" max="{len(d['rejilla']) - 1}" step="1" value="{next(i for i, f in enumerate(d['rejilla']) if f['escenario'] == of['escenario'])}" aria-describedby="tasa-total">
    <p id="tasa-total" class="grande" aria-live="polite"></p>
    <div class="botones" role="group" aria-label="Ir a un escenario">{''.join(f'<button type="button" data-escenario="{_e(e["escenario"])}">{_e(nombre_escenario(e["escenario"]))}<small>{pct(e["tasa"])} · {entero(e["total"])}</small></button>' for e in d['escenarios'])}</div>
  </div>
  <svg id="barras-lotes" class="barras" viewBox="0 0 1000 260" role="img" aria-label="Total por lote a la tasa elegida"></svg>
  {_tabla(['Escenario', 'Regla', 'Tasa', 'Total'], [[nombre_escenario(e['escenario']) + (' (oficial)' if e['oficial'] else ''), e['regla'], pct(e['tasa']), entero(e['total'])] for e in d['escenarios']], num={2, 3})}
</section>

<section id="s5"><h2>5 · Segmentos</h2>{_seccion_segmentos(d['segmentos'])}</section>

<section id="s6"><h2>6 · A quién llamar</h2>
  <p>Si el equipo llama en orden de probabilidad, ¿qué parte de los desembolsos esperados alcanza? Cambia la capacidad:</p>
  <div class="campos">
    <label>Asesores <input type="number" id="asesores" min="1" max="2000" value="40"></label>
    <label>Llamadas por día <input type="number" id="llamadas" min="1" max="500" value="30"></label>
    <label>Días hábiles <input type="number" id="dias" min="1" max="31" value="20"></label>
  </div>
  <p id="cobertura-texto" class="grande" aria-live="polite"></p>
  <svg id="curva" class="curva" viewBox="-56 -14 500 300" role="img" aria-label="Curva de cobertura"></svg>
  <h3>Los 100 clientes más propensos</h3>
  <div class="filtros"><label>Lote <select id="filtro-top"><option value="">Todos</option>{''.join(f'<option>{_e(l["lote"])}</option>' for l in lotes['lotes'])}</select></label></div>
  <div class="desliza"><table id="tabla-top"><thead><tr><th scope="col" class="n">#</th><th scope="col">Cliente</th><th scope="col">Lote</th>
    <th scope="col" class="n">Probabilidad</th><th scope="col" class="n">Decil</th><th scope="col">Lo que más la sube</th></tr></thead><tbody></tbody></table></div>
</section>

<section id="s7"><h2>7 · Calidad de datos</h2>{_seccion_calidad(d['calidad'])}</section>
<section id="s8"><h2>8 · Validación del modelo</h2>{_seccion_validacion(d)}</section>
<section id="s9"><h2>9 · Anexo técnico</h2>{_seccion_anexo(d)}</section>
''', datos_js, JS_CORRIDA)


def _pagina(titulo: str, subtitulo: str, meta: str, nav: list[str], cuerpo: str, datos_js: dict, js: str) -> str:
    """Un HTML de un solo archivo: estilos, datos (JSON) y JavaScript embebidos; sin nada de internet."""
    js_datos = json.dumps(datos_js, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    indice = ''.join(f'<li><a href="#s{i + 1}">{_e(t)}</a></li>' for i, t in enumerate(nav))
    return f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(titulo)}</title>
<style>{CSS}</style></head>
<body>
<a class="saltar" href="#s1">Ir al contenido</a>
<header class="cab">
  <div class="marca"><span class="logo" aria-hidden="true"></span>Marea <small>{_e(subtitulo)}</small></div>
  <p class="meta">{meta}</p>
</header>
<nav class="indice" aria-label="Secciones"><ol>{indice}</ol></nav>
<main>
{cuerpo}</main>
<footer>Reto 3 · Tamaño de la oportunidad · v{_e(__version__)}. Este archivo funciona sin internet.</footer>
<script id="datos" type="application/json">{js_datos}</script>
<script>(function () {{ 'use strict';{JS_COMUN}{js}}})();</script>
</body></html>'''


CSS = '''
:root{--tinta:#14213d;--tinta-suave:#4a5a68;--piedra:#6b7b83;--niebla:#eef3f2;--papel:#fbfcfc;--linea:#d3dddc;--marea:#1f7a80;
--marea-honda:#0f5257;--marea-clara:#8fd0c9;--calendula:#f2a541;--calendula-honda:#c97f12;--coral:#c8553d;--verde:#2b8a5e;
--display:'Bricolage Grotesque','Avenir Next',system-ui,sans-serif;--texto:'Instrument Sans','Helvetica Neue',system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--niebla);color:var(--tinta);font:15px/1.55 var(--texto);-webkit-font-smoothing:antialiased}
h2,h3{font-family:var(--display);letter-spacing:-.01em;margin:0 0 12px}h2{font-size:26px}h3{font-size:18px;margin-top:22px}
:focus-visible{outline:3px solid var(--calendula);outline-offset:2px}
.saltar{position:absolute;left:-999px}.saltar:focus{left:12px;top:12px;background:#fff;padding:8px 12px;z-index:9}
.cab{max-width:1180px;margin:0 auto;padding:20px 24px 8px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:center}
.marca{font:800 22px/1 var(--display);display:flex;gap:10px;align-items:center}.marca small{font:500 13px var(--texto);color:var(--piedra)}
.logo{width:22px;height:26px;border:2px solid var(--tinta);border-radius:11px;position:relative;overflow:hidden}
.logo::after{content:'';position:absolute;inset:45% 0 0;background:var(--marea);border-top:3px solid var(--calendula)}
.meta{margin:0;color:var(--piedra);font-size:13px}
.indice{max-width:1180px;margin:0 auto;padding:0 24px}.indice ol{list-style:none;display:flex;flex-wrap:wrap;gap:6px;padding:0;margin:8px 0 16px;counter-reset:s}
.indice a{display:block;font-size:13px;padding:5px 11px;border-radius:99px;background:#fff;border:1px solid var(--linea);color:var(--tinta-suave);text-decoration:none}
.indice a:hover{border-color:var(--marea-clara)}
main{max-width:1180px;margin:0 auto;padding:0 24px 40px;display:grid;gap:18px}
section{background:#fff;border:1px solid var(--linea);border-radius:20px;padding:24px 28px;min-width:0}
.hero{background:var(--papel)}.pregunta{margin:0;color:var(--tinta-suave);font-size:17px}
.cifra{font:800 clamp(64px,10vw,112px)/.95 var(--display);letter-spacing:-.045em;color:var(--marea-honda);margin:6px 0 10px;font-variant-numeric:tabular-nums}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:0 0 14px}
.kpis div{background:#fff;border:1px solid var(--linea);border-radius:14px;padding:10px 14px}.kpis dt{font-size:12.5px;color:var(--piedra)}
.kpis dd{margin:0;font:700 22px var(--display);font-variant-numeric:tabular-nums}
.mensaje{margin:0;padding-left:20px;display:grid;gap:4px;max-width:90ch}.mensaje li::marker{color:var(--calendula-honda);font-weight:700}
.formula{font:500 19px var(--display);border-left:3px solid var(--calendula);padding-left:12px}.formula b{color:var(--marea-honda)}
.formula small{font:13px var(--texto);color:var(--piedra)}
.desliza{overflow-x:auto;margin:8px 0}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th{text-align:left;font-size:12.5px;color:var(--piedra);font-weight:600;padding:8px 10px;border-bottom:1px solid var(--linea);white-space:nowrap}
td{padding:8px 10px;border-bottom:1px solid var(--linea);font-size:14px}.n{text-align:right}
th button{all:unset;cursor:pointer;color:inherit}th button:focus-visible{outline:3px solid var(--calendula)}
th[aria-sort=ascending] button::after{content:' ▲'}th[aria-sort=descending] button::after{content:' ▼'}
tfoot td{font-weight:700;border-bottom:0}
.filtros{display:flex;gap:14px;align-items:center;flex-wrap:wrap;font-size:13.5px;color:var(--tinta-suave)}
input,select,button{font:inherit;color:inherit}
input[type=search],select,.campos input{border:1px solid var(--linea);border-radius:10px;padding:7px 10px;background:#fff}
.control{display:grid;gap:8px;margin:10px 0}.control label{font-weight:600}.control output{font:800 22px var(--display);color:var(--marea-honda);margin-left:8px}
input[type=range]{width:100%;accent-color:var(--calendula-honda)}
.grande{font-size:17px;margin:6px 0}.grande b{font:800 24px var(--display);color:var(--marea-honda)}
.botones{display:flex;flex-wrap:wrap;gap:8px}.botones button{background:#fff;border:1px solid var(--linea);border-radius:12px;padding:7px 12px;cursor:pointer;text-align:left;display:flex;flex-direction:column}
.botones button small{color:var(--piedra);font-size:12px}.botones button[aria-pressed=true]{border-color:var(--tinta);box-shadow:inset 0 0 0 1px var(--tinta)}
svg text{font-family:var(--texto)}.barras{width:100%;height:auto}.barras rect{fill:var(--marea)}.barras .inc{stroke:var(--tinta);stroke-opacity:.5}
.barras text{font-size:12px;fill:var(--piedra)}.barras .v{fill:var(--tinta);font-weight:600}
.segmentos{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px}
.segmento{margin:0;border:1px solid var(--linea);border-radius:14px;padding:14px}.segmento figcaption{font:600 15px var(--display);margin-bottom:8px}
.segmento ul{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.segmento li{display:grid;grid-template-columns:minmax(0,1.2fr) 1fr 54px 60px;gap:8px;align-items:center;font-size:13px}
.segmento .pista{position:relative;height:11px;background:var(--niebla);border-radius:6px}.segmento .pista span{display:block;height:100%;background:var(--marea);border-radius:6px}
.segmento .pista i{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--calendula-honda)}
.segmento .n{text-align:right;font-weight:600}.segmento .c{text-align:right;color:var(--piedra)}
.campos{display:grid;grid-template-columns:repeat(3,minmax(0,160px));gap:10px}.campos label{display:flex;flex-direction:column;font-size:13px;color:var(--piedra)}
.campos input{font:600 18px var(--display);color:var(--tinta)}
.curva{width:100%;max-width:560px;height:auto}.curva .diag{stroke:var(--linea);stroke-dasharray:4 5}.curva .linea{fill:none;stroke:var(--marea);stroke-width:3}
.curva .guia{stroke:var(--calendula-honda);stroke-dasharray:3 4}.curva .punto{fill:var(--calendula);stroke:var(--tinta);stroke-width:1.5}.curva text{font-size:12px;fill:var(--piedra)}
.motivos span{display:inline-block;font-size:12px;background:var(--niebla);border-radius:6px;padding:1px 7px;margin:1px 4px 1px 0}
.aviso{border-radius:12px;padding:10px 14px;font-weight:600}.aviso.ok{background:#e3f4ea;color:var(--verde)}
.aviso.adv{background:#fdf0dc;color:var(--calendula-honda)}.aviso.err{background:#f8e1dc;color:var(--coral)}
.hallazgos{list-style:none;padding:0;display:grid;gap:6px}.hallazgos li{border-left:4px solid var(--linea);padding:6px 12px;background:var(--papel);border-radius:0 10px 10px 0}
.hallazgos li.error{border-color:var(--coral)}.hallazgos li.error b{color:var(--coral)}
.hallazgos li.advertencia{border-color:var(--calendula)}.hallazgos li.advertencia b{color:var(--calendula-honda)}
.hallazgos li.info{border-color:var(--marea-clara)}.hallazgos .archivo{color:var(--piedra)}.hallazgos .sub{margin:4px 0 0;font-size:13px;color:var(--tinta-suave)}
.anexo td:first-child{color:var(--piedra);width:30%}.oculto{position:absolute;left:-9999px}
footer{text-align:center;color:var(--piedra);font-size:12.5px;padding:0 20px 28px}
.kpis dd small{font:500 13px var(--texto);color:var(--piedra)}
.posicion{margin-top:12px}.posicion rect{fill:var(--marea-clara)}.posicion rect.este{fill:var(--marea-honda)}
.posicion .este-t{fill:var(--tinta);font-weight:700}.posicion .ref{stroke:var(--calendula-honda);stroke-dasharray:4 4}.posicion .ref-t{fill:var(--calendula-honda)}
.desliza.alta{max-height:560px;overflow:auto}.desliza.alta thead th{position:sticky;top:0;background:#fff}
@media (max-width:760px){.kpis{grid-template-columns:1fr 1fr}section{padding:18px 16px}main,.cab,.indice{padding-left:12px;padding-right:12px}
.campos{grid-template-columns:repeat(3,minmax(0,1fr))}.segmento li{grid-template-columns:minmax(0,1fr) 70px 48px 52px}}
@media print{.indice,.control input,.botones,.filtros,.campos,.saltar{display:none}section{break-inside:avoid;border:0}body{background:#fff}}
'''

JS_COMUN = r'''
  var D = JSON.parse(document.getElementById('datos').textContent);
  var entero = function (x) { return String(Math.round(x)).replace(/\B(?=(\d{3})+(?!\d))/g, '.'); };
  var pct = function (x, d) { d = d === undefined ? 2 : d; return (x * 100).toFixed(d).replace('.', ',') + ' %'; };
  var dec = function (x, d) { return x.toFixed(d).replace('.', ','); };
  var $ = function (id) { return document.getElementById(id); };
  var NS = 'http://www.w3.org/2000/svg';
  function el(tag, attrs, txt) { var e = document.createElementNS(NS, tag); for (var k in attrs) e.setAttribute(k, attrs[k]); if (txt !== undefined) e.textContent = txt; return e; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function num(id) { return Math.max(1, Math.round(Number($(id).value) || 1)); }
  function capacidad() { return num('asesores') * num('llamadas') * num('dias'); }
  // parte de los desembolsos esperados que se cubre llamando a los k más propensos (curva precalculada)
  function cubre(C, k) {
    var pts = [{ clientes: 0, pct_desembolsos: 0 }].concat(C.curva);
    if (k >= C.clientes) return 1;
    for (var i = 1; i < pts.length; i++) if (k <= pts[i].clientes) {
      var a = pts[i - 1], b = pts[i]; return a.pct_desembolsos + (b.pct_desembolsos - a.pct_desembolsos) * (k - a.clientes) / (b.clientes - a.clientes);
    }
    return 1;
  }
  function dibujarCurva(s, C, k) {
    var Wc = 420, Hc = 240, c = cubre(C, k), az = k / C.clientes;
    s.innerHTML = '';
    var d = 'M0,' + Hc + ' ' + C.curva.map(function (p) { return 'L' + (p.pct_clientes * Wc).toFixed(1) + ',' + (Hc - p.pct_desembolsos * Hc).toFixed(1); }).join(' ');
    s.appendChild(el('line', { x1: 0, y1: Hc, x2: Wc, y2: 0, 'class': 'diag' }));
    s.appendChild(el('path', { d: d, 'class': 'linea' }));
    s.appendChild(el('line', { x1: az * Wc, x2: az * Wc, y1: Hc, y2: Hc - c * Hc, 'class': 'guia' }));
    s.appendChild(el('line', { x1: 0, x2: az * Wc, y1: Hc - c * Hc, y2: Hc - c * Hc, 'class': 'guia' }));
    s.appendChild(el('circle', { cx: az * Wc, cy: Hc - c * Hc, r: 6, 'class': 'punto' }));
    s.appendChild(el('text', { x: 0, y: Hc + 22 }, '0 %'));
    s.appendChild(el('text', { x: Wc, y: Hc + 22, 'text-anchor': 'end' }, '100 % de clientes llamados'));
    s.appendChild(el('text', { x: -8, y: 4, 'text-anchor': 'end' }, '100 %'));
    s.appendChild(el('text', { x: -8, y: Hc, 'text-anchor': 'end' }, '0'));
    s.appendChild(el('text', { x: Wc - 6, y: Hc * 0.3, 'text-anchor': 'end' }, 'al azar'));
    s.setAttribute('aria-label', 'Con ' + pct(az, 0) + ' de los clientes se cubre ' + pct(c, 0) + ' de los desembolsos');
  }
  // tabla ordenable: encabezados con <button data-col>
  function ordenable(tabla, estado, pintar) {
    tabla.querySelectorAll('th button').forEach(function (b) {
      b.addEventListener('click', function () {
        estado.dir = estado.col === b.dataset.col ? -estado.dir : (b.dataset.asc ? 1 : -1); estado.col = b.dataset.col; pintar();
      });
    });
  }
  function marcarOrden(tabla, estado) {
    tabla.querySelectorAll('th').forEach(function (th) {
      var b = th.querySelector('button'); th.setAttribute('aria-sort', b && b.dataset.col === estado.col ? (estado.dir > 0 ? 'ascending' : 'descending') : 'none');
    });
  }
'''

JS_CORRIDA = r'''
  // ---------------- lotes + escenarios (rejilla precalculada)
  var idx = Number($('tasa').value), orden = { col: 'lote', dir: 1 };
  function filasLotes() {
    var f = D.rejilla[idx];
    return D.lotes.map(function (l, i) {
      return { lote: l.lote, clientes: l.clientes, esperado: f.esperados[i], total: f.totales[i], inc: f.inc[i], tasa: f.esperados[i] / l.clientes };
    });
  }
  function pintarLotes() {
    var f = D.rejilla[idx], filas = filasLotes(), q = $('filtro-lote').value.trim().toUpperCase();
    var vis = filas.filter(function (r) { return !q || r.lote.toUpperCase().indexOf(q) >= 0; });
    vis.sort(function (a, b) { var x = a[orden.col], y = b[orden.col]; return (x < y ? -1 : x > y ? 1 : 0) * orden.dir; });
    $('tabla-lotes').tBodies[0].innerHTML = vis.map(function (r) {
      return '<tr><td>' + esc(r.lote) + '</td><td class="n">' + entero(r.clientes) + '</td><td class="n">' + dec(r.esperado, 1) +
        '</td><td class="n"><b>' + entero(r.total) + '</b></td><td class="n">±' + entero(r.inc) + '</td><td class="n">' + pct(r.tasa) + '</td></tr>';
    }).join('');
    var s = function (k) { return vis.reduce(function (a, r) { return a + r[k]; }, 0); };
    var cli = s('clientes'), esp = s('esperado');
    $('tabla-lotes').tFoot.innerHTML = '<tr><td>' + (q ? 'Filtrados' : 'Total') + '</td><td class="n">' + entero(cli) + '</td><td class="n">' + dec(esp, 1) +
      '</td><td class="n">' + entero(s('total')) + '</td><td class="n">±' + entero(Math.sqrt(vis.reduce(function (a, r) { return a + r.inc * r.inc; }, 0))) +
      '</td><td class="n">' + (cli ? pct(esp / cli) : '—') + '</td></tr>';
    $('resumen-lotes').textContent = vis.length + ' de ' + filas.length + ' lotes';
    marcarOrden($('tabla-lotes'), orden);
    document.querySelectorAll('[data-tasa-actual]').forEach(function (e) { e.textContent = pct(f.tasa); });
  }
  function pintarEscenario() {
    var f = D.rejilla[idx], total = f.totales.reduce(function (a, b) { return a + b; }, 0);
    var inc = Math.sqrt(f.inc.reduce(function (a, b) { return a + b * b; }, 0));
    $('tasa-valor').textContent = pct(f.tasa);
    $('tasa').setAttribute('aria-valuetext', pct(f.tasa) + ': ' + entero(total) + ' desembolsos');
    var nombre = f.escenario ? D.escenarios.filter(function (e) { return e.escenario === f.escenario; })[0].nombre : null;
    $('tasa-total').innerHTML = '<b>' + entero(total) + '</b> desembolsos ±' + entero(inc) + (nombre ? ' · escenario «' + esc(nombre) + '»' : '');
    document.querySelectorAll('.botones button').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.escenario === f.escenario)); });
    var svg = $('barras-lotes'); svg.innerHTML = '';
    var W = 1000, H = 260, X0 = 40, Y0 = 16, Y1 = 220, n = f.totales.length, paso = (W - X0) / n;
    var mx = 0; D.rejilla.forEach(function (r) { r.totales.forEach(function (t, i) { mx = Math.max(mx, t + r.inc[i]); }); });
    var y = function (v) { return Y1 - v / mx * (Y1 - Y0); };
    f.totales.forEach(function (t, i) {
      var x = X0 + i * paso + paso * 0.18, w = paso * 0.64;
      svg.appendChild(el('rect', { x: x, y: y(t), width: w, height: Y1 - y(t), rx: 4 }));
      svg.appendChild(el('line', { x1: x + w / 2, x2: x + w / 2, y1: y(t + f.inc[i]), y2: y(Math.max(0, t - f.inc[i])), 'class': 'inc' }));
      svg.appendChild(el('text', { x: x + w / 2, y: y(t + f.inc[i]) - 5, 'text-anchor': 'middle', 'class': 'v' }, entero(t)));
      svg.appendChild(el('text', { x: x + w / 2, y: Y1 + 18, 'text-anchor': 'middle' }, D.lotes[i].lote));
    });
    svg.setAttribute('aria-label', 'Total por lote a la tasa de ' + pct(f.tasa) + ': ' + entero(total) + ' en total');
    pintarLotes();
  }
  $('tasa').addEventListener('input', function (e) { idx = Number(e.target.value); pintarEscenario(); });
  document.querySelectorAll('.botones button').forEach(function (b) {
    b.addEventListener('click', function () {
      D.rejilla.forEach(function (r, i) { if (r.escenario === b.dataset.escenario) idx = i; });
      $('tasa').value = idx; pintarEscenario();
    });
  });
  ordenable($('tabla-lotes'), orden, pintarLotes);
  $('filtro-lote').addEventListener('input', pintarLotes);

  // ---------------- cobertura con capacidad editable
  function pintarCobertura() {
    var C = D.cobertura, k = Math.min(capacidad(), C.clientes), c = cubre(C, k), az = k / C.clientes;
    $('cobertura-texto').innerHTML = '<b>' + entero(k) + '</b> contactos alcanzan a <b>' + pct(c, 0) + '</b> de los ' + entero(C.esperados) +
      ' desembolsos esperados (≈ ' + entero(c * C.esperados) + '). Llamando al azar serían ' + pct(az, 0) + '.';
    dibujarCurva($('curva'), C, k);
  }
  ['asesores', 'llamadas', 'dias'].forEach(function (id) { $(id).addEventListener('input', pintarCobertura); });

  // ---------------- top 100
  function pintarTop() {
    var l = $('filtro-top').value;
    var filas = D.top.filter(function (c) { return !l || c.lote === l; });
    $('tabla-top').tBodies[0].innerHTML = filas.length ? filas.map(function (c) {
      return '<tr><td class="n">' + entero(c.rk) + '</td><td>' + esc(c.id) + '</td><td>' + esc(c.lote) + '</td><td class="n"><b>' + pct(c.p, 0) +
        '</b></td><td class="n">' + c.decil + '</td><td class="motivos">' + c.motivos.map(function (m) { return '<span>' + esc(m) + '</span>'; }).join('') + '</td></tr>';
    }).join('') : '<tr><td colspan="6">Ningún cliente de este lote está entre los 100 más propensos. La lista completa está en el CSV de clientes.</td></tr>';
  }
  $('filtro-top').addEventListener('change', pintarTop);

  pintarEscenario(); pintarCobertura(); pintarTop();
  pintarEscenario(); pintarCobertura(); pintarTop();
'''


# ---------------------------------------------------------------- Excel
TINTA, MAREA, CORAL, CALENDULA = '14213D', '0F5257', 'C8553D', 'F2A541'
ENT, DEC1, PCT2 = '#,##0', '#,##0.0', '0.00%'          # Excel en español los muestra como 13.535 · 1.234,5 · 19,83 %


def _libro():
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def _hoja(wb, nombre: str, cab: list[str], filas: list[list], formatos: dict[int, str] | None = None,
          anchos: dict[int, int] | None = None, filtro: bool = False):
    """Hoja con encabezado de color y congelado, formatos por columna, anchos ajustados y, si se pide, filtros."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    ws = wb.create_sheet(nombre)
    ws.append(cab)
    for c in ws[1]:
        c.fill, c.font = PatternFill('solid', fgColor=MAREA), Font(bold=True, color='FFFFFF')
        c.alignment = Alignment(vertical='center', wrap_text=True)
    for f in filas:
        ws.append(f)
    for j, fmt in (formatos or {}).items():
        for (celda,) in ws.iter_rows(min_row=2, min_col=j + 1, max_col=j + 1):
            celda.number_format = fmt
    for j in range(len(cab)):
        muestra = [cab[j]] + [f[j] for f in filas[:300] if j < len(f)]
        ancho = (anchos or {}).get(j) or min(60, max(10, max(len(str(v)) for v in muestra) + 2))
        ws.column_dimensions[get_column_letter(j + 1)].width = ancho
    ws.freeze_panes = 'A2'
    if filtro and filas:
        ws.auto_filter.ref = f'A1:{get_column_letter(len(cab))}{len(filas) + 1}'
    return ws


def _escala_probabilidad(ws, columna: int, filas: int) -> None:
    """Formato condicional: de blanco a marea según la probabilidad."""
    from openpyxl.formatting.rule import ColorScaleRule
    from openpyxl.utils import get_column_letter
    if filas:
        letra = get_column_letter(columna + 1)
        ws.conditional_formatting.add(f'{letra}2:{letra}{filas + 1}', ColorScaleRule(
            start_type='min', start_color='FFFFFF', mid_type='percentile', mid_value=50, mid_color='D9EEEB',
            end_type='max', end_color='1F7A80'))


def _pestanas(wb) -> None:
    for w in wb.worksheets:
        w.sheet_properties.tabColor = {'Resumen': CALENDULA, 'Calidad de datos': CORAL}.get(w.title, TINTA)


DICCIONARIO_CLIENTES = [
    ['Clientes', 'Probabilidad', 'Probabilidad de que el cliente reciba un desembolso de consumo el mes siguiente, a la tasa del informe.'],
    ['Clientes', 'Ranking', '1 = el cliente más propenso (el orden no cambia con la tasa).'],
    ['Clientes', 'Decil', '1 = el 10 % más propenso de todos los clientes; 10 = el 10 % menos propenso.'],
    ['Clientes', 'Motivo 1 a 3', 'Las variables que más suben la probabilidad de ese cliente (contribuciones SHAP), con su valor.'],
]


def excel(d: dict, clientes: pd.DataFrame, ruta: Path) -> Path:
    from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = _libro()

    def hoja(*a, **k):
        return _hoja(wb, *a, **k)

    of, n, lotes = d['oficial'], d['nivel'], d['lotes']
    msg = mensaje_principal(d)
    # Resumen
    ws = hoja('Resumen', ['Dato', 'Valor'], [
        ['Total estimado (escenario oficial)', of['total']], ['Tasa estimada', of['tasa']],
        ['Escenario oficial', nombre_escenario(of['escenario'])], ['Clientes evaluados', d['salud']['clientes']],
        ['Lotes', d['salud']['lotes']], ['Corte de la prueba', n.get('corte_prueba') or ''],
        ['Mes que se estima', mes_objetivo(n.get('corte_prueba'))],
        ['Margen por azar (total, ±)', lotes['incertidumbre_total']],
        ['Rango por escenarios', ' – '.join(entero(x) for x in (min(e['total'] for e in d['escenarios'] if e['escenario'] != 'pico'),
                                                               max(e['total'] for e in d['escenarios'] if e['escenario'] != 'pico')))],
        ['Mes base', f'{n["mes_base"]} ({mes_corte(n["mes_base"])})'], ['Tasa del mes base', n['tasa_base']],
        ['Factor de composición', n['factor_composicion']], ['Tasa estimada por la regla', n['tasa_estimada']],
        ['Meses atípicos excluidos', ', '.join(m['mes'] for m in n['meses'] if not m['normal']) or 'ninguno'],
        ['Mensaje 1', msg[0]], ['Mensaje 2', msg[1]], ['Mensaje 3', msg[2]],
        ['Corrida', (d['corrida'] or {}).get('id') or 'modelo vigente'], ['Generado', d['generado']],
    ], anchos={0: 36, 1: 110})
    for fila in ws.iter_rows(min_row=2):
        dato, val = fila
        if isinstance(val.value, float) and 0 < val.value < 1 and 'Tasa' in str(dato.value):
            val.number_format = PCT2
        elif isinstance(val.value, (int, float)):
            val.number_format = '0.0000' if 'Factor' in str(dato.value) else ENT
        val.alignment = Alignment(wrap_text=True, vertical='top', horizontal='left')
    ws['B2'].font = Font(bold=True, size=14, color=MAREA)

    # Lotes
    filas = [[l['lote'], l['clientes'], l['esperado'], l['total'], l['incertidumbre'], l['tasa_lote']] for l in lotes['lotes']]
    k = len(filas) + 1
    filas.append(['Total', f'=SUM(B2:B{k})', f'=SUM(C2:C{k})', f'=SUM(D2:D{k})', lotes['incertidumbre_total'], f'=C{k + 1}/B{k + 1}'])
    ws = hoja('Lotes', ['Lote', 'Clientes', 'Esperado (suma de probabilidades)', 'Total estimado', '± Incertidumbre', 'Tasa del lote'],
              filas, {1: ENT, 2: DEC1, 3: ENT, 4: DEC1, 5: PCT2}, anchos={2: 20, 4: 16}, filtro=False)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)

    # Escenarios (+ totales por lote de cada escenario)
    lotes_ids = [l['lote'] for l in lotes['lotes']]
    esc_filas = []
    for e in d['escenarios']:
        fila = next(r for r in d['rejilla'] if r['escenario'] == e['escenario'])
        esc_filas.append([e['escenario'], nombre_escenario(e['escenario']), e['regla'], e['tasa'], e['total'],
                          'sí' if e['oficial'] else ''] + fila['totales'])
    hoja('Escenarios', ['Escenario', 'Nombre', 'Regla', 'Tasa', 'Total', 'Oficial'] + lotes_ids, esc_filas,
         {3: PCT2, 4: ENT, **{6 + i: ENT for i in range(len(lotes_ids))}})

    # Segmentos
    seg = [[s['titulo'], g['grupo'], g['clientes'], g['pct_clientes'], g['esperados'], g['tasa']]
           for s in d['segmentos']['segmentos'] for g in s['grupos']]
    ws = hoja('Segmentos', ['Segmento', 'Grupo', 'Clientes', '% de clientes', 'Desembolsos esperados', 'Tasa esperada'], seg,
              {2: ENT, 3: PCT2, 4: DEC1, 5: PCT2}, filtro=True)
    if seg:
        ws.conditional_formatting.add(f'F2:F{len(seg) + 1}', ColorScaleRule(start_type='min', start_color='FFFFFF', end_type='max', end_color='8FD0C9'))

    # Clientes priorizados (todos)
    cols = list(clientes.columns)
    nombres = {'probabilidad': 'Probabilidad', 'ranking': 'Ranking', 'decil': 'Decil', 'motivo_1': 'Motivo 1', 'motivo_2': 'Motivo 2',
               'motivo_3': 'Motivo 3'}
    filas = clientes.astype(object).where(clientes.notna(), '').values.tolist()
    j_p = cols.index('probabilidad')
    ws = hoja('Clientes priorizados', [nombres.get(c, c) for c in cols], filas,
              {j_p: '0.0%', cols.index('ranking'): ENT}, anchos={cols.index(f'motivo_{i}'): 42 for i in (1, 2, 3) if f'motivo_{i}' in cols},
              filtro=True)
    letra_d, ult = get_column_letter(cols.index('decil') + 1), len(filas) + 1
    _escala_probabilidad(ws, j_p, len(filas))
    ws.conditional_formatting.add(f'{letra_d}2:{letra_d}{ult}', CellIsRule(operator='equal', formula=['1'],
                                                                           fill=PatternFill('solid', fgColor='FDE7C4'), font=Font(bold=True)))

    # Calidad de datos
    cal = d['calidad'] or {'hallazgos': [], 'archivos': {}}
    filas = [[{'error': 'Error', 'advertencia': 'Advertencia', 'info': 'Dato'}[h['nivel']], h['archivo'].replace('_', ' '), h['mensaje']]
             for h in cal['hallazgos']]
    filas += [['Dato', rol.replace('_', ' '), f'{a["nombre"]}: {entero(a["filas"])} filas, {a["columnas"]} columnas, {a["formato"].upper()}'
               + (f' ({a["separador"]}, {a["codificacion"]})' if a.get('separador') else '') + f', huella {a.get("huella", "")}']
              for rol, a in cal['archivos'].items()]
    filas += [['Vacíos', rol.replace('_', ' '), f'{v["variable"]}: {pct(v["pct"], 1)} vacío'] for rol, a in cal['archivos'].items()
              for v in a.get('vacios', [])[:15]]
    ws = hoja('Calidad de datos', ['Nivel', 'Archivo', 'Mensaje'], filas, anchos={0: 14, 1: 16, 2: 120}, filtro=True)
    if filas:
        rango = f'A2:A{len(filas) + 1}'
        ws.conditional_formatting.add(rango, CellIsRule(operator='equal', formula=['"Error"'], fill=PatternFill('solid', fgColor='F8E1DC'),
                                                        font=Font(bold=True, color=CORAL)))
        ws.conditional_formatting.add(rango, CellIsRule(operator='equal', formula=['"Advertencia"'], fill=PatternFill('solid', fgColor='FDF0DC'),
                                                        font=Font(bold=True, color='C97F12')))
    for (c,) in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        c.alignment = Alignment(wrap_text=True, vertical='top')

    # Diccionario de columnas
    dic = [
        ['Lotes', 'Lote', 'Identificador del lote (ID_LOTE).'], ['Lotes', 'Clientes', 'Clientes de la prueba asignados al lote.'],
        ['Lotes', 'Esperado', 'Suma de las probabilidades de sus clientes: el número esperado de desembolsos, con decimales.'],
        ['Lotes', 'Total estimado', 'Esperado llevado a entero con el método de mayor resto (el total de los lotes cuadra exacto). Es lo que se envía.'],
        ['Lotes', '± Incertidumbre', 'Desviación por puro azar del lote (raíz de la suma de p·(1−p)): aunque la tasa fuera exacta, el real se mueve así.'],
        ['Lotes', 'Tasa del lote', 'Esperado / clientes.'],
        ['Escenarios', 'Tasa', 'Tasa del mes usada en el escenario. La regla: tasa del mes base × factor de composición, más el ajuste del escenario.'],
        ['Escenarios', 'Total', 'Suma de los totales por lote a esa tasa.'],
        ['Segmentos', 'Tasa esperada', 'Probabilidad media de los clientes del grupo (con la tasa oficial).'],
        ['Segmentos', 'Desembolsos esperados', 'Suma de las probabilidades del grupo.'],
        *[['Clientes priorizados', *f[1:]] for f in DICCIONARIO_CLIENTES],
        ['Calidad de datos', 'Nivel', 'Error: impide procesar. Advertencia: se procesa, pero conviene revisar. Dato: información útil.'],
    ]
    imp = {v['variable']: v['importancia_pct'] for v in d['variables']}
    pre_vars = (d['calidad'] or {}).get('archivos', {}).get('prueba', {}).get('vista_previa', {}).get('columnas', [])
    for v in [x for x in pre_vars if x not in (d['columnas']['id'], 'FECHA')] or list(imp):
        dic.append(['Variables del modelo', v, etiqueta(v) + (f' · importancia {dec(imp[v], 1)} %' if v in imp else '')])
    hoja('Diccionario de columnas', ['Hoja', 'Columna', 'Descripción'], dic, anchos={0: 22, 1: 36, 2: 110}, filtro=True)

    _pestanas(wb)
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


# ================================================================ informe de un lote (para su supervisor)
def _ordinal(n: int) -> str:
    return f'{n}.º'


def reunir_lote(sv: Servicio, lote: str, escenario: str | None = None, tasa: float | None = None,
                corrida: str | None = None) -> dict:
    """Todo lo que lleva el informe de un lote, a la tasa o el escenario que mira el analista.
    Los totales por lote son los mismos de los tubos (redondeo de mayor resto sobre los 20 lotes)."""
    nombre, t = sv.tasa(escenario, tasa)
    todos = sv.lotes(escenario, tasa)
    filas = todos['lotes']
    fila = next(l for l in filas if l['lote'] == lote)
    i = [l['lote'] for l in filas].index(lote)
    orden = sorted(filas, key=lambda l: -l['tasa_lote'])
    posicion = [l['lote'] for l in orden].index(lote) + 1
    prom_esp = sum(l['esperado'] for l in filas) / len(filas)

    escenarios = sv.escenarios()
    esc_lote = []
    for e in escenarios:
        fl = next(l for l in sv.lotes(e['escenario'])['lotes'] if l['lote'] == lote)
        esc_lote.append({**e, 'nombre': nombre_escenario(e['escenario']), 'total_lote': fl['total'],
                         'esperado_lote': fl['esperado'], 'inc_lote': fl['incertidumbre'], 'total_corrida': e['total']})
    rejilla = [{'tasa': f['tasa'], 'total': f['totales'][i], 'esperado': f['esperados'][i], 'inc': f['inc'][i],
                'total_corrida': sum(f['totales']), 'escenario': f['escenario']} for f in _rejilla_informe(sv, escenarios)]
    if tasa is not None and not any(abs(f['tasa'] - t) < 1e-6 for f in rejilla):        # la tasa exacta que eligió
        rejilla.append({'tasa': t, 'total': fila['total'], 'esperado': fila['esperado'], 'inc': fila['incertidumbre'],
                        'total_corrida': todos['total'], 'escenario': None})
        rejilla.sort(key=lambda f: f['tasa'])
    inicio = min(range(len(rejilla)), key=lambda k: abs(rejilla[k]['tasa'] - t))

    cola = sv.cola_lote(lote, escenario, tasa)
    top = cola.head(100)
    conteo: dict[str, dict] = {}
    for k in (1, 2, 3):
        for m in top[f'motivo_{k}']:
            if m:
                e = conteo.setdefault(m.split(': ')[0], {'clientes': 0, 'primero': 0})
                e['clientes'] += 1
                e['primero'] += k == 1
    motivos_top = sorted(({'etiqueta': k, **v, 'pct': v['clientes'] / max(len(top), 1)} for k, v in conteo.items()),
                         key=lambda m: (-m['clientes'], -m['primero']))
    m = sv.art.manifiesto
    return {
        'lote': lote, 'corrida': corrida, 'escenario': nombre if tasa is None else None, 'tasa': t,
        'vista': nombre if tasa is None else f'tasa_{t * 100:.2f}',
        'vista_texto': f'escenario «{nombre_escenario(nombre)}» ({pct(t)})' if tasa is None else f'tasa elegida {pct(t)}',
        'corte': sv.pred.corte, 'mes': mes_objetivo(sv.pred.corte),
        'resumen': {**fila, 'tasa_total': sum(l['esperado'] for l in filas) / sum(l['clientes'] for l in filas),
                    'total_corrida': todos['total'], 'n_lotes': len(filas), 'posicion': posicion,
                    'promedio_esperado': prom_esp, 'promedio_tasa': sum(l['tasa_lote'] for l in filas) / len(filas)},
        'lotes': [{'lote': l['lote'], 'tasa_lote': l['tasa_lote'], 'total': l['total']} for l in filas],
        'escenarios': esc_lote, 'rejilla': rejilla, 'inicio': inicio,
        'cola': cola, 'cobertura': sv.cobertura(escenario, tasa, lote=lote), 'perfil': sv.segmentos(escenario, tasa, lote=lote),
        'motivos_top': motivos_top, 'n_top': len(top),
        'anexo': {'version': m.get('version_solucion') or __version__, 'modelo_creado': m.get('creado'),
                  'huella_config': m.get('huella_config'), 'generado': datetime.now().astimezone().isoformat(timespec='seconds')},
        'columnas': {'id': sv.c.id, 'lote': sv.c.lote},
    }


def resumen_lote(d: dict) -> list[str]:
    r = d['resumen']
    dif = (r['tasa_lote'] - r['tasa_total']) * 100
    lado = 'por encima' if dif > 0.005 else 'por debajo' if dif < -0.005 else 'en'
    return [
        f'El lote {d["lote"]} tiene {entero(r["clientes"])} clientes y se esperan {entero(r["total"])} desembolsos en {d["mes"]} '
        f'({dec(r["esperado"], 1)} sin redondear), con un margen por azar de ±{entero(r["incertidumbre"])}.',
        f'Su tasa esperada es {pct(r["tasa_lote"])}, {dec(abs(dif), 2) + " pts " if lado != "en" else ""}{lado} '
        f'{"de" if lado != "en" else "línea con"} la tasa de todos los lotes ({pct(r["tasa_total"])}): '
        f'{_ordinal(r["posicion"])} de {r["n_lotes"]} lotes, de mayor a menor tasa.',
        f'Llamando primero a los más propensos, {entero(d["cobertura"]["contactos_50"])} contactos cubren la mitad de los '
        f'desembolsos esperados del lote y {entero(d["cobertura"]["contactos_80"])}, el 80 %.',
    ]


def _barras_lotes(d: dict) -> str:
    """SVG estático: tasa esperada de cada lote, con el lote del informe resaltado y la tasa total marcada."""
    ls, r = d['lotes'], d['resumen']
    W, X0, Y0, Y1 = 1000, 44, 12, 150
    mx = max(l['tasa_lote'] for l in ls) * 1.12
    y = lambda v: Y1 - v / mx * (Y1 - Y0)
    paso = (W - X0) / len(ls)
    partes = [f'<line x1="{X0}" x2="{W}" y1="{y(r["tasa_total"]):.1f}" y2="{y(r["tasa_total"]):.1f}" class="ref"/>',
              f'<text x="{W}" y="{y(r["tasa_total"]) - 5:.1f}" text-anchor="end" class="ref-t">todos: {pct(r["tasa_total"])}</text>']
    for k, l in enumerate(ls):
        x, w = X0 + k * paso + paso * 0.2, paso * 0.6
        este = l['lote'] == d['lote']
        partes.append(f'<rect x="{x:.1f}" y="{y(l["tasa_lote"]):.1f}" width="{w:.1f}" height="{Y1 - y(l["tasa_lote"]):.1f}" rx="3"'
                      f'{" class=este" if este else ""}/><text x="{x + w / 2:.1f}" y="{Y1 + 16}" text-anchor="middle"'
                      f'{" class=este-t" if este else ""}>{_e(l["lote"])}</text>')
    return (f'<svg class="barras posicion" viewBox="0 0 {W} 175" role="img" aria-label="Tasa esperada por lote: '
            f'{_e(d["lote"])} es el {_ordinal(r["posicion"])} de {r["n_lotes"]}">{"".join(partes)}</svg>')


def html_lote(d: dict) -> str:
    r, cob = d['resumen'], d['cobertura']
    c = d['cola']
    filas_cola = [[int(x.ranking_lote), int(x.ranking_global), str(getattr(x, d['columnas']['id'])), round(float(x.probabilidad), 4),
                   int(x.decil), [m for m in (x.motivo_1, x.motivo_2, x.motivo_3) if m]] for x in c.itertuples(index=False)]
    datos_js = {'rejilla': d['rejilla'], 'escenarios': [{'escenario': e['escenario'], 'nombre': e['nombre']} for e in d['escenarios']],
                'cobertura': cob, 'cola': filas_cola, 'lote': d['lote']}
    nav = ['Resumen', 'Escenarios', 'Cola de llamadas', 'Capacidad', 'Perfil del lote', 'Motivos más frecuentes', 'Anexo']
    titulo = f'Lote {d["lote"]} · {entero(r["total"])} desembolsos estimados en {d["mes"]}'
    meta = f'Corrida {_e(d["corrida"] or "modelo vigente")} · {_e(d["vista_texto"])} · corte {_e(d["corte"] or "")}'
    dif = (r['tasa_lote'] - r['tasa_total']) * 100
    motivos = _tabla(['Motivo', 'Clientes del top 100', '%', 'Como motivo principal'],
                     [[m['etiqueta'], m['clientes'], pct(m['pct'], 0), m['primero']] for m in d['motivos_top']], num={1, 2, 3}) \
        if d['motivos_top'] else '<p>Ningún motivo sube la probabilidad de estos clientes.</p>'
    escenarios = _tabla(['Escenario', 'Tasa', f'Total del lote {d["lote"]}', 'Esperado', '± Azar', 'Total de la corrida'],
                        [[e['nombre'] + (' (oficial)' if e['oficial'] else ''), pct(e['tasa']), entero(e['total_lote']),
                          dec(e['esperado_lote'], 1), f'±{entero(e["inc_lote"])}', entero(e['total_corrida'])] for e in d['escenarios']],
                        num={1, 2, 3, 4, 5})
    a = d['anexo']
    anexo = _tabla(['Dato', 'Valor'], [['Lote', d['lote']], ['Corrida', d['corrida'] or 'modelo vigente'],
                                       ['Escenario o tasa usados', d['vista_texto']], ['Versión de la solución', a['version']],
                                       ['Modelo entrenado el', str(a['modelo_creado'] or '')], ['Huella de la configuración', a['huella_config'] or ''],
                                       ['Corte de la prueba', d['corte'] or ''], ['Informe generado', a['generado']]], clase='anexo')
    cuerpo = f'''<section id="s1" class="hero">
  <h2>1 · Resumen del lote {_e(d["lote"])}</h2>
  <p class="pregunta">¿Cuántos clientes del lote {_e(d["lote"])} recibirán un desembolso de consumo en {_e(d["mes"])}?</p>
  <p class="cifra" id="total-lote">{entero(r["total"])}</p>
  <dl class="kpis">
    <div><dt>Clientes del lote</dt><dd>{entero(r["clientes"])}</dd></div>
    <div><dt>Esperado (decimal)</dt><dd>{dec(r["esperado"], 1)}</dd></div>
    <div><dt>Margen por azar del lote</dt><dd>±{entero(r["incertidumbre"])}</dd></div>
    <div><dt>Tasa del lote · todos</dt><dd>{pct(r["tasa_lote"])} · {pct(r["tasa_total"])}</dd></div>
    <div><dt>Posición entre {r["n_lotes"]} lotes</dt><dd>{_ordinal(r["posicion"])} <small>({"+" if dif >= 0 else "−"}{dec(abs(dif), 2)} pts)</small></dd></div>
    <div><dt>Esperado frente al promedio</dt><dd>{"+" if r["esperado"] >= r["promedio_esperado"] else "−"}{dec(abs(r["esperado"] - r["promedio_esperado"]), 1)}</dd></div>
  </dl>
  <ol class="mensaje">{"".join(f"<li>{_e(x)}</li>" for x in resumen_lote(d))}</ol>
  {_barras_lotes(d)}
</section>

<section id="s2"><h2>2 · Escenarios</h2>
  <p>El total del lote con cada tasa del mes. Mueve el control para probar cualquier tasa entre 15 % y 30 % (rejilla precalculada).</p>
  <div class="control">
    <label for="tasa">Tasa del mes <output id="tasa-valor" for="tasa">{pct(d["tasa"])}</output></label>
    <input type="range" id="tasa" min="0" max="{len(d["rejilla"]) - 1}" step="1" value="{d["inicio"]}" aria-describedby="tasa-total">
    <p id="tasa-total" class="grande" aria-live="polite"></p>
    <div class="botones" role="group" aria-label="Ir a un escenario">{"".join(f'<button type="button" data-escenario="{_e(e["escenario"])}">{_e(e["nombre"])}<small>{pct(e["tasa"])} · {entero(e["total_lote"])}</small></button>' for e in d["escenarios"])}</div>
  </div>
  {escenarios}
</section>

<section id="s3"><h2>3 · Cola de llamadas del lote</h2>
  <p>Los {entero(len(c))} clientes del lote, de mayor a menor probabilidad (a la {_e(d["vista_texto"])}). Toca un encabezado para ordenar.</p>
  <div class="filtros">
    <label>Buscar cliente <input type="search" id="buscar" placeholder="ID"></label>
    <label>Decil <select id="decil"><option value="">Todos</option>{"".join(f"<option>{k}</option>" for k in range(1, 11))}</select></label>
    <label>Probabilidad mínima (%) <input type="number" id="pmin" min="0" max="100" step="1" value="0" style="width:80px"></label>
    <span id="cuenta" aria-live="polite"></span>
  </div>
  <div class="desliza alta"><table id="tabla-cola" class="ordenable"><caption class="oculto">Cola de llamadas del lote</caption>
    <thead><tr><th scope="col" class="n"><button data-col="0" data-asc="1"># lote</button></th><th scope="col" class="n"><button data-col="1" data-asc="1"># global</button></th>
      <th scope="col"><button data-col="2" data-asc="1">Cliente</button></th><th scope="col" class="n"><button data-col="3">Probabilidad</button></th>
      <th scope="col" class="n"><button data-col="4" data-asc="1">Decil</button></th><th scope="col">Lo que más la sube</th></tr></thead><tbody></tbody></table></div>
  <noscript><p>Activa JavaScript para ver la cola; también está en el Excel y en el CSV del lote.</p></noscript>
</section>

<section id="s4"><h2>4 · Capacidad del equipo</h2>
  <p>Si el equipo llama a los clientes del lote en orden de probabilidad, ¿qué parte de sus desembolsos esperados alcanza?</p>
  <div class="campos">
    <label>Asesores <input type="number" id="asesores" min="1" max="500" value="2"></label>
    <label>Llamadas por día <input type="number" id="llamadas" min="1" max="500" value="30"></label>
    <label>Días hábiles <input type="number" id="dias" min="1" max="31" value="20"></label>
  </div>
  <p id="cobertura-texto" class="grande" aria-live="polite"></p>
  <p>Para cubrir el <b>50 %</b> hacen falta <b>{entero(cob["contactos_50"])}</b> contactos; para el <b>80 %</b>, <b>{entero(cob["contactos_80"])}</b>
    (de {entero(cob["clientes"])} clientes).</p>
  <svg id="curva" class="curva" viewBox="-56 -14 500 300" role="img" aria-label="Curva de cobertura del lote"></svg>
</section>

<section id="s5"><h2>5 · Perfil del lote</h2>{_seccion_segmentos(d["perfil"], f'<p>Tasa esperada del lote: <b>{pct(d["perfil"]["tasa_general"])}</b> (todos los lotes: {pct(d["perfil"]["tasa_total"])}). Cada barra es la probabilidad media del grupo en este lote; la línea marca la del mismo grupo en todos los lotes. A la derecha, cuántos clientes del lote hay en el grupo.</p>')}</section>

<section id="s6"><h2>6 · Motivos más frecuentes entre los {d["n_top"]} primeros</h2>
  <p>Qué variables explican la prioridad de los clientes que conviene llamar primero (cada cliente aporta sus 3 motivos).</p>
  {motivos}
</section>

<section id="s7"><h2>7 · Anexo</h2>{anexo}</section>
'''
    return _pagina(titulo, f'Informe del lote {d["lote"]}', meta, nav, cuerpo, datos_js, JS_LOTE)


JS_LOTE = r'''
  // ---------------- escenarios del lote (rejilla precalculada)
  var idx = Number($('tasa').value);
  function pintarEscenario() {
    var f = D.rejilla[idx];
    $('tasa-valor').textContent = pct(f.tasa);
    var nombre = f.escenario ? D.escenarios.filter(function (e) { return e.escenario === f.escenario; })[0].nombre : null;
    $('tasa-total').innerHTML = 'Lote ' + esc(D.lote) + ': <b>' + entero(f.total) + '</b> desembolsos (' + dec(f.esperado, 1) + ') ±' + entero(f.inc) +
      ' · todos los lotes: ' + entero(f.total_corrida) + (nombre ? ' · escenario «' + esc(nombre) + '»' : '');
    $('tasa').setAttribute('aria-valuetext', pct(f.tasa) + ': ' + entero(f.total) + ' desembolsos en el lote');
    document.querySelectorAll('.botones button').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.escenario === f.escenario)); });
  }
  $('tasa').addEventListener('input', function (e) { idx = Number(e.target.value); pintarEscenario(); });
  document.querySelectorAll('.botones button').forEach(function (b) {
    b.addEventListener('click', function () {
      D.rejilla.forEach(function (r, i) { if (r.escenario === b.dataset.escenario) idx = i; });
      $('tasa').value = idx; pintarEscenario();
    });
  });

  // ---------------- cola: búsqueda, filtros y orden
  var orden = { col: '0', dir: 1 };
  function pintarCola() {
    var q = $('buscar').value.trim().toUpperCase(), dc = $('decil').value, pm = (Number($('pmin').value) || 0) / 100;
    var c = Number(orden.col);
    var vis = D.cola.filter(function (r) { return (!q || r[2].toUpperCase().indexOf(q) >= 0) && (!dc || r[4] === Number(dc)) && r[3] >= pm; });
    vis.sort(function (a, b) { var x = a[c], y = b[c]; return (x < y ? -1 : x > y ? 1 : 0) * orden.dir; });
    $('tabla-cola').tBodies[0].innerHTML = vis.map(function (r) {
      return '<tr><td class="n">' + entero(r[0]) + '</td><td class="n">' + entero(r[1]) + '</td><td>' + esc(r[2]) + '</td><td class="n"><b>' + pct(r[3], 1) +
        '</b></td><td class="n">' + r[4] + '</td><td class="motivos">' + r[5].map(function (m) { return '<span>' + esc(m) + '</span>'; }).join('') + '</td></tr>';
    }).join('') || '<tr><td colspan="6">Ningún cliente cumple los filtros.</td></tr>';
    $('cuenta').textContent = entero(vis.length) + ' de ' + entero(D.cola.length) + ' clientes';
    marcarOrden($('tabla-cola'), orden);
  }
  ordenable($('tabla-cola'), orden, pintarCola);
  ['buscar', 'pmin'].forEach(function (id) { $(id).addEventListener('input', pintarCola); });
  $('decil').addEventListener('change', pintarCola);

  // ---------------- capacidad
  function pintarCobertura() {
    var C = D.cobertura, k = Math.min(capacidad(), C.clientes), c = cubre(C, k);
    $('cobertura-texto').innerHTML = '<b>' + entero(capacidad()) + '</b> contactos' + (capacidad() > C.clientes ? ' (más que los ' + entero(C.clientes) + ' clientes del lote)' : '') +
      ' alcanzan a <b>' + pct(c, 0) + '</b> de los ' + dec(C.esperados, 1) + ' desembolsos esperados del lote. Llamando al azar serían ' + pct(k / C.clientes, 0) + '.';
    dibujarCurva($('curva'), C, k);
  }
  ['asesores', 'llamadas', 'dias'].forEach(function (id) { $(id).addEventListener('input', pintarCobertura); });

  pintarEscenario(); pintarCola(); pintarCobertura();
'''


def excel_lote(d: dict) -> bytes:
    """Libro del lote: Resumen, Cola de llamadas, Escenarios, Perfil y Diccionario."""
    import io
    from openpyxl.styles import Alignment, Font
    wb = _libro()
    r = d['resumen']
    ws = _hoja(wb, 'Resumen', ['Dato', 'Valor'], [
        ['Lote', d['lote']], ['Desembolsos estimados (entero)', r['total']], ['Desembolsos esperados (decimal)', r['esperado']],
        ['Margen por azar del lote (±)', r['incertidumbre']], ['Clientes del lote', r['clientes']],
        ['Tasa esperada del lote', r['tasa_lote']], ['Tasa de todos los lotes', r['tasa_total']],
        ['Posición (de mayor a menor tasa)', f'{_ordinal(r["posicion"])} de {r["n_lotes"]}'],
        ['Total de todos los lotes', r['total_corrida']], ['Escenario o tasa', d['vista_texto']],
        ['Contactos para cubrir el 50 %', d['cobertura']['contactos_50']], ['Contactos para cubrir el 80 %', d['cobertura']['contactos_80']],
        *[[f'Mensaje {k + 1}', x] for k, x in enumerate(resumen_lote(d))],
        ['Corrida', d['corrida'] or 'modelo vigente'], ['Versión', d['anexo']['version']],
        ['Huella de la configuración', d['anexo']['huella_config'] or ''], ['Generado', d['anexo']['generado']],
    ], anchos={0: 36, 1: 110})
    for dato, val in ws.iter_rows(min_row=2):
        if isinstance(val.value, float) and 'Tasa' in str(dato.value):
            val.number_format = PCT2
        elif isinstance(val.value, float):
            val.number_format = DEC1
        elif isinstance(val.value, int):
            val.number_format = ENT
        val.alignment = Alignment(wrap_text=True, vertical='top', horizontal='left')
    ws['B3'].font = Font(bold=True, size=14, color=MAREA)

    c = d['cola']
    cols = ['ranking_lote', 'ranking_global', d['columnas']['id'], 'probabilidad', 'decil', 'motivo_1', 'motivo_2', 'motivo_3']
    filas = c[cols].astype(object).where(c[cols].notna(), '').values.tolist()
    ws = _hoja(wb, 'Cola de llamadas', ['# en el lote', '# global', 'Cliente', 'Probabilidad', 'Decil', 'Motivo 1', 'Motivo 2', 'Motivo 3'],
               filas, {0: ENT, 1: ENT, 3: '0.0%'}, anchos={5: 42, 6: 42, 7: 42}, filtro=True)
    _escala_probabilidad(ws, 3, len(filas))

    _hoja(wb, 'Escenarios', ['Escenario', 'Nombre', 'Regla', 'Tasa', f'Total del lote {d["lote"]}', 'Esperado', '± Azar', 'Total de la corrida', 'Oficial'],
          [[e['escenario'], e['nombre'], e['regla'], e['tasa'], e['total_lote'], e['esperado_lote'], e['inc_lote'], e['total_corrida'],
            'sí' if e['oficial'] else ''] for e in d['escenarios']], {3: PCT2, 4: ENT, 5: DEC1, 6: DEC1, 7: ENT})

    perfil = [[s['titulo'], g['grupo'], g['clientes'], g['pct_clientes'], g['esperados'], g['tasa'], g['tasa_total'], g['tasa'] - g['tasa_total']]
              for s in d['perfil']['segmentos'] for g in s['grupos']]
    _hoja(wb, 'Perfil', ['Segmento', 'Grupo', 'Clientes del lote', '% del lote', 'Desembolsos esperados', 'Tasa en el lote',
                         'Tasa en todos los lotes', 'Diferencia'], perfil, {2: ENT, 3: PCT2, 4: DEC1, 5: PCT2, 6: PCT2, 7: '+0.00%;-0.00%'},
          filtro=True)

    _hoja(wb, 'Diccionario', ['Hoja', 'Columna', 'Descripción'], [
        ['Resumen', 'Desembolsos estimados', 'Esperado del lote llevado a entero con el redondeo de mayor resto sobre todos los lotes: es el número del tubo.'],
        ['Resumen', 'Margen por azar', 'Cuánto puede moverse el lote por puro azar aunque la tasa sea exacta (raíz de la suma de p·(1−p)).'],
        ['Resumen', 'Posición', 'Lugar del lote al ordenar los lotes de mayor a menor tasa esperada.'],
        ['Cola de llamadas', '# en el lote', '1 = el cliente más propenso del lote.'],
        ['Cola de llamadas', '# global', 'Su lugar entre todos los clientes de la corrida.'],
        *[['Cola de llamadas', *f[1:]] for f in DICCIONARIO_CLIENTES if f[1] != 'Ranking'],
        ['Escenarios', 'Total del lote', 'Desembolsos del lote con la tasa de ese escenario.'],
        ['Perfil', 'Tasa en el lote', 'Probabilidad media de los clientes del grupo dentro del lote.'],
        ['Perfil', 'Tasa en todos los lotes', 'La del mismo grupo en todos los lotes: sirve para ver si el lote es distinto.'],
    ], anchos={0: 20, 1: 26, 2: 110})
    _pestanas(wb)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


class InformeLote:
    """El informe de un lote en sus tres formatos, con el nombre de archivo que pide negocio:
    informe_<lote>_<escenario o tasa>_<corrida>.<ext>."""

    def __init__(self, datos: dict):
        self.datos = datos

    @property
    def lote(self) -> str:
        return self.datos['lote']

    @property
    def total(self) -> int:
        return int(self.datos['resumen']['total'])

    def nombre(self, ext: str) -> str:
        return f'informe_{self.lote}_{self.datos["vista"]}_{self.datos["corrida"] or "vigente"}.{ext}'

    def html(self) -> str:
        return html_lote(self.datos)

    def excel(self) -> bytes:
        return excel_lote(self.datos)

    def csv(self) -> str:
        c = self.datos['cola']
        cols = ['ranking_lote', 'ranking_global', self.datos['columnas']['id'], self.datos['columnas']['lote'], 'probabilidad', 'decil',
                'motivo_1', 'motivo_2', 'motivo_3']
        return c[cols].to_csv(index=False)


def zip_lotes(sv: Servicio, escenario: str | None = None, tasa: float | None = None, corrida: str | None = None) -> tuple[bytes, str]:
    """Los informes HTML de todos los lotes en un zip."""
    import io
    import zipfile
    buf, vista = io.BytesIO(), None
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for lote in sv.lotes_ids():
            inf = sv.informe_lote(lote, escenario, tasa, corrida)
            vista = inf.datos['vista']
            z.writestr(inf.nombre('html'), inf.html())
    return buf.getvalue(), f'informes_lotes_{vista}_{corrida or "vigente"}.zip'


# ================================================================ comparación A vs B
def _vista_tasa(t: float) -> str:
    return f'{t * 100:.2f}'


def nombre_comparacion(c: dict, corrida: str | None, ext: str, otra: str | None = None) -> str:
    a, b = _vista_tasa(c['a']['tasa']), _vista_tasa(c['b']['tasa'])
    cuerpo = f'{corrida or "vigente"}_vs_{otra}_tasa_{a}' if c['modo'] == 'corridas' else f'tasa_{a}_vs_{b}_{corrida or "vigente"}'
    return f'comparacion_{cuerpo}.{ext}'


def _filas_resumen_comparacion(c: dict) -> list[list]:
    a, b, d = c['a'], c['b'], c['diferencia']
    ca, cb = a['cobertura'], b['cobertura']
    cap = c['capacidad']
    return [
        ['Tasa', a['tasa'], b['tasa'], d['tasa']],
        ['Clientes que desembolsan', a['total'], b['total'], d['total']],
        ['Margen por azar (±)', a['margen'], b['margen'], d['margen']],
        [f'% cubierto con {cap["asesores"]} asesores × {cap["llamadas"]} llamadas × {cap["dias"]} días', ca['pct_cubierto'], cb['pct_cubierto'], d['pct_cubierto']],
        ['Contactos para cubrir el 50 %', ca['contactos_50'], cb['contactos_50'], d['contactos_50']],
        ['Contactos para cubrir el 80 %', ca['contactos_80'], cb['contactos_80'], d['contactos_80']],
        ['Asesores necesarios para el 80 %', ca['asesores_80'], cb['asesores_80'], d['asesores_80']],
        ['Costo de equivocarse de tasa (error por lote)', '', '', d['costo_por_lote']],
        ['Lotes cuya diferencia supera el azar', '', '', d['lotes_sobre_azar']],
        ['Lectura', '', '', d['lectura']],
    ]


def comparacion_csv(c: dict) -> str:
    """Una fila por lote (lo que se lleva el analista a su hoja de cálculo), con la fila de total al final."""
    filas = pd.DataFrame(c['lotes'])[['lote', 'a', 'b', 'delta', 'delta_pct', 'azar', 'supera_azar']]
    filas.columns = ['lote', f'A ({_vista_tasa(c["a"]["tasa"])} %)', f'B ({_vista_tasa(c["b"]["tasa"])} %)', 'delta', 'delta_pct',
                     'azar_lote', 'supera_azar']
    total = pd.DataFrame([['TOTAL', c['a']['total'], c['b']['total'], c['diferencia']['total'],
                           c['diferencia']['total'] / c['a']['total'] if c['a']['total'] else None, c['diferencia']['margen'],
                           c['diferencia']['cambio_real']]], columns=filas.columns)
    return pd.concat([filas, total]).to_csv(index=False)


def comparacion_excel(c: dict, etiqueta_a: str = 'A', etiqueta_b: str = 'B') -> bytes:
    import io
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = _libro()
    filas = _filas_resumen_comparacion(c)
    ws = _hoja(wb, 'Resumen', ['Dato', etiqueta_a, etiqueta_b, 'Diferencia (B − A)'], filas, anchos={0: 46, 1: 18, 2: 18, 3: 70})
    for fila in ws.iter_rows(min_row=2):
        dato = str(fila[0].value)
        for celda in fila[1:]:
            if isinstance(celda.value, float) and ('Tasa' in dato or '%' in dato):
                celda.number_format = '+0.00%;-0.00%;0.00%' if celda.column == 4 else PCT2
            elif isinstance(celda.value, (int, float)):
                celda.number_format = ('+#,##0;-#,##0;0' if celda.column == 4 and 'Margen' not in dato and 'Costo' not in dato
                                       else '#,##0.0' if isinstance(celda.value, float) else ENT)
            celda.alignment = Alignment(wrap_text=True, vertical='top')
    ws['D11'].font = Font(bold=True, color=MAREA)
    lotes = [[l['lote'], l['a'], l['b'], l['delta'], l['delta_pct'], l['azar'], 'sí' if l['supera_azar'] else 'no'] for l in c['lotes']]
    ws = _hoja(wb, 'Lotes', ['Lote', etiqueta_a, etiqueta_b, 'Diferencia', 'Diferencia %', '± Azar del lote', 'Supera el azar'], lotes,
               {1: ENT, 2: ENT, 3: '+#,##0;-#,##0;0', 4: '+0.0%;-0.0%;0.0%', 5: DEC1}, filtro=True)
    if lotes:
        r = f'D2:D{len(lotes) + 1}'
        ws.conditional_formatting.add(r, CellIsRule(operator='greaterThan', formula=['0'], font=Font(bold=True, color=MAREA)))
        ws.conditional_formatting.add(r, CellIsRule(operator='lessThan', formula=['0'], font=Font(bold=True, color=CORAL)))
        ws.conditional_formatting.add(f'G2:G{len(lotes) + 1}', CellIsRule(operator='equal', formula=['"sí"'], fill=PatternFill('solid', fgColor='FDE7C4')))
    _hoja(wb, 'Diccionario', ['Columna', 'Descripción'], [
        ['A / B', 'Desembolsos estimados con cada tasa (o de cada corrida): los mismos números de los tubos.'],
        ['Diferencia', 'B − A. Positivo: B espera más desembolsos.'],
        ['± Azar del lote', 'Cuánto puede moverse el lote por puro azar (el mayor de A y B). Si la diferencia lo supera, el cambio es real.'],
        ['Margen por azar', 'Lo mismo para el total. La lectura compara la diferencia con este margen.'],
        ['Costo de equivocarse de tasa', 'Error por lote promedio si se planifica con A y el mes resulta B (la misma unidad que la métrica de Kaggle).'],
        ['Asesores necesarios para el 80 %', 'Contactos para cubrir el 80 % de los desembolsos ÷ (llamadas por día × días).'],
    ], anchos={0: 32, 1: 110})
    _pestanas(wb)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
