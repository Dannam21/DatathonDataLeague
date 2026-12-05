# Guion de demo · 3 minutos

**Antes de empezar** (no cuenta en los 3 minutos)

```bash
source .venv/bin/activate
reto3 servir                                   # terminal 1
cd frontend && npm run dev                     # terminal 2 → abrir http://localhost:5173
```

Ten a mano la carpeta `data/` con los 4 CSV del reto. Si quieres mostrar el reentrenamiento sin esperar,
procesa una corrida antes (paso 3) y en la demo ábrela desde el Historial.

---

**0:00 · El problema (15 s)**
«La empresa quiere saber cuántos clientes de cada lote recibirán un crédito de consumo el mes que viene.
Hasta hoy eso pedía un científico de datos. Ahora lo hace el analista, desde el navegador.»

**0:15 · Subir (30 s)**
1. Pestaña **Subir datos**.
2. Elegir **Reentrenar con mis datos**.
3. Arrastrar los 4 CSV de `data/` a la zona punteada: cada uno cae en su tarjeta por el nombre.
4. En un segundo aparece la validación: **«Todo listo para procesar»**, con 4 fechas de corte (mayo a agosto),
   68.248 clientes y 20 lotes de unos 3.412.
   *Si hay tiempo:* mostrar el botón **Plantilla vacía**: así sabe la empresa qué columnas subir.

**0:45 · Validar (20 s)**
«Si falta algo, lo decimos en castellano.» Quitar la plantilla y soltar un archivo de prueba sin una columna:
aparece en coral «Falta 1 columna que el modelo necesita: …» y **Procesar** queda deshabilitado.
Volver a poner el archivo correcto: verde.

**1:05 · Procesar (25 s, o abrir una corrida ya hecha)**
Clic en **Procesar**. La barra avanza por pasos: validando → entrenando → validando el modelo → prediciendo →
armando el informe, con el reloj al lado (≈ 90 s en total). Mientras tanto:
«Reentrena con sus datos, corre los backtests y arma el informe. Cada carga queda guardada aparte.»
(Si se prefiere no esperar: **Historial → Abrir** la corrida hecha antes.)

**1:30 · Ver 13.535 (20 s)**
Al terminar se abre la corrida en Marea: **13.535 clientes**, 19,83 %, margen por azar ±98.
En **Comparar con… → Modelo vigente (envío a Kaggle)**: las marcas coral coinciden con los tubos, diferencia +0.
«Mismo código, mismos números que el envío que quedó 5.º en el privado.»

**1:50 · Mover la tasa (20 s)**
Arrastrar la línea amarilla hacia 21 %: los tubos suben al instante y el total pasa a 14.332.
Clic en el chip **Prudente** (18,98 %): 12.955. «Negocio decide la tasa; el modelo reparte por lote.»

**2:10 · Abrir un lote (20 s)**
Clic en el tubo **05**: abajo aparece la cola de llamadas de ese lote, con la probabilidad y los 3 motivos
(«Uso de tarjetas», «Entidades donde usa tarjeta»…). Cambiar **Asesores** a 20: la curva muestra qué parte
de los desembolsos se alcanza.

**2:30 · Descargar el informe y el Excel (30 s)**
Panel **Descargas**:
1. **Informe interactivo (HTML)**: se abre en otra pestaña, sin internet. Mostrar el resumen en 3 líneas,
   mover el control de tasa (sección 4) y ordenar la tabla por lote (sección 3).
2. **Libro Excel**: hojas Resumen, Lotes, Escenarios, Segmentos, Clientes priorizados (68.248 filas con filtros
   y colores), Calidad de datos y Diccionario.

**3:00 · Cierre**
«Subir, validar, procesar y llevarse el informe: sin código, en la computadora de la empresa,
sin base de datos ni nube.»
