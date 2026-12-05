import { useState } from 'react'
import { eliminarCorrida, urlClientes, urlEnvio, urlInforme, type CorridaResumen, type EstadoCorrida } from '../api'
import { duracion, entero, fechaHora, pct } from '../formato'
import { hrefRuta } from '../rutas'

interface Props { corridas: CorridaResumen[]; activa: string | null; onCambio: () => void }

const ESTADO: Record<EstadoCorrida, string> = { en_cola: 'En cola', procesando: 'Procesando', terminada: 'Terminada', fallida: 'Falló' }

export default function Historial({ corridas, activa, onCambio }: Props) {
  const [confirmar, setConfirmar] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const borrar = async (id: string) => {
    if (confirmar !== id) { setConfirmar(id); return }
    setConfirmar(null)
    try { await eliminarCorrida(id); setError(null); onCambio() } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  return (
    <section className="historial" aria-labelledby="t-historial">
      <header className="subir-cab">
        <h2 id="t-historial">Historial de corridas</h2>
        <p>Cada carga de datos queda guardada con sus archivos, su modelo, sus resultados y su informe.</p>
      </header>
      {error && <p className="aviso error" role="alert">{error}</p>}
      {!corridas.length ? (
        <p className="vacio-historial">Todavía no hay corridas. <a href={hrefRuta({ vista: 'subir' })}>Sube tus datos</a> para crear la primera.</p>
      ) : (
        <div className="desliza">
          <table className="tabla-historial">
            <caption className="oculto">Corridas, de la más reciente a la más antigua</caption>
            <thead><tr>
              <th scope="col">Fecha</th><th scope="col">Modo</th><th scope="col">Estado</th><th scope="col" className="n">Total oficial</th>
              <th scope="col" className="n">Tasa</th><th scope="col">Acciones</th>
            </tr></thead>
            <tbody>
              {corridas.map(c => {
                const ok = c.estado === 'terminada'
                return (
                  <tr key={c.id}>
                    <td><span className="fecha">{fechaHora(c.creada)}</span><small className="id">{c.id}{c.id === activa && ' · activa'}</small></td>
                    <td>{c.modo === 'completo' ? 'Reentrenada' : 'Solo predicción'}</td>
                    <td>
                      <span className={`estado-corrida ${c.estado}`}>{ESTADO[c.estado]}{c.estado === 'procesando' && ` · ${c.avance} %`}</span>
                      {c.estado === 'fallida' && c.errores.length > 0 && <small className="error-corto">{c.errores[c.errores.length - 1]}</small>}
                      {ok && c.segundos !== null && <small className="id">{duracion(c.segundos)}</small>}
                    </td>
                    <td className="n cifra-tabla">{c.total_oficial !== null ? entero(c.total_oficial) : '—'}</td>
                    <td className="n">{c.tasa_oficial !== null ? pct(c.tasa_oficial) : '—'}</td>
                    <td>
                      <div className="acciones-fila">
                        {ok && <a className="boton suave" href={hrefRuta({ vista: 'resultado', id: c.id })}>Abrir</a>}
                        {ok && <a className="enlace" href={urlInforme(c.id, 'html')} target="_blank" rel="noreferrer">Informe HTML</a>}
                        {ok && <a className="enlace" href={urlInforme(c.id, 'xlsx')}>Excel</a>}
                        {ok && <a className="enlace" href={urlEnvio(c.id)}>Envío CSV</a>}
                        {ok && <a className="enlace" href={urlClientes(c.id)}>Clientes</a>}
                        {c.estado !== 'en_cola' && c.estado !== 'procesando' && (
                          <button className={`enlace peligro ${confirmar === c.id ? 'confirmar' : ''}`} onClick={() => borrar(c.id)}
                                  onBlur={() => setConfirmar(x => (x === c.id ? null : x))}
                                  aria-label={confirmar === c.id ? `Confirmar: eliminar la corrida ${c.id}` : `Eliminar la corrida ${c.id}`}>
                            {confirmar === c.id ? '¿Seguro? Eliminar' : 'Eliminar'}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
