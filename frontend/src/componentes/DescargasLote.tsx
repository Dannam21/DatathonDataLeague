import { useState } from 'react'
import {
  CORRIDA_BASE, descargar, urlClientes, urlInforme, urlInformeLote, urlInformesLotes,
  type FormatoLote, type VistaTasa,
} from '../api'
import { nombreEscenario, pct } from '../formato'

interface Props {
  /** corrida abierta; null = instantánea sin servidor */
  corrida: string | null
  /** lote tocado en los tubos (null = ninguno) */
  lote: string | null
  lotes: string[]
  vista: VistaTasa
}

const TODOS = '__todos__'
const ETIQUETA: Record<FormatoLote, string> = { html: 'Informe del lote (HTML)', xlsx: 'Informe del lote (Excel)', csv: 'Clientes del lote (CSV)' }

const Icono = () => (
  <svg className="icono-descarga" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
    <path d="M8 1.5v8.2M4.6 6.6 8 10l3.4-3.4M2.5 11.5v2h11v-2" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

/** Descargas del panel de la cola: el informe del lote elegido (o de cualquiera, con el selector) y el zip de todos. */
export default function DescargasLote({ corrida, lote, lotes, vista }: Props) {
  const [elegido, setElegido] = useState<string>(lotes[0] ?? TODOS)
  const [generando, setGenerando] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const objetivo = lote ?? elegido
  const sinApi = corrida === null
  const real = corrida !== null && corrida !== CORRIDA_BASE
  const texto = vista.escenario ? `escenario «${nombreEscenario(vista.escenario)}»` : `tasa de ${pct(vista.tasa)}`

  const bajar = async (clave: string, href: string, nombre: string) => {
    setGenerando(clave); setError(null)
    try { await descargar(href, nombre) } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setGenerando(null) }
  }

  const boton = (clave: string, etiqueta: string, href: (c: string) => string, nombre: string, deshabilitado = false) => (
    <button key={clave} type="button" className="boton suave con-icono" disabled={sinApi || deshabilitado || generando !== null}
            aria-busy={generando === clave} onClick={() => corrida && bajar(clave, href(corrida), nombre)}>
      <Icono />{generando === clave ? 'Generando…' : etiqueta}
    </button>
  )

  return (
    <div className="descargas-lote" role="group" aria-labelledby="t-descargas-lote">
      <p id="t-descargas-lote" className="dl-titulo">
        {lote ? <>Descargar el lote <b>{lote}</b></> : (
          <label>Descargar informe de:{' '}
            <select value={elegido} onChange={e => setElegido(e.target.value)} disabled={sinApi}>
              {lotes.map(l => <option key={l} value={l}>{l}</option>)}
              <option value={TODOS}>Todos</option>
            </select>
          </label>
        )}
        <small> · con el {texto}</small>
      </p>
      <div className="dl-botones">
        {objetivo !== TODOS
          ? (['html', 'xlsx', 'csv'] as FormatoLote[]).map(f =>
              boton(`${objetivo}-${f}`, ETIQUETA[f], c => urlInformeLote(c, objetivo, f, vista), `informe_${objetivo}.${f}`))
          : [
              boton('todos-html', 'Informe general (HTML)', c => urlInforme(c, 'html', true), 'informe.html', !real),
              boton('todos-xlsx', 'Informe general (Excel)', c => urlInforme(c, 'xlsx'), 'informe.xlsx', !real),
              boton('todos-csv', 'Todos los clientes (CSV)', c => urlClientes(c), 'clientes.csv', !real),
            ]}
        {boton('zip', 'Todos los lotes (ZIP)', c => urlInformesLotes(c, vista), 'informes_lotes.zip')}
      </div>
      <div aria-live="polite">
        {sinApi && <p className="nota">Requiere la API (reto3 servir).</p>}
        {!sinApi && objetivo === TODOS && !real && <p className="nota">El informe general se genera al procesar una corrida en «Subir datos».</p>}
        {!sinApi && objetivo === TODOS && real && <p className="nota">El informe general usa el escenario oficial.</p>}
        {generando === 'zip' && <p className="nota">Armando los {lotes.length} informes; puede tardar hasta un minuto.</p>}
        {error && <p className="aviso error" role="alert">No se pudo descargar: {error}</p>}
      </div>
    </div>
  )
}
