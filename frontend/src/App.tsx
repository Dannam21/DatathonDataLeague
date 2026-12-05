import { useCallback, useEffect, useState } from 'react'
import {
  ErrorApi, historial, respaldo, resultadoCorrida, salud, urlDocs,
  type CorridaResumen, type Instantanea, type ResultadoCorrida, type Salud,
} from './api'
import { hrefRuta, ir, useRuta, type Ruta } from './rutas'
import VistaResultado from './componentes/VistaResultado'
import SubirDatos from './componentes/SubirDatos'
import Historial from './componentes/Historial'

export default function App() {
  const ruta = useRuta()
  const [api, setApi] = useState<Salud | null | undefined>(undefined)          // undefined = conectando · null = sin API
  const [corridas, setCorridas] = useState<CorridaResumen[]>([])
  const [activa, setActiva] = useState<string | null>(null)

  useEffect(() => { salud().then(setApi) }, [])

  const refrescar = useCallback(() => {
    if (!api) return
    historial().then(h => { setCorridas(h.corridas); setActiva(h.activa) }).catch(() => { /* la API se cayó: se mantiene lo último */ })
  }, [api])
  useEffect(() => { refrescar() }, [refrescar, ruta.vista])

  // mientras haya corridas en proceso, el historial se actualiza solo
  const hayEnCurso = corridas.some(c => c.estado === 'en_cola' || c.estado === 'procesando')
  useEffect(() => {
    if (!hayEnCurso) return
    const t = setInterval(refrescar, 3000)
    return () => clearInterval(t)
  }, [hayEnCurso, refrescar])

  const enlace = (r: Ruta, texto: string, activo: boolean) => (
    <a href={hrefRuta(r)} className={`pestana ${activo ? 'activa' : ''}`} aria-current={activo ? 'page' : undefined}>{texto}</a>
  )

  return (
    <>
      <a className="saltar" href="#contenido">Ir al contenido</a>
      <header className="barra">
        <div className="marca"><span className="logo" aria-hidden />Marea<small>Reto 3 · Data League 2026</small></div>
        <nav className="pestanas" aria-label="Secciones">
          {enlace({ vista: 'resultado', id: null }, 'Resultado', ruta.vista === 'resultado')}
          {enlace({ vista: 'subir' }, 'Subir datos', ruta.vista === 'subir')}
          {enlace({ vista: 'historial' }, 'Historial', ruta.vista === 'historial')}
        </nav>
        <div className="estado">
          {api === undefined ? <span className="pill">Conectando…</span>
            : api ? <a className="pill vivo" href={urlDocs} target="_blank" rel="noreferrer">API en vivo · v{api.version}</a>
            : <span className="pill" title="Inicia la API con: reto3 servir">Sin servidor: datos exportados</span>}
        </div>
      </header>

      <main id="contenido" tabIndex={-1}>
        {api === null && <AvisoSinApi vista={ruta.vista} />}
        {ruta.vista === 'subir' && api && <SubirDatos onTerminada={id => { refrescar(); ir({ vista: 'resultado', id }) }} />}
        {ruta.vista === 'historial' && api && <Historial corridas={corridas} activa={activa} onCambio={refrescar} />}
        {ruta.vista === 'resultado' && (
          <Resultado api={api} id={ruta.id ?? api?.corrida_activa ?? null} corridas={corridas} />
        )}
      </main>

      <footer>
        Marea · Reto 3 · el frontend no calcula probabilidades: todo lo que muestra viene del modelo
        {api ? ' (API en vivo)' : ' (última exportación: reto3 exportar)'}.
      </footer>
    </>
  )
}

function AvisoSinApi({ vista }: { vista: Ruta['vista'] }) {
  return (
    <p className="aviso advertencia aviso-api" role="status">
      {vista === 'resultado'
        ? 'Sin servidor: se muestra la última instantánea exportada. '
        : 'Para subir datos y ver el historial hace falta la API. '}
      Inicia el servidor con <code>reto3 servir</code> y recarga la página.
    </p>
  )
}

/** Carga el resultado de una corrida (o la instantánea si no hay API) y lo muestra en Marea. */
function Resultado({ api, id, corridas }: { api: Salud | null | undefined; id: string | null; corridas: CorridaResumen[] }) {
  const [d, setD] = useState<Instantanea | ResultadoCorrida>(respaldo)
  const [mostrada, setMostrada] = useState<string | null>(null)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!api || !id) { setD(respaldo); setMostrada(null); return }
    let vigente = true
    setCargando(true); setError(null)
    resultadoCorrida(id)
      .then(r => { if (vigente) { setD(r); setMostrada(id) } })
      .catch((e: unknown) => {
        if (!vigente) return
        setError(e instanceof ErrorApi && e.estado === 404 ? `No existe la corrida ${id}.`
          : e instanceof ErrorApi && e.estado === 503 ? 'Todavía no hay un modelo entrenado: sube tus datos en modo «Reentrenar con mis datos».'
          : `No se pudo cargar la corrida: ${e instanceof Error ? e.message : String(e)}`)
        setD(respaldo); setMostrada(null)
      })
      .finally(() => { if (vigente) setCargando(false) })
    return () => { vigente = false }
  }, [api, id])

  return (
    <>
      <div aria-live="polite">
        {cargando && <p className="aviso neutro"><span className="giro" aria-hidden /> Cargando la corrida…</p>}
        {error && <p className="aviso error">{error} Se muestra la instantánea exportada. <a href={hrefRuta({ vista: 'subir' })}>Subir datos</a></p>}
      </div>
      <VistaResultado key={mostrada ?? 'instantanea'} d={d} corrida={mostrada} corridas={corridas}
                      onElegirCorrida={c => ir({ vista: 'resultado', id: c })} />
    </>
  )
}
