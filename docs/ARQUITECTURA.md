# Arquitectura · Reto 3, tamaño de la oportunidad

## 1. El problema, en una línea

Para cada lote (L01–L20), estimar **cuántos clientes recibirán al menos un desembolso de crédito de consumo** el mes siguiente al corte. La métrica es el MAE por lote.

La pregunta se descompone en dos, y la arquitectura respeta esa división:

| Pregunta | Quién la responde | Por qué va separada |
|---|---|---|
| **¿Quién** es más propenso? | `modelo.py` (LightGBM) | Es estable mes a mes (AUC entre 0,71 y 0,75 en los 4 meses) |
| **¿Cuántos** en total? | `nivel.py` (regla de nivel + escenarios) | Cambia con el mercado (julio llegó a 28,4 %) y ninguna variable lo explica |

Si las dos preguntas se mezclan en un solo modelo, el pico de julio contamina el ranking de clientes. Separadas, cada una se valida y se ajusta por su cuenta.

## 2. Vista general

```mermaid
flowchart LR
    subgraph Entrada
        A[entrenamiento.csv]:::d
        B[prueba.csv · mapa_lotes · plantilla]:::d
        Y[configs/reto3.yaml]:::c
    end
    subgraph Entrenar["reto3 entrenar (solo ve el pasado)"]
        D1[datos.py<br/>contrato + Preprocesador]
        M1[modelo.py<br/>LightGBM x3 semillas<br/>con punto de partida por mes]
        N1[nivel.py<br/>mes base + modelo sin mes base]
    end
    R[(artefactos/<br/>manifiesto.json · modelos · preprocesador)]:::s
    subgraph Predecir["reto3 predecir"]
        D2[datos.py<br/>valida prueba vs lotes]
        N2[nivel.py<br/>factor de composición<br/>+ escenario]
        G[agregacion.py<br/>calibrar → sumar por lote<br/>→ redondeo de mayor resto]
    end
    O[resultados/<br/>submission_*.csv · clientes_priorizados · resumen.json]:::s
    API[api.py · REST]:::x
    UI[Dashboard React]:::x
    V[evaluacion.py<br/>reto3 validar · backtests A y B]

    Y --> Entrenar & Predecir & V
    A --> D1 --> M1 --> R
    D1 --> N1 --> R
    B --> D2
    R --> D2 --> N2 --> G --> O
    R --> API --> UI
    A --> V
    classDef d fill:#EEF3F2,stroke:#0F5257
    classDef c fill:#FFF4E0,stroke:#F2A541
    classDef s fill:#E6EEF0,stroke:#14213D
    classDef x fill:#F7E3DE,stroke:#C8553D
```

## 3. Capas y responsabilidades

Cada módulo hace una sola cosa y solo conoce a los de abajo. No hay dependencias circulares.

```
frontend/ (React + TS)       ← pantalla del analista y del jurado
        │  HTTP (o instantánea JSON si no hay servidor)
cli.py · api.py (FastAPI)    ← entrada (personas y sistemas)
        │
corridas.py · informe.py     ← cargas desde el navegador (cola, carpetas) e informe HTML / Excel
        │
servicio.py · explicacion.py ← respuestas listas para el frontend y motivos por cliente
        │
pipeline.py                  ← casos de uso: entrenar, predecir, validar
        │
 ┌──────┼──────────┬──────────────┬──────────────┐
datos   modelo     nivel          agregacion     evaluacion
 └──────┴──────────┴──────────────┴──────────────┘
        │
config.py · artefactos.py    ← configuración y persistencia
```

| Módulo | Responsabilidad | No hace |
|---|---|---|
| `config.py` | Lee y valida el YAML en objetos inmutables; calcula una huella de la configuración | No contiene números del método en el código |
| `datos.py` | Lectura CSV/XLSX (separador `,` o `;`, UTF-8 o Latin-1, decimal con coma). Contrato de archivos en un solo lugar (`revisar_*`): da el reporte de validación previa (error / advertencia / dato, con mensajes de negocio) y el pipeline falla con los mismos errores. El `Preprocesador` fija variables y categorías **solo con entrenamiento** | No entrena nada |
| `modelo.py` | `ModeloPropension`: entrena con `init_score = logit(tasa del mes)`, promedia semillas, devuelve el puntaje **sin** el nivel, la importancia y los motivos (SHAP) | No decide cuántos |
| `nivel.py` | Mes base (último mes normal), pico histórico, factor de composición y tasa por escenario | No toca clientes |
| `agregacion.py` | `calibrar` (desplaza el logit a la tasa), suma por lote y redondeo de mayor resto que conserva el total | No sabe de modelos |
| `evaluacion.py` | MAE por lote con particiones al azar, piso de azar, prueba de lotes aleatorios, backtests A y B, búsqueda de rondas | No escribe envíos |
| `artefactos.py` | Guarda y carga modelos + manifiesto (versión, fecha, huella de config y de datos, entorno) | — |
| `pipeline.py` | Orquesta los casos de uso y escribe los resultados | No implementa fórmulas |
| `servicio.py` | Arma las respuestas del frontend (lotes con incertidumbre, cobertura, prioridad, rejilla de tasas, segmentos, clientes con motivos, instantánea). Lo usan la API y `reto3 exportar`, así que el frontend ve lo mismo con o sin servidor | No sabe de HTTP |
| `explicacion.py` | Nombres legibles de variables y motivos por cliente (SHAP), también vectorizado para todos los clientes | — |
| `corridas.py` | `GestorCorridas`: guarda cada carga en `corridas/<id>/`, valida, encola y procesa en un hilo (una a la vez) llamando a `pipeline.entrenar / validar / predecir` con la misma configuración apuntando a la carpeta de la corrida; `estado.json` con paso, % de avance, tiempos, huellas y totales | No implementa fórmulas ni sabe de HTTP |
| `informe.py` | Arma el informe HTML (un archivo, JS y SVG embebidos) y el Excel (openpyxl) con lo que ya calculó el Servicio | No calcula probabilidades |
| `cli.py`, `api.py` | Entrada por terminal y por HTTP (FastAPI): reciben archivos (tope 500 MB, solo .csv/.xlsx), traducen errores a 404 / 409 / 413 / 422 | No tienen lógica de negocio |
| `frontend/` | React + TypeScript: `api.ts` (tipos y cliente con respaldo), `Marea` (tubos + línea de tasa + comparación), `Recorrido`, `Llamadas`, `SubirDatos`, `Historial`, `Descargas` | No calcula probabilidades: solo muestra lo que da el backend |

## 4. Flujos

**Entrenar** (`reto3 entrenar`): lee solo `entrenamiento.csv` → valida → ajusta el Preprocesador → entrena el modelo principal (3 semillas × 400 rondas) → identifica el mes base (agosto, 19,36 %) → entrena el modelo auxiliar sin ese mes y guarda su propensión media en el mes base → escribe `artefactos/`.

**Predecir** (`reto3 predecir -e medio2`): carga los artefactos → valida prueba, mapa y plantilla → puntúa → factor de composición (1,0113) → tasa estimada (19,58 %) → escenario (+0,25 → 19,83 %) → calibra → suma por lote → `submission_reto3_medio2.csv` (13.535).

**Validar** (`reto3 validar`): early stopping dejando cada mes fuera (resultado: 400 rondas). El backtest A mide si el modelo sabe quién: MAE 16,4–18,4 contra 17,2–20,1 sin modelo, cerca del piso de azar. El backtest B prueba la regla de nivel usando solo meses anteriores.

**Servir** (`reto3 servir`): la API puntúa una vez al arrancar (unos 3 s). Después, cada consulta de escenario o tasa responde en unos 30 ms.

```mermaid
sequenceDiagram
    participant U as Analista / Dashboard
    participant API as api.py
    participant P as pipeline.puntuar
    participant A as artefactos/
    U->>API: GET /lotes?tasa=0.20
    Note over API: al iniciar: carga artefactos y puntúa la prueba una vez
    API->>API: calibrar(puntaje, 0.20) + suma por lote (caché)
    API-->>U: 20 lotes, total 13.650
```

**Cargar datos desde el navegador** (`POST /corridas`): de la carga al informe.

```mermaid
flowchart LR
    U[Analista<br/>Subir datos]:::x -->|arrastra CSV / XLSX| V[POST /corridas/validar<br/>datos.revisar_*]
    V -->|reporte: errores · advertencias · vista previa| U
    U -->|Procesar| C[POST /corridas<br/>valida otra vez · 422 si hay errores]
    C --> D[(corridas/&lt;id&gt;/datos<br/>CSV estándar · huellas)]:::s
    C --> Q{{cola · un hilo<br/>una corrida a la vez}}
    Q --> E1[entrenar<br/>solo modo completo]
    E1 --> E2[validar · backtests A y B<br/>solo modo completo]
    Q -.solo_prediccion: copia artefactos/.-> E3
    E2 --> E3[predecir<br/>escenarios + envíos]
    E3 --> E4[Servicio + informe.py<br/>resultado.json · clientes con motivos<br/>informe.html · informe.xlsx]
    E4 --> R[(corridas/&lt;id&gt;/resultados · informe)]:::s
    Q -. estado.json: paso, % , tiempos .-> P[GET /corridas/&lt;id&gt;<br/>cada segundo]
    P --> U
    R --> M[GET /corridas/&lt;id&gt;/resultado<br/>Marea muestra esa corrida]:::x
    R --> I[Descargas: HTML · Excel · envío · clientes]:::x
    classDef s fill:#E6EEF0,stroke:#14213D
    classDef x fill:#F7E3DE,stroke:#C8553D
```

```
corridas/20261205-122400-d6zia7/
  datos/          prueba.csv · mapa_lotes_reto3.csv · plantilla_envio_reto3.csv · entrenamiento.csv
  artefactos/     el modelo con que se predijo (reentrenado, o copia del vigente)
  resultados/     submission_*.csv · escenarios · resumen.json · resultado.json · clientes_con_motivos.csv · backtests
  informe/        informe.html · informe.xlsx
  estado.json     estado, paso, % de avance, errores, tiempos por paso, huellas, escenario oficial y totales
  validacion.json el reporte de la validación previa
```

## 5. Decisiones de diseño

| # | Decisión | Alternativa descartada | Por qué |
|---|---|---|---|
| D1 | Separar quién (modelo) de cuántos (nivel) | Un modelo que prediga todo | El nivel mensual no se explica con las variables; mezclado, el pico de julio sesga el ranking |
| D2 | Punto de partida por mes (`init_score`) | Variable "mes" o ignorar el mes | El modelo no puede usar el mes para memorizar el nivel, así que aprende el perfil del cliente |
| D3 | Conteo = suma de probabilidades | Contar clientes con p > 0,5 | Backtest A: el corte en 0,5 da un MAE de más de 500; la suma da unos 17 |
| D4 | Redondeo de mayor resto, con empates por orden de lote | `round()` por lote | El total cuadra exactamente y el resultado es determinista |
| D5 | Entrenar y predecir separados, con artefactos persistidos | Un script monolítico | Un mes nuevo se predice sin reentrenar, y queda registro de qué modelo produjo cada envío |
| D6 | Categorías fijadas con entrenamiento; las no vistas pasan a faltante con aviso | Unir las categorías de entrenamiento y prueba | Así la predicción no depende de los datos futuros. En el reto ambas opciones dan el mismo resultado (prueba ⊂ entrenamiento) |
| D7 | Escenarios en la configuración | Variantes escritas en el código | Negocio cambia la tasa sin tocar el código, y cada envío queda trazado a una regla con nombre |
| D8 | Factor de composición con un modelo que no vio el mes base | Usar el modelo principal | El principal ya conoce a los clientes de agosto, y eso sesgaría la comparación |
| D9 | Capa de servicio compartida por la API y la instantánea | Que el frontend llame a la API o lea un JSON distinto | La demo funciona sin servidor con los mismos números, y no hay dos lógicas que mantener |
| D10 | Rejilla de tasas precalculada en el frontend | Llamar a la API en cada movimiento del mouse | El arrastre responde al instante; al soltar, la API da el valor exacto |
| D11 | Una carpeta por corrida y la misma configuración apuntando a ella (`Config.con_carpetas`) | Una base de datos, o un segundo flujo para cargas web | Sin servicios externos; cada corrida es reproducible y se puede borrar entera. La prueba lenta exige que una corrida "completo" con los datos del reto dé los 6 envíos idénticos a Kaggle |
| D12 | Un hilo y una cola en el mismo proceso | Celery, Redis | Una corrida usa todos los núcleos (LightGBM); de a una es lo más rápido y no necesita infraestructura. Si el servidor se reinicia, las corridas a medias quedan como fallidas (no se reintentan solas) |
| D13 | Los archivos se guardan con los nombres de la configuración; un CSV con coma y UTF-8 se copia tal cual | Reescribir todo con pandas | Mismos bytes = mismos números. Solo se convierten `;`, Latin-1 y XLSX |
| D14 | Un solo contrato de datos para la validación previa y el pipeline | Validaciones distintas en la web y en el pipeline | Lo que la pantalla aprueba es exactamente lo que el pipeline acepta |
| D15 | Validar antes de crear la corrida (422 con el reporte) | Fallar a mitad del proceso | El analista corrige en segundos, sin esperar el entrenamiento |
| D16 | Modo "solo predicción" copia el modelo vigente a la corrida | Leerlo directamente de `artefactos/` | Si mañana se reentrena, la corrida de hoy sigue explicando con qué modelo se hizo |
| D17 | Motivos SHAP de todos los clientes calculados una vez, al armar el informe (~30 s) | Calcularlos en cada descarga | La descarga de clientes y el Excel son inmediatos |
| D18 | Informe HTML con datos en JSON y JS/SVG embebidos, sin librerías ni fuentes externas | PDF, o un HTML que pida datos a la API | Se manda por correo y se abre sin internet; el control de tasa usa la misma rejilla que Marea |
| D19 | Sin mes atípico, el escenario "pico" se omite en la corrida (con advertencia) | Fallar | Los datos de otra empresa pueden no tener un pico; los demás escenarios no cambian |
| D20 | Endpoints de siempre = corrida activa (la última terminada); `base` = modelo vigente | Romper las rutas existentes | El frontend y los scripts anteriores siguen funcionando |

## 6. Atributos de calidad

- **Reproducibilidad:** LightGBM `deterministic` + `force_row_wise`, semillas fijas y orden estable. La prueba `test_reproduce_los_envios_de_kaggle` exige que los 6 envíos sean **idénticos byte a byte** a los subidos (medio2 = privado 18,86).
- **Trazabilidad:** `manifiesto.json` guarda la versión, la fecha, la huella de la configuración, la huella del CSV de entrenamiento, las versiones de librerías y el nivel. `resumen.json` guarda la huella de la prueba.
- **Robustez ante datos nuevos:** el contrato de datos se valida antes de entrenar o predecir, con errores claros (código de salida 2). Una categoría nueva no rompe la predicción. Si no hay mes atípico, el escenario pico avisa.
- **Pruebas:** 25. Unitarias (calibración, redondeo, regla de nivel, contrato, configuración), flujo completo, API y servicio con datos sintéticos; corridas (solo predicción por la API, completo igual al pipeline), validación previa (422 legible, `;`, Latin-1, XLSX, extensiones), informe HTML (un archivo, sin internet, JS sin errores de sintaxis; con Playwright si está instalado) y Excel (hojas, filtros, congelado). Lentas: la regresión de Kaggle y una corrida completa con los datos del reto que también debe dar los envíos idénticos (≈ 2 min en total).
- **Rendimiento:** entrenar ≈ 15 s, backtests ≈ 40 s, predecir ≈ 2 s, informe ≈ 35 s (corrida completa ≈ 90 s); validación previa de los 4 archivos ≈ 1 s; consulta de la API ≈ 30 ms.
- **Seguridad básica:** tope de 500 MB por archivo, solo `.csv` y `.xlsx`, nombres saneados (nunca se usan como ruta), ids de corrida validados con una expresión regular, cada corrida aislada en su carpeta, CORS configurable (`reto3 servir --cors` o `RETO3_CORS`).
- **Extensible:** un escenario nuevo es una línea en el YAML; otro modelo solo tiene que implementar la interfaz `ajustar / puntaje`.

## 7. Con datos nuevos (por ejemplo, otro mes)

Desde el navegador: «Subir datos» → «Reentrenar con mis datos» (o «Solo predecir» si solo cambió la prueba). Desde la terminal:

1. Copiar los CSV nuevos a `data/` (mismos nombres o ajustar `datos.archivos` en el YAML).
2. `reto3 todo --validar` → reentrena, valida y genera todos los escenarios.
3. Revisar `resultados/resumen.json`: mes base, factor de composición, tasa y prueba de lotes aleatorios.
4. Si solo cambió la prueba (mismo entrenamiento): basta con `reto3 predecir`.
