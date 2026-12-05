"""Explicación para negocio: nombres legibles de variables y motivos por cliente (contribuciones SHAP)."""
from __future__ import annotations

import numpy as np
import pandas as pd

ETIQUETAS = {
    'MTOUSO_TARJETA_RCC': 'Uso de tarjetas (S/)', 'NROENT_USO_TARJ_RCC': 'Entidades donde usa tarjeta',
    'SALCAP_TOT_RCC': 'Deuda total en el sistema (S/)', 'NROENT_DIR_CONSUMO_RCC_3M': 'Entidades con deuda de consumo',
    'PROM_INC_RCC_ULT60M': 'Crecimiento de su deuda (60 m)', 'INGRESO': 'Ingreso (S/)', 'EDAD': 'Edad',
    'NRO_DESEMBOLSOS_ENT_ULT60M': 'Desembolsos previos en la entidad', 'NROENT_TOT_RCC': 'Entidades con deuda',
    'SALDO_VIGENTE': 'Saldo vigente (S/)', 'MESES_PENDIENTES_MAX': 'Meses que le faltan pagar',
    'AVANCE_CUO_TOT': 'Avance de cuotas pagadas', 'SOW_ENT': 'Parte de su deuda en la entidad',
    'PEOR_ATRASO_RCC': 'Peor atraso (días)', 'RATIOSALDO_RCC_3M': 'Variación de deuda (3 m)',
    'SALDO_CONSUMO_PROM_RCC_ULT3M': 'Deuda de consumo (3 m, S/)', 'ANTIGÜEDAD_SF': 'Meses en el sistema',
    'TICKET_PROMEDIO_DESEM_ENT_ULTTOTAL': 'Monto promedio de sus créditos (S/)',
    'NRO_CREDITOS_ACTUAL_ENT': 'Créditos vigentes en la entidad', 'PEOR_CALIFICACION_RCC_ULT12M': 'Peor calificación SBS',
    'NRO_CUO_PAG_MIN': 'Cuotas pagadas', 'MONTO_DESEMBOLSADO_ENT': 'Monto desembolsado (S/)',
    'PLAZO_PROM_MESES_ENT': 'Plazo promedio (meses)', 'PLAZO_MESES_MIN_ORI': 'Plazo mínimo original (meses)',
    'SALDO_CONVENIO_PROM_RCC_ULT12M': 'Deuda por convenio (12 m, S/)', 'MESES_VIG_CREORI_MIN': 'Meses del crédito más nuevo',
    'AVANCE_MONTO_MAX': 'Avance máximo del monto pagado', 'TASA_MAXIMA_ACTUAL_ENT': 'Tasa máxima actual',
    'TASA_MIN_ENT': 'Tasa mínima', 'TASA_MAX_ENT': 'Tasa máxima', 'ANTIGUEDAD_PRIMER_DESEM_ENT': 'Antigüedad como cliente',
    'NIVEL_EDUCATIVO': 'Nivel educativo', 'ESTADO_CIVIL': 'Estado civil', 'TIPO_VIVIENDA': 'Tipo de vivienda',
    'GENERO': 'Género',
}


def etiqueta(variable: str) -> str:
    return ETIQUETAS.get(variable, variable.replace('_', ' ').capitalize())


def _valor(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return 'sin dato'
    if isinstance(v, (int, float, np.integer, np.floating)):
        if float(v).is_integer():
            return f'{int(v):,}'.replace(',', '.')
        t = f'{v:,.0f}' if abs(v) >= 10 else f'{v:,.2f}'
        return t.replace(',', '_').replace('.', ',').replace('_', '.')     # 1.234,56
    return str(v)


def motivos(contribuciones: pd.DataFrame, valores: pd.DataFrame, n: int = 3) -> list[list[dict]]:
    """Para cada fila, las `n` variables que más SUBEN su propensión, con su valor."""
    salida = []
    for i in range(len(contribuciones)):
        fila = contribuciones.iloc[i]
        top = fila[fila > 0].sort_values(ascending=False).head(n)
        salida.append([{'variable': v, 'etiqueta': etiqueta(v), 'valor': _valor(valores.iloc[i][v]),
                        'aporte': round(float(a), 4)} for v, a in top.items()])
    return salida


def motivos_texto(contribuciones: pd.DataFrame, valores: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """Versión vectorizada de `motivos` para muchos clientes (el CSV de todos los clientes):
    columnas motivo_1..n con el texto «Etiqueta: valor», solo para variables que SUBEN la propensión."""
    c = contribuciones.to_numpy()
    orden = np.argsort(-c, axis=1, kind='stable')[:, :n]
    nombres = np.asarray(contribuciones.columns)
    out = {}
    for k in range(n):
        if k >= orden.shape[1]:                     # el modelo tiene menos variables que motivos pedidos
            out[f'motivo_{k + 1}'] = [''] * len(c)
            continue
        j = orden[:, k]
        positivo = c[np.arange(len(c)), j] > 0
        col = []
        for i, (jj, ok) in enumerate(zip(j, positivo)):
            col.append(f'{etiqueta(nombres[jj])}: {_valor(valores.iat[i, valores.columns.get_loc(nombres[jj])])}' if ok else '')
        out[f'motivo_{k + 1}'] = col
    return pd.DataFrame(out, index=contribuciones.index)
