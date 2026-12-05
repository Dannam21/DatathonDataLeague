import { hrefRuta } from '../rutas'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import {
  crearCorrida, estadoCorrida, urlPlantilla, validarArchivos,
  type Corrida, type FichaArchivo, type Hallazgo, type Modo, type ReporteValidacion, type Rol,
} from '../api'
import { duracion, entero, pct, tamano } from '../formato'

interface Props { onTerminada: (id: string) => void }

const TARJETAS: { rol: Rol; titulo: string; texto: string; obligatorio: (m: Modo) => boolean }[] = [
  { rol: 'prueba', titulo: 'Prueba', texto: 'Los clientes a evaluar, con las variables del modelo.', obligatorio: () => true },
  { rol: 'mapa_lotes', titulo: 'Mapa de lotes', texto: 'A qué lote pertenece cada cliente (ID_REGISTRO, ID_LOTE).', obligatorio: () => true },
  { rol: 'plantilla', titulo: 'Plantilla de envío', texto: 'El orden de los lotes. Si falta, se arma con el mapa.', obligatorio: () => false },
  { rol: 'entrenamiento', titulo: 'Entrenamiento', texto: 'Meses anteriores con TARGET (0/1). Solo para reentrenar.', obligatorio: m => m === 'completo' },
]
const NOMBRE_ROL: Record<Rol | 'general', string> = {
  prueba: 'Prueba', mapa_lotes: 'Mapa de lotes', plantilla: 'Plantilla', entrenamiento: 'Entrenamiento', general: 'General',
}
const PASOS_MODO: Record<Modo, string[]> = {
  solo_prediccion: ['Validando los datos', 'Prediciendo', 'Armando el informe'],
  completo: ['Validando los datos', 'Entrenando el modelo', 'Validando el modelo', 'Prediciendo', 'Armando el informe'],
}
const EXT = /\.(csv|xlsx)$/i

/** Asigna un archivo soltado a su tarjeta por el nombre. */
function adivinarRol(nombre: string): Rol | null {
  const n = nombre.toLowerCase()
  if (/mapa|lote/.test(n)) return 'mapa_lotes'
  if (/plantilla|envio|envío|submission|template/.test(n)) return 'plantilla'
  if (/entren|train|histor/.test(n)) return 'entrenamiento'
  if (/prueba|test|clientes/.test(n)) return 'prueba'
  return null
}

export default function SubirDatos({ onTerminada }: Props) {
  const [modo, setModo] = useState<Modo>('solo_prediccion')
  const [archivos, setArchivos] = useState<Partial<Record<Rol, File>>>({})
  const [reporte, setReporte] = useState<ReporteValidacion | null>(null)
  const [validando, setValidando] = useState(false)
  const [aviso, setAviso] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const [corrida, setCorrida] = useState<Corrida | null>(null)
  const [arrastrando, setArrastrando] = useState(false)
  const [ahora, setAhora] = useState(() => Date.now() / 1000)
  const pedido = useRef(0)
  const inicioLocal = useRef(0)
  const entradaVarios = useRef<HTMLInputElement>(null)

  // ---------------------------------------------------------- validación previa al cambiar archivos o modo
  useEffect(() => {
    if (!Object.keys(archivos).length) { setReporte(null); return }
    const n = ++pedido.current
    setValidando(true); setAviso(null)
    const t = setTimeout(() => {
      validarArchivos(modo, archivos)
        .then(r => { if (n === pedido.current) setReporte(r) })
        .catch((e: Error) => { if (n === pedido.current) { setReporte(null); setAviso(`No se pudo validar: ${e.message}`) } })
        .finally(() => { if (n === pedido.current) setValidando(false) })
    }, 250)
    return () => clearTimeout(t)
  }, [archivos, modo])

  // ---------------------------------------------------------- avance de la corrida (cada segundo)
  const enCurso = corrida !== null && (corrida.estado === 'en_cola' || corrida.estado === 'procesando')
  useEffect(() => {
    if (!corrida || !enCurso) return
    const t = setInterval(() => {
      setAhora(Date.now() / 1000)
      estadoCorrida(corrida.id).then(c => {
        setCorrida(c)
        if (c.estado === 'terminada') setTimeout(() => onTerminada(c.id), 900)
      }).catch(() => { /* se reintenta en el siguiente segundo */ })
    }, 1000)
    return () => clearInterval(t)
  }, [corrida?.id, enCurso])  // eslint-disable-line react-hooks/exhaustive-deps

  const agregar = (lista: FileList | File[], rol?: Rol) => {
    const nuevos: Partial<Record<Rol, File>> = {}
    const ignorados: string[] = []
    for (const f of Array.from(lista)) {
      const r = rol ?? adivinarRol(f.name) ?? TARJETAS.find(t => !archivos[t.rol] && !nuevos[t.rol])?.rol
      if (!EXT.test(f.name) || !r) { ignorados.push(f.name); continue }
      nuevos[r] = f
    }
    setArchivos(a => ({ ...a, ...nuevos }))
    setCorrida(null)
    setAviso(ignorados.length ? `No se usaron: ${ignorados.join(', ')} (solo CSV o XLSX).` : null)
  }
  const quitar = (rol: Rol) => setArchivos(a => { const b = { ...a }; delete b[rol]; return b })

  const soltar = (e: DragEvent, rol?: Rol) => {
    e.preventDefault(); e.stopPropagation(); setArrastrando(false)
    if (e.dataTransfer.files.length) agregar(e.dataTransfer.files, rol)
  }

  const procesar = async () => {
    setEnviando(true); setAviso(null)
    const r = await crearCorrida(modo, archivos)
    setEnviando(false)
    if (r.ok) { inicioLocal.current = Date.now() / 1000; setAhora(inicioLocal.current); setCorrida(r.estado) }
    else { if (r.reporte) setReporte(r.reporte); setAviso(r.mensaje) }
  }

  const listo = !!reporte && reporte.ok && !validando && !enviando && !enCurso
  const estadoGeneral = !reporte ? null : !reporte.ok ? 'error' : reporte.advertencias ? 'advertencia' : 'ok'

  return (
    <section className="subir" aria-labelledby="t-subir">
      <header className="subir-cab">
        <h2 id="t-subir">Subir datos</h2>
        <p>Cada mes se agrega el corte anterior con su TARGET al entrenamiento y se reentrena; los datos no salen de la máquina del banco.</p>
        <a className="boton suave" href={hrefRuta({ vista: 'resultado', id: 'base' })}>Volver al corte del reto</a>
        <p>Sube tus archivos (CSV con coma o punto y coma, o Excel .xlsx). Los revisamos antes de procesar y te decimos qué corregir.</p>
      </header>

      <fieldset className="modos">
        <legend>¿Qué quieres hacer?</legend>
        {(['solo_prediccion', 'completo'] as Modo[]).map(m => (
          <label key={m} className={`modo ${modo === m ? 'activo' : ''}`}>
            <input type="radio" name="modo" value={m} checked={modo === m} onChange={() => { setModo(m); setCorrida(null) }} disabled={enCurso} />
            <b>{m === 'solo_prediccion' ? 'Solo predecir con el modelo actual' : 'Reentrenar con mis datos'}</b>
            <span>{m === 'solo_prediccion'
              ? 'Rápido (menos de un minuto). Usa el modelo ya entrenado con prueba + mapa de lotes.'
              : 'Además sube el entrenamiento: se valida, se reentrena y se corren los backtests (unos minutos).'}</span>
          </label>
        ))}
      </fieldset>

      <div className={`zona ${arrastrando ? 'encima' : ''}`}
           onDragOver={e => { e.preventDefault(); setArrastrando(true) }} onDragLeave={() => setArrastrando(false)} onDrop={e => soltar(e)}>
        <p className="zona-texto">
          Arrastra aquí tus archivos o{' '}
          <button type="button" className="enlace" onClick={() => entradaVarios.current?.click()} disabled={enCurso}>elígelos de tu computadora</button>.
          <span> Los asignamos por el nombre; también puedes soltar cada uno en su tarjeta.</span>
        </p>
        <input ref={entradaVarios} type="file" multiple accept=".csv,.xlsx" hidden onChange={e => { if (e.target.files) agregar(e.target.files); e.target.value = '' }} />
        <ul className="tarjetas-archivo">
          {TARJETAS.map(t => (
            <TarjetaArchivo key={t.rol} {...t} obligatorio={t.obligatorio(modo)} archivo={archivos[t.rol]} ficha={reporte?.archivos[t.rol]}
                            hallazgos={reporte?.hallazgos.filter(h => h.archivo === t.rol) ?? []} bloqueado={enCurso}
                            onElegir={f => agregar([f], t.rol)} onQuitar={() => quitar(t.rol)} onSoltar={e => soltar(e, t.rol)}
                            atenuado={t.rol === 'entrenamiento' && modo === 'solo_prediccion' && !archivos.entrenamiento} />
          ))}
        </ul>
      </div>

      <div aria-live="polite" className="vivo">
        {aviso && <p className="aviso error">{aviso}</p>}
        {validando && <p className="aviso neutro"><span className="giro" aria-hidden /> Revisando los archivos…</p>}
      </div>

      {reporte && !validando && <Reporte reporte={reporte} estado={estadoGeneral} />}

      <div className="acciones">
        <button className="boton grande" onClick={procesar} disabled={!listo} aria-describedby="nota-procesar">
          {enviando ? 'Enviando…' : 'Procesar'}
        </button>
        <span id="nota-procesar" className="nota">
          {!Object.keys(archivos).length ? 'Primero sube los archivos.'
            : validando ? 'Esperando la validación…'
            : reporte && !reporte.ok ? `Corrige ${reporte.errores === 1 ? 'el error' : `los ${reporte.errores} errores`} para poder procesar.`
            : enCurso ? 'Procesando…' : 'Listo para procesar.'}
        </span>
      </div>

      {corrida && <Avance corrida={corrida} ahora={ahora} inicioLocal={inicioLocal.current} modo={modo} onAbrir={() => onTerminada(corrida.id)} />}
    </section>
  )
}

// ------------------------------------------------------------------ tarjeta de un archivo
interface TarjetaProps {
  rol: Rol; titulo: string; texto: string; obligatorio: boolean; archivo?: File; ficha?: FichaArchivo; hallazgos: Hallazgo[]
  bloqueado: boolean; atenuado: boolean; onElegir: (f: File) => void; onQuitar: () => void; onSoltar: (e: DragEvent) => void
}

function TarjetaArchivo({ rol, titulo, texto, obligatorio, archivo, ficha, hallazgos, bloqueado, atenuado, onElegir, onQuitar, onSoltar }: TarjetaProps) {
  const entrada = useRef<HTMLInputElement>(null)
  const errores = hallazgos.filter(h => h.nivel === 'error').length
  const advert = hallazgos.filter(h => h.nivel === 'advertencia').length
  const estado = !archivo ? 'vacia' : errores ? 'error' : advert ? 'advertencia' : ficha ? 'ok' : 'cargada'
  return (
    <li className={`tarjeta-archivo ${estado} ${atenuado ? 'atenuada' : ''}`} onDragOver={e => e.preventDefault()} onDrop={onSoltar}>
      <div className="ta-cab">
        <h3>{titulo}</h3>
        <span className={`etiqueta ${obligatorio ? 'obl' : ''}`}>{obligatorio ? 'obligatorio' : 'opcional'}</span>
      </div>
      <p className="ta-texto">{texto}</p>
      {archivo ? (
        <p className="ta-archivo">
          <span className="ta-nombre" title={archivo.name}>{archivo.name}</span>
          <span className="ta-meta">{tamano(archivo.size)}{ficha && <> · {entero(ficha.filas)} filas · {ficha.columnas} columnas</>}</span>
          <span className={`ta-estado ${estado}`}>
            {estado === 'error' ? `${errores} ${errores === 1 ? 'error' : 'errores'}` : estado === 'advertencia' ? `${advert} ${advert === 1 ? 'advertencia' : 'advertencias'}`
              : estado === 'ok' ? 'Correcto' : 'Revisando…'}
          </span>
        </p>
      ) : <p className="ta-archivo vacio">Sin archivo</p>}
      <div className="ta-acciones">
        <button type="button" className="boton suave" onClick={() => entrada.current?.click()} disabled={bloqueado}
                aria-label={`${archivo ? 'Cambiar' : 'Elegir'} archivo de ${titulo.toLowerCase()}`}>{archivo ? 'Cambiar' : 'Elegir archivo'}</button>
        {archivo && <button type="button" className="enlace" onClick={onQuitar} disabled={bloqueado} aria-label={`Quitar archivo de ${titulo.toLowerCase()}`}>Quitar</button>}
        <a className="enlace" href={urlPlantilla(rol)} download={`${rol}.csv`} aria-label={`Descargar plantilla vacía de ${titulo.toLowerCase()}`}>Plantilla vacía</a>
      </div>
      <input ref={entrada} type="file" accept=".csv,.xlsx" hidden onChange={e => { const f = e.target.files?.[0]; if (f) onElegir(f); e.target.value = '' }} />
    </li>
  )
}

// ------------------------------------------------------------------ reporte de validación
function Reporte({ reporte, estado }: { reporte: ReporteValidacion; estado: string | null }) {
  const grupos: { nivel: Hallazgo['nivel']; titulo: string }[] = [
    { nivel: 'error', titulo: 'Errores (impiden procesar)' }, { nivel: 'advertencia', titulo: 'Advertencias (se puede seguir)' },
    { nivel: 'info', titulo: 'Lo que encontramos' },
  ]
  return (
    <section className="reporte" aria-labelledby="t-reporte">
      <h3 id="t-reporte" className={`aviso ${estado === 'ok' ? 'ok' : estado ?? ''}`} role="status">
        {estado === 'ok' ? '✓ ' : estado === 'error' ? '✕ ' : '! '}{reporte.resumen}
      </h3>
      {grupos.map(g => {
        const hs = reporte.hallazgos.filter(h => h.nivel === g.nivel)
        if (!hs.length) return null
        return (
          <div key={g.nivel} className="grupo-hallazgos">
            <h4>{g.titulo}</h4>
            <ul className="hallazgos">
              {hs.map((h, i) => (
                <li key={`${h.codigo}-${i}`} className={h.nivel}>
                  <span className="archivo">{NOMBRE_ROL[h.archivo]}</span> {h.mensaje}
                  {h.codigo === 'cortes' && h.detalle.length > 0 && <ul className="sub">{h.detalle.map(d => <li key={d}>{d}</li>)}</ul>}
                </li>
              ))}
            </ul>
          </div>
        )
      })}
      {Object.entries(reporte.archivos).map(([rol, f]) => f && <VistaPrevia key={rol} rol={rol as Rol} ficha={f} />)}
    </section>
  )
}

function VistaPrevia({ rol, ficha }: { rol: Rol; ficha: FichaArchivo }) {
  const vacios = ficha.vacios.slice(0, 5)
  return (
    <details className="vista-previa">
      <summary>
        Vista previa · {NOMBRE_ROL[rol]} <small>({ficha.nombre}: {entero(ficha.filas)} filas, {ficha.columnas} columnas,
          {' '}{ficha.formato.toUpperCase()}{ficha.separador ? `, separador ${ficha.separador}, ${ficha.codificacion}` : ''})</small>
      </summary>
      <div className="desliza" tabIndex={0} role="region" aria-label={`Primeras 5 filas de ${NOMBRE_ROL[rol].toLowerCase()}`}>
        <table className="tabla-previa">
          <thead><tr>{ficha.vista_previa.columnas.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>{ficha.vista_previa.filas.map((f, i) => <tr key={i}>{f.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody>
        </table>
      </div>
      {vacios.length > 0 && <p className="nota">Variables con más vacíos: {vacios.map(v => `${v.variable} (${pct(v.pct, 1)})`).join(', ')}.</p>}
    </details>
  )
}

// ------------------------------------------------------------------ avance de la corrida
function Avance({ corrida, ahora, inicioLocal, modo, onAbrir }: { corrida: Corrida; ahora: number; inicioLocal: number; modo: Modo; onAbrir: () => void }) {
  const pasos = corrida.pasos.length ? corrida.pasos : PASOS_MODO[modo].map((n, i) => ({ clave: String(i), nombre: n, estado: 'pendiente' as const, segundos: null, inicio: null, fin: null }))
  const transcurrido = corrida.segundos ?? (ahora - (corrida.inicio ?? inicioLocal))
  const terminado = corrida.estado === 'terminada', fallo = corrida.estado === 'fallida'
  return (
    <section className={`avance ${corrida.estado}`} aria-labelledby="t-avance">
      <div className="avance-cab">
        <h3 id="t-avance">{terminado ? 'Listo' : fallo ? 'La corrida falló' : corrida.estado === 'en_cola' ? 'En cola' : corrida.paso_nombre}</h3>
        <span className="reloj" aria-label="Tiempo transcurrido">{duracion(transcurrido)}</span>
      </div>
      <div className="barra-avance" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={corrida.avance}
           aria-valuetext={`${corrida.avance} %: ${corrida.paso_nombre}`}>
        <span style={{ width: `${Math.max(corrida.avance, terminado ? 100 : 3)}%` }} />
      </div>
      <ol className="pasos-avance">
        {pasos.map(p => (
          <li key={p.clave} className={p.estado}>
            <span className="icono" aria-hidden>{p.estado === 'hecho' ? '✓' : p.estado === 'fallido' ? '✕' : p.estado === 'en_curso' ? '' : '·'}</span>
            <span>{p.nombre}</span>
            <small>{p.estado === 'hecho' && p.segundos !== null ? duracion(p.segundos)
              : p.estado === 'en_curso' && p.inicio ? duracion(ahora - p.inicio) : p.estado === 'pendiente' ? 'pendiente' : ''}</small>
          </li>
        ))}
      </ol>
      <div aria-live="polite">
        {terminado && (
          <p className="aviso ok">Total oficial: <b>{entero(corrida.total_oficial ?? 0)}</b>{corrida.tasa_oficial !== null && <> ({pct(corrida.tasa_oficial)})</>}.{' '}
            <button className="enlace" onClick={onAbrir}>Ver el resultado</button></p>
        )}
        {fallo && <p className="aviso error">{corrida.errores.join(' ') || 'Error desconocido.'}</p>}
      </div>
      <p className="nota">Corrida {corrida.id}</p>
    </section>
  )
}
