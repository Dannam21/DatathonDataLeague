"""Registro de artefactos: lo que el entrenamiento deja para la predicción.

artefactos/
  manifiesto.json          versión, fecha, huella de config y de datos, nivel, archivos de modelo
  preprocesador.json       variables y categorías
  modelo/*.txt             boosters principales (una por semilla)
  modelo_sin_base/*.txt    modelo auxiliar del factor de composición
  importancia.csv
"""
from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import lightgbm
import pandas as pd

from . import __version__
from .config import Config
from .datos import Preprocesador
from .modelo import ModeloPropension
from .nivel import Nivel

MANIFIESTO = 'manifiesto.json'


def huella_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()[:16]


@dataclass
class Artefactos:
    preprocesador: Preprocesador
    modelo: ModeloPropension
    modelo_sin_base: ModeloPropension
    nivel: Nivel
    tasas_mensuales: dict[str, float]
    manifiesto: dict

    def guardar(self, carpeta: Path, cfg: Config, extra: dict | None = None) -> Path:
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / 'preprocesador.json').write_text(json.dumps(self.preprocesador.a_dict(), ensure_ascii=False, indent=1))
        arch = self.modelo.guardar(carpeta / 'modelo', 'propension')
        arch_sb = self.modelo_sin_base.guardar(carpeta / 'modelo_sin_base', 'sin_base')
        self.modelo.importancia().round(4).to_csv(carpeta / 'importancia.csv')
        self.manifiesto = {
            'version_solucion': __version__,
            'creado': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'huella_config': cfg.huella(),
            'entorno': {'python': platform.python_version(), 'lightgbm': lightgbm.__version__,
                        'pandas': pd.__version__},
            'modelo': {'parametros': cfg.modelo.parametros, 'rondas': self.modelo.rondas,
                       'semillas': list(self.modelo.semillas), 'archivos': arch},
            'modelo_sin_base': {'semillas': list(self.modelo_sin_base.semillas), 'archivos': arch_sb},
            'nivel': self.nivel.a_dict(),
            'tasas_mensuales': self.tasas_mensuales,
            **(extra or {}),
        }
        (carpeta / MANIFIESTO).write_text(json.dumps(self.manifiesto, ensure_ascii=False, indent=1))
        return carpeta

    @classmethod
    def cargar(cls, carpeta: Path) -> 'Artefactos':
        if not (carpeta / MANIFIESTO).exists():
            raise FileNotFoundError(f'No hay artefactos en {carpeta}. Ejecuta primero: reto3 entrenar')
        man = json.loads((carpeta / MANIFIESTO).read_text())
        pre = Preprocesador.desde_dict(json.loads((carpeta / 'preprocesador.json').read_text()))
        m = man['modelo']
        modelo = ModeloPropension.cargar(carpeta / 'modelo', m['archivos'], m['parametros'], m['rondas'],
                                         tuple(m['semillas']))
        sb = man['modelo_sin_base']
        sin_base = ModeloPropension.cargar(carpeta / 'modelo_sin_base', sb['archivos'], m['parametros'], m['rondas'],
                                           tuple(sb['semillas']))
        return cls(pre, modelo, sin_base, Nivel(**man['nivel']), man['tasas_mensuales'], man)
