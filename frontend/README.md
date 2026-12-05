# Marea · frontend (React + TypeScript)

La tasa de octubre es una línea que se arrastra; los 20 lotes son tubos que se llenan con lo que calcula el modelo.
Debajo: el recorrido para el jurado (quién, cuánto, por lote, comprobado) y la cola de llamadas por lote.

## Correr

```bash
# 1) backend (otra terminal, en la carpeta raíz, con el entorno activado)
reto3 todo        # solo la primera vez
reto3 servir      # API FastAPI en http://127.0.0.1:8000

# 2) frontend
cd frontend
npm install
npm run dev       # http://localhost:5173
```

Si la API no está corriendo, la página funciona igual con `src/datos/instantanea.json`
(la etiqueta de arriba dice «Sin servidor»). Para actualizar esa copia: `reto3 exportar`.

`npm run build` genera `dist/index.html`, un solo archivo que se abre con doble clic.
Otra dirección de API: `VITE_API_URL=http://otra:8000 npm run dev`.

## Pantallas

- **Resultado** (`#/` o `#/corrida/<id>`): Marea con la corrida elegida arriba, «Comparar con…» (marcas coral con el
  total de otra corrida en cada tubo) y el panel de **Descargas** (informe HTML, Excel, envío CSV, clientes).
- **Subir datos** (`#/subir`): tarjetas por archivo con arrastrar y soltar, plantillas vacías, modo «Solo predecir» /
  «Reentrenar», validación previa al instante (con vista previa de 5 filas) y barra de avance por pasos.
- **Historial** (`#/historial`): corridas con estado, total y acciones (abrir, descargar, eliminar).

Sin la API, Resultado usa la instantánea y las otras dos pantallas avisan que hace falta `reto3 servir`.

## Estructura

```
src/api.ts                 tipos + cliente de la API + respaldo (la app no sabe de dónde vienen los datos)
src/App.tsx                navegación (rutas con #, sin librerías) y carga de la corrida
src/rutas.ts               #/subir, #/historial, #/corrida/<id>
src/componentes/VistaResultado.tsx  estado: escenario, tasa, lote seleccionado, comparación
src/componentes/SubirDatos.tsx      carga, validación previa y avance
src/componentes/Historial.tsx · Descargas.tsx
src/componentes/Marea.tsx  los tubos y la línea de nivel (SVG, arrastre con mouse, touch y teclado)
src/componentes/Recorrido.tsx   los 4 pasos del método
src/componentes/Llamadas.tsx    capacidad del equipo, curva de cobertura y cola por lote
src/formato.ts             números en formato peruano (13.535 · 19,83 %)
```

Mientras se arrastra la línea, los tubos usan una rejilla precalculada (respuesta inmediata).
Al soltar, la API calcula el valor exacto para esa tasa.
