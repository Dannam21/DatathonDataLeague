"""Carga y valida la configuración (configs/reto3.yaml) en objetos inmutables."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml


class ErrorConfig(ValueError):
    """La configuración no es válida."""


@dataclass(frozen=True)
class Columnas:
    id: str = 'ID_REGISTRO'
    fecha: str = 'FECHA'
    objetivo: str = 'TARGET'
    lote: str = 'ID_LOTE'
    salida: str = 'TOTAL_ESTIMADO'


@dataclass(frozen=True)
class ConfigDatos:
    carpeta: str
    archivos: dict[str, str]
    columnas: Columnas
    categoricas: tuple[str, ...]

    def ruta(self, clave: str) -> Path:
        return Path(self.carpeta) / self.archivos[clave]


@dataclass(frozen=True)
class ConfigModelo:
    rondas: int
    semillas: tuple[int, ...]
    semilla_composicion: int
    parametros: dict[str, Any]


@dataclass(frozen=True)
class Escenario:
    """Una forma de fijar la tasa del mes: ajuste en puntos sobre la estimación, o una tasa fija."""
    nombre: str
    ajuste_pts: float = 0.0
    tasa: float | str | None = None          # número, o 'pico_historico'

    def describir(self) -> str:
        if self.tasa == 'pico_historico':
            return 'tasa del mes atípico más alto'
        if self.tasa is not None:
            return f'tasa fija {float(self.tasa):.2%}'
        return f'estimación {self.ajuste_pts:+.2f} pts'


@dataclass(frozen=True)
class ConfigEvaluacion:
    repeticiones: int = 300
    semilla: int = 0
    max_rondas_busqueda: int = 1000
    paciencia: int = 50


@dataclass(frozen=True)
class ConfigPersonal:
    """Supuestos para traducir desembolsos en asesores (no tocan el modelo ni los conteos).
    asesores = ⌈ desembolsos × pct_asesor × minutos ÷ 60 ÷ (horas × dias) ⌉"""
    pct_asesor: float = 0.70      # parte de los desembolsos que pasa por un asesor
    minutos: float = 45           # minutos de asesor por desembolso (contacto, evaluación, cierre)
    horas: float = 6              # horas productivas por asesor y día
    dias: int = 20                # días hábiles del mes

    def asesores(self, desembolsos: float) -> int:
        horas_necesarias = desembolsos * self.pct_asesor * self.minutos / 60
        return int(math.ceil(horas_necesarias / (self.horas * self.dias) - 1e-9)) if desembolsos > 0 else 0

    def con(self, **cambios: Any) -> 'ConfigPersonal':
        """Los mismos supuestos con algunos cambiados (los None se ignoran)."""
        c = replace(self, **{k: v for k, v in cambios.items() if v is not None})
        _validar_personal(c)
        return c

    def a_dict(self) -> dict:
        return asdict(self)


def _validar_personal(p: 'ConfigPersonal') -> None:
    if not 0 < p.pct_asesor <= 1:
        raise ErrorConfig('personal.pct_asesor debe estar entre 0 y 1 (por ejemplo 0.70)')
    if not p.minutos > 0 or not 0 < p.horas <= 24 or not 1 <= p.dias <= 31:
        raise ErrorConfig('personal: minutos > 0, horas entre 0 y 24, días entre 1 y 31')


@dataclass(frozen=True)
class ConfigSalida:
    artefactos: str = 'artefactos'
    resultados: str = 'resultados'
    prefijo_envio: str = 'submission_reto3'
    corridas: str = 'corridas'               # una carpeta por cada carga hecha desde el navegador


@dataclass(frozen=True)
class Config:
    datos: ConfigDatos
    modelo: ConfigModelo
    umbral_atipico: float
    escenarios: dict[str, Escenario]
    escenario_oficial: str
    evaluacion: ConfigEvaluacion = field(default_factory=ConfigEvaluacion)
    salida: ConfigSalida = field(default_factory=ConfigSalida)
    historial_kaggle: tuple = ()             # resultados reales de los envíos (solo informativo)
    personal: ConfigPersonal = field(default_factory=ConfigPersonal)

    def huella(self) -> str:
        """Hash corto de la configuración del modelo: se guarda con los artefactos para trazabilidad."""
        parte = {'datos': asdict(self.datos), 'modelo': asdict(self.modelo), 'umbral': self.umbral_atipico}
        return hashlib.sha256(json.dumps(parte, sort_keys=True, default=str).encode()).hexdigest()[:12]

    def con_carpetas(self, datos: str | Path, artefactos: str | Path, resultados: str | Path) -> 'Config':
        """La misma configuración (mismo método, mismos números) apuntando a otras carpetas.
        Equivale a cargar_config(datos=..., artefactos=..., resultados=...) pero conserva los cambios
        hechos en memoria (por ejemplo, en las pruebas)."""
        return replace(self, datos=replace(self.datos, carpeta=str(datos)),
                       salida=replace(self.salida, artefactos=str(artefactos), resultados=str(resultados)))


def cargar_config(ruta: str | Path = 'configs/reto3.yaml', **cambios: Any) -> Config:
    """Lee el YAML. `cambios` permite sobrescribir carpetas desde la línea de comandos
    (datos=..., artefactos=..., resultados=..., corridas=...)."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorConfig(f'No existe el archivo de configuración: {ruta}')
    c = yaml.safe_load(ruta.read_text(encoding='utf-8'))

    d = c['datos']
    datos = ConfigDatos(carpeta=cambios.get('datos') or d['carpeta'], archivos=dict(d['archivos']),
                        columnas=Columnas(**d.get('columnas', {})), categoricas=tuple(d['categoricas']))
    m = c['modelo']
    modelo = ConfigModelo(rondas=int(m['rondas']), semillas=tuple(int(s) for s in m['semillas']),
                          semilla_composicion=int(m['semilla_composicion']), parametros=dict(m['parametros']))
    escenarios = {n: Escenario(nombre=n, **(v or {})) for n, v in c['escenarios'].items()}
    s = c.get('salida', {})
    salida = ConfigSalida(artefactos=cambios.get('artefactos') or s.get('artefactos', 'artefactos'),
                          resultados=cambios.get('resultados') or s.get('resultados', 'resultados'),
                          prefijo_envio=s.get('prefijo_envio', 'submission_reto3'),
                          corridas=cambios.get('corridas') or s.get('corridas', 'corridas'))
    cfg = Config(datos=datos, modelo=modelo, umbral_atipico=float(c['nivel']['umbral_atipico']),
                 escenarios=escenarios, escenario_oficial=c['escenario_oficial'],
                 evaluacion=ConfigEvaluacion(**c.get('evaluacion', {})), salida=salida,
                 historial_kaggle=tuple(c.get('historial_kaggle', [])),
                 personal=ConfigPersonal(**c.get('personal', {})))
    _validar(cfg)
    _validar_personal(cfg.personal)
    return cfg


def _validar(cfg: Config) -> None:
    faltan = {'entrenamiento', 'prueba', 'mapa_lotes', 'plantilla'} - set(cfg.datos.archivos)
    if faltan:
        raise ErrorConfig(f'datos.archivos necesita: {sorted(faltan)}')
    if cfg.modelo.rondas < 1 or not cfg.modelo.semillas:
        raise ErrorConfig('modelo.rondas debe ser >= 1 y debe haber al menos una semilla')
    if cfg.modelo.parametros.get('objective') != 'binary':
        raise ErrorConfig('el modelo debe ser binario (objective: binary)')
    if not cfg.umbral_atipico > 1:
        raise ErrorConfig('nivel.umbral_atipico debe ser > 1')
    if cfg.escenario_oficial not in cfg.escenarios:
        raise ErrorConfig(f'escenario_oficial "{cfg.escenario_oficial}" no está en escenarios')
    for e in cfg.escenarios.values():
        if isinstance(e.tasa, str) and e.tasa != 'pico_historico':
            raise ErrorConfig(f'escenario {e.nombre}: tasa debe ser un número o "pico_historico"')
        if isinstance(e.tasa, (int, float)) and not 0 < e.tasa < 1:
            raise ErrorConfig(f'escenario {e.nombre}: la tasa fija debe estar entre 0 y 1')
