"""Capa de datos: lectura, contrato de los archivos y preparación de variables.

El Preprocesador se AJUSTA solo con entrenamiento y se guarda con el modelo; así la predicción
de un mes nuevo usa exactamente las mismas variables y categorías que vio el modelo.

El contrato de los archivos vive en un solo lugar (`revisar_entrenamiento`, `revisar_prediccion`):
  - la validación previa amigable (`ReporteValidacion`) muestra TODOS los hallazgos, con mensajes para negocio;
  - `validar_entrenamiento` / `validar_prediccion` (los que usa el pipeline) fallan si hay algún error.
"""
from __future__ import annotations

import codecs
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import pandas as pd

from .config import ConfigDatos

log = logging.getLogger(__name__)
SIN_DATO = 'NA'
EXTENSIONES = ('.csv', '.xlsx')
UMBRAL_VACIOS = 0.5            # advertencia si una variable del modelo está vacía en más de la mitad de las filas


class ErrorDatos(ValueError):
    """Los archivos de entrada no cumplen el contrato esperado."""


@dataclass
class Insumos:
    entrenamiento: pd.DataFrame | None
    prueba: pd.DataFrame | None
    mapa: pd.DataFrame | None
    plantilla: pd.DataFrame | None


# ------------------------------------------------------------------ lectura (CSV o XLSX)
@dataclass
class Lectura:
    df: pd.DataFrame
    formato: str                       # 'csv' | 'xlsx'
    separador: str | None = None
    codificacion: str | None = None
    decimal: str = '.'

    @property
    def es_canonica(self) -> bool:
        """CSV con coma y UTF-8: se puede guardar tal cual, sin reescribirlo."""
        return self.formato == 'csv' and self.separador == ',' and self.codificacion == 'utf-8' and self.decimal == '.'


def detectar_codificacion(muestra: bytes) -> str:
    if muestra.startswith(codecs.BOM_UTF8):
        return 'utf-8-sig'
    try:
        codecs.getincrementaldecoder('utf-8')().decode(muestra, final=False)
        return 'utf-8'
    except UnicodeDecodeError:
        return 'latin-1'


def detectar_separador(encabezado: str) -> str:
    cuentas = {s: encabezado.count(s) for s in (',', ';', '\t', '|')}
    sep = max(cuentas, key=cuentas.get)
    return sep if cuentas[sep] else ','


_NUM_COMA = re.compile(r'^-?\d{1,3}(\.\d{3})*(,\d+)?$|^-?\d+(,\d+)?$')


def _parece_decimal_coma(df: pd.DataFrame) -> bool:
    """¿Alguna columna de texto son en realidad números escritos como 1.234,56?"""
    for c in df.columns[df.dtypes == object].tolist() + [c for c in df.columns if pd.api.types.is_string_dtype(df[c])]:
        v = df[c].dropna().astype(str).head(200)
        if len(v) and v.str.contains(',').any() and v.str.match(_NUM_COMA).mean() > 0.95:
            return True
    return False


def leer_tabla(ruta: str | Path) -> Lectura:
    """Lee CSV (separador , ; tab o |, UTF-8 o Latin-1, decimal con punto o coma) o XLSX (primera hoja).
    Un CSV con coma y UTF-8 se lee exactamente igual que con pd.read_csv(ruta)."""
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    if ext == '.xlsx':
        return Lectura(pd.read_excel(ruta, engine='openpyxl'), 'xlsx')
    if ext not in ('.csv', '.txt'):
        raise ErrorDatos(f'El archivo {ruta.name} no es CSV ni Excel (.xlsx)')
    with open(ruta, 'rb') as f:
        muestra = f.read(1 << 16)
    if not muestra.strip():
        raise ErrorDatos(f'El archivo {ruta.name} está vacío')
    cod = detectar_codificacion(muestra)
    sep = detectar_separador(muestra.decode(cod, errors='ignore').splitlines()[0])
    try:
        df = pd.read_csv(ruta, sep=sep, encoding=cod)
    except UnicodeDecodeError:                       # el texto raro apareció más allá de la muestra
        cod = 'latin-1'
        df = pd.read_csv(ruta, sep=sep, encoding=cod)
    dec = '.'
    if sep != ',' and _parece_decimal_coma(df):
        df, dec = pd.read_csv(ruta, sep=sep, encoding=cod, decimal=',', thousands='.'), ','
    return Lectura(df, 'csv', sep, cod, dec)


def _normalizar_fechas(df: pd.DataFrame, cfg: ConfigDatos) -> pd.DataFrame:
    """Excel convierte '2025-09-30' en fecha: se vuelve al texto AAAA-MM-DD que espera el resto."""
    f = cfg.columnas.fecha
    if f in df.columns and pd.api.types.is_datetime64_any_dtype(df[f]):
        df = df.assign(**{f: df[f].dt.strftime('%Y-%m-%d')})
    return df


def _leer(cfg: ConfigDatos, clave: str) -> pd.DataFrame:
    ruta = cfg.ruta(clave)
    if not ruta.exists():
        raise ErrorDatos(f'Falta el archivo {ruta}')
    return _normalizar_fechas(leer_tabla(ruta).df, cfg)


def leer_entrenamiento(cfg: ConfigDatos) -> pd.DataFrame:
    df = _leer(cfg, 'entrenamiento')
    validar_entrenamiento(df, cfg)
    return df


def leer_prediccion(cfg: ConfigDatos) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """prueba, mapa de lotes y plantilla, ya validados entre sí."""
    te, mp, pl = _leer(cfg, 'prueba'), _leer(cfg, 'mapa_lotes'), _leer(cfg, 'plantilla')
    validar_prediccion(te, mp, pl, cfg)
    return te, mp, pl


def plantilla_desde_mapa(mp: pd.DataFrame, cfg: ConfigDatos) -> pd.DataFrame:
    """Si la empresa no sube plantilla, se arma con los lotes del mapa, en orden."""
    c = cfg.columnas
    return pd.DataFrame({c.lote: sorted(mp[c.lote].dropna().astype(str).unique()), c.salida: 0})


# ------------------------------------------------------------------ hallazgos
Nivel = Literal['error', 'advertencia', 'info']
NOMBRES = {'entrenamiento': 'entrenamiento', 'prueba': 'prueba', 'mapa_lotes': 'mapa de lotes', 'plantilla': 'plantilla'}


@dataclass
class Hallazgo:
    nivel: Nivel                        # error = bloquea · advertencia = deja seguir · info = dato útil
    archivo: str                        # entrenamiento | prueba | mapa_lotes | plantilla | general
    codigo: str
    mensaje: str
    detalle: list[str] = field(default_factory=list)


def _n(x: float) -> str:
    return f'{int(round(x)):,}'.replace(',', '.')


def _pct(x: float, d: int = 1) -> str:
    return f'{x * 100:.{d}f} %'.replace('.', ',')


def _lista(xs, k: int = 8) -> str:
    xs = [str(x) for x in xs]
    return ', '.join(xs[:k]) + (f' y {len(xs) - k} más' if len(xs) > k else '')


def _plural(n: int, uno: str, varios: str) -> str:
    return f'{_n(n)} {uno if n == 1 else varios}'


def _faltantes(df: pd.DataFrame, cols: list[str], archivo: str) -> list[Hallazgo]:
    falta = [c for c in cols if c not in df.columns]
    if not falta:
        return []
    return [Hallazgo('error', archivo, 'columnas_obligatorias',
                     f'Al archivo de {NOMBRES.get(archivo, archivo)} le '
                     f'{"falta la columna" if len(falta) == 1 else f"faltan {len(falta)} columnas"} obligatoria'
                     f'{"" if len(falta) == 1 else "s"}: {_lista(falta)}.', falta)]


def _fechas(df: pd.DataFrame, cfg: ConfigDatos) -> list[str]:
    f = cfg.columnas.fecha
    return sorted(df[f].dropna().astype(str).unique()) if f in df.columns else []


QUE_ES = {'entrenamiento': 'un archivo de entrenamiento', 'prueba': 'un archivo de prueba',
          'mapa_lotes': 'un mapa de lotes', 'plantilla': 'una plantilla de envío'}


def revisar_tipo_archivo(rol: str, df: pd.DataFrame, nombre: str, cfg: ConfigDatos,
                         variables: list[str] | None = None) -> Hallazgo | None:
    """¿El archivo que se subió en este lugar es del tipo correcto? Se aplica en cualquier modo, para detectar
    archivos cambiados de lugar o equivocados (por ejemplo, el diccionario subido como entrenamiento).
    En la prueba también cuentan las variables del modelo: si falta el ID o la mayoría de ellas, no es una prueba
    (si faltan pocas, lo informa _revisar_variables con el detalle)."""
    c = cfg.columnas
    clave = {'entrenamiento': [c.id, c.fecha, c.objetivo], 'prueba': [c.id],
             'mapa_lotes': [c.id, c.lote], 'plantilla': [c.lote]}[rol]
    faltan = [x for x in clave if x not in df.columns]
    if rol == 'prueba' and variables:
        sin = [v for v in variables if v not in df.columns]
        if faltan or len(sin) > len(variables) / 2:
            faltan += sin
    if not faltan:
        return None
    return Hallazgo('error', rol, 'tipo_archivo',
                    f'«{nombre}» no parece {QUE_ES[rol]}: le {"falta" if len(faltan) == 1 else "faltan"} {_lista(faltan)}.', faltan)


def revisar_entrenamiento(df: pd.DataFrame, cfg: ConfigDatos) -> list[Hallazgo]:
    c, out = cfg.columnas, []
    out += _faltantes(df, [c.id, c.fecha, c.objetivo], 'entrenamiento')
    if out:
        return out
    if df.empty:
        return [Hallazgo('error', 'entrenamiento', 'vacio', 'El archivo de entrenamiento no tiene filas.')]
    y = df[c.objetivo]
    if y.isna().any():
        out.append(Hallazgo('error', 'entrenamiento', 'objetivo_vacio',
                            f'{c.objetivo} está vacío en {_plural(int(y.isna().sum()), "fila", "filas")}; debe valer 0 o 1 en todas.'))
    raros = sorted(set(y.dropna().unique()) - {0, 1}, key=str)
    if raros:
        out.append(Hallazgo('error', 'entrenamiento', 'objetivo_no_binario',
                            f'{c.objetivo} debe valer 0 o 1, pero trae otros valores: {_lista(raros, 5)}.', [str(r) for r in raros]))
    dup = df.duplicated([c.id, c.fecha])
    if dup.any():
        out.append(Hallazgo('error', 'entrenamiento', 'ids_duplicados',
                            f'Hay {_plural(int(dup.sum()), "cliente repetido", "clientes repetidos")} dentro de un mismo corte '
                            f'(por ejemplo: {_lista(df.loc[dup, c.id].head(5))}).'))
    meses = _fechas(df, cfg)
    if len(meses) < 2:
        out.append(Hallazgo('error', 'entrenamiento', 'pocos_cortes',
                            f'El entrenamiento necesita al menos 2 fechas de corte para fijar el nivel del mes; trae {len(meses)}.'))
    elif not raros and not y.isna().any():
        t = df.groupby(c.fecha)[c.objetivo].agg(['size', 'mean'])
        out.append(Hallazgo('info', 'entrenamiento', 'cortes',
                            f'{len(meses)} fechas de corte, de {meses[0]} a {meses[-1]}, con {_n(len(df))} filas.',
                            [f'{k}: {_n(r["size"])} clientes, tasa {_pct(r["mean"], 2)}' for k, r in t.iterrows()]))
        if len(meses) < 4:
            out.append(Hallazgo('advertencia', 'entrenamiento', 'pocos_cortes',
                                f'Solo hay {len(meses)} fechas de corte: la regla de nivel y los backtests serán menos confiables (lo ideal son 4 o más).'))
    texto = [v for v in df.columns if v not in (c.id, c.fecha, c.objetivo) and v not in cfg.categoricas
             and not pd.api.types.is_numeric_dtype(df[v])]
    if texto:
        out.append(Hallazgo('advertencia', 'entrenamiento', 'texto_como_categoria',
                            f'{_plural(len(texto), "columna trae", "columnas traen")} texto y se usará{"n" if len(texto) > 1 else ""} '
                            f'como categoría: {_lista(texto)}. Si son números, revisa el separador decimal.', texto))
    return out


def revisar_prediccion(te: pd.DataFrame | None, mp: pd.DataFrame | None, pl: pd.DataFrame | None, cfg: ConfigDatos,
                       pre: 'Preprocesador | None' = None, cortes_entrenamiento: list[str] | None = None) -> list[Hallazgo]:
    """Prueba, mapa de lotes y plantilla, por separado y entre sí. Con `pre` (lo que espera el modelo) también
    revisa columnas, tipos, categorías nunca vistas y vacíos."""
    c, out = cfg.columnas, []
    for df, nombre in [(te, 'prueba'), (mp, 'mapa_lotes')]:
        if df is None:
            out.append(Hallazgo('error', nombre, 'falta_archivo', f'Falta el archivo de {NOMBRES[nombre]}.'))
    if te is not None:
        out += _faltantes(te, [c.id], 'prueba')
    if mp is not None:
        out += _faltantes(mp, [c.id, c.lote], 'mapa_lotes')
    if pl is not None:
        out += _faltantes(pl, [c.lote], 'plantilla')
    if any(h.nivel == 'error' for h in out):
        return out

    # --- prueba
    if te.empty:
        out.append(Hallazgo('error', 'prueba', 'vacio', 'El archivo de prueba no tiene filas.'))
        return out
    dup = te[c.id].duplicated()
    if dup.any():
        out.append(Hallazgo('error', 'prueba', 'ids_duplicados',
                            f'La prueba tiene {_plural(int(dup.sum()), "ID repetido", "IDs repetidos")} '
                            f'(por ejemplo: {_lista(te.loc[dup, c.id].head(5))}).'))
    if c.objetivo in te.columns:
        out.append(Hallazgo('info', 'prueba', 'objetivo_en_prueba',
                            f'La prueba trae la columna {c.objetivo}; no se usa para predecir.'))
    cortes = _fechas(te, cfg)
    if cortes:
        out.append(Hallazgo('info' if len(cortes) == 1 else 'advertencia', 'prueba', 'corte',
                            f'Fecha de corte de la prueba: {cortes[-1]} ({_n(len(te))} clientes).' if len(cortes) == 1 else
                            f'La prueba trae {len(cortes)} fechas de corte ({_lista(cortes, 4)}); se predice el mes siguiente a {cortes[-1]}.'))
        if cortes_entrenamiento and cortes[-1] <= max(cortes_entrenamiento):
            out.append(Hallazgo('advertencia', 'prueba', 'corte_no_posterior',
                                f'El corte de la prueba ({cortes[-1]}) no es posterior al último corte de entrenamiento '
                                f'({max(cortes_entrenamiento)}).'))
    if pre is not None:
        out += _revisar_variables(te, pre, cfg)

    # --- mapa de lotes
    ids_te, ids_mp = set(te[c.id]), set(mp[c.id])
    dup_mp = mp[c.id].duplicated()
    if dup_mp.any():
        out.append(Hallazgo('error', 'mapa_lotes', 'ids_duplicados',
                            f'El mapa de lotes asigna más de un lote a {_plural(int(dup_mp.sum()), "cliente", "clientes")} '
                            f'(por ejemplo: {_lista(mp.loc[dup_mp, c.id].head(5))}).'))
    sin_lote = ids_te - ids_mp
    if sin_lote:
        out.append(Hallazgo('error', 'mapa_lotes', 'clientes_sin_lote',
                            f'{_plural(len(sin_lote), "cliente de prueba no tiene", "clientes de prueba no tienen")} lote en el mapa '
                            f'(por ejemplo: {_lista(sorted(map(str, sin_lote))[:5])}).'))
    sobran = ids_mp - ids_te
    if sobran:
        out.append(Hallazgo('error', 'mapa_lotes', 'mapa_sin_prueba',
                            f'El mapa de lotes trae {_plural(len(sobran), "cliente que no está", "clientes que no están")} en la prueba '
                            f'(por ejemplo: {_lista(sorted(map(str, sobran))[:5])}).'))
    if mp[c.lote].isna().any():
        out.append(Hallazgo('error', 'mapa_lotes', 'lote_vacio',
                            f'{_plural(int(mp[c.lote].isna().sum()), "fila del mapa no tiene", "filas del mapa no tienen")} lote.'))

    # --- plantilla
    lotes_mp = set(mp[c.lote].dropna().astype(str))
    if pl is None:
        out.append(Hallazgo('info', 'plantilla', 'plantilla_generada',
                            f'No se subió plantilla: se armará con los {len(lotes_mp)} lotes del mapa, en orden.'))
    else:
        lotes_pl = set(pl[c.lote].dropna().astype(str))
        vacios = sorted(lotes_pl - lotes_mp)
        if vacios:
            out.append(Hallazgo('error', 'plantilla', 'lotes_vacios',
                                f'{_plural(len(vacios), "lote de la plantilla no tiene", "lotes de la plantilla no tienen")} '
                                f'clientes en el mapa: {_lista(vacios)}.', vacios))
        fuera = sorted(lotes_mp - lotes_pl)
        if fuera:
            out.append(Hallazgo('error', 'plantilla', 'lotes_fuera_de_plantilla',
                                f'{_plural(len(fuera), "lote del mapa no está", "lotes del mapa no están")} en la plantilla: {_lista(fuera)}.', fuera))
        if pl[c.lote].duplicated().any():
            out.append(Hallazgo('error', 'plantilla', 'lotes_duplicados', 'La plantilla repite lotes.'))
    if not any(h.nivel == 'error' and h.archivo in ('mapa_lotes', 'plantilla') for h in out):
        tam = mp[c.lote].value_counts()
        out.append(Hallazgo('info', 'mapa_lotes', 'lotes',
                            f'{len(tam)} lotes, de {_n(tam.min())} a {_n(tam.max())} clientes cada uno.'))
    return out


def _revisar_variables(te: pd.DataFrame, pre: 'Preprocesador', cfg: ConfigDatos) -> list[Hallazgo]:
    c, out = cfg.columnas, []
    falta = [v for v in pre.variables if v not in te.columns]
    if falta:
        out.append(Hallazgo('error', 'prueba', 'faltan_variables',
                            f'{"Falta 1 columna" if len(falta) == 1 else f"Faltan {len(falta)} columnas"} que el modelo necesita: '
                            f'{_lista(falta)}.', falta))
    sobran = [v for v in te.columns if v not in pre.variables and v not in (c.id, c.fecha, c.objetivo, c.lote)]
    if sobran:
        out.append(Hallazgo('advertencia', 'prueba', 'columnas_sobrantes',
                            f'{_plural(len(sobran), "columna no la usa", "columnas no las usa")} el modelo y se ignorará'
                            f'{"n" if len(sobran) > 1 else ""}: {_lista(sobran)}.', sobran))
    for v in [v for v in pre.variables if v in te.columns]:
        if v in pre.categorias:
            x = te[v].fillna(SIN_DATO).astype(str)
            nuevas = x[~x.isin(pre.categorias[v])]
            if len(nuevas):
                vc = nuevas.value_counts()
                out.append(Hallazgo('advertencia', 'prueba', 'categorias_nuevas',
                                    f'{v} trae {_plural(len(vc), "categoría", "categorías")} que el modelo nunca vio '
                                    f'({_lista([f"{k}: {_n(n)} filas" for k, n in vc.items()], 4)}); se tratarán como dato faltante.',
                                    [str(k) for k in vc.index]))
        elif not pd.api.types.is_numeric_dtype(te[v]):
            raros = pd.to_numeric(te[v], errors='coerce').isna() & te[v].notna()
            out.append(Hallazgo('error', 'prueba', 'tipo',
                                f'La columna {v} debería ser numérica, pero trae texto en {_plural(int(raros.sum()), "fila", "filas")} '
                                f'(por ejemplo: {_lista(te.loc[raros, v].astype(str).unique()[:3])}).'))
    vac = te[[v for v in pre.variables if v in te.columns]].isna().mean()
    altos = vac[vac > UMBRAL_VACIOS].sort_values(ascending=False)
    todo_vacio = altos[altos >= 1].index.tolist()
    if todo_vacio:
        out.append(Hallazgo('advertencia', 'prueba', 'variables_vacias',
                            f'{_plural(len(todo_vacio), "variable viene", "variables vienen")} completamente vacía'
                            f'{"s" if len(todo_vacio) > 1 else ""}: {_lista(todo_vacio)}. El modelo las trata como dato faltante.', todo_vacio))
    parciales = altos[altos < 1]
    if len(parciales):
        out.append(Hallazgo('advertencia', 'prueba', 'muchos_vacios',
                            f'{_plural(len(parciales), "variable está vacía", "variables están vacías")} en más de la mitad de las filas: '
                            f'{_lista([f"{k} ({_pct(x, 0)})" for k, x in parciales.items()], 5)}.'))
    return out


def _exigir(hallazgos: list[Hallazgo]) -> None:
    errores = [h.mensaje for h in hallazgos if h.nivel == 'error']
    if errores:
        raise ErrorDatos(' '.join(errores))
    for h in hallazgos:
        if h.nivel == 'advertencia':
            log.warning('%s', h.mensaje)


def validar_entrenamiento(df: pd.DataFrame, cfg: ConfigDatos) -> None:
    _exigir(revisar_entrenamiento(df, cfg))


def validar_prediccion(te: pd.DataFrame, mp: pd.DataFrame, pl: pd.DataFrame, cfg: ConfigDatos) -> None:
    _exigir(revisar_prediccion(te, mp, pl, cfg))


# ------------------------------------------------------------------ reporte para la pantalla y el informe
def perfil(df: pd.DataFrame, lectura: Lectura | None, nombre_original: str, cfg: ConfigDatos,
           variables: list[str] | None = None, filas_vista: int = 5) -> dict:
    """Ficha de un archivo: tamaño, cómo se leyó, vista previa y % de vacíos por variable."""
    c = cfg.columnas
    vistas = df.head(filas_vista).astype(object).where(df.head(filas_vista).notna(), '')
    cols = [v for v in (variables or df.columns) if v in df.columns and v not in (c.id, c.fecha)]
    vac = df[cols].isna().mean().sort_values(ascending=False) if cols else pd.Series(dtype=float)
    return {
        'nombre': nombre_original, 'filas': int(len(df)), 'columnas': int(df.shape[1]),
        'formato': lectura.formato if lectura else 'csv',
        'separador': {',': 'coma', ';': 'punto y coma', '\t': 'tabulador', '|': 'barra'}.get(lectura.separador or '', None) if lectura else None,
        'codificacion': lectura.codificacion if lectura else None, 'decimal': lectura.decimal if lectura else '.',
        'vista_previa': {'columnas': [str(x) for x in df.columns],
                         'filas': [[_celda(x) for x in fila] for fila in vistas.itertuples(index=False)]},
        'vacios': [{'variable': str(k), 'pct': round(float(x), 4)} for k, x in vac.items() if x > 0],
        'fechas': _fechas(df, cfg),
    }


def _celda(x) -> str:
    if isinstance(x, float):
        return f'{x:.6g}'
    return str(x)


@dataclass
class ReporteValidacion:
    modo: str
    hallazgos: list[Hallazgo] = field(default_factory=list)
    archivos: dict[str, dict] = field(default_factory=dict)

    @property
    def errores(self) -> list[Hallazgo]:
        return [h for h in self.hallazgos if h.nivel == 'error']

    @property
    def ok(self) -> bool:
        return not self.errores

    def resumen(self) -> str:
        if self.ok:
            adv = sum(h.nivel == 'advertencia' for h in self.hallazgos)
            return 'Todo listo para procesar.' if not adv else f'Se puede procesar, con {_plural(adv, "advertencia", "advertencias")}.'
        e = len(self.errores)
        return f'Hay {_plural(e, "problema que impide", "problemas que impiden")} procesar: {self.errores[0].mensaje}'

    def a_dict(self) -> dict:
        orden = {'error': 0, 'advertencia': 1, 'info': 2}
        return {'modo': self.modo, 'ok': self.ok, 'resumen': self.resumen(),
                'errores': len(self.errores), 'advertencias': sum(h.nivel == 'advertencia' for h in self.hallazgos),
                'hallazgos': [asdict(h) for h in sorted(self.hallazgos, key=lambda h: orden[h.nivel])],
                'archivos': self.archivos}


def columnas_esperadas(archivo: str, cfg: ConfigDatos, variables: list[str] | None = None) -> list[str]:
    """Encabezados de la plantilla vacía que se ofrece para descargar."""
    c, vs = cfg.columnas, list(variables or [])
    return {'entrenamiento': [c.id, c.fecha, c.objetivo, *vs], 'prueba': [c.id, c.fecha, *vs],
            'mapa_lotes': [c.id, c.lote], 'plantilla': [c.lote, c.salida]}[archivo]


# ------------------------------------------------------------------ variables
class Preprocesador:
    """Decide qué columnas son variables y fija las categorías de las categóricas."""

    def __init__(self, variables: list[str] | None = None, categorias: dict[str, list[str]] | None = None):
        self.variables = variables or []
        self.categorias = categorias or {}

    def ajustar(self, tr: pd.DataFrame, cfg: ConfigDatos) -> 'Preprocesador':
        c = cfg.columnas
        excluidas = {c.id, c.fecha, c.objetivo, 'OFF'}
        self.variables = [v for v in tr.columns if v not in excluidas]
        cats = [v for v in self.variables if v in cfg.categoricas or not pd.api.types.is_numeric_dtype(tr[v])]
        self.categorias = {v: sorted(set(tr[v].fillna(SIN_DATO).astype(str))) for v in cats}
        return self

    def transformar(self, df: pd.DataFrame) -> pd.DataFrame:
        falta = [v for v in self.variables if v not in df.columns]
        if falta:
            raise ErrorDatos(f'Faltan variables que el modelo necesita: {falta}')
        X = df[self.variables].copy()
        for v, cats in self.categorias.items():
            x = X[v].fillna(SIN_DATO).astype(str)
            nuevas = ~x.isin(cats)
            if nuevas.any():                   # categoría nunca vista: se trata como faltante
                log.warning('%s: %d filas con categorías no vistas en entrenamiento (%s) -> faltante',
                            v, int(nuevas.sum()), sorted(x[nuevas].unique())[:5])
                x = x.where(~nuevas)
            X[v] = x.astype(pd.CategoricalDtype(cats))
        for v in self.variables:
            if v not in self.categorias and not pd.api.types.is_numeric_dtype(X[v]):
                raise ErrorDatos(f'La variable {v} debería ser numérica')
        return X

    def a_dict(self) -> dict:
        return {'variables': self.variables, 'categorias': self.categorias}

    @classmethod
    def desde_dict(cls, d: dict) -> 'Preprocesador':
        return cls(d['variables'], d['categorias'])


def tasas_mensuales(tr: pd.DataFrame, cfg: ConfigDatos) -> pd.Series:
    return tr.groupby(cfg.columnas.fecha)[cfg.columnas.objetivo].mean().sort_index()


def resumen(tr: pd.DataFrame, cfg: ConfigDatos) -> pd.DataFrame:
    c = cfg.columnas
    return tr.groupby(c.fecha)[c.objetivo].agg(clientes='size', tasa='mean')


__all__ = ['ErrorDatos', 'Insumos', 'Preprocesador', 'leer_entrenamiento', 'leer_prediccion', 'leer_tabla', 'Lectura',
           'validar_entrenamiento', 'validar_prediccion', 'revisar_entrenamiento', 'revisar_tipo_archivo', 'revisar_prediccion', 'Hallazgo',
           'ReporteValidacion', 'perfil', 'plantilla_desde_mapa', 'columnas_esperadas', 'tasas_mensuales', 'resumen']
