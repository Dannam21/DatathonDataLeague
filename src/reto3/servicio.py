"""Capa de servicio: respuestas listas para el frontend.

La usan la API (api.py) y la exportación de la instantánea de respaldo (reto3 exportar), así que
el dashboard ve exactamente los mismos datos con o sin servidor.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .artefactos import Artefactos
from .config import Config, ConfigPersonal
from .datos import SIN_DATO
from .evaluacion import lotes_son_aleatorios
from .explicacion import etiqueta, motivos, motivos_texto
from .nivel import es_normal
from .pipeline import Prediccion, puntuar

SUPUESTOS_CAMPANA = ConfigPersonal(pct_asesor=0.90, minutos=60, horas=6, dias=22)

# Segmentos para negocio: (clave, título, variable, cómo agrupar)
SEGMENTOS = [
    ('calificacion', 'Peor calificación SBS (12 meses)', 'PEOR_CALIFICACION_RCC_ULT12M', 'sbs'),
    ('edad', 'Rango de edad', 'EDAD', 'edad'),
    ('ingreso', 'Rango de ingreso (quintiles)', 'INGRESO', 'quintil'),
    ('vivienda', 'Tipo de vivienda', 'TIPO_VIVIENDA', 'categoria'),
    ('educacion', 'Nivel educativo', 'NIVEL_EDUCATIVO', 'categoria'),
    ('decil', 'Decil de probabilidad (1 = los más propensos)', None, 'decil'),
]
_EDADES = [0, 18, 25, 35, 45, 55, 65, 200]
_ETQ_EDADES = ['Menos de 18', '18 a 24', '25 a 34', '35 a 44', '45 a 54', '55 a 64', '65 o más']


def _miles(x: float) -> str:
    return f'{int(round(x)):,}'.replace(',', '.')


def _etiqueta_categoria(v) -> str:
    """'0.NORMAL' -> 'Normal', '1.CPP' -> 'CPP', 'Propia Cancelada' -> 'Propia cancelada'."""
    if v is None or (isinstance(v, float) and np.isnan(v)) or v == SIN_DATO:
        return 'Sin dato'
    t = re.sub(r'^\d+\.', '', str(v)).strip()
    return t if len(t) <= 4 else t.capitalize()


def _grupos(x: pd.Series, modo: str) -> tuple[pd.Series, list[str] | None]:
    """Etiqueta de grupo por cliente y, si aplica, el orden en que se muestran los grupos
    (None = de mayor a menor número de clientes)."""
    if modo == 'edad':
        g = pd.cut(x, _EDADES, right=False, labels=_ETQ_EDADES).astype(object).where(x.notna(), 'Sin dato')
        return g, _ETQ_EDADES + ['Sin dato']
    if modo == 'quintil':
        q = pd.qcut(x, 5, duplicates='drop')
        etq = [f'S/ {_miles(max(iv.left, x.min()))} a {_miles(iv.right)}' for iv in q.cat.categories]
        if len(set(etq)) < len(etq):                      # rangos muy angostos: se numeran para no repetir
            etq = [f'Q{i + 1} · {e}' for i, e in enumerate(etq)]
        g = q.cat.rename_categories(etq).astype(object).where(x.notna(), 'Sin dato')
        return g, etq + ['Sin dato']
    crudo = x.astype(object).where(x.notna(), None)
    g = crudo.map(_etiqueta_categoria)
    if modo == 'sbs':                                    # el código SBS (0 normal ... 4 pérdida) da el orden
        orden = sorted(set(zip(crudo.fillna('99').astype(str), g)))
        return g, list(dict.fromkeys(e for _, e in orden))
    return g, None


class EscenarioDesconocido(KeyError):
    pass


class LoteDesconocido(KeyError):
    pass


class Servicio:
    def __init__(self, cfg: Config, art: Artefactos | None = None, pred: Prediccion | None = None):
        self.cfg = cfg
        self.art = art or Artefactos.cargar(Path(cfg.salida.artefactos))
        self.pred = pred or puntuar(cfg, self.art)
        self.c = cfg.datos.columnas
        self._lote_cliente = self.pred.mapa.set_index(self.c.id).loc[self.pred.ids, self.c.lote].to_numpy()
        self._orden = np.argsort(-self.pred.puntaje, kind='mergesort')       # el orden no cambia con la tasa
        self._probs = lru_cache(maxsize=32)(self.pred.probabilidades)
        self._motivos_todos: pd.DataFrame | None = None                    # SHAP de todos (se calcula una vez)

    # ------------------------------------------------------------ utilidades
    def tasa(self, escenario: str | None = None, tasa: float | None = None) -> tuple[str, float]:
        if tasa is not None:
            return 'personalizado', float(tasa)
        nombre = escenario or self.cfg.escenario_oficial
        if nombre not in self.cfg.escenarios:
            raise EscenarioDesconocido(nombre)
        return nombre, float(self.pred.tasa(nombre))

    def lotes_ids(self) -> list[str]:
        return [str(l) for l in self.pred.plantilla[self.c.lote]]

    def exigir_lote(self, lote: str) -> str:
        if lote not in self.lotes_ids():
            ids = self.lotes_ids()
            raise LoteDesconocido(f'No existe el lote «{lote}». Los lotes de esta corrida son {ids[0]} a {ids[-1]} ({len(ids)}).')
        return lote

    def motivos_de(self, idx: np.ndarray, n: int = 3) -> pd.DataFrame:
        """Motivos (texto) de los clientes en las posiciones `idx`. Si ya se calcularon para todos, se reutilizan;
        si se piden muchos, se calculan para todos de una vez (SHAP no depende de la tasa)."""
        if self._motivos_todos is None and len(idx) > len(self.pred.ids) / 4:
            self._motivos_todos = motivos_texto(self.art.modelo.contribuciones(self.pred.X), self.pred.X, n).reset_index(drop=True)
        if self._motivos_todos is not None:
            return self._motivos_todos.iloc[idx].reset_index(drop=True)
        X = self.pred.X.iloc[idx]
        return motivos_texto(self.art.modelo.contribuciones(X), X, n).reset_index(drop=True)

    # ------------------------------------------------------------ respuestas
    def salud(self) -> dict:
        m = self.art.manifiesto
        return {'estado': 'ok', 'version': __version__, 'modelo_creado': m.get('creado'),
                'huella_config': m.get('huella_config'), 'clientes': int(len(self.pred.ids)),
                'lotes': int(len(self.pred.plantilla)), 'corte_prueba': self.pred.corte}

    def nivel(self) -> dict:
        t = pd.Series(self.art.tasas_mensuales)
        normal = es_normal(t, self.cfg.umbral_atipico)
        return {'mes_base': self.pred.nivel.mes_base, 'tasa_base': self.pred.nivel.tasa_base,
                'factor_composicion': self.pred.factor, 'tasa_estimada': self.pred.tasa_estimada,
                'pico_historico': self.pred.nivel.pico_historico, 'umbral_atipico': self.cfg.umbral_atipico,
                'mediana': float(t.median()), 'corte_prueba': self.pred.corte,
                'meses': [{'mes': k, 'tasa': float(v), 'normal': bool(normal[k])} for k, v in t.items()]}

    def escenarios(self) -> list[dict]:
        out = []
        for n, e in self.cfg.escenarios.items():
            _, t = self.tasa(n)
            out.append({'escenario': n, 'regla': e.describir(), 'tasa': t, 'total': self.lotes(tasa=t)['total'],
                        'oficial': n == self.cfg.escenario_oficial})
        return out

    def personal(self, supuestos: ConfigPersonal = SUPUESTOS_CAMPANA) -> dict:
        factor = supuestos.pct_asesor * supuestos.minutos / (60 * supuestos.horas * supuestos.dias)
        filas = self.escenarios()
        base = next(f['total'] for f in filas if f['oficial'])
        por_punto = len(self.pred.ids) / 100
        return {'supuestos': supuestos.a_dict(), 'desembolsos_por_punto': por_punto,
                'asesores_por_punto': por_punto * factor,
                'escenarios': [{**f, 'asesores': f['total'] * factor,
                                'diferencia': f['total'] - base} for f in filas]}

    def lotes(self, escenario: str | None = None, tasa: float | None = None) -> dict:
        nombre, t = self.tasa(escenario, tasa)
        return self._lotes(round(t, 6), nombre)

    @lru_cache(maxsize=256)
    def _lotes(self, t: float, nombre: str) -> dict:
        p = self._probs(t)
        tabla = self.pred.por_lote(t)
        var = pd.Series(p * (1 - p)).groupby(self._lote_cliente).sum()
        tabla['incertidumbre'] = np.sqrt(tabla[self.c.lote].map(var).to_numpy())
        tabla['tasa_lote'] = tabla.esperado / tabla.clientes
        filas = [{'lote': r[self.c.lote], 'clientes': int(r.clientes), 'esperado': round(float(r.esperado), 2),
                  'total': int(r[self.c.salida]), 'incertidumbre': round(float(r.incertidumbre), 2),
                  'tasa_lote': round(float(r.tasa_lote), 5)} for _, r in tabla.iterrows()]
        return {'escenario': nombre, 'tasa': t, 'total': int(tabla[self.c.salida].sum()),
                'incertidumbre_total': round(float(np.sqrt(var.sum())), 2), 'lotes': filas}

    def cobertura(self, escenario: str | None = None, tasa: float | None = None, puntos: int = 40,
                  lote: str | None = None, contactos: int | None = None) -> dict:
        """Si se llama a los clientes en orden de probabilidad: qué parte de los desembolsos esperados se cubre.
        Con `lote`, solo entre los clientes de ese lote. Con `contactos` (la capacidad del equipo), además
        el valor exacto para esa cantidad de llamadas."""
        nombre, t = self.tasa(escenario, tasa)
        orden = self._orden if lote is None else self._orden[self._lote_cliente[self._orden] == self.exigir_lote(lote)]
        p = self._probs(t)[orden]
        acum = np.cumsum(p); n = len(p)
        ks = np.unique(np.linspace(0, n, puntos + 1).astype(int))[1:]
        necesarios = lambda f: int(np.searchsorted(acum, f * acum[-1]) + 1)
        exacto = {}
        if contactos is not None:
            k = int(min(max(contactos, 0), n))
            cubiertos = float(acum[k - 1]) if k else 0.0
            exacto = {'contactos': k, 'desembolsos_cubiertos': round(cubiertos, 1), 'pct_cubierto': cubiertos / float(acum[-1])}
        return {'escenario': nombre, 'tasa': t, 'lote': lote, 'clientes': n, 'esperados': float(acum[-1]),
                'contactos_50': necesarios(0.5), 'contactos_80': necesarios(0.8), **exacto,
                'curva': [{'clientes': int(k), 'pct_clientes': k / n, 'desembolsos': round(float(acum[k - 1]), 1),
                           'pct_desembolsos': float(acum[k - 1] / acum[-1])} for k in ks]}

    def prioridad(self, top: int = 50, lote: str | None = None, escenario: str | None = None, tasa: float | None = None) -> dict:
        nombre, t = self.tasa(escenario, tasa)
        p = self._probs(t)
        idx = self._orden if lote is None else self._orden[self._lote_cliente[self._orden] == lote]
        idx = idx[:top]
        X = self.pred.X.iloc[idx]
        mot = motivos(self.art.modelo.contribuciones(X), X)

        def numero(columna, posicion):
            if columna not in X:
                return None
            valor = pd.to_numeric(X[columna].iloc[posicion], errors='coerce')
            return float(valor) if pd.notna(valor) and np.isfinite(valor) else None
        ranking = np.empty(len(p), int); ranking[self._orden] = np.arange(1, len(p) + 1)
        return {'escenario': nombre, 'tasa': t, 'lote': lote,
                'clientes': [{'id': str(self.pred.ids.iloc[i]), 'lote': str(self._lote_cliente[i]),
                              'probabilidad': round(float(p[i]), 4), 'ranking': int(ranking[i]),
                              'decil': int(np.ceil(ranking[i] / len(p) * 10)), 'motivos': m,
                              'edad': numero('EDAD', pos), 'ingreso': numero('INGRESO', pos)}
                             for pos, (i, m) in enumerate(zip(idx, mot))]}

    def ranking(self) -> tuple[np.ndarray, np.ndarray]:
        """Ranking (1 = más propenso) y decil por cliente, con la misma fórmula que clientes_priorizados.csv."""
        rk = np.empty(len(self._orden), int); rk[self._orden] = np.arange(1, len(self._orden) + 1)
        return rk, pd.qcut(rk, 10, labels=range(1, 11)).astype(int)

    def segmentos(self, escenario: str | None = None, tasa: float | None = None, lote: str | None = None) -> dict:
        """Tasa esperada de desembolso por segmento de clientes (calificación, edad, ingreso, vivienda,
        educación y decil). Es la media de las probabilidades del grupo: no hay números nuevos, solo cortes.
        Con `lote`: el perfil de ese lote (los rangos son los de todos los clientes, para poder comparar) y,
        en cada grupo, `tasa_total` = la tasa del mismo grupo en todos los lotes."""
        nombre, t = self.tasa(escenario, tasa)
        p_todos = pd.Series(self._probs(t))
        _, decil = self.ranking()
        mascara = np.ones(len(p_todos), bool) if lote is None else self._lote_cliente == self.exigir_lote(lote)
        p = p_todos[mascara]
        out = []
        for clave, titulo, var, modo in SEGMENTOS:
            if var is not None and var not in self.pred.X.columns or (lote is not None and modo == 'decil'):
                continue
            if modo == 'decil':
                g, orden = pd.Series([f'Decil {d}' for d in decil]), [f'Decil {d}' for d in range(1, 11)]
            else:
                x = self.pred.X[var].reset_index(drop=True)
                numerico = pd.api.types.is_numeric_dtype(x) and not isinstance(x.dtype, pd.CategoricalDtype)
                g, orden = _grupos(x, modo if numerico or modo in ('sbs', 'categoria') else 'categoria')
            g = g.to_numpy()
            tab = p.groupby(g[mascara], sort=False).agg(['size', 'sum', 'mean'])
            tab = tab.loc[[e for e in orden if e in tab.index]] if orden else tab.sort_values('size', ascending=False)
            total = p_todos.groupby(g, sort=False).mean() if lote is not None else None
            alertas = set()
            if modo == 'sbs':
                codigos = x.astype(str).str.extract(r'^([1-4])(?:\.|$)', expand=False).notna()
                alertas = set(g[codigos.to_numpy()])
            out.append({'clave': clave, 'titulo': titulo, 'variable': var,
                        'grupos': [{'grupo': str(k), 'clientes': int(r['size']), 'pct_clientes': round(float(r['size'] / len(p)), 5),
                                    'esperados': round(float(r['sum']), 1),
                                    'participacion': round(float(r['sum'] / p.sum()), 5) if p.sum() else 0.0,
                                    'alerta_sbs': k in alertas, 'tasa': round(float(r['mean']), 5),
                                    **({'tasa_total': round(float(total[k]), 5)} if total is not None else {})}
                                   for k, r in tab.iterrows()]})
        return {'escenario': nombre, 'tasa': t, 'lote': lote, 'tasa_general': float(p.mean()),
                'tasa_total': float(p_todos.mean()), 'segmentos': out}

    def comparar(self, tasa_a: float, tasa_b: float, asesores: int = 40, llamadas: int = 30, dias: int = 20,
                 otro: 'Servicio | None' = None) -> dict:
        """A contra B: dos tasas del mismo modelo o, con `otro`, esta corrida (A) contra otra corrida (B).
        Todo sale de lotes() y cobertura(): no hay números nuevos, solo restas.
          - cambio real si |B − A| supera el margen por azar (el mayor de los dos);
          - costo de equivocarse de tasa = error por lote promedio si se planifica con A y el mes resulta B
            (la misma unidad que la métrica de Kaggle, MAE por lote)."""
        sv_b = otro or self
        la, lb = self.lotes(tasa=tasa_a), sv_b.lotes(tasa=tasa_b)
        capacidad = asesores * llamadas * dias
        por_asesor = llamadas * dias

        def lado(l: dict, sv: 'Servicio') -> dict:
            c = sv.cobertura(tasa=l['tasa'], contactos=capacidad)
            return {'tasa': l['tasa'], 'total': l['total'], 'margen': l['incertidumbre_total'], 'esperados': round(c['esperados'], 1),
                    'cobertura': {k: c[k] for k in ('contactos', 'desembolsos_cubiertos', 'pct_cubierto', 'contactos_50', 'contactos_80')}
                    | {'asesores_80': int(np.ceil(c['contactos_80'] / por_asesor))}}

        a, b = lado(la, self), lado(lb, sv_b)
        en_b = {l['lote']: l for l in lb['lotes']}
        lotes = []
        for x in la['lotes']:
            y = en_b.get(x['lote'])
            if y is None:
                continue
            delta, azar = y['total'] - x['total'], max(x['incertidumbre'], y['incertidumbre'])
            lotes.append({'lote': x['lote'], 'a': x['total'], 'b': y['total'], 'delta': delta,
                          'delta_pct': round(delta / x['total'], 5) if x['total'] else None,
                          'azar': round(azar, 2), 'supera_azar': abs(delta) > azar})
        diff = b['total'] - a['total']
        margen = max(a['margen'], b['margen'])
        veces = abs(diff) / margen if margen else 0.0
        signo = lambda v: ('+' if v > 0 else '−' if v < 0 else '±') + _miles(abs(v))
        if diff == 0:
            lectura = 'A y B dan el mismo total: no hay diferencia.'
        elif veces >= 2:
            lectura = f'La diferencia de {signo(diff)} clientes es {veces:.0f} veces el margen por azar (±{_miles(margen)}): es otro escenario, no ruido.'
        elif veces > 1:
            lectura = (f'La diferencia de {signo(diff)} clientes es {veces:.1f}'.replace('.', ',') +
                       f' veces el margen por azar (±{_miles(margen)}): supera el ruido, pero por poco.')
        else:
            lectura = f'La diferencia de {signo(diff)} clientes es menor que el margen por azar (±{_miles(margen)}): está dentro del ruido.'
        ca, cb = a['cobertura'], b['cobertura']
        return {
            'modo': 'corridas' if otro is not None else 'tasas', 'a': a, 'b': b,
            'diferencia': {'tasa': b['tasa'] - a['tasa'], 'total': diff, 'margen': margen, 'veces_margen': round(veces, 2),
                           'cambio_real': veces > 1, 'lectura': lectura,
                           'costo_por_lote': round(float(np.mean([abs(l['delta']) for l in lotes])) if lotes else 0.0, 2),
                           'pct_cubierto': cb['pct_cubierto'] - ca['pct_cubierto'],
                           'contactos_50': cb['contactos_50'] - ca['contactos_50'], 'contactos_80': cb['contactos_80'] - ca['contactos_80'],
                           'asesores_80': cb['asesores_80'] - ca['asesores_80'],
                           'lotes_sobre_azar': sum(l['supera_azar'] for l in lotes)},
            'lotes': lotes, 'capacidad': {'asesores': asesores, 'llamadas': llamadas, 'dias': dias, 'contactos': capacidad},
        }

    def cola_lote(self, lote: str, escenario: str | None = None, tasa: float | None = None) -> pd.DataFrame:
        """Todos los clientes del lote, en orden de probabilidad: ranking en el lote y global, decil y 3 motivos."""
        _, t = self.tasa(escenario, tasa)
        idx = self._orden[self._lote_cliente[self._orden] == self.exigir_lote(lote)]
        rk, decil = self.ranking()
        df = pd.DataFrame({'ranking_lote': np.arange(1, len(idx) + 1), 'ranking_global': rk[idx],
                           self.c.id: self.pred.ids.to_numpy()[idx], self.c.lote: lote,
                           'probabilidad': self._probs(t)[idx], 'decil': decil[idx]})
        return pd.concat([df, self.motivos_de(idx)], axis=1)

    def cola_global(self, n: int = 50, escenario: str | None = None, tasa: float | None = None) -> pd.DataFrame:
        """Los `n` clientes más propensos de todos los lotes, con probabilidad, lote, decil y 3 motivos."""
        _, t = self.tasa(escenario, tasa)
        idx = self._orden[:n]
        rk, decil = self.ranking()
        df = pd.DataFrame({'ranking': rk[idx], self.c.id: self.pred.ids.to_numpy()[idx], self.c.lote: self._lote_cliente[idx],
                           'probabilidad': self._probs(t)[idx], 'decil': decil[idx]})
        return pd.concat([df, self.motivos_de(idx)], axis=1)

    def informe_lote(self, lote: str, escenario: str | None = None, tasa: float | None = None,
                     corrida: str | None = None):
        """Informe para el supervisor de un lote (HTML, Excel y CSV), a la tasa o el escenario que mira el analista.
        Lo arma informe.py con las mismas piezas que el informe de la corrida."""
        from .informe import InformeLote, reunir_lote
        return InformeLote(reunir_lote(self, self.exigir_lote(lote), escenario, tasa, corrida))

    def clientes_detalle(self, motivos_por_cliente: int = 3) -> pd.DataFrame:
        """Todos los clientes con probabilidad (tasa oficial), ranking, decil, lote y los motivos que más la suben.
        Calcula SHAP para todos: en los datos del reto tarda unos 30 s."""
        t = self.pred.tasa(self.cfg.escenario_oficial)
        rk, decil = self.ranking()
        df = pd.DataFrame({self.c.id: self.pred.ids.to_numpy(), self.c.lote: self._lote_cliente,
                           'probabilidad': self._probs(t), 'ranking': rk, 'decil': decil})
        mot = self.motivos_de(np.arange(len(df)), motivos_por_cliente)
        return pd.concat([df, mot], axis=1).sort_values('ranking').reset_index(drop=True)

    def variables(self, n: int = 12) -> list[dict]:
        imp = self.art.modelo.importancia().head(n)
        return [{'variable': v, 'etiqueta': etiqueta(v), 'importancia_pct': round(float(x), 2)} for v, x in imp.items()]

    def validacion(self) -> dict:
        res = Path(self.cfg.salida.resultados)
        leer = lambda f: pd.read_csv(res / f).round(5).to_dict(orient='records') if (res / f).exists() else []
        p = self._probs(self.pred.tasa(self.cfg.escenario_oficial))
        return {'backtest_modelo': leer('backtest_modelo.csv'), 'backtest_regla': leer('backtest_regla.csv'),
                'lotes_aleatorios': lotes_son_aleatorios(p, self._lote_cliente),
                'kaggle': self.cfg.historial_kaggle}

    def rejilla(self, desde: float = 0.15, hasta: float = 0.30, paso: float = 0.0025) -> dict:
        """Totales por lote para una rejilla de tasas: permite mover la tasa en el frontend sin servidor."""
        tasas = np.round(np.arange(desde, hasta + paso / 2, paso), 4)
        filas = []
        for t in tasas:
            ls = self._lotes(float(t), 'rejilla')['lotes']
            filas.append({'tasa': float(t), 'totales': [l['total'] for l in ls], 'incertidumbre': [l['incertidumbre'] for l in ls],
                          'esperados': [l['esperado'] for l in ls]})
        return {'lotes': [l for l in self.pred.plantilla[self.c.lote]], 'filas': filas}

    def instantanea(self, incluir_clientes: bool = False) -> dict:
        """Todo lo que el frontend necesita, en un solo JSON (modo sin servidor)."""
        lotes = list(self.pred.plantilla[self.c.lote])
        # Only explicit local exports may embed a larger contact list.
        lista = {'todos': self.prioridad(5000 if incluir_clientes else 60),
                 **{l: self.prioridad(25, lote=l) for l in lotes}}
        if not incluir_clientes:
            for prioridad in lista.values():
                for cliente in prioridad['clientes']:
                    cliente.pop('edad', None)
                    cliente.pop('ingreso', None)
        return {'salud': {**self.salud(), 'origen': 'instantanea'}, 'nivel': self.nivel(),
                'escenarios': self.escenarios(), 'lotes': {e['escenario']: self.lotes(e['escenario']) for e in self.escenarios()},
                'cobertura': self.cobertura(), 'variables': self.variables(), 'validacion': self.validacion(),
                'personal': self.personal(), 'segmentos': self.segmentos(),
                'prioridad': lista,
                'rejilla': self.rejilla()}
