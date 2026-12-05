# Reto 3 · Tamaño de la Oportunidad (Data League 2026)

Solución reproducible y MVP de autoservicio (**Marea**) para estimar **cuántos clientes de cada lote (`L01–L20`) recibirán al menos un desembolso de crédito de consumo el mes siguiente**, y priorizar a quién llamar primero con explicaciones en lenguaje de negocio.

## Métrica oficial y resultado en Kaggle

| Concepto | Valor |
|---|---|
| **Métrica oficial** | **MAE por lote** (*Mean Absolute Error* sobre `TOTAL_ESTIMADO` por `ID_LOTE`) |
| **Envío seleccionado** | `medio2` → `resultados/submission_reto3_medio2.csv` |
| **Score Kaggle Público** | **`14,67`** |
| **Score Kaggle Privado** | **`18,86`** (**5.º lugar**) |
| **Tasa y total estimados** | `19,83 %` (`0,198319`) sobre `68.248` clientes → **`13.535` desembolsos** |
| **Reproducibilidad (Bases, punto 12)** | Determinista (`deterministic: true`, `force_row_wise: true`, semillas `[1, 2, 3]`). Reproduce **byte a byte** los 6 envíos subidos a Kaggle (`referencia/`), verificado por prueba automática |

### Escenarios generados

| Escenario | Regla sobre tasa estimada (`19,58 %`) | Tasa | Total estimado | Kaggle Público | Kaggle Privado |
|---|---|---:|---:|---:|---:|
| `bajo` (Prudente) | `-0,60 pts` | 18,98 % | 12.955 | — | — |
| `principal` | `+0,00 pts` | 19,58 % | 13.364 | 16,17 | 22,00 |
| `medio` | `+0,18 pts` | 19,76 % | 13.487 | 14,83 | 19,64 |
| **`medio2` (Oficial)** | **`+0,25 pts`** | **19,83 %** | **13.535** | **14,67** | **18,86** |
| `alto` (Optimista) | `+0,60 pts` | 20,18 % | 13.774 | 18,33 | 19,36 |
| `pico` (Estrés) | Repite pico histórico (julio) | 28,40 % | 19.381 | — | — |

---

## Reproducción paso a paso (de cero al envío oficial)

### 1. Requisitos previos
- **Python 3.12+** (sin base de datos ni servicios en la nube).
- **Node.js 20+** (opcional, solo para ejecutar el frontend Marea en modo desarrollo).

### 2. Instalar dependencias

```bash
git clone https://github.com/Dannam21/DatathonDataLeague.git
cd DatathonDataLeague

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
pip install -e . --no-deps
# Alternativa equivalente con extras de API y pruebas:
# pip install -e ".[api,dev]"
```

> `requirements.txt` fija `lightgbm==4.7.0` y las versiones mínimas compatibles del resto de librerías. Todos los parámetros del método viven centralizados en [`configs/reto3.yaml`](configs/reto3.yaml).

### 3. Colocar los datos en `data/`

Copia los 4 archivos CSV del reto dentro de la carpeta `data/` (incluida vacía en el repositorio):

| Archivo en `data/` | Columnas clave requeridas | Descripción |
|---|---|---|
| `data/entrenamiento.csv` | `ID_REGISTRO`, `FECHA`, `TARGET` + variables | Cortes históricos para entrenar y validar |
| `data/prueba.csv` | `ID_REGISTRO`, `FECHA` + variables | Corte a predecir (`68.248` clientes) |
| `data/mapa_lotes_reto3.csv` | `ID_REGISTRO`, `ID_LOTE` | Asignación de clientes a los 20 lotes |
| `data/plantilla_envio_reto3.csv` | `ID_LOTE`, `TOTAL_ESTIMADO` | Orden oficial de los lotes de salida |

### 4. Entrenar, predecir y verificar la métrica

```bash
reto3 todo                         # entrena + genera los 6 envíos y resumen (~40 s)
reto3 predecir -e medio2           # regenera solo el envío oficial usando artefactos guardados
reto3 validar                      # backtests A y B + búsqueda de rondas (~2 min)
```

`python -m reto3 ...` funciona igual. Al finalizar `reto3 todo`, el envío oficial queda en **`resultados/submission_reto3_medio2.csv`** (`13.535` desembolsos).

Para comprobar automáticamente que los 6 envíos generados coinciden **byte a byte** con los subidos a Kaggle:

```bash
pytest tests/test_flujo.py -k kaggle    # regresión exacta contra referencia/
pytest                                  # suite completa (31 pruebas)
```

<details>
<summary>Alternativas con Makefile y Docker</summary>

```bash
# Makefile
make instalar && make todo && make pruebas

# Docker (montando data/ en /app/data)
docker build -t reto3 .
docker run -v "$PWD/data:/app/data" -p 8000:8000 reto3
```

</details>

---

## Estructura del repositorio

| Ruta | Propósito |
|---|---|
| `data/` | Carpeta vacía (`.gitkeep`) donde se colocan los 4 CSV de entrenamiento y prueba |
| `notebooks/` | Cuaderno de análisis, backtests y verificación exacta ([`01_analisis_y_validacion.ipynb`](notebooks/01_analisis_y_validacion.ipynb)) |
| `src/reto3/` | Código fuente modular: preparación de datos, modelado, nivel, agregación, informes, API y CLI |
| `artefactos/` | Modelos LightGBM entrenados, preprocesador y `manifiesto.json` (equivale a `models/`, generado al entrenar) |
| `configs/` | [`reto3.yaml`](configs/reto3.yaml): configuración única de variables, hiperparámetros, escenarios y supuestos |
| `frontend/` | Aplicación web **Marea** (React + TypeScript), con soporte de escritorio y móvil |
| `resultados/` | Envíos CSV (`submission_reto3_*.csv`), escenarios, clientes priorizados, resumen y backtests |
| `referencia/` | Los 6 CSV subidos a Kaggle usados por la prueba automática de reproducibilidad |
| `tests/` | 31 pruebas con `pytest` (unitarias, flujo sintético, API, corridas, informes y regresión Kaggle) |
| `docs/` | [`ARQUITECTURA.md`](docs/ARQUITECTURA.md), [`DEMO.md`](docs/DEMO.md) y capturas en [`docs/capturas/`](docs/capturas/) |
| `corridas/` | Se crea al procesar cargas desde la web; aísla datos, modelo, resultados e informes de cada corrida |
| `requirements.txt` | Librerías y versiones necesarias para replicar el entorno |
| `README.md` | Contexto general, métrica oficial, guía de reproducción y documentación del MVP |

<details>
<summary>Detalle de módulos dentro de <code>src/reto3/</code></summary>

```text
src/reto3/
├── config.py        lectura y validación de configs/reto3.yaml + huella de configuración
├── datos.py         lectura CSV/XLSX (coma/punto y coma, UTF-8/Latin-1), validación previa y Preprocesador
├── modelo.py        LightGBM binario con init_score por mes (responde QUIÉN es más propenso)
├── nivel.py         mes base normal, detección de pico atípico, factor de composición y escenarios (CUÁNTO)
├── agregacion.py    calibración en logit → suma de probabilidades por lote → redondeo de mayor resto
├── evaluacion.py    MAE por lote, piso de azar, prueba de lotes aleatorios, backtests A/B y búsqueda de rondas
├── artefactos.py    persistencia de modelos y manifiesto.json (trazabilidad)
├── pipeline.py      casos de uso: entrenar / predecir / validar
├── explicacion.py   nombres de negocio y 3 motivos SHAP por cliente
├── servicio.py      respuestas compartidas por la API y la instantánea estática del frontend
├── corridas.py      gestión de cargas web: validación, cola secuencial y estado.json por corrida
├── informe.py       informe HTML interactivo autocontenido y libro Excel multi-hoja
├── informe_pdf.py   informes PDF (ejecutivo general y por lote para supervisores)
├── cli.py           interfaz de línea de comandos (reto3)
└── api.py           API REST con FastAPI
```

</details>

---

## Cómo funciona la solución (QUIÉN vs. CUÁNTO)

El problema se separa en dos preguntas independientes para evitar que meses atípicos (como el pico de julio, `28,40 %`) contaminen el ordenamiento de clientes:

1. **¿Quién es más propenso? (`modelo.py`)**
   Un LightGBM binario entrenado con `init_score = logit(tasa del mes)` (400 rondas, promedio de 3 semillas). Al fijar el nivel mensual como punto de partida, el modelo aprende únicamente el perfil del cliente y mantiene un **AUC estable entre `0,71` y `0,75`** en los 4 cortes.
2. **¿Cuántos desembolsos habrá en total? (`nivel.py`)**
   Parte del último mes normal (agosto, `19,36 %`), excluye automáticamente meses atípicos (`> 1,25 × mediana`) y ajusta por **factor de composición** (`1,0113`) calculado con un modelo auxiliar que no vio el mes base → tasa estimada `19,58 %` → escenario oficial `medio2` (`+0,25 pts` = `19,83 %`).
3. **Agregación por lote (`agregacion.py`)**
   Calibra las probabilidades al nivel del escenario, suma probabilidades por lote (en lugar de cortar en `p > 0,5`, que eleva el MAE por encima de 500) y aplica redondeo de mayor resto para conservar el total exacto (`13.535`).

Detalles completos, diagramas Mermaid y las 20 decisiones de arquitectura en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

---

## MVP interactivo: Marea (para el analista y gerencia)

```bash
reto3 servir                                   # terminal 1: API en http://127.0.0.1:8000 (docs en /docs)
cd frontend && npm install && npm run dev      # terminal 2: UI en http://localhost:5173
```

> Marea también funciona **sin servidor** usando la última instantánea exportada (`reto3 exportar`) y cuenta con diseño adaptable a móvil (ver [`docs/capturas/`](docs/capturas/)). Guion de demo de 3 minutos en [`docs/DEMO.md`](docs/DEMO.md).

### Qué puede hacer el usuario desde el navegador
1. **Subir datos y validar en 1 segundo:** arrastra CSV (`,`, `;`, UTF-8 o Latin-1) o Excel `.xlsx` hasta 500 MB. Si falta una columna, lo informa en lenguaje de negocio antes de procesar. Permite elegir **Solo predecir** o **Reentrenar con mis datos** y descargar plantillas vacías.
2. **Simular tasas y supuestos de campaña:** arrastra la línea de tasa en el gráfico de tubos por lote o selecciona chips de escenarios (*Prudente*, *Principal*, *Optimista*, *Pico*) para recalcular volúmenes y dimensionamiento de asesores al instante.
3. **Comparar dos tasas (A vs B) o dos corridas:** indica si la diferencia es un cambio real o ruido estadístico (margen por azar), cuántos asesores requiere cada escenario y cuánto cuesta equivocarse de tasa.
4. **Priorizar la gestión comercial ("A quién llamar"):** al hacer clic en cualquier lote muestra la cola de clientes con su probabilidad, decil, **3 motivos SHAP** en español de negocio y curva de cobertura según la capacidad del equipo.
5. **Explorar segmentos, validación e historial:** pestañas dedicadas a segmentos (SBS, edad, ingreso, vivienda, educación), backtests A/B y registro auditable de cada corrida en `corridas/<id>/`.

---

## Entregables que genera

| Archivo | Contenido |
|---|---|
| `resultados/submission_reto3_<escenario>.csv` | Envío listo para Kaggle (`ID_LOTE,TOTAL_ESTIMADO`) |
| `resultados/escenarios.csv` · `resumen.json` | Tasa, total, nivel base, factor de composición y piso de azar |
| `resultados/clientes_priorizados.csv` | Probabilidad, ranking y decil por cliente |
| `resultados/backtest_*.csv` · `rondas.csv` | Validación de propensión (A), regla de nivel (B) y early stopping |
| `corridas/<id>/informe/informe.html` | Informe interactivo en un solo archivo (funciona sin internet) |
| `corridas/<id>/informe/informe.xlsx` | Libro Excel: Resumen, Lotes, Escenarios, Segmentos, Clientes priorizados, Calidad y Diccionario |
| `GET .../informe.pdf` · `lotes/informes_pdf.zip` | Informes PDF listos para imprimir (ejecutivo general y uno por lote para supervisores) |
| `corridas/<id>/resultados/clientes_con_motivos.csv` | Todos los clientes con probabilidad, ranking, decil, lote y 3 motivos SHAP |

---

## Referencia rápida de la API REST

Documentación interactiva completa en `http://127.0.0.1:8000/docs`. Los endpoints sin prefijo `/corridas/{id}` apuntan a la **corrida activa** (`base` = modelo vigente).

| Grupo | Rutas principales |
|---|---|
| **Estado y plantillas** | `GET /salud` · `GET /plantillas/{archivo}.csv` |
| **Análisis y simulación** | `GET /nivel` · `GET /escenarios` · `GET /lotes?escenario=medio2\|tasa=0.20` · `GET /personal` · `GET /cobertura` · `GET /segmentos` · `GET /variables` · `GET /validacion` |
| **Cola comercial** | `GET /clientes/prioridad?top=100&lote=L05` · `GET /clientes/prioridad.{csv\|xlsx}` · `GET /envio.csv?escenario=medio2` |
| **Comparación A vs B** | `GET /corridas/{id}/comparar` (`?tasa_a=&tasa_b=&asesores=&llamadas=&dias=&otra=`) · `comparar.csv` · `comparar.xlsx` |
| **Corridas (cargas web)** | `POST /corridas/validar` · `POST /corridas` · `GET /corridas` · `GET /corridas/{id}` · `GET /corridas/{id}/resultado` · `DELETE /corridas/{id}` |
| **Descargas e informes** | `GET /corridas/{id}/informe.{html\|pdf\|xlsx}` · `clientes.csv` · `lotes/{lote}/informe.{html\|pdf\|xlsx}` · `lotes/informes.zip` · `lotes/informes_pdf.zip` |

---

## Checklist rápido para el evaluador

- [ ] Los 4 CSV originales fueron copiados en `data/`.
- [ ] `reto3 todo` finaliza sin errores y genera `resultados/submission_reto3_medio2.csv` con suma **`13.535`**.
- [ ] `pytest tests/test_flujo.py -k kaggle` confirma coincidencia **byte a byte** con `referencia/submission_reto3_medio2.csv` (MAE público `14,67` / privado `18,86`).
- [ ] `reto3 servir` + `npm run dev` en `frontend/` abre **Marea** con todos los escenarios, lotes y descargas disponibles.
