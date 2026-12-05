import { CORRIDA_BASE, urlClientes, urlEnvio, urlInforme } from '../api'

interface Props {
  /** id de la corrida abierta; null = instantánea sin servidor */
  corrida: string | null
  escenario: string | null
  onEnvioTasa: () => void
}

/** Lo que el analista se lleva de la corrida abierta. */
export default function Descargas({ corrida, escenario, onEnvioTasa }: Props) {
  const real = corrida !== null && corrida !== CORRIDA_BASE
  return (
    <aside className="descargas" aria-labelledby="t-descargas">
      <h2 id="t-descargas">Descargas</h2>
      <ul>
        {real && <li><a className="boton" href={urlInforme(corrida, 'html')} target="_blank" rel="noreferrer">Informe interactivo (HTML)</a>
          <small>Un solo archivo; se abre sin internet.</small></li>}
        {real && <li><a className="boton suave" href={urlInforme(corrida, 'xlsx')}>Libro Excel para el analista</a>
          <small>Resumen, lotes, escenarios, segmentos, clientes, calidad.</small></li>}
        {corrida && escenario && <li><a className="boton suave" href={urlEnvio(corrida, escenario)}>Envío CSV del escenario</a>
          <small>ID_LOTE, TOTAL_ESTIMADO</small></li>}
        <li><button className="boton suave" onClick={onEnvioTasa}>Envío CSV de la tasa en pantalla</button>
          <small>Lo que muestran los tubos ahora.</small></li>
        {real && <li><a className="boton suave" href={urlClientes(corrida)}>Todos los clientes (CSV)</a>
          <small>Probabilidad, ranking, decil, lote y 3 motivos.</small></li>}
      </ul>
      {!real && <p className="nota">{corrida ? 'El informe y el Excel se generan al procesar una corrida en «Subir datos».'
        : 'Para el informe y el Excel hace falta la API (reto3 servir).'}</p>}
    </aside>
  )
}
