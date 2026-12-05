import type { Cliente } from './api'
import { entero, pct } from './formato'

export function descargarInformeCliente(cliente: Cliente, nivel: string) {
  const lineas = [
    'Informe de prioridad comercial',
    `Cliente: ${cliente.id} | Lote: ${cliente.lote} | Puesto: ${entero(cliente.ranking)}`,
    `Prioridad ${nivel} | Probabilidad estimada de desembolso: ${pct(cliente.probabilidad)}`,
    '',
    'Señales que elevan la estimación:',
    ...cliente.motivos.map(m => `- ${m.etiqueta}: ${m.valor}`),
    '',
    'No indica aprobación ni rechazo de crédito.',
  ]
  const hex = (linea: string) => Array.from(linea, c => {
    const n = c.charCodeAt(0)
    return (n >= 32 && n <= 255 ? n : 63).toString(16).padStart(2, '0')
  }).join('')
  const cuerpo = lineas.slice(1).flatMap(l => l.match(/.{1,78}(?:\s|$)|.{1,78}/gu) ?? [''])
  const color = nivel === 'alta' ? '0.08 0.32 0.18' : nivel === 'media' ? '0.40 0.26 0' : '0.52 0.15 0.10'
  const stream = [
    `BT /F1 22 Tf 0.08 0.13 0.24 rg 42 748 Td <${hex(lineas[0])}> Tj ET`,
    ...cuerpo.map((l, i) => `BT /F1 12 Tf ${i === 1 ? color : '0.08 0.13 0.24'} rg 42 ${710 - i * 22} Td <${hex(l)}> Tj ET`),
  ].join('\n') + '\n'
  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}endstream`,
  ]
  let pdf = '%PDF-1.4\n'
  const offsets = objetos.map((objeto, i) => {
    const offset = pdf.length
    pdf += `${i + 1} 0 obj\n${objeto}\nendobj\n`
    return offset
  })
  const xref = pdf.length
  pdf += `xref\n0 6\n0000000000 65535 f \n${offsets.map(o => String(o).padStart(10, '0') + ' 00000 n \n').join('')}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  const nombre = `prioridad-${cliente.id.replace(/[^a-z0-9_-]/gi, '_')}.pdf`
  const href = URL.createObjectURL(new Blob([pdf], { type: 'application/pdf' }))
  const enlace = document.createElement('a')
  enlace.href = href
  enlace.download = nombre
  enlace.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
  return nombre
}
