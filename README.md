# Reto 3 · Tamaño de la oportunidad (Data League 2026)

Estima cuántos clientes de cada lote recibirán al menos un desembolso de crédito de consumo el mes siguiente.

**Envío seleccionado:** `medio2`, con tasa de 19,83 % y un total de 13.535. Obtuvo 14,67 en el público y 18,86 en el privado (5.º lugar).
Esta versión (v7) reproduce **byte a byte** los 6 envíos subidos a Kaggle; lo comprueba una prueba automática.

Arquitectura, diagramas y decisiones: [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

## Para la empresa: subir datos y llevarse el informe

```bash
reto3 servir                                   # terminal 1: API en http://127.0.0.1:8000
cd frontend && npm install && npm run dev      # terminal 2: http://localhost:5173
```

1. **Subir datos**: arrastra prueba + mapa de lotes (+ plantilla opcional). Para reentrenar, también el entrenamiento.
   Se aceptan CSV (coma o punto y coma, UTF-8 o Latin-1) y Excel `.xlsx`, hasta 500 MB por archivo.
2. La **validación previa** dice qué falta o qué está mal, en lenguaje de negocio (errores en coral, advertencias en caléndula).
3. **Procesar**: la barra muestra cada paso (validando → entrenando → validando el modelo → prediciendo → armando el informe).
4. Al terminar se abre la corrida en Marea. **Descargas**: informe HTML (un solo archivo, funciona sin internet),
   Excel para el analista, envío CSV y todos los clientes con 3 motivos.

Cada carga queda en `corridas/<id>/` (datos, modelo, resultados, informe y `estado.json`); el **Historial** las lista.
Guion de demo de 3 minutos: [`docs/DEMO.md`](docs/DEMO.md).

**Comparar dos tasas**: en el gráfico de tubos, «Comparar dos tasas» muestra dos marcadores, A (petróleo) y B (caléndula).
Se arrastran, se mueven con las flechas (Shift salta de a 0,5 pts) o con un clic en el eje. Debajo, el panel «A vs B»
dice si la diferencia es un cambio real o ruido, cuántos asesores hacen falta y cuánto cuesta equivocarse de tasa.
Capturas en [`docs/capturas/`](docs/capturas/).

## Instalación (Mac, Python 3.12+ y Node 20+; sin base de datos ni nube)

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[api,dev]"
```

Copia los 4 CSV del reto en `data/` (entrenamiento, prueba, mapa_lotes_reto3, plantilla_envio_reto3).

## Uso

```bash
reto3 todo                       # entrena + genera todos los escenarios        (~40 s)
reto3 predecir -e medio2         # solo el envío oficial (usa los artefactos guardados)
reto3 validar                    # backtests A y B + búsqueda de rondas         (~2 min)
reto3 servir                     # API en http://127.0.0.1:8000/docs  (--cors http://mi-host:5173 para restringir)
reto3 corrida --modo completo --prueba data/prueba.csv --mapa data/mapa_lotes_reto3.csv \
              --plantilla data/plantilla_envio_reto3.csv --entrenamiento data/entrenamiento.csv
                                 # lo mismo que subir los archivos en el navegador (~90 s)
reto3 corridas                   # historial
reto3 informe --corrida <id>     # regenera el informe HTML y el Excel
pytest                           # 25 pruebas, incluidas la regresión contra Kaggle y una corrida completa con los datos del reto
```

`python -m reto3 ...` funciona igual. Para usar otras carpetas: `--datos`, `--artefactos`, `--resultados`, `--config`.

## Frontend (React + TypeScript)

```bash
reto3 servir                       # terminal 1: API
cd frontend && npm install && npm run dev   # terminal 2: http://localhost:5173
```

Sin la API funciona igual con la última `reto3 exportar`. Detalles en [`frontend/README.md`](frontend/README.md).

## Qué produce

| Archivo | Contenido |
|---|---|
| `resultados/submission_reto3_<escenario>.csv` | Envío para Kaggle (`ID_LOTE,TOTAL_ESTIMADO`) |
| `resultados/escenarios.csv` | Tasa y total de cada escenario |
| `resultados/clientes_priorizados.csv` | Probabilidad, ranking y decil por cliente (escenario oficial) |
| `resultados/resumen.json` | Nivel, factor de composición, piso de azar, prueba de lotes aleatorios |
| `resultados/backtest_*.csv` | Validación |
| `artefactos/` | Modelos + `manifiesto.json` (versión, huellas, entorno) |
| `corridas/<id>/informe/informe.html` | Informe interactivo para el analista (un solo archivo) |
| `corridas/<id>/informe/informe.xlsx` | Resumen, Lotes, Escenarios, Segmentos, Clientes priorizados, Calidad de datos, Diccionario |
| `corridas/<id>/resultados/clientes_con_motivos.csv` | Todos los clientes con probabilidad, ranking, decil, lote y 3 motivos |

## API

| Ruta | Devuelve |
|---|---|
| `GET /salud` | Estado, versión y huella del modelo |
| `GET /nivel` | Mes base, factor de composición, tasa estimada y tasas mensuales |
| `GET /escenarios` | Tasa y total por escenario |
| `GET /lotes?escenario=medio2` o `?tasa=0.20` | Conteo por lote |
| `GET /envio.csv?escenario=medio2` | El CSV listo para Kaggle |
| `GET /clientes/prioridad?top=100&lote=L05` | A quién llamar primero |
| `GET /segmentos` | Tasa esperada por calificación SBS, edad, ingreso, vivienda, educación y decil |
| `POST /corridas/validar` | Validación previa de los archivos (multipart), sin procesar |
| `POST /corridas` | Crea una corrida (`modo` = `solo_prediccion` o `completo`); 422 con el reporte si hay errores |
| `GET /corridas` · `GET /corridas/{id}` | Historial · estado y % de avance |
| `GET /corridas/{id}/resultado` | Todo lo que muestra Marea para esa corrida |
| `GET /corridas/{id}/lotes?tasa=` (y `/nivel`, `/escenarios`, `/cobertura`, ...) | Los mismos endpoints, por corrida (`base` = modelo vigente) |
| `GET /corridas/{id}/informe.html` · `informe.xlsx` · `envio.csv` · `clientes.csv` | Descargas |
| `GET /corridas/{id}/lotes/{lote}/informe.html` · `informe.xlsx` · `clientes.csv` (`?escenario=` o `?tasa=`) | Informe de un lote para su supervisor: resumen, escenarios, cola completa, capacidad, perfil, motivos |
| `GET /corridas/{id}/lotes/informes.zip` | Los informes HTML de todos los lotes |
| `GET /corridas/{id}/comparar?tasa_a=&tasa_b=&asesores=&llamadas=&dias=` | A contra B: totales, margen por azar, cambio real o ruido, por lote, cobertura y costo de equivocarse de tasa (`&otra=<corrida>`: corrida contra corrida). También `comparar.csv` y `comparar.xlsx` |
| `DELETE /corridas/{id}` | Elimina una corrida |
| `GET /plantillas/{archivo}.csv` | Encabezados que se esperan en cada archivo |

Los endpoints sin `/corridas/{id}` apuntan a la **corrida activa**: la última terminada o, si no hay, el modelo vigente.

## Estructura

```
configs/reto3.yaml     todos los parámetros y escenarios
src/reto3/
  config.py            configuración validada
  datos.py             lectura CSV/XLSX, contrato de archivos, validación previa + Preprocesador
  modelo.py            LightGBM con punto de partida por mes (el QUIÉN)
  nivel.py             regla de nivel y escenarios (el CUÁNTO)
  agregacion.py        calibrar → sumar por lote → redondeo de mayor resto
  evaluacion.py        MAE por lote, backtests, búsqueda de rondas
  artefactos.py        persistencia + manifiesto
  pipeline.py          casos de uso: entrenar / predecir / validar
  servicio.py          respuestas para el frontend (API e instantánea) + segmentos y clientes con motivos
  explicacion.py       motivos por cliente
  corridas.py          cada carga desde el navegador: carpeta, cola, ejecución en segundo plano
  informe.py           informe HTML autocontenido y libro Excel
  cli.py · api.py      terminal y REST (FastAPI)
frontend/              React + TypeScript (Marea)
tests/                 unitarias, flujo sintético, API, corridas e informe, regresión Kaggle
referencia/            los 6 CSV subidos a Kaggle (para la prueba de regresión)
docs/ARQUITECTURA.md · docs/DEMO.md
corridas/              (se crea al usar) una carpeta por carga
```

### Planificación de campaña

En **Resultado**, abre **Supuestos de campaña** para ajustar el escenario, la tasa
y la capacidad comercial. La capacidad se guarda en el navegador, sin cambiar
el modelo. El dimensionamiento muestra equivalentes a tiempo completo sin
redondear hacia arriba; los informes PDF conservan sus supuestos de siempre.

- `GET /corridas/{id}/personal`: parte de 90 %, 60 minutos, 6 horas y 22 días.
  Acepta `pct_asesor` como fracción (por ejemplo, `0.9`), `minutos`, `horas` y `dias`.
- `GET /corridas/{id}/segmentos?tasa=0.1983`: agrega participación estimada y alertas SBS.
- `GET /corridas/{id}/clientes/prioridad?tasa=0.1983&top=50`: incluye edad e ingreso cuando
  están disponibles. Las variantes `prioridad.csv` y `prioridad.xlsx` exportan
  la misma selección, independientemente del orden visual y de los filtros.

`reto3 exportar` incluye personal y segmentos en la nueva instantánea. Si el
entorno de uso es local y su distribución está autorizada, se puede usar
`--incluir-clientes` para agregar hasta 5.000 contactos. No se debe publicar ni
versionar una instantánea enriquecida con datos de clientes. La instantánea
histórica incluida en el repositorio no contiene segmentos ni los 5.000 contactos
y la vista lo informa sin inventar datos.
