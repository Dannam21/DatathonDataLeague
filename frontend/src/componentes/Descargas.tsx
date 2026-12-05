import { useState } from 'react'
import { CORRIDA_BASE, urlClientes, urlEnvio, urlInforme, urlInformePdf, descargar, type SupuestosCampana, type VistaTasa } from '../api'

interface Props {
  /** id de la corrida abierta; null = instantánea sin servidor */
  corrida: string | null
  vista: VistaTasa
  supuestos: SupuestosCampana
  onEnvioTasa: () => void
}

/** Lo que el analista se lleva de la corrida abierta. */
export default function Descargas({ corrida, vista, supuestos, onEnvioTasa }: Props) {
  const [generando, setGenerando] = useState(false)
  const [error, setError] = useState('')
  const { escenario } = vista
  async function bajarPdf() {
    if (!corrida) return
    setGenerando(true)
    setError('')
    try {
      await descargar(urlInformePdf(corrida, vista, supuestos), 'informe.pdf')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo descargar el PDF.')
    } finally {
      setGenerando(false)
    }
  }
  const real = corrida !== null && corrida !== CORRIDA_BASE
  return (
    <aside className="descargas" aria-labelledby="t-descargas">
      <h2 id="t-descargas">Descargas</h2>
      <ul>
        <li><button type="button" className="boton" disabled={!corrida || generando} onClick={bajarPdf}>
          {generando ? 'Generando…' : 'Descargar informe PDF'}
        </button>
          <small>{corrida ? 'Usa la tasa y los supuestos de campaña en pantalla.' : 'El PDF requiere la API.'}</small>
          {error && <p role="alert">{error}</p>}
        </li>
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
