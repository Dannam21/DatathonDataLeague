import { useCallback, useEffect, useRef, useState } from 'react'
import {
  CORRIDA_BASE, compararLocal, compararTasas, lotesDeRejilla, lotesParaTasa, resultadoCorrida,
  type Capacidad, type Comparacion as DatosComparacion, type CorridaResumen, type Instantanea, type Lotes, type ResultadoCorrida,
} from '../api'
import { dec, entero, mesCorte, mesObjetivo, nombreCorrida, nombreEscenario, pct } from '../formato'
import Marea, { type Marcador } from './Marea'
import Comparacion, { type Atajo } from './Comparacion'
import Recorrido from './Recorrido'
import { EscenariosCampana, PrioridadCampana, RangoCampana, SegmentosCampana, Supuestos, usarCobertura, usarSupuestos, ValidacionCampana } from './Campana'
import Descargas from './Descargas'
import DescargasLote from './DescargasLote'

interface Props {
  d: Instantanea | ResultadoCorrida
  /** id de la corrida que se muestra; null = instantánea sin servidor */
  corrida: string | null
  /** corridas terminadas (para el selector y para comparar) */
  corridas: CorridaResumen[]
  onElegirCorrida: (id: string) => void
}

const opciones = (corridas: CorridaResumen[]) => [{ id: CORRIDA_BASE, creada: null, modo: 'base' }, ...corridas.filter(c => c.estado === 'terminada')]

export default function VistaResultado({ d, corrida, corridas, onElegirCorrida }: Props) {
  const oficial = d.escenarios.find(e => e.oficial) ?? d.escenarios[0]
  const [escenario, setEscenario] = useState<string | null>(oficial.escenario)
  const [tasa, setTasa] = useState(oficial.tasa)
  const [lotes, setLotes] = useState<Lotes>(d.lotes[oficial.escenario])
  const [sel, setSel] = useState<string | null>(null)
  const [pestana, setPestana] = useState(0)
  const [creditosPorPersona, setCreditosPorPersona] = useState('30')
  const capacidadMensual = Number(creditosPorPersona)
  const [supuestos, setSupuestos] = usarSupuestos()
  const cobertura = usarCobertura(d, corrida, tasa)
  const [otra, setOtra] = useState<string>('')
  const [comparar, setComparar] = useState<{ etiqueta: string; total: number; totales: Record<string, number> } | null>(null)
  const pedido = useRef(0)
  // capacidad del equipo: la usan «A quién llamar» y el panel A vs B
  const [equipo, setEquipo] = useState({ asesores: 40, llamadas: 30 })
  const cap: Capacidad = { ...equipo, dias: supuestos.dias }
  // modo «Comparar dos tasas»: A = la tasa de la línea; B = la otra
  const [dos, setDos] = useState<{ b: number; activo: Marcador } | null>(null)
  const [modoComp, setModoComp] = useState<'tasas' | 'corridas'>('tasas')
  const [compApi, setCompApi] = useState<DatosComparacion | null>(null)
  const [cargandoComp, setCargandoComp] = useState(false)
  const [soltado, setSoltado] = useState(0)                     // sube al soltar un marcador: ahí se llama a la API
  const ultimo = useRef({ tasa: oficial.tasa, b: oficial.tasa })

  // comparar con otra corrida: su total oficial, por lote
  useEffect(() => {
    if (!otra) { setComparar(null); return }
    let vigente = true
    resultadoCorrida(otra).then(r => {
      if (!vigente) return
      const of = r.escenarios.find(e => e.oficial) ?? r.escenarios[0]
      const ls = r.lotes[of.escenario]
      const c = opciones(corridas).find(x => x.id === otra)
      setComparar({ etiqueta: c ? nombreCorrida(c) : otra, total: ls.total, totales: Object.fromEntries(ls.lotes.map(l => [l.lote, l.total])) })
    }).catch(() => { if (vigente) setComparar(null) })
    return () => { vigente = false }
  }, [otra, corridas])

  const elegirEscenario = (nombre: string) => {
    ++pedido.current
    const e = d.escenarios.find(x => x.escenario === nombre)!
    setEscenario(nombre); setTasa(e.tasa); setLotes(d.lotes[nombre])
  }

  // mientras se arrastra: rejilla local (instantáneo); al soltar: la API calcula el valor exacto
  const moverTasa = useCallback((t: number, final: boolean) => {
    const coincide = d.escenarios.find(e => Math.abs(e.tasa - t) < 0.0004)
    if (final && coincide) { elegirEscenario(coincide.escenario); return }
    const n = ++pedido.current
    setEscenario(null); setTasa(t); setLotes(lotesDeRejilla(d, t))
    if (final) {
      lotesParaTasa(d, t, corrida).then(l => { if (n === pedido.current) setLotes({ ...l, tasa: t }) })
    }
  }, [d, corrida])  // eslint-disable-line react-hooks/exhaustive-deps

  /** a menos de 0,04 pts de un escenario, se usa su tasa exacta (así A = 19,83 % da 13.535, como el envío) */
  const iman = useCallback((t: number) => d.escenarios.find(e => Math.abs(e.tasa - t) < 0.0004)?.tasa ?? t, [d])
  const limitar = (t: number) => Math.min(0.30, Math.max(0.15, t))

  const moverA = useCallback((t: number, final: boolean) => {
    moverTasa(t, final)
    if (final) setSoltado(n => n + 1)
  }, [moverTasa])
  const moverB = useCallback((t: number, final: boolean) => {
    setDos(x => (x ? { ...x, b: final ? iman(t) : t } : x))
    if (final) setSoltado(n => n + 1)
  }, [iman])
  const entrarComparar = () => { setDos({ b: limitar(tasa + 0.02), activo: 'B' }); setSoltado(n => n + 1) }
  const salirComparar = useCallback(() => { setDos(null); setCompApi(null) }, [])
  const intercambiar = () => {
    if (!dos) return
    const a = tasa
    moverTasa(dos.b, true); setDos({ ...dos, b: a }); setSoltado(n => n + 1)
  }
  const tasaDe = (e: string) => d.escenarios.find(x => x.escenario === e)?.tasa ?? null
  const atajos: Atajo[] = [
    { etiqueta: 'A = Prudente, B = Optimista', a: tasaDe('bajo'), b: tasaDe('alto') },
    { etiqueta: 'A = Nuestra estimación, B = Repite julio', a: tasaDe('medio2'), b: tasaDe('pico') },
  ]
  const usarAtajo = (x: Atajo) => {
    if (x.a === null || x.b === null) return
    moverTasa(x.a, true); setDos(v => ({ activo: v?.activo ?? 'B', b: x.b as number })); setSoltado(n => n + 1)
  }

  useEffect(() => { ultimo.current = { tasa, b: dos?.b ?? tasa } })
  useEffect(() => { if (!otra) setModoComp('tasas') }, [otra])

  // al soltar (o al cambiar la capacidad o el modo): el valor exacto de la API
  useEffect(() => {
    if (!dos || !corrida) return
    let vigente = true
    const { tasa: ta, b: tb } = ultimo.current
    setCargandoComp(true)
    const t = setTimeout(() => {
      compararTasas(corrida, ta, tb, cap, modoComp === 'corridas' ? otra : null)
        .then(c => { if (vigente) setCompApi(c) })
        .catch(() => { if (vigente) setCompApi(null) })
        .finally(() => { if (vigente) setCargandoComp(false) })
    }, 120)
    return () => { vigente = false; clearTimeout(t) }
  }, [soltado, equipo, cap.dias, modoComp, otra, corrida, dos !== null])  // eslint-disable-line react-hooks/exhaustive-deps

  // Escape: vuelve al modo normal
  useEffect(() => {
    if (!dos) return
    const f = (e: KeyboardEvent) => { if (e.key === 'Escape') salirComparar() }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  }, [dos !== null, salirComparar])  // eslint-disable-line react-hooks/exhaustive-deps

  const cerca = (x: number, y: number) => Math.abs(x - y) < 1e-6
  const vigenteApi = !!compApi && dos !== null && compApi.modo === modoComp && cerca(compApi.a.tasa, tasa) &&
    (modoComp === 'corridas' || cerca(compApi.b.tasa, dos.b)) &&
    compApi.capacidad.asesores === cap.asesores && compApi.capacidad.llamadas === cap.llamadas && compApi.capacidad.dias === cap.dias
  const vistaComp: DatosComparacion | null = !dos ? null
    : vigenteApi ? compApi
    : modoComp === 'tasas' ? compararLocal(d, tasa, dos.b, cap)
    : compApi
  const otraInfo = otra ? { id: otra, etiqueta: comparar?.etiqueta ?? otra } : null
  const nombreTasa = (t: number) => {
    const e = d.escenarios.find(x => cerca(x.tasa, t))
    return e ? `${pct(t)} · ${nombreEscenario(e.escenario)}` : pct(t)
  }
  const etiquetaA = modoComp === 'corridas' ? `esta corrida, ${pct(tasa)}` : nombreTasa(tasa)
  const etiquetaB = modoComp === 'corridas' ? `${otraInfo?.etiqueta ?? ''}, ${pct(tasa)}` : dos ? nombreTasa(dos.b) : ''

  const objetivo = d.nivel.corte_prueba ? mesObjetivo(d.nivel.corte_prueba) : 'el próximo mes'
  const incLote = lotes.lotes.reduce((a, l) => a + l.incertidumbre, 0) / Math.max(lotes.lotes.length, 1)
  const picos = d.nivel.meses.filter(m => !m.normal).sort((a, b) => b.tasa - a.tasa)

  const descargar = () => {
    const csv = 'ID_LOTE,TOTAL_ESTIMADO\n' + lotes.lotes.map(l => `${l.lote},${l.total}`).join('\n') + '\n'
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    a.download = `submission_reto3_${escenario ?? 'tasa_' + dec(tasa * 100)}.csv`
    a.click(); URL.revokeObjectURL(a.href)
  }

  const lista = opciones(corridas)
  const advertencias = 'advertencias' in d ? d.advertencias : []

  return (
    <>
      {corrida && (
        <div className="selector-corrida" role="group" aria-label="Corrida que se muestra">
          <label>
            <span>Corrida</span>
            <select value={corrida} onChange={e => { setOtra(''); onElegirCorrida(e.target.value) }}>
              {lista.map(c => <option key={c.id} value={c.id}>{nombreCorrida(c)}</option>)}
            </select>
          </label>
          <label>
            <span>Comparar con…</span>
            <select value={otra} onChange={e => setOtra(e.target.value)}>
              <option value="">Sin comparar</option>
              {lista.filter(c => c.id !== corrida).map(c => <option key={c.id} value={c.id}>{nombreCorrida(c)}</option>)}
            </select>
          </label>
          {comparar && (
            <p className="delta" aria-live="polite">
              {comparar.etiqueta}: <b>{entero(comparar.total)}</b> · diferencia <b>{lotes.total - comparar.total >= 0 ? '+' : '−'}{entero(Math.abs(lotes.total - comparar.total))}</b>
            </p>
          )}
        </div>
      )}

      <section className="escena">
        <div className="titular">
          <p className="pregunta">¿Cuántos clientes recibirán un desembolso de consumo en {objetivo}?</p>
          <h1><span className="cifra">{entero(lotes.total)}</span> clientes</h1>
          <p className="sub">
            {pct(lotes.tasa)} de {entero(d.salud.clientes)} · margen por azar ±{entero(lotes.incertidumbre_total)} en total, ±{entero(incLote)} por lote
          </p>
          <p className="guia">Arrastra la línea amarilla para probar otra tasa. Toca un tubo para ver a quién llamar en ese lote.</p>
          <RangoCampana d={d} total={lotes.total} cobertura={cobertura} supuestos={supuestos} />
          <section className="campana" aria-labelledby="capacidad-mensual">
            <h2 id="capacidad-mensual">Personal para el próximo mes</h2>
            <div className="campana-campos">
              <label>Créditos por persona al mes
                <input type="number" min={1} step={1} value={creditosPorPersona}
                  onChange={e => setCreditosPorPersona(e.target.value)} />
              </label>
            </div>
            <p aria-live="polite">{Number.isInteger(capacidadMensual) && capacidadMensual > 0
              ? <><strong>{entero(Math.ceil(lotes.total / capacidadMensual))} personas</strong> para {entero(lotes.total)} créditos proyectados.</>
              : 'Ingresa una capacidad mensual mayor que cero.'}</p>
            <p className="nota">Referencia de planificación ajustable. Este cálculo no cambia los supuestos por horas del informe.</p>
          </section>
          <Supuestos d={d} escenario={escenario} tasa={tasa} cambiarEscenario={nombre => {
            elegirEscenario(nombre)
            setSoltado(n => n + 1)
          }} cambiarTasa={t => moverA(limitar(t), true)} supuestos={supuestos} cambiar={setSupuestos} />
        </div>
        <div className="tanque">
          <div className="barra-tanque">
            {!dos
              ? <button type="button" className="boton suave" onClick={entrarComparar}>Comparar dos tasas</button>
              : <>
                  <button type="button" className="boton" onClick={salirComparar}>Salir de comparar</button>
                  <p className="ayuda-dos">Arrastra <b className="t-a">A</b> o <b className="t-b">B</b>, o haz clic en el eje de tasa para mover el marcador activo.
                    Flechas: 0,05 pts (Shift: 0,5 pts). Esc para salir.</p>
                </>}
          </div>
          <Marea lotes={lotes.lotes} tasa={tasa} pico={d.nivel.pico_historico} mes={objetivo} comparar={comparar}
                 picoEtiqueta={`pico, corte ${mesCorte(picos[0]?.mes ?? '')}`} seleccionado={sel} onTasa={dos ? moverA : moverTasa} onSeleccion={lote => {
                   setSel(lote)
                   if (lote) setPestana(3)
                 }}
                 dos={dos && vistaComp ? {
                   tasaB: modoComp === 'corridas' ? null : dos.b, etiquetaB: etiquetaB, activo: dos.activo,
                   totalesB: Object.fromEntries(vistaComp.lotes.map(l => [l.lote, l.b])),
                   onMoverB: moverB, onActivo: m => setDos(x => (x ? { ...x, activo: m } : x)), onSalir: salirComparar,
                 } : dos ? {
                   tasaB: null, etiquetaB: etiquetaB, activo: dos.activo, totalesB: {}, onMoverB: moverB,
                   onActivo: m => setDos(x => (x ? { ...x, activo: m } : x)), onSalir: salirComparar,
                 } : null} />
        </div>
      </section>

      {dos && <div className="campana-campos" role="group" aria-label="Capacidad de llamadas para comparar">
        <label>Asesores para llamadas<input type="number" min={1} max={500} value={equipo.asesores}
          onChange={e => setEquipo({ ...equipo, asesores: Math.max(1, Math.min(500, Math.round(e.target.valueAsNumber) || 1)) })} /></label>
        <label>Llamadas por día<input type="number" min={1} max={200} value={equipo.llamadas}
          onChange={e => setEquipo({ ...equipo, llamadas: Math.max(1, Math.min(200, Math.round(e.target.valueAsNumber) || 1)) })} /></label>
      </div>}
      {dos && vistaComp && (
        <Comparacion c={vistaComp} etiquetaA={etiquetaA} etiquetaB={etiquetaB} capacidad={cap} corrida={corrida} otra={otraInfo}
                     modo={modoComp} onModo={setModoComp} onIntercambiar={intercambiar} atajos={atajos} onAtajo={usarAtajo}
                     cargando={cargandoComp} />
      )}
      {dos && !vistaComp && <p className="aviso neutro"><span className="giro" aria-hidden /> Comparando las dos corridas…</p>}

      {advertencias.length > 0 && (
        <section className="advertencias" aria-labelledby="t-adv">
          <h2 id="t-adv">Para leer con cuidado</h2>
          <ul>{advertencias.map(a => <li key={a}>{a}</li>)}</ul>
        </section>
      )}

      <div className="campana-pestanas" role="tablist" aria-label="Resultado">
        {['Resumen', 'Escenarios y personal', 'Lotes y segmentos', 'A quién llamar', 'Cómo lo validamos'].map((label, i) =>
          <button type="button" role="tab" id={`campana-tab-${i}`} key={label} aria-selected={pestana === i}
            aria-controls="campana-panel" tabIndex={pestana === i ? 0 : -1} onClick={() => setPestana(i)}
            onKeyDown={e => {
              const destino = ({ ArrowRight: (i + 1) % 5, ArrowLeft: (i + 4) % 5, Home: 0, End: 4 } as Record<string, number>)[e.key]
              if (destino === undefined) return
              e.preventDefault(); setPestana(destino); document.getElementById(`campana-tab-${destino}`)?.focus()
            }}>{label}</button>)}
      </div>
      <section id="campana-panel" role="tabpanel" tabIndex={0} aria-labelledby={`campana-tab-${pestana}`} className="campana-panel">
        {pestana === 0 && <div className="fila-recorrido">
          <Recorrido d={d} tasa={tasa} incertidumbreLote={incLote} />
          <Descargas corrida={corrida} vista={{ escenario, tasa }} supuestos={supuestos} onEnvioTasa={descargar} />
        </div>}
        {pestana === 1 && <EscenariosCampana d={d} corrida={corrida} escenario={escenario} lotes={lotes} supuestos={supuestos} />}
        {pestana === 2 && <SegmentosCampana d={d} corrida={corrida} lotes={lotes} tasa={tasa} />}
        {pestana === 3 && <>
          <PrioridadCampana d={d} corrida={corrida} tasa={tasa} cobertura={cobertura} lote={sel} cambiarLote={setSel} />
          <DescargasLote corrida={corrida} lote={sel} lotes={lotes.lotes.map(l => l.lote)} vista={{ escenario, tasa }} />
        </>}
        {pestana === 4 && <ValidacionCampana d={d} />}
      </section>
    </>
  )
}
