import { useMemo, useState } from 'react'
import { descargar, urlComparacion, type Capacidad, type Comparacion as Datos, type LoteComparado } from '../api'
import { dec, entero, pct, pctSigno, pts, signo } from '../formato'

export interface Atajo { etiqueta: string; a: number | null; b: number | null }

interface Props {
  c: Datos
  /** nombres de A y B («19,83 %» o el nombre de la corrida) */
  etiquetaA: string
  etiquetaB: string
  capacidad: Capacidad
  /** corrida abierta (null = instantánea, sin API) */
  corrida: string | null
  /** otra corrida elegida en «Comparar con…» (habilita comparar corrida contra corrida) */
  otra: { id: string; etiqueta: string } | null
  modo: 'tasas' | 'corridas'
  onModo: (m: 'tasas' | 'corridas') => void
  onIntercambiar: () => void
  atajos: Atajo[]
  onAtajo: (a: Atajo) => void
  cargando: boolean
}

type Col = 'lote' | 'a' | 'b' | 'delta' | 'delta_pct' | 'azar'
const COLUMNAS: { col: Col; titulo: string }[] = [
  { col: 'lote', titulo: 'Lote' }, { col: 'a', titulo: 'A' }, { col: 'b', titulo: 'B' }, { col: 'delta', titulo: 'Diferencia' },
  { col: 'delta_pct', titulo: 'Diferencia %' }, { col: 'azar', titulo: '± Azar' },
]
const tono = (x: number) => (x > 0 ? 'mas' : x < 0 ? 'menos' : '')

export default function Comparacion({ c, etiquetaA, etiquetaB, capacidad, corrida, otra, modo, onModo, onIntercambiar, atajos, onAtajo, cargando }: Props) {
  const [orden, setOrden] = useState<{ col: Col; dir: 1 | -1 }>({ col: 'lote', dir: 1 })
  const [generando, setGenerando] = useState<'csv' | 'xlsx' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const d = c.diferencia
  const ca = c.a.cobertura, cb = c.b.cobertura

  const filas = useMemo(() => [...c.lotes].sort((x: LoteComparado, y: LoteComparado) => {
    const a = x[orden.col] ?? 0, b = y[orden.col] ?? 0
    return (a < b ? -1 : a > b ? 1 : 0) * orden.dir
  }), [c.lotes, orden])

  const ordenar = (col: Col) => setOrden(o => ({ col, dir: o.col === col ? (o.dir === 1 ? -1 : 1) : col === 'lote' ? 1 : -1 }))
  const bajar = async (f: 'csv' | 'xlsx') => {
    if (!corrida) return
    setGenerando(f); setError(null)
    try { await descargar(urlComparacion(corrida, f, c.a.tasa, c.b.tasa, capacidad, modo === 'corridas' ? otra?.id : null), `comparacion.${f}`) }
    catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setGenerando(null) }
  }
  const equipo = `${entero(capacidad.asesores)} asesores × ${capacidad.llamadas} llamadas × ${capacidad.dias} días`
  const nada = '…'

  return (
    <section className="comparacion" aria-labelledby="t-comparacion" aria-busy={cargando}>
      <header className="comp-cab">
        <div>
          <h2 id="t-comparacion">A vs B</h2>
          <p className={`lectura ${d.cambio_real ? 'real' : 'ruido'}`} aria-live="polite">{d.lectura}</p>
        </div>
        {otra && (
          <fieldset className="comp-modo">
            <legend>Comparar</legend>
            <label><input type="radio" name="comp-modo" checked={modo === 'tasas'} onChange={() => onModo('tasas')} /> Dos tasas</label>
            <label><input type="radio" name="comp-modo" checked={modo === 'corridas'} onChange={() => onModo('corridas')} /> Esta corrida vs {otra.etiqueta}, a la tasa A</label>
          </fieldset>
        )}
      </header>

      <div className="comp-columnas">
        <article className="comp-col col-a" aria-labelledby="t-col-a">
          <h3 id="t-col-a"><span className="punto-a" aria-hidden />A · {etiquetaA}</h3>
          <dl>
            <div><dt>Clientes que desembolsan</dt><dd className="grande-num">{entero(c.a.total)}</dd></div>
            <div><dt>Margen por azar</dt><dd>±{entero(c.a.margen)}</dd></div>
            <div><dt>Asesores para cubrir el 80 %</dt><dd>{ca ? entero(ca.asesores_80) : nada}</dd></div>
            <div><dt>Cubierto con el equipo actual</dt><dd>{ca ? pct(ca.pct_cubierto, 0) : nada}</dd></div>
            <div><dt>Contactos para el 50 % · 80 %</dt><dd>{ca ? `${entero(ca.contactos_50)} · ${entero(ca.contactos_80)}` : nada}</dd></div>
          </dl>
        </article>
        <article className="comp-col col-b" aria-labelledby="t-col-b">
          <h3 id="t-col-b"><span className="punto-b" aria-hidden />B · {etiquetaB}</h3>
          <dl>
            <div><dt>Clientes que desembolsan</dt><dd className="grande-num">{entero(c.b.total)}</dd></div>
            <div><dt>Margen por azar</dt><dd>±{entero(c.b.margen)}</dd></div>
            <div><dt>Asesores para cubrir el 80 %</dt><dd>{cb ? entero(cb.asesores_80) : nada}</dd></div>
            <div><dt>Cubierto con el equipo actual</dt><dd>{cb ? pct(cb.pct_cubierto, 0) : nada}</dd></div>
            <div><dt>Contactos para el 50 % · 80 %</dt><dd>{cb ? `${entero(cb.contactos_50)} · ${entero(cb.contactos_80)}` : nada}</dd></div>
          </dl>
        </article>
        <article className="comp-col col-d" aria-labelledby="t-col-d">
          <h3 id="t-col-d">Diferencia (B − A){modo === 'tasas' && <small> · {pts(d.tasa)}</small>}</h3>
          <dl>
            <div><dt>Clientes que desembolsan</dt><dd className={`grande-num ${tono(d.total)}`}>{signo(d.total)}</dd></div>
            <div><dt>Frente al margen por azar</dt><dd><span className={`chip-ruido ${d.cambio_real ? 'real' : ''}`}>
              {d.total === 0 ? 'sin diferencia' : d.cambio_real ? `cambio real · ${d.veces_margen >= 2 ? Math.round(d.veces_margen) : dec(d.veces_margen, 1)} veces` : 'dentro del ruido'}</span></dd></div>
            <div><dt>Asesores para cubrir el 80 %</dt><dd className={tono(d.asesores_80 ?? 0)}>{d.asesores_80 !== null ? signo(d.asesores_80) : nada}</dd></div>
            <div><dt>Cubierto con el equipo actual</dt><dd className={tono(d.pct_cubierto ?? 0)}>{d.pct_cubierto !== null ? pts(d.pct_cubierto, 1) : nada}</dd></div>
            <div className="costo"><dt>Costo de equivocarse de tasa</dt>
              <dd>{dec(d.costo_por_lote, 1)} <small>clientes de error por lote</small></dd></div>
          </dl>
        </article>
      </div>
      <p className="nota">Equipo actual ({equipo}): se cambia en «A quién llamar primero». El costo es el error por lote promedio si se planifica
        con A y el mes resulta B, la misma unidad que la métrica de Kaggle. {!c.exacta && 'Vista previa con la rejilla: al soltar, la API da el valor exacto.'}</p>

      <div className="comp-acciones" role="group" aria-label="Acciones de la comparación">
        {modo === 'tasas' && <button type="button" className="boton suave" onClick={onIntercambiar}>Intercambiar A y B</button>}
        {modo === 'tasas' && atajos.map(a => (
          <button key={a.etiqueta} type="button" className="boton suave" disabled={a.a === null || a.b === null} onClick={() => onAtajo(a)}>{a.etiqueta}</button>
        ))}
        <button type="button" className="boton suave con-icono" disabled={!corrida || generando !== null} aria-busy={generando === 'csv'} onClick={() => bajar('csv')}>
          {generando === 'csv' ? 'Generando…' : 'Descargar comparación (CSV)'}</button>
        <button type="button" className="boton suave con-icono" disabled={!corrida || generando !== null} aria-busy={generando === 'xlsx'} onClick={() => bajar('xlsx')}>
          {generando === 'xlsx' ? 'Generando…' : 'Descargar comparación (Excel)'}</button>
      </div>
      <div aria-live="polite">
        {!corrida && <p className="nota">Las descargas requieren la API (reto3 servir).</p>}
        {error && <p className="aviso error" role="alert">No se pudo descargar: {error}</p>}
      </div>

      <p className="nota-tabla">Por lote · {d.lotes_sobre_azar} de {c.lotes.length} lotes cambian más que su margen por azar
        (<span className="supera" aria-hidden>●</span>)</p>
      <div className="desliza" tabIndex={0} role="region" aria-label="Diferencia por lote">
        <table className="tabla-comp">
          <caption className="oculto">Diferencia por lote entre A y B</caption>
          <thead><tr>
            {COLUMNAS.map(k => (
              <th key={k.col} scope="col" className={k.col === 'lote' ? '' : 'n'}
                  aria-sort={orden.col === k.col ? (orden.dir === 1 ? 'ascending' : 'descending') : 'none'}>
                <button type="button" onClick={() => ordenar(k.col)}>{k.titulo}</button>
              </th>
            ))}
          </tr></thead>
          <tbody>{filas.map(l => (
            <tr key={l.lote}>
              <th scope="row">{l.lote}</th>
              <td className="n">{entero(l.a)}</td>
              <td className="n">{entero(l.b)}</td>
              <td className={`n fuerte ${tono(l.delta)}`}>{signo(l.delta)}
                {l.supera_azar ? <span className="supera" title="La diferencia supera el margen por azar del lote"> ●<span className="oculto"> supera el azar</span></span>
                  : <span className="supera vacio" aria-hidden> ●</span>}</td>
              <td className={`n ${tono(l.delta)}`}>{l.delta_pct !== null ? pctSigno(l.delta_pct) : '—'}</td>
              <td className="n">±{entero(l.azar)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  )
}
