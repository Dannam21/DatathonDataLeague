import { useEffect, useState, type ReactNode } from 'react'
import {
  coberturaCampana, personalCorrida, prioridadCampana, segmentosCampana, urlPrioridadCampana,
  type Cliente, type Cobertura, type Instantanea, type Lotes, type Personal, type Segmentos, type SupuestosCampana,
} from '../api'
import { descargarInformeCliente } from '../informeClientePdf'
import { dec, entero, pct, signo, nombreEscenario } from '../formato'

const defecto: SupuestosCampana = { pct_asesor: .9, minutos: 60, horas: 6, dias: 22 }
const opciones = [
  ['medio2', 'Nuestra estimación'], ['principal', 'Solo la regla'], ['bajo', 'Bajo (−0,6)'],
  ['alto', 'Alto (+0,6)'], ['pico', 'Estrés pico julio'],
]
const campos = [
  ['pct_asesor', '% que pasa por asesor', 1, 100, 1, 100],
  ['minutos', 'Minutos por desembolso', 1, 600, 1, 1],
  ['horas', 'Horas productivas por día', .5, 24, .5, 1],
  ['dias', 'Días hábiles', 1, 31, 1, 1],
] as const
const clave = 'marea-supuestos-campana'
export function usarSupuestos() {
  const [supuestos, cambiar] = useState<SupuestosCampana>(() => {
    try {
      const guardado = JSON.parse(localStorage.getItem(clave) ?? 'null')
      if (guardado && campos.every(([k, , min, max, , escala]) =>
        typeof guardado[k] === 'number' && guardado[k] * escala >= min && guardado[k] * escala <= max &&
        (k !== 'dias' || Number.isInteger(guardado[k])))) return guardado
    } catch { /* Storage can be unavailable. */ }
    return defecto
  })
  useEffect(() => {
    try { localStorage.setItem(clave, JSON.stringify(supuestos)) } catch { /* Keep the session settings. */ }
  }, [supuestos])
  return [supuestos, cambiar] as const
}

export function Supuestos({ d, escenario, tasa, cambiarEscenario, cambiarTasa, supuestos, cambiar }: {
  d: Instantanea; escenario: string | null; tasa: number; cambiarEscenario: (s: string) => void;
  cambiarTasa: (n: number) => void; supuestos: SupuestosCampana; cambiar: (s: SupuestosCampana) => void
}) {
  return <details className="campana">
    <summary>Supuestos de campaña</summary>
    <div className="campana-campos">
      <label>Nivel planificado<select value={opciones.some(([s]) => s === escenario) ? escenario! : ''}
        onChange={e => e.target.value ? cambiarEscenario(e.target.value) : cambiarTasa(tasa + .0005)}>
        {opciones.filter(([s]) => d.escenarios.some(e => e.escenario === s)).map(([s, nombre]) =>
          <option key={s} value={s}>{nombre}</option>)}
        <option value="">Otra tasa</option>
      </select></label>
      <label>Tasa planificada · {pct(tasa)}
        <input type="range" min=".15" max=".30" step=".0001" value={tasa} onChange={e => cambiarTasa(+e.target.value)} />
      </label>
      {campos.map(([k, label, min, max, step, escala]) => <label key={k}>{label}
        <input type="number" min={min} max={max} step={step} value={supuestos[k] * escala}
          onChange={e => { const n = e.target.valueAsNumber; if (n >= min && n <= max && (k !== 'dias' || Number.isInteger(n))) cambiar({ ...supuestos, [k]: n / escala }) }} />
      </label>)}
    </div>
  </details>
}

const fte = (total: number, s: SupuestosCampana) => total * s.pct_asesor * s.minutos / (60 * s.horas * s.dias)
const coberturaEn = (c: Cobertura, n: number) => {
  const puntos = [{ clientes: 0, pct_desembolsos: 0 }, ...c.curva]
  const i = puntos.findIndex(p => p.clientes >= n)
  if (i < 0) return 1
  if (i === 0) return 0
  const a = puntos[i - 1], b = puntos[i]
  return a.pct_desembolsos + (b.pct_desembolsos - a.pct_desembolsos) * (n - a.clientes) / (b.clientes - a.clientes)
}

export function RangoCampana({ d, total, cobertura, supuestos }: {
  d: Instantanea; total: number; cobertura: Cobertura; supuestos: SupuestosCampana
}) {
  const filas = ['bajo', 'medio2', 'alto', 'pico'].map(s => d.escenarios.find(e => e.escenario === s))
  if (filas.some(f => !f)) return null
  const [bajo, medio, alto, pico] = filas.map(f => f!.total)
  const ancho = Math.max(pico - bajo, 1)
  const x = (n: number) => 10 + 380 * (n - bajo) / ancho
  return <div className="rango-campana">
    <svg viewBox="0 0 400 24" role="img" aria-label="Rango de desembolsos esperados entre Bajo y Alto">
      <rect x={10} y={4} height={16} width={Math.max(0, x(alto) - 10)} fill="#EEF3F2" />
      <line x1={10} x2={390} y1={12} y2={12} stroke="#0F5257" />
      {[bajo, medio, alto, pico].map((n, i) =>
        <circle key={i} cx={x(n)} cy={12} r={i === 1 ? 6 : 4} fill={['#0F5257', '#F2A541', '#0F5257', '#C8553D'][i]} />)}
    </svg>
    <ul>{['Bajo', 'Estimado', 'Alto', 'Pico julio'].map((nombre, i) =>
      <li key={nombre}>{nombre} <strong>{entero([bajo, medio, alto, pico][i])}</strong></li>)}</ul>
    <p>Lo más probable es que estén entre {entero(bajo)} y {entero(alto)}. Para atenderlos hacen falta unos {entero(fte(total, supuestos))} asesores a tiempo completo, y si priorizamos al 20 % de clientes con mayor probabilidad cubrimos el {pct(cobertura.pct_cubierto ?? coberturaEn(cobertura, Math.round(cobertura.clientes * .2)), 0)} de los desembolsos.</p>
  </div>
}

function Tabla({ titulo, columnas, children }: { titulo: string; columnas: string[]; children: ReactNode }) {
  return <div className="campana-tabla" role="region" aria-label={titulo} tabIndex={0}>
    <table><caption>{titulo}</caption><thead><tr>{columnas.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead><tbody>{children}</tbody></table>
  </div>
}

export function EscenariosCampana({ d, corrida, escenario, lotes, supuestos }: {
  d: Instantanea; corrida: string | null; escenario: string | null; lotes: Lotes; supuestos: SupuestosCampana
}) {
  const [datos, setDatos] = useState<Personal | null>(null)
  useEffect(() => {
    if (!corrida) return
    let vivo = true
    setDatos(null)
    personalCorrida(corrida, supuestos).then(r => { if (vivo) setDatos(r) }).catch(() => {})
    return () => { vivo = false }
  }, [corrida, supuestos])
  const base = d.escenarios.find(e => e.oficial)?.total ?? lotes.total
  const local = d.personal?.escenarios ?? d.escenarios
  const filas = datos?.escenarios ?? local.map(e => ({ ...e, asesores: fte(e.total, supuestos), diferencia: e.total - base }))
  const porPunto = datos?.desembolsos_por_punto ?? d.personal?.desembolsos_por_punto ?? d.salud.clientes / 100
  const grafico = escenario ? filas : [...filas, { escenario: '', oficial: false, tasa: lotes.tasa, total: lotes.total, asesores: fte(lotes.total, supuestos), diferencia: lotes.total - base }]
  const maximo = Math.max(1, ...grafico.map(f => f.asesores))
  return <>
    <h2>Escenarios y personal</h2>
    <svg className="campana-barras" viewBox="0 0 440 150" role="img" aria-label="Asesores a tiempo completo por escenario; valores en la tabla">
      {grafico.map((f, i) => {
        const paso = 420 / grafico.length, x = 10 + i * paso, h = f.asesores / maximo * 100
        return <g key={f.escenario}><text x={x + paso / 2} y={120 - h - 5} textAnchor="middle">{dec(f.asesores, 1)}</text>
          <rect x={x + 4} y={120 - h} width={paso - 8} height={h} fill={f.escenario === (escenario ?? '') ? '#F2A541' : f.escenario === 'pico' ? '#C8553D' : '#657c7d'} />
          <text x={x + paso / 2} y={139} textAnchor="middle">{f.oficial ? 'Estimado' : f.escenario || 'Otra tasa'}</text></g>
      })}
    </svg>
    <Tabla titulo="Necesidad de personal" columnas={['Escenario', 'Tasa', 'Desembolsos', 'Asesores', 'Diferencia frente a Nuestra estimación']}>
      {grafico.map(f => <tr key={f.escenario}><th scope="row">{opciones.find(([s]) => s === f.escenario)?.[1] ?? (f.escenario ? nombreEscenario(f.escenario) : 'Otra tasa')}</th>
        <td>{pct(f.tasa)}</td><td>{entero(f.total)}</td><td>{dec(f.asesores, 1)}</td><td>{signo(f.diferencia)}</td></tr>)}
    </Tabla>
    <p>Asesores = desembolsos × (% por asesor / 100) × minutos ÷ 60 ÷ (horas productivas × días hábiles).</p>
    <p>Cada punto porcentual de tasa equivale a unos <b>{entero(porPunto)}</b> desembolsos y <b>{dec(fte(porPunto, supuestos), 1)}</b> asesores.</p>
  </>
}

export function SegmentosCampana({ d, corrida, lotes, tasa }: { d: Instantanea; corrida: string | null; lotes: Lotes; tasa: number }) {
  const [obtenidos, setDatos] = useState<Segmentos | null>(null)
  useEffect(() => {
    if (!corrida) return
    let vivo = true
    setDatos(null)
    const timer = setTimeout(() => segmentosCampana(corrida, tasa).then(r => { if (vivo) setDatos(r) }).catch(() => {}), 150)
    return () => { vivo = false; clearTimeout(timer) }
  }, [corrida, tasa])
  const datos = obtenidos ?? d.segmentos
  return <>
    <h2>Lotes y segmentos</h2>
    <Tabla titulo="Lotes" columnas={['Lote', 'Clientes', 'Desembolsos', 'Participación', 'Tasa', '±azar']}>
      {lotes.lotes.map(l => <tr key={l.lote}><th scope="row">{l.lote}</th><td>{entero(l.clientes)}</td>
        <td>{entero(l.total)}</td><td>{pct(lotes.total ? l.total / lotes.total : 0)}</td><td>{pct(l.tasa_lote)}</td><td>±{entero(l.incertidumbre)}</td></tr>)}
    </Tabla>
    {!datos ? <p>La instantánea no incluye segmentos. Exporta una nueva con el modelo y los datos del corte.</p> :
      <><p>Segmentos a la tasa {pct(datos.tasa)}.</p><Tabla titulo="Segmentos" columnas={['Segmento', 'Grupo', 'Desembolsos esperados', 'Participación', 'Tasa esperada', 'Alerta SBS']}>
        {datos.segmentos.filter(s => s.clave !== 'decil').flatMap(s => s.grupos.map(g =>
          <tr key={s.clave + g.grupo}><th scope="row">{s.titulo}</th><td>{g.grupo}</td><td>{dec(g.esperados, 1)}</td>
            <td>{g.participacion == null ? '—' : pct(g.participacion)}</td><td>{pct(g.tasa)}</td><td>{g.alerta_sbs ? 'Revisar' : '—'}</td></tr>))}
      </Tabla></>}
  </>
}

export function ValidacionCampana({ d }: { d: Instantanea }) {
  const v = d.validacion
  return <>
    <h2>Cómo lo validamos</h2>
    <Tabla titulo="Backtest A · Regla de nivel" columnas={['Corte', 'Regla', 'Tasa usada', 'Tasa real', 'Error (puntos)', 'MAE por lote']}>
      {v.backtest_regla.map((r, i) => <tr key={i}><th scope="row">{r.mes_corte}</th><td>{r.regla}</td>
        <td>{pct(r.tasa_usada)}</td><td>{pct(r.tasa_real)}</td><td>{dec(r.error_pts)}</td><td>{dec(r.MAE_lote)}</td></tr>)}
    </Tabla>
    <Tabla titulo="Backtest B · Modelo" columnas={['Corte', 'Tasa real', 'AUC', 'MAE uniforme', 'MAE modelo', 'Piso por azar']}>
      {v.backtest_modelo.map((r, i) => <tr key={i}><th scope="row">{r.mes_corte}</th><td>{pct(r.tasa_real)}</td>
        <td>{dec(r.auc, 3)}</td><td>{dec(r.MAE_uniforme)}</td><td>{dec(r.MAE_modelo)}</td><td>{dec(r.piso_azar)}</td></tr>)}
    </Tabla>
    <Tabla titulo="Resultados de Kaggle" columnas={['Escenario', 'Público', 'Privado', 'Envío elegido']}>
      {v.kaggle.map(r => <tr key={r.escenario}><th scope="row">{nombreEscenario(r.escenario)}</th><td>{dec(r.publico)}</td>
        <td>{dec(r.privado)}</td><td>{r.seleccionado ? 'Sí' : '—'}</td></tr>)}
    </Tabla>
    <h3>Prueba de lotes aleatorios</h3>
    <p>Dispersión real: {dec(v.lotes_aleatorios.dispersion_real, 4)} · al azar: {dec(v.lotes_aleatorios.dispersion_azar, 4)} · cociente: {dec(v.lotes_aleatorios.cociente)}</p>
  </>
}

function descargarCsv(clientes: Cliente[]) {
  const csv = (dato: unknown) => {
    const s = String(dato ?? '')
    return '"' + (typeof dato === 'string' && /^[=+@-]/.test(s.trimStart()) ? "'" + s : s).replace(/"/g, '""') + '"'
  }
  const filas = clientes.map(c => [c.id, c.probabilidad, c.lote, c.edad, c.ingreso, c.motivos.map(m => m.etiqueta + ': ' + m.valor).join('; ')])
  const href = URL.createObjectURL(new Blob(['\uFEFFCliente,Probabilidad,Lote,Edad,Ingreso (S/),Motivos\r\n', filas.map(r => r.map(csv).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a'); a.href = href; a.download = 'prioridad.csv'; a.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}

export function usarCobertura(d: Instantanea, corrida: string | null, tasa: number) {
  const [datos, setDatos] = useState<Cobertura | null>(null)
  useEffect(() => {
    if (!corrida) return
    let vivo = true
    const timer = setTimeout(() => coberturaCampana(corrida, tasa, Math.round(d.salud.clientes * .2))
      .then(r => { if (vivo) setDatos(r) }).catch(() => {}), 150)
    return () => { vivo = false; clearTimeout(timer) }
  }, [d, corrida, tasa])
  return datos?.tasa === tasa ? datos : d.cobertura
}

function InformeCliente({ cliente }: { cliente: Cliente }) {
  const [archivo, setArchivo] = useState('')
  const nivel = cliente.decil <= 3 ? 'alta' : cliente.decil <= 7 ? 'media' : 'baja'
  return <details className="informe-cliente">
    <summary>Ver informe de {cliente.id}</summary>
    <h3>Informe de prioridad comercial</h3>
    <p><strong className={`prioridad-cliente prioridad-cliente--${nivel}`}>Prioridad {nivel}</strong></p>
    <p><strong>{pct(cliente.probabilidad)}</strong> de probabilidad estimada de desembolso · Lote {cliente.lote} · Puesto {entero(cliente.ranking)}</p>
    <p>El semáforo usa la posición del cliente en el ranking: deciles 1–3, prioridad alta; 4–7, media; 8–10, baja.</p>
    <h4>Señales que elevan la estimación</h4>
    {cliente.motivos.length ? <ul>{cliente.motivos.map(m =>
      <li key={m.variable}><strong>{m.etiqueta}:</strong> {m.valor}</li>)}</ul>
      : <p>No hay señales disponibles para este cliente.</p>}
    <button type="button" className="boton suave" onClick={() => setArchivo(descargarInformeCliente(cliente, nivel))}>
      Descargar PDF
    </button>
    {archivo && <p role="status">{archivo} · Revisa Descargas en tu navegador para ver dónde se guardó.</p>}
    <p className="nota">Sirve para priorizar contactos. No indica aprobación ni rechazo de crédito.</p>
  </details>
}

export function PrioridadCampana({ d, corrida, tasa, cobertura, lote, cambiarLote }: {
  d: Instantanea; corrida: string | null; tasa: number; cobertura: Cobertura; lote: string | null; cambiarLote: (s: string | null) => void
}) {
  const [n, setN] = useState(50)
  const [busqueda, buscar] = useState('')
  const [orden, ordenar] = useState<keyof Pick<Cliente, 'ranking' | 'id' | 'probabilidad' | 'lote' | 'edad' | 'ingreso'>>('ranking')
  const [datos, setDatos] = useState<{ tasa: number; n: number; clientes: Cliente[] } | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    if (!corrida) return
    let vivo = true
    setError(false)
    const timer = setTimeout(() => prioridadCampana(corrida, tasa, n)
      .then(r => { if (vivo) setDatos({ tasa, n, clientes: r.clientes }) }).catch(() => { if (vivo) setError(true) }), 150)
    return () => { vivo = false; clearTimeout(timer) }
  }, [corrida, tasa, n])
  const clientes = corrida ? (datos?.n === n && datos.tasa === tasa ? datos.clientes : []) : d.prioridad.todos.clientes.slice(0, n)
  const visibles = clientes.filter(c => (!lote || c.lote === lote) && c.id.toLowerCase().includes(busqueda.trim().toLowerCase()))
    .sort((a, b) => orden === 'probabilidad' ? b.probabilidad - a.probabilidad : typeof a[orden] === 'number' && typeof b[orden] === 'number'
      ? Number(a[orden]) - Number(b[orden]) : String(a[orden] ?? '').localeCompare(String(b[orden] ?? '')))
  const cubre = coberturaEn(cobertura, n), veinte = cobertura.pct_cubierto ?? coberturaEn(cobertura, Math.round(cobertura.clientes * .2))
  const x = Math.min(1, n / cobertura.clientes) * 400
  const listo = clientes.length === n
  return <>
    <h2>A quién llamar</h2>
    <p>El 20 % de clientes cubre el {pct(veinte, 0)} de los desembolsos.</p>
    <label className="campana-rango">¿Cuántos clientes priorizamos? <strong>{entero(n)}</strong>
      <input type="range" min={50} max={5000} value={n} onChange={e => setN(+e.target.value)} />
    </label>
    <svg className="curva campana-curva" viewBox="-10 -10 420 220" role="img" aria-label={`Cobertura priorizada: ${pct(cubre, 0)}; llamando al azar: ${pct(x / 400, 0)}`}>
      <line x1={0} y1={180} x2={400} y2={0} stroke="#657c7d" strokeDasharray="5 4" />
      <path d={'M0,180 ' + cobertura.curva.map(p => `L${p.pct_clientes * 400},${180 * (1 - p.pct_desembolsos)}`).join(' ')} fill="none" stroke="#0F5257" strokeWidth={3} />
      <circle cx={x} cy={180 * (1 - cubre)} r={5} fill="#F2A541" />
      <text x={260} y={100} fill="#14213D">llamando al azar</text>
      <text x={400} y={202} textAnchor="end" fill="#14213D">100 % de clientes llamados</text>
    </svg>
    <div className="campana-campos">
      <label>Buscar cliente <input type="search" value={busqueda} onChange={e => buscar(e.target.value)} /></label>
      <label>Lote <select value={lote ?? ''} onChange={e => cambiarLote(e.target.value || null)}>
        <option value="">Todos los lotes</option>{d.rejilla.lotes.map(l => <option key={l}>{l}</option>)}
      </select></label>
      <label>Ordenar por <select value={orden} onChange={e => ordenar(e.target.value as typeof orden)}>
        <option value="ranking">Prioridad</option><option value="id">Cliente</option><option value="probabilidad">Probabilidad</option>
        <option value="lote">Lote</option><option value="edad">Edad</option><option value="ingreso">Ingreso</option>
      </select></label>
    </div>
    <p aria-live="polite">{error ? 'No se pudo cargar la prioridad.' : !listo
      ? corrida ? 'La lista todavía no contiene la cantidad solicitada.' : `Esta instantánea contiene ${entero(clientes.length)} de los ${entero(n)} clientes solicitados.`
      : `${entero(visibles.length)} visibles de ${entero(n)} priorizados.`}</p>
    {listo && <div className="campana-campos">
      {corrida ? <>
        <a className="boton suave" href={urlPrioridadCampana(corrida, tasa, n, 'csv')} download>Descargar lista de contacto · CSV</a>
        <a className="boton suave" href={urlPrioridadCampana(corrida, tasa, n, 'xlsx')} download>Descargar lista de contacto · Excel</a>
      </> : <button className="boton suave" onClick={() => descargarCsv(clientes)}>Descargar lista de contacto · CSV</button>}
    </div>}
    <Tabla titulo="Clientes priorizados" columnas={['Cliente', 'Probabilidad', 'Por qué está en la lista', 'Lote', 'Edad', 'Ingreso S/', 'Informe']}>
      {visibles.map(c => <tr key={c.id}><th scope="row">{c.id}</th><td>{pct(c.probabilidad)}</td>
        <td>{c.motivos.map(m => <div key={m.variable}>{m.etiqueta}: {m.valor}</div>)}</td><td>{c.lote}</td>
        <td>{c.edad == null ? '—' : entero(c.edad)}</td><td>{c.ingreso == null ? '—' : entero(c.ingreso)}</td><td><InformeCliente cliente={c} /></td></tr>)}
    </Tabla>
    <p>Los motivos son las tres variables que más suben la probabilidad de cada cliente (contribuciones SHAP de LightGBM).</p>
  </>
}
