.PHONY: instalar todo predecir validar servir pruebas pruebas-rapidas frontend limpiar
instalar:        ; pip install -e ".[api,dev]"
todo:            ; reto3 todo
predecir:        ; reto3 predecir -e medio2
validar:         ; reto3 validar
servir:          ; reto3 servir
pruebas:         ; pytest -q
pruebas-rapidas: ; pytest -q -m "not lento"
frontend:        ; cd frontend && npm install && npm run build
limpiar:         ; rm -rf artefactos resultados corridas .pytest_cache
