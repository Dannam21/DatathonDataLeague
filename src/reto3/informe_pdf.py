"""Informes en PDF para imprimir o enviar: el general (para el gerente) y uno por lote (para su supervisor).

ReportLab arma el documento (A4 vertical, márgenes de 2 cm) y matplotlib los gráficos (PNG a 200 dpi).
No recalcula nada: toma los números del Servicio (lotes, escenarios, cobertura, segmentos, validación, cola de
llamadas) y del informe de lote de informe.py. Los asesores salen de los supuestos de personal (config.personal).
"""
from __future__ import annotations

import html
import io
import json
import zipfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING


from . import __version__
from .config import ConfigPersonal
from .informe import _ordinal, advertencias_modelo, dec, entero, mes_corte, mes_objetivo, nombre_escenario, pct, reunir_lote, resumen_lote

if TYPE_CHECKING:
    from .servicio import Servicio

TINTA, PETROLEO, PETROLEO_2 = '#14213D', '#0F5257', '#1F7A80'
CALENDULA, CALENDULA_SUAVE, CORAL, CORAL_SUAVE = '#F2A541', '#FDEBCF', '#C8553D', '#F8E1DC'
NIEBLA, PIEDRA, LINEA, TEXTO, MAREA_CLARA = '#EEF3F2', '#6B7B83', '#D3DDDC', '#22303F', '#8FD0C9'
CM = 28.3465                                   # puntos por centímetro
ANCHO = (21.0 - 4.0) * CM                      # A4 menos márgenes de 2 cm

GLOSARIO = [
    ('Tasa del mes', 'Parte de los clientes que recibe al menos un desembolso de consumo en el mes. 19,83 % de 68.248 son 13.535.'),
    ('Desembolsos esperados', 'Suma de las probabilidades de los clientes. Se lleva a enteros por lote con el método de mayor resto, '
                              'que conserva el total exacto.'),
    ('Margen por azar', 'Cuánto puede moverse el resultado por puro azar aunque la tasa sea exacta (raíz de la suma de p·(1−p)). '
                        'Una diferencia menor que este margen no es un cambio real.'),
    ('Factor de composición', 'Propensión media de los clientes de este corte frente a la del mes base, medida con un modelo que no vio ese mes. '
                              'Mayor que 1: los clientes de hoy son más propensos.'),
    ('Mes atípico', 'Un mes cuya tasa supera 1,25 veces la mediana (el pico de julio). Se excluye de la regla y queda como escenario de estrés.'),
    ('Escenario', 'El mismo modelo con otra tasa del mes. Cambia cuántos; el orden de los clientes no cambia.'),
    ('MAE por lote', 'Error absoluto medio por lote: la métrica de Kaggle. Si un lote tenía 680 y se estimó 670, el error es 10.'),
    ('AUC', 'Qué tan bien ordena el modelo: 0,5 es azar y 1 es perfecto. Entre 0,71 y 0,75 en los meses de prueba.'),
    ('Decil', '1 = el 10 % de los clientes más propenso; 10 = el 10 % menos propenso.'),
    ('Motivo', 'Variable que más sube la probabilidad de un cliente (contribución SHAP), con su valor.'),
]


# etiquetas cortas para la cola de llamadas impresa (una línea por cliente); el HTML y el Excel usan las completas
CORTAS = {
    'Entidades con deuda de consumo': 'Entid. consumo', 'Crecimiento de su deuda (60 m)': 'Crec. deuda 60 m',
    'Uso de tarjetas (S/)': 'Uso tarjetas', 'Deuda por convenio (12 m, S/)': 'Convenio 12 m', 'Ingreso (S/)': 'Ingreso',
    'Deuda total en el sistema (S/)': 'Deuda sistema', 'Desembolsos previos en la entidad': 'Desemb. previos',
    'Meses en el sistema': 'Meses sistema', 'Antigüedad como cliente': 'Antigüedad', 'Parte de su deuda en la entidad': 'Deuda en entidad',
    'Avance máximo del monto pagado': 'Avance pagado', 'Monto desembolsado (S/)': 'Monto desemb.', 'Variación de deuda (3 m)': 'Var. deuda 3 m',
    'Meses que le faltan pagar': 'Meses por pagar', 'Meses del crédito más nuevo': 'Créd. más nuevo', 'Entidades donde usa tarjeta': 'Entid. tarjeta',
    'Plazo mínimo original (meses)': 'Plazo mín.', 'Deuda de consumo (3 m, S/)': 'Consumo 3 m', 'Peor calificación SBS': 'Calif. SBS',
    'Tasa máxima actual': 'Tasa máx. actual', 'Plazo promedio (meses)': 'Plazo prom.', 'Nivel educativo': 'Educación', 'Tipo de vivienda': 'Vivienda',
    'Créditos vigentes en la entidad': 'Créd. vigentes', 'Monto promedio de sus créditos (S/)': 'Monto prom.', 'Saldo vigente (S/)': 'Saldo vigente',
}


def motivo_corto(m: str) -> str:
    """«Uso de tarjetas (S/): 80.613» -> «Uso tarjetas S/ 80.613»."""
    if not m:
        return ''
    etq, _, valor = m.partition(': ')
    corta = CORTAS.get(etq) or (etq if len(etq) <= 18 else etq[:17].rstrip() + '.')
    return f'{corta} {"S/ " if "S/" in etq else ""}{valor}'.strip()


# ================================================================ fuentes y formato
@lru_cache(maxsize=1)
def fuentes() -> tuple[str, str]:
    """Una sans con tildes, ñ, «», − y S/: DejaVu Sans del sistema o la que trae matplotlib; si no, Helvetica."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    carpetas = [Path.home() / 'Library/Fonts', Path('/Library/Fonts'), Path('/usr/share/fonts/truetype/dejavu')]
    try:
        import matplotlib
        carpetas.append(Path(matplotlib.get_data_path()) / 'fonts/ttf')
    except ImportError:
        pass
    for c in carpetas:
        normal, negrita = c / 'DejaVuSans.ttf', c / 'DejaVuSans-Bold.ttf'
        if normal.exists() and negrita.exists():
            pdfmetrics.registerFont(TTFont('Marea', str(normal)))
            pdfmetrics.registerFont(TTFont('Marea-Negrita', str(negrita)))
            for b, i, nombre in [(0, 0, 'Marea'), (1, 0, 'Marea-Negrita'), (0, 1, 'Marea'), (1, 1, 'Marea-Negrita')]:
                addMapping('Marea', b, i, nombre)
            return 'Marea', 'Marea-Negrita'
    return 'Helvetica', 'Helvetica-Bold'


def _menos() -> str:
    return '−' if fuentes()[0] == 'Marea' else '-'                    # Helvetica no tiene el signo menos tipográfico


def signo(x: float) -> str:
    return ('+' if x > 0 else _menos() if x < 0 else '±') + entero(abs(x))


def pts(x: float, d: int = 2) -> str:
    return ('+' if x > 0 else _menos() if x < 0 else '±') + dec(abs(x) * 100, d) + ' pts'


def soles(x: float) -> str:
    return f'S/ {entero(x)}'


def _x(s) -> str:
    """Texto seguro para ReportLab, sin cortes entre el número y su unidad (19,83 %, 0,25 pts, S/ 1.234)."""
    t = html.escape(str(s), quote=False)
    return t.replace(' %', '\u00a0%').replace(' pts', '\u00a0pts').replace('S/ ', 'S/\u00a0')


def decs(x: float, d: int = 2) -> str:
    """Decimal con signo menos tipográfico: −0,06."""
    return (_menos() if x < 0 else '') + dec(abs(x), d)


def fecha_iso(t: str | None) -> str:
    if not t:
        return ''
    try:
        return datetime.fromisoformat(t).astimezone().strftime('%d/%m/%Y %H:%M')
    except ValueError:
        return t


def valor_param(v) -> str:
    if isinstance(v, bool):
        return 'sí' if v else 'no'
    if isinstance(v, float):
        return dec(v, 2).rstrip('0').rstrip(',') if v != int(v) else entero(v)
    return str(v)


@lru_cache(maxsize=1)
def estilos() -> dict:
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    n, b = fuentes()
    base = ParagraphStyle('cuerpo', fontName=n, fontSize=10.5, leading=14.5, textColor=TEXTO, spaceAfter=6)
    e = {
        'cuerpo': base,
        'h1': ParagraphStyle('h1', parent=base, fontName=b, fontSize=17, leading=21, textColor=TINTA, spaceBefore=4, spaceAfter=10, keepWithNext=1),
        'h2': ParagraphStyle('h2', parent=base, fontName=b, fontSize=12, leading=15, textColor=PETROLEO, spaceBefore=10, spaceAfter=5, keepWithNext=1),
        'nota': ParagraphStyle('nota', parent=base, fontSize=8.5, leading=11, textColor=PIEDRA, spaceBefore=3, spaceAfter=4),
        'vineta': ParagraphStyle('vineta', parent=base, leftIndent=14, bulletIndent=2, spaceAfter=5),
        'formula': ParagraphStyle('formula', parent=base, fontName=b, fontSize=11, leading=15, textColor=TINTA, leftIndent=10,
                                  borderPadding=(4, 0, 4, 8), spaceBefore=4, spaceAfter=10),
        'celda': ParagraphStyle('celda', parent=base, fontSize=8.8, leading=11, spaceAfter=0),
        'celda_num': ParagraphStyle('celda_num', parent=base, fontSize=8.8, leading=11, spaceAfter=0, alignment=TA_RIGHT),
        'celda_peq': ParagraphStyle('celda_peq', parent=base, fontSize=7, leading=8.6, spaceAfter=0),
        'celda_compacta': ParagraphStyle('celda_compacta', parent=base, fontSize=6.8, leading=8, spaceAfter=0),
        'cab': ParagraphStyle('cab', parent=base, fontName=b, fontSize=8.5, leading=10.5, textColor='#FFFFFF', spaceAfter=0),
        'cab_num': ParagraphStyle('cab_num', parent=base, fontName=b, fontSize=8.5, leading=10.5, textColor='#FFFFFF', spaceAfter=0,
                                  alignment=TA_RIGHT),
        'kpi_etq': ParagraphStyle('kpi_etq', parent=base, fontSize=8.5, leading=10.5, textColor=PIEDRA, spaceAfter=1),
        'kpi_val': ParagraphStyle('kpi_val', parent=base, fontName=b, fontSize=15.5, leading=19, textColor=TINTA, spaceAfter=1),
        'kpi_nota': ParagraphStyle('kpi_nota', parent=base, fontSize=8, leading=10, textColor=PIEDRA, spaceAfter=0),
        'lectura_tit': ParagraphStyle('lectura_tit', parent=base, fontName=b, fontSize=9.5, leading=12, textColor=PETROLEO, spaceAfter=3),
        'lectura': ParagraphStyle('lectura', parent=base, fontSize=10, leading=13.5, spaceAfter=3),
        'portada_marca': ParagraphStyle('portada_marca', parent=base, fontName=b, fontSize=13, leading=16, textColor=PETROLEO),
        'portada_tit': ParagraphStyle('portada_tit', parent=base, fontName=b, fontSize=28, leading=33, textColor=TINTA, spaceAfter=8),
        'portada_sub': ParagraphStyle('portada_sub', parent=base, fontSize=13, leading=17, textColor=PIEDRA, spaceAfter=24),
        'portada_cifra': ParagraphStyle('portada_cifra', parent=base, fontName=b, fontSize=64, leading=68, textColor=PETROLEO, spaceAfter=2),
        'portada_unidad': ParagraphStyle('portada_unidad', parent=base, fontName=b, fontSize=17, leading=21, textColor=TINTA, spaceAfter=26),
        'toc0': ParagraphStyle('toc0', parent=base, fontSize=11, leading=17, leftIndent=0),
        'centro': ParagraphStyle('centro', parent=base, alignment=TA_CENTER),
    }
    return e


# ================================================================ documento: encabezado, pie y "Página X de Y"
def _documento(buf, titulo: str, nombre_informe: str, pie: str):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph
    n, b = fuentes()

    def encabezado_y_pie(canv, doc, portada: bool = False):
        canv.saveState()
        if not portada:
            canv.setFont(b, 8.5); canv.setFillColor(TINTA)
            canv.drawString(2 * CM, A4[1] - 1.35 * CM, 'Marea · Reto 3')
            canv.setFont(n, 8.5); canv.setFillColor(PIEDRA)
            canv.drawRightString(A4[0] - 2 * CM, A4[1] - 1.35 * CM, nombre_informe)
            canv.setStrokeColor(LINEA); canv.setLineWidth(0.6)
            canv.line(2 * CM, A4[1] - 1.55 * CM, A4[0] - 2 * CM, A4[1] - 1.55 * CM)
        canv.setStrokeColor(LINEA); canv.setLineWidth(0.6)
        canv.line(2 * CM, 1.55 * CM, A4[0] - 2 * CM, 1.55 * CM)
        canv.setFont(n, 8); canv.setFillColor(PIEDRA)
        canv.drawString(2 * CM, 1.1 * CM, pie)
        canv.restoreState()

    class Doc(BaseDocTemplate):
        def __init__(self):
            super().__init__(buf, pagesize=A4, leftMargin=2 * CM, rightMargin=2 * CM, topMargin=2.2 * CM, bottomMargin=2.1 * CM,
                             title=titulo, author='Marea · Reto 3', subject=nombre_informe)
            marco = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id='cuerpo',
                          leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
            self.addPageTemplates([PageTemplate('portada', [marco], onPage=lambda c, d: encabezado_y_pie(c, d, True)),
                                   PageTemplate('normal', [marco], onPage=encabezado_y_pie)])
            self._secciones = 0

        def beforeDocument(self):                      # multiBuild arma el documento varias veces: el contador vuelve a 0
            self._secciones = 0

        def afterFlowable(self, f):                    # índice y marcadores del PDF
            if isinstance(f, Paragraph) and f.style.name == 'h1':
                self._secciones += 1
                clave = f'sec{self._secciones}'
                self.canv.bookmarkPage(clave)
                self.canv.addOutlineEntry(f.getPlainText(), clave, 0, 0)
                self.notify('TOCEntry', (0, f.getPlainText(), self.page, clave))

    return Doc()


def _lienzo():
    """Canvas que conoce el total de páginas al final: escribe «Página X de Y» en cada pie."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    n, _ = fuentes()

    class Lienzo(canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._paginas = []

        def showPage(self):
            self._paginas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._paginas)
            for estado in self._paginas:
                self.__dict__.update(estado)
                self.setFont(n, 8); self.setFillColor(PIEDRA)
                self.drawRightString(A4[0] - 2 * CM, 1.1 * CM, f'Página {self._pageNumber} de {total}')
                super().showPage()
            super().save()
    return Lienzo


# ================================================================ piezas: títulos, tablas, cajas, gráficos
def _h1(texto: str) -> list:
    from reportlab.platypus import CondPageBreak, Paragraph
    return [CondPageBreak(7 * CM), Paragraph(_x(texto), estilos()['h1'])]      # nunca un título solo al pie


def _h2(texto: str) -> list:
    from reportlab.platypus import CondPageBreak, Paragraph
    return [CondPageBreak(4.5 * CM), Paragraph(_x(texto), estilos()['h2'])]


def _p(texto: str, estilo: str = 'cuerpo'):
    from reportlab.platypus import Paragraph
    return Paragraph(texto.replace(' %', '\u00a0%').replace(' pts', '\u00a0pts'), estilos()[estilo])


def _tabla(cab: list[str], filas: list[list], anchos: list[float], num: set[int] = frozenset(), destacar: set[int] = frozenset(),
           alerta: set[int] = frozenset(), total: bool = False, parrafos: set[int] | None = None, peq: bool = False, juntas: bool | None = None,
           compacta: bool = False):
    """Tabla con encabezado petróleo (repetido al cortar de página), filas alternas en niebla, números a la derecha.
    `destacar`: filas en caléndula (lo elegido); `alerta`: filas en coral; `parrafos`: columnas que se ajustan en varias líneas."""
    from reportlab.platypus import KeepTogether, Paragraph, Table, TableStyle
    E = estilos(); n, b = fuentes()
    tam = 6.8 if compacta else 7 if peq else 8.8
    ancho_total = sum(anchos)
    anchos = [a * ANCHO / ancho_total for a in anchos]
    cuerpo_p = E['celda_compacta'] if compacta else E['celda_peq'] if peq else E['celda']
    datos = [[Paragraph(_x(c), E['cab_num'] if i in num else E['cab']) for i, c in enumerate(cab)]]
    for k, f in enumerate(filas):
        ultima = total and k == len(filas) - 1
        datos.append([Paragraph(_x(v), cuerpo_p) if not ultima and ((parrafos is None and i not in num) or (parrafos is not None and i in parrafos))
                      else (str(v) if i in num or ultima else _x(v)) for i, v in enumerate(f)])
    t = Table(datos, colWidths=anchos, repeatRows=1)
    st = [('FONT', (0, 1), (-1, -1), n, tam), ('TEXTCOLOR', (0, 1), (-1, -1), TEXTO),
          ('BACKGROUND', (0, 0), (-1, 0), PETROLEO), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
          ('ROWBACKGROUNDS', (0, 1), (-1, -1), ['#FFFFFF', NIEBLA]),
          ('LINEBELOW', (0, 1), (-1, -1), 0.25, LINEA),
          ('TOPPADDING', (0, 0), (-1, -1), 1.6 if compacta else 2.5 if peq else 4),
          ('BOTTOMPADDING', (0, 0), (-1, -1), 1.6 if compacta else 2.5 if peq else 4),
          ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5)]
    for j in num:
        st.append(('ALIGN', (j, 1), (j, -1), 'RIGHT'))
    for i in destacar:
        st += [('BACKGROUND', (0, i + 1), (-1, i + 1), CALENDULA_SUAVE), ('FONT', (0, i + 1), (-1, i + 1), b, tam),
               ('LINEBEFORE', (0, i + 1), (0, i + 1), 3, CALENDULA)]
    for i in alerta:
        st += [('TEXTCOLOR', (0, i + 1), (-1, i + 1), CORAL), ('LINEBEFORE', (0, i + 1), (0, i + 1), 3, CORAL)]
    if total:
        st += [('FONT', (0, -1), (-1, -1), b, tam), ('LINEABOVE', (0, -1), (-1, -1), 1, TINTA), ('BACKGROUND', (0, -1), (-1, -1), '#FFFFFF')]
    t.setStyle(TableStyle(st))
    if juntas is None:
        juntas = len(filas) <= 28
    return KeepTogether([t]) if juntas else t


def _lectura(frases: list[str]):
    """Caja «Lectura para el negocio» al final de cada sección: 2 o 3 frases claras."""
    from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle
    contenido = [_p('Lectura para el negocio', 'lectura_tit')] + [_p(f, 'lectura') for f in frases]
    t = Table([[contenido]], colWidths=[ANCHO])
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), NIEBLA), ('LINEBEFORE', (0, 0), (0, 0), 3.5, CALENDULA),
                           ('LEFTPADDING', (0, 0), (-1, -1), 12), ('RIGHTPADDING', (0, 0), (-1, -1), 12),
                           ('TOPPADDING', (0, 0), (-1, -1), 9), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
    return KeepTogether([Spacer(1, 8), t, Spacer(1, 6)])


def _kpis(items: list[tuple], columnas: int = 3):
    """Cuadrícula de cifras: (etiqueta, valor, nota, color del valor)."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import KeepTogether, Table, TableStyle
    E = estilos()
    celdas = []
    for etq, val, nota, *color in items:
        estilo_val = ParagraphStyle('kv', parent=E['kpi_val'], textColor=color[0]) if color and color[0] else E['kpi_val']
        celdas.append([_p(_x(etq), 'kpi_etq'), _par(_x(val), estilo_val), _p(_x(nota or ''), 'kpi_nota')])
    while len(celdas) % columnas:
        celdas.append('')
    filas = [celdas[i:i + columnas] for i in range(0, len(celdas), columnas)]
    t = Table(filas, colWidths=[ANCHO / columnas] * columnas)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), NIEBLA), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                           ('LINEAFTER', (0, 0), (-2, -1), 4, '#FFFFFF'), ('LINEBELOW', (0, 0), (-1, -2), 4, '#FFFFFF'),
                           ('LEFTPADDING', (0, 0), (-1, -1), 10), ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))
    return KeepTogether([t])


def _par(texto, estilo):
    from reportlab.platypus import Paragraph
    return Paragraph(texto, estilo)


def _p_vineta(texto: str):
    from reportlab.platypus import Paragraph
    return Paragraph(texto.replace(' %', '\u00a0%').replace(' pts', '\u00a0pts'), estilos()['vineta'], bulletText='•')


def _bloque(titulo: str, *contenido) -> list:
    """Subtítulo + su tabla o gráfico en un solo bloque: nunca queda el título solo al pie de una página."""
    from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph
    piezas = [Paragraph(_x(titulo), estilos()['h2'])]
    for c in contenido:
        piezas += list(c._content) if isinstance(c, KeepTogether) else [c]
    return [CondPageBreak(4.5 * CM), KeepTogether(piezas)]


def _h2_suelto(texto: str) -> list:
    """Subtítulo de una tabla larga (que se corta de página): no se ata a ella, solo pide espacio para empezar."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import CondPageBreak, Paragraph
    return [CondPageBreak(5 * CM), Paragraph(_x(texto), ParagraphStyle('h2s', parent=estilos()['h2'], keepWithNext=0))]


# ---------------------------------------------------------------- gráficos (matplotlib → PNG 200 dpi)
def _plt():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 8.5, 'axes.edgecolor': LINEA, 'axes.labelcolor': PIEDRA,
                         'xtick.color': PIEDRA, 'ytick.color': PIEDRA, 'axes.spines.top': False, 'axes.spines.right': False,
                         'axes.titlesize': 9.5, 'axes.titleweight': 'bold', 'axes.titlecolor': TINTA, 'axes.titlelocation': 'left'})
    return plt


def _imagen(fig, ancho_cm: float = 17.0, pie: str | None = None):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether
    plt = _plt()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=200, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    buf.seek(0)
    w, h = ImageReader(buf).getSize()
    buf.seek(0)
    ancho = min(ancho_cm * CM, ANCHO)
    piezas = [Image(buf, width=ancho, height=ancho * h / w)]
    if pie:
        piezas.append(_p(pie, 'nota'))
    return KeepTogether(piezas)


def _fmt_entero():
    from matplotlib.ticker import FuncFormatter
    return FuncFormatter(lambda v, _: entero(v))


def _fmt_pct(d: int = 0):
    from matplotlib.ticker import FuncFormatter
    return FuncFormatter(lambda v, _: pct(v, d))


def _grafico_variables(variables: list[dict]):
    plt = _plt()
    vs = variables[:10][::-1]
    fig, ax = plt.subplots(figsize=(6.7, 3.1))
    ax.barh([v['etiqueta'] for v in vs], [v['importancia_pct'] for v in vs], color=PETROLEO_2, height=0.62)
    for i, v in enumerate(vs):
        ax.text(v['importancia_pct'] + 0.3, i, f"{dec(v['importancia_pct'], 1)} %", va='center', fontsize=7.5, color=TINTA)
    ax.set_xlabel('importancia en el modelo (% de la ganancia total)')
    from matplotlib.ticker import FuncFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{entero(v)} %'))
    ax.set_xlim(0, max(v['importancia_pct'] for v in vs) * 1.18)
    ax.spines['left'].set_visible(False); ax.tick_params(axis='y', length=0)
    return fig


def _grafico_meses(nivel: dict, tasa: float, corte: str | None):
    plt = _plt()
    meses = nivel['meses']
    etiquetas = [mes_corte(m['mes']) for m in meses] + [f'{mes_corte(corte)}\n→ {mes_objetivo(corte)}' if corte else 'estimado']
    valores = [m['tasa'] for m in meses] + [tasa]
    colores = [CORAL if not m['normal'] else (PETROLEO if m['mes'] == nivel['mes_base'] else MAREA_CLARA) for m in meses] + [CALENDULA]
    fig, ax = plt.subplots(figsize=(6.7, 2.8))
    barras = ax.bar(etiquetas, valores, color=colores, width=0.62)
    for m, br in zip(meses, barras):
        if not m['normal']:
            br.set_hatch('////'); br.set_edgecolor('white')
    for br, v in zip(barras, valores):
        ax.text(br.get_x() + br.get_width() / 2, v + 0.004, pct(v, 1), ha='center', fontsize=8, color=TINTA, fontweight='bold')
    ax.axhline(nivel['umbral_atipico'] * nivel['mediana'], color=CORAL, lw=0.8, ls='--')
    ax.text(len(valores) - 0.5, nivel['umbral_atipico'] * nivel['mediana'] + 0.003, 'umbral de mes atípico', ha='right', fontsize=7, color=CORAL)
    ax.yaxis.set_major_formatter(_fmt_pct(0)); ax.set_ylim(0, max(valores) * 1.18)
    ax.set_ylabel('tasa del mes siguiente')
    return fig


def _grafico_asesores(escenarios: list[dict], vista: str | None):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6.7, 2.6))
    nombres = [e['nombre'] for e in escenarios]
    vals = [e['asesores'] for e in escenarios]
    colores = [CALENDULA if e['clave'] == vista else CORAL if e['estres'] else PETROLEO_2 for e in escenarios]
    barras = ax.bar(nombres, vals, color=colores, width=0.6)
    for br, v in zip(barras, vals):
        ax.text(br.get_x() + br.get_width() / 2, v + max(vals) * 0.02, entero(v), ha='center', fontsize=8, color=TINTA, fontweight='bold')
    ax.set_ylabel('asesores necesarios'); ax.set_ylim(0, max(vals) * 1.18)
    ax.yaxis.set_major_formatter(_fmt_entero())
    plt.setp(ax.get_xticklabels(), fontsize=7.5)
    return fig


def _grafico_lotes(lotes: list[dict], destacado: str | None = None, valor: str = 'total'):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6.7, 2.7))
    xs = [l['lote'].replace('L', '') for l in lotes]
    ys = [l[valor] for l in lotes]
    colores = [CALENDULA if l['lote'] == destacado else PETROLEO_2 for l in lotes]
    if valor == 'total':
        ax.bar(xs, ys, color=colores, width=0.62, yerr=[l['incertidumbre'] for l in lotes], ecolor=TINTA, capsize=1.6,
               error_kw={'elinewidth': 0.7, 'alpha': 0.6})
        prom = sum(ys) / len(ys)
        ax.axhline(prom, color=CALENDULA, lw=1, ls='--')
        ax.text(-0.4, max(ys) * 1.045, f'línea punteada: promedio {entero(prom)} por lote', ha='left', fontsize=7, color='#9A5F08')
        ax.set_ylim(min(ys) * 0.94, max(ys) * 1.08); ax.yaxis.set_major_formatter(_fmt_entero()); ax.set_ylabel('desembolsos')
    else:
        ax.bar(xs, ys, color=colores, width=0.62)
        ax.yaxis.set_major_formatter(_fmt_pct(1)); ax.set_ylim(min(ys) * 0.96, max(ys) * 1.03); ax.set_ylabel('tasa esperada')
    ax.set_xlabel('lote')
    return fig


def _grafico_cobertura(cob: dict, marcas: list[tuple[float, str]]):
    """Curva de cobertura del modelo frente a llamar al azar, con marcas (fracción de clientes, texto)."""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6.0, 3.0))
    xs = [0] + [p['pct_clientes'] for p in cob['curva']]
    ys = [0] + [p['pct_desembolsos'] for p in cob['curva']]
    ax.plot([0, 1], [0, 1], color=PIEDRA, lw=1, ls='--', label='llamando al azar')
    ax.plot(xs, ys, color=PETROLEO_2, lw=2.4, label='en orden de probabilidad')
    import numpy as np
    for fx, texto in marcas:
        fy = float(np.interp(fx, xs, ys))
        ax.plot([fx, fx], [0, fy], color=CALENDULA, lw=0.9, ls=':'); ax.plot([0, fx], [fy, fy], color=CALENDULA, lw=0.9, ls=':')
        ax.scatter([fx], [fy], color=CALENDULA, edgecolor=TINTA, zorder=5, s=28)
        ax.annotate(texto, (fx, fy), xytext=(10, -14), textcoords='offset points', fontsize=7.5, color=TINTA,
                    bbox={'boxstyle': 'round,pad=0.25', 'fc': 'white', 'ec': 'none', 'alpha': 0.92}, zorder=6)
    ax.xaxis.set_major_formatter(_fmt_pct(0)); ax.yaxis.set_major_formatter(_fmt_pct(0))
    ax.set_xlabel('clientes llamados'); ax.set_ylabel('desembolsos alcanzados')
    ax.set_xlim(0, 1); ax.set_ylim(0, 1.02); ax.legend(frameon=False, fontsize=7.5, loc='lower right')
    return fig


# ================================================================ datos del informe general
def _supuestos_texto(s: ConfigPersonal) -> str:
    return (f'{pct(s.pct_asesor, 0)} de los desembolsos pasa por un asesor · {dec(s.minutos, 0)} minutos por caso · '
            f'{dec(s.horas, 0)} horas productivas por día · {s.dias} días hábiles')


def _titulo_mes(corte: str | None) -> str:
    if not corte:
        return 'el próximo mes'
    anio, mes = int(corte[:4]), int(corte[5:7])
    return f'{mes_objetivo(corte)} {anio + (1 if mes == 12 else 0)}'


def datos_general(sv: 'Servicio', escenario: str | None = None, tasa: float | None = None, supuestos: ConfigPersonal | None = None,
                  corrida: str | None = None, estado: dict | None = None, calidad: dict | None = None) -> dict:
    """Junta lo que lleva el PDF general; todos los números vienen del Servicio."""
    supuestos = supuestos or sv.cfg.personal
    nombre, t = sv.tasa(escenario, tasa)
    lotes = sv.lotes(escenario, tasa)
    n = len(sv.pred.ids)
    cob = sv.cobertura(escenario, tasa, contactos=round(0.2 * n))
    escs = []
    for e in sv.escenarios():
        cfg_e = sv.cfg.escenarios[e['escenario']]
        escs.append({**e, 'clave': e['escenario'], 'nombre': nombre_escenario(e['escenario']), 'estres': cfg_e.tasa == 'pico_historico',
                     'asesores': supuestos.asesores(e['total']), 'diferencia': e['total'] - lotes['total']})
    if tasa is not None:                                         # la tasa que eligió el analista, como una fila más
        escs.append({'escenario': 'personalizado', 'clave': 'personalizado', 'nombre': 'Tasa elegida', 'regla': 'elegida en pantalla',
                     'tasa': t, 'total': lotes['total'], 'oficial': False, 'estres': False,
                     'asesores': supuestos.asesores(lotes['total']), 'diferencia': 0})
        escs.sort(key=lambda e: e['tasa'])
    validacion = sv.validacion()
    if corrida and corrida != 'base':
        validacion['kaggle'] = []                                # el historial de Kaggle es del envío original
    res = Path(sv.cfg.salida.resultados) / 'resumen.json'
    resumen = json.loads(res.read_text(encoding='utf-8')) if res.exists() else {}
    m = sv.art.manifiesto
    return {
        'corrida': corrida or 'modelo vigente', 'estado': estado or {}, 'calidad': calidad, 'supuestos': supuestos,
        'escenario': nombre if tasa is None else None, 'tasa': t, 'vista_clave': nombre if tasa is None else 'personalizado',
        'vista_texto': f'escenario «{nombre_escenario(nombre)}» ({pct(t)})' if tasa is None else f'tasa elegida {pct(t)}',
        'vista': nombre if tasa is None else f'tasa_{t * 100:.2f}',
        'lotes': lotes, 'escenarios': escs, 'nivel': sv.nivel(), 'cobertura': cob, 'segmentos': sv.segmentos(escenario, tasa),
        'top': sv.cola_global(50, escenario, tasa), 'variables': sv.variables(10), 'validacion': validacion,
        'advertencias': advertencias_modelo(sv, validacion, estado, resumen), 'clientes': n, 'corte': sv.pred.corte,
        'manifiesto': m, 'parametros': m.get('modelo', {}), 'huella_config': m.get('huella_config'),
        'generado': datetime.now().astimezone(), 'columnas': {'id': sv.c.id, 'lote': sv.c.lote},
        'asesores': supuestos.asesores(lotes['total']),
    }


# ================================================================ PDF general
def _portada(titulo: str, subtitulo: str, cifra: str, unidad: str, filas: list[tuple[str, str]]) -> list:
    from reportlab.platypus import NextPageTemplate, PageBreak, Spacer, Table, TableStyle
    E = estilos()
    t = Table([[_p(_x(a), 'kpi_etq'), _p(_x(b), 'cuerpo')] for a, b in filas], colWidths=[4.2 * CM, ANCHO - 4.2 * CM])
    t.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.4, LINEA), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                           ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('LEFTPADDING', (0, 0), (-1, -1), 0)]))
    barra = Table([['']], colWidths=[3 * CM], rowHeights=[5])
    barra.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), CALENDULA)]))
    return [Spacer(1, 2.2 * CM), _par('MAREA · RETO 3', E['portada_marca']), Spacer(1, 10), barra, Spacer(1, 18),
            _par(titulo, E['portada_tit']), _par(_x(subtitulo), E['portada_sub']),
            _par(_x(cifra), E['portada_cifra']), _par(_x(unidad), E['portada_unidad']), t,
            NextPageTemplate('normal'), PageBreak()]


def pdf_general(d: dict) -> bytes:
    from reportlab.platypus import PageBreak, Spacer
    from reportlab.platypus.tableofcontents import TableOfContents
    E = estilos()
    lotes, n = d['lotes'], d['nivel']
    total, t = lotes['total'], d['tasa']
    mes = _titulo_mes(d['corte'])
    normales = [e for e in d['escenarios'] if not e['estres'] and e['clave'] != 'personalizado']
    bajo, alto = min(normales, key=lambda e: e['total']), max(normales, key=lambda e: e['total'])
    estres = next((e for e in d['escenarios'] if e['estres']), None)
    cob = d['cobertura']
    fecha = d['generado'].strftime('%d/%m/%Y %H:%M')
    pie = f'Corrida {d["corrida"]} · {fecha}'
    s = d['supuestos']
    inc_lote = sum(l['incertidumbre'] for l in lotes['lotes']) / len(lotes['lotes'])

    story = _portada(f'Tamaño de la oportunidad<br/><font color="{PETROLEO}">{mes}</font>', 'Data League 2026 · Reto 3: clientes que recibirán un desembolso '
                     'de crédito de consumo, por lote', entero(total), f'clientes · {pct(t)}',
                     [('Corrida', d['corrida']), ('Fecha', fecha), ('Escenario o tasa', d['vista_texto']),
                      ('Corte de los datos', f'{d["corte"]} ({mes_corte(d["corte"])})' if d['corte'] else '—'),
                      ('Clientes evaluados', entero(d['clientes'])), ('Modelo', f'versión {__version__} · configuración {d["huella_config"]}')])

    toc = TableOfContents(dotsMinLevel=0)
    toc.levelStyles = [E['toc0']]
    story += [_par('Índice', E['h2']), Spacer(1, 4), toc, Spacer(1, 22)]
    story += [_par('Cómo leer este informe', E['h2'])]
    story += [_p_vineta(x) for x in [
        '<b>La página 1 basta para decidir:</b> cuántos desembolsos esperar, el rango razonable, el escenario de estrés y cuánta gente hace falta.',
        '<b>Las secciones 2 a 6 explican el número:</b> cómo se calculó, qué cambia con cada escenario, cómo se reparte por lote y a quién llamar primero.',
        '<b>Las secciones 7 y 8 dicen cuánto confiar:</b> la validación con meses pasados y con Kaggle, y la calidad de los datos recibidos.',
        '<b>Formato:</b> miles con punto y decimales con coma (13.535 · 19,83 %). En caléndula, el escenario elegido; en coral, el estrés.',
    ]]
    story.append(PageBreak())

    # ---- 1. resumen ejecutivo (una página)
    story += _h1('1. Resumen ejecutivo')
    story.append(_kpis([
        ('Desembolsos estimados', entero(total), f'{pct(t)} de {entero(d["clientes"])} clientes', PETROLEO),
        ('Rango razonable', f'{entero(bajo["total"])}–{entero(alto["total"])}', f'{bajo["nombre"].lower()} a {alto["nombre"].lower()}'),
        ('Pico de estrés', entero(estres['total']) if estres else '—', f'si se repite {pct(estres["tasa"])}' if estres else 'sin mes atípico', CORAL),
        ('Margen por azar', f'±{entero(lotes["incertidumbre_total"])}', f'total; ±{entero(inc_lote)} por lote'),
        ('Asesores necesarios', entero(d['asesores']), f'{dec(s.minutos, 0)} min por caso, {s.dias} días'),
        ('Cobertura del 20 % priorizado', pct(cob['pct_cubierto'], 0), f'llamando a {entero(cob["contactos"])} clientes'),
    ]))
    story.append(Spacer(1, 10))
    story += _h2('Conclusiones para el gerente')
    conclusiones = [
        f'<b>Planifique para unos {entero(total)} desembolsos en {mes}</b> ({pct(t)}). El rango razonable va de '
        f'{entero(bajo["total"])} a {entero(alto["total"])}; fuera de ese rango, el azar solo explica ±{entero(lotes["incertidumbre_total"])}.',
        (f'<b>Prepare un plan de estrés:</b> si el mes repite el pico de {mes_corte(next((m["mes"] for m in n["meses"] if not m["normal"]), ""))} '
         f'({pct(estres["tasa"])}), serían {entero(estres["total"])} ({signo(estres["total"] - total)}) y harían falta '
         f'{entero(estres["asesores"])} asesores en lugar de {entero(d["asesores"])}.') if estres else
        '<b>No hubo un mes atípico</b> en el historial: no hay escenario de estrés de referencia.',
        f'<b>Priorice la cola de llamadas:</b> el 20 % más propenso concentra el {pct(cob["pct_cubierto"], 0)} de los desembolsos '
        f'esperados; la mitad se alcanza con {entero(cob["contactos_50"])} contactos.',
    ]
    story += [_p_vineta(c) for c in conclusiones]
    story.append(_lectura([
        (f'El número a comunicar es {entero(total)}: es la estimación con la que se eligió el envío a Kaggle '
         f'(privado {dec(next(x["privado"] for x in d["validacion"]["kaggle"] if x.get("seleccionado")))}).')
        if d['escenario'] == sv_oficial(d) and any(x.get('seleccionado') for x in d['validacion'].get('kaggle') or [])
        else f'El número a comunicar es {entero(total)}, con la {d["vista_texto"]}.',
        'La incertidumbre grande no es el modelo sino el nivel del mes: por eso conviene tener listo el plan de estrés.',
    ]))
    if d['advertencias']:
        story += _h2('Para leer con cuidado')
        story += [_p_vineta(_x(a).replace('(-', '(' + _menos())) for a in d['advertencias']]
    story.append(PageBreak())

    # ---- 2. cómo se calculó
    story += _h1('2. Cómo se calculó')
    story += _h2('Quién: qué clientes son más propensos')
    aucs = [b['auc'] for b in d['validacion'].get('backtest_modelo') or []]
    story.append(_p(f'Un modelo LightGBM ordena a los {entero(d["clientes"])} clientes según su probabilidad de recibir un desembolso. '
                    'Cada mes entra con su propia tasa como punto de partida, así que aprende el perfil del cliente y no lo alto o bajo '
                    'que fue el mes.' + (f' Prediciendo cada mes con un modelo que no lo vio, el AUC va de {dec(min(aucs))} a {dec(max(aucs))}.' if aucs else '')))
    story.append(_imagen(_grafico_variables(d['variables']), 16, 'Las 10 variables que más pesan en el modelo.'))
    story += _h2('Cuánto: el nivel del mes')
    ajuste = t - n['tasa_estimada']
    atip = [m for m in n['meses'] if not m['normal']]
    story.append(_p(f'El nivel no sale del modelo sino de una regla: la tasa del último mes normal ({mes_corte(n["mes_base"])}) '
                    f'ajustada por quiénes son los clientes de este corte (factor de composición).'
                    + (f' {", ".join(mes_corte(m["mes"]) for m in atip).capitalize()} queda fuera por superar '
                       f'{dec(n["umbral_atipico"])} veces la mediana ({pct(n["mediana"])}).' if atip else '')))
    story.append(_par(f'{pct(n["tasa_base"])} <font color="{PIEDRA}" size="9">(base, {mes_corte(n["mes_base"])})</font> × '
                      f'{dec(n["factor_composicion"], 4)} <font color="{PIEDRA}" size="9">(composición)</font> = {pct(n["tasa_estimada"])}'
                      + (f' {"+" if ajuste >= 0 else _menos()} {dec(abs(ajuste) * 100, 2)} pts <font color="{PIEDRA}" size="9">(ajuste)</font> = '
                         f'<font color="{PETROLEO}">{pct(t)}</font>' if abs(ajuste) > 1e-9 else ''), E['formula']))
    story.append(_imagen(_grafico_meses(n, t, d['corte']), 16, 'Tasa del mes siguiente por mes de corte. Coral rayado: mes atípico, '
                         'excluido de la regla. Petróleo oscuro: mes base. Caléndula: la estimación para este corte.'))
    story += _h2('Por lote: suma de probabilidades')
    story.append(_p('Cada lote suma las probabilidades de sus clientes y se redondea con el método de mayor resto, que conserva el total '
                    'exacto. No se cuentan «los que pasan de 50 %»: en los backtests eso da un error por lote de más de 500.'))
    story.append(_lectura([
        'El modelo responde quién; la regla responde cuántos. Separarlos evita que un mes raro (como el pico) contamine el orden de los clientes.',
        f'La tasa se apoya en {mes_corte(n["mes_base"])} y se corrige por la composición de los clientes de hoy (×{dec(n["factor_composicion"], 4)}).',
    ]))

    # ---- 3. escenarios y personal
    story += _h1('3. Escenarios y personal')
    filas, destacar, alerta = [], set(), set()
    for i, e in enumerate(d['escenarios']):
        filas.append([e['nombre'] + (' (oficial)' if e['oficial'] else ''), pct(e['tasa']), entero(e['total']), entero(e['asesores']),
                      '—' if e['clave'] == d['vista_clave'] else signo(e['diferencia'])])
        if e['clave'] == d['vista_clave']:
            destacar.add(i)
        elif e['estres']:
            alerta.add(i)
    story.append(_tabla(['Escenario', 'Tasa', 'Desembolsos', 'Asesores', 'Frente a la estimación'], filas, [5, 2.2, 2.6, 2.2, 3.4],
                        num={1, 2, 3, 4}, destacar=destacar, alerta=alerta))
    story.append(_p('En caléndula, el escenario del informe; en coral, el de estrés.', 'nota'))
    story.append(_imagen(_grafico_asesores(d['escenarios'], d['vista_clave']), 15.5, 'Asesores necesarios en cada escenario.'))
    story += _bloque('Supuestos de personal',
                     _tabla(['Supuesto', 'Valor'], [['Desembolsos que pasan por un asesor', pct(s.pct_asesor, 0)],
                                                    ['Minutos de asesor por desembolso', dec(s.minutos, 0)],
                                                    ['Horas productivas por asesor y día', dec(s.horas, 0)],
                                                    ['Días hábiles del mes', str(s.dias)]], [10, 4], num={1}),
                     _p('Asesores = desembolsos × % que pasa por asesor × minutos ÷ 60 ÷ (horas × días), redondeado hacia arriba. '
                        'Son supuestos de operación: se cambian en la pantalla o en configs/reto3.yaml sin tocar el modelo.', 'nota'))
    story.append(_lectura([
        f'Con los supuestos actuales hacen falta {entero(d["asesores"])} asesores para {entero(total)} desembolsos.'
        + (f' El escenario de estrés pide {entero(estres["asesores"])} ({signo(estres["asesores"] - d["asesores"])}).' if estres else ''),
        f'Entre el escenario prudente y el optimista la diferencia es de {entero(alto["asesores"] - bajo["asesores"])} asesores: '
        'conviene tenerlos identificados como refuerzo.',
    ]))

    # ---- 4. por lote
    story += _h1('4. Resultado por lote')
    filas = [[l['lote'], entero(l['clientes']), entero(l['total']), f'±{entero(l["incertidumbre"])}', pct(l['tasa_lote']),
              pct(l['total'] / total, 1)] for l in lotes['lotes']]
    filas.append(['Total', entero(sum(l['clientes'] for l in lotes['lotes'])), entero(total), f'±{entero(lotes["incertidumbre_total"])}',
                  pct(t), '100,0 %'])
    story.append(_tabla(['Lote', 'Clientes', 'Desembolsos', '± Azar', 'Tasa', 'Participación'], filas, [2, 2.6, 2.8, 2.2, 2.2, 2.6],
                        num={1, 2, 3, 4, 5}, total=True))
    story.append(_imagen(_grafico_lotes(lotes['lotes']), 16, 'Desembolsos por lote con su margen por azar (barra fina); la línea punteada es el promedio.'))
    mayor = max(lotes['lotes'], key=lambda l: l['total']); menor = min(lotes['lotes'], key=lambda l: l['total'])
    story.append(_lectura([
        f'Los lotes van de {entero(menor["total"])} ({menor["lote"]}) a {entero(mayor["total"])} ({mayor["lote"]}): una diferencia de '
        f'{entero(mayor["total"] - menor["total"])}, del orden del margen por azar de un lote (±{entero(inc_lote)}).',
        'Los lotes están armados al azar, así que todos rondan el mismo valor: repartir la fuerza de ventas en partes iguales es razonable.',
    ]))

    # ---- 5. segmentos
    story += _h1('5. Segmentos')
    tg = d['segmentos']['tasa_general']
    story.append(_p(f'Tasa esperada de cada grupo de clientes frente a la tasa total ({pct(tg)}). Es la media de las probabilidades del grupo.'))
    extremos = []
    for sgm in d['segmentos']['segmentos']:
        if sgm['clave'] == 'decil':
            continue
        filas = [[g['grupo'], entero(g['clientes']), pct(g['pct_clientes'], 1), pct(g['tasa'], 1), pts(g['tasa'] - tg, 1)] for g in sgm['grupos']]
        grandes = [g for g in sgm['grupos'] if g['clientes'] >= 200]
        if grandes:
            extremos.append((sgm['titulo'], max(grandes, key=lambda g: g['tasa']), min(grandes, key=lambda g: g['tasa'])))
        story += _bloque(sgm['titulo'], _tabla(['Grupo', 'Clientes', '% de clientes', 'Tasa esperada', 'Frente al total'], filas,
                                               [5, 2.4, 2.4, 2.6, 2.8], num={1, 2, 3, 4}))
    alto_seg = max(extremos, key=lambda x: x[1]['tasa']) if extremos else None
    bajo_seg = min(extremos, key=lambda x: x[2]['tasa']) if extremos else None
    story.append(_lectura([
        f'El grupo más propenso es «{alto_seg[1]["grupo"]}» ({alto_seg[0].lower()}): {pct(alto_seg[1]["tasa"], 1)}, '
        f'{pts(alto_seg[1]["tasa"] - tg, 1)} sobre el total.' if alto_seg else 'Sin segmentos con suficientes clientes.',
        f'El menos propenso es «{bajo_seg[2]["grupo"]}» ({bajo_seg[0].lower()}): {pct(bajo_seg[2]["tasa"], 1)}. '
        'Sirve para orientar campañas, no para excluir clientes: el modelo ya los ordena uno por uno.' if bajo_seg else '',
    ]))

    # ---- 6. a quién llamar
    story += _h1('6. A quién llamar')
    story.append(_p(f'Si el equipo llama en orden de probabilidad, alcanza mucho más que llamando al azar. Para cubrir la mitad de los '
                    f'desembolsos esperados hacen falta <b>{entero(cob["contactos_50"])}</b> contactos; para el 80 %, '
                    f'<b>{entero(cob["contactos_80"])}</b> (de {entero(cob["clientes"])} clientes).'))
    story.append(_imagen(_grafico_cobertura(cob, [(0.2, f'20 % de los clientes → {pct(cob["pct_cubierto"], 0)}'),
                                                  (cob['contactos_50'] / cob['clientes'], '50 % de los desembolsos'),
                                                  (cob['contactos_80'] / cob['clientes'], '80 % de los desembolsos')]), 14.5,
                         'Curva de cobertura: qué parte de los desembolsos esperados se alcanza según cuántos clientes se llaman.'))
    story += _h2_suelto('Los 50 clientes más propensos')
    top = d['top']
    cid, clo = d['columnas']['id'], d['columnas']['lote']
    filas = [[entero(r['ranking']), str(r[cid]), str(r[clo]), pct(r['probabilidad'], 1), str(int(r['decil'])),
              _x(' · '.join(m for m in (r['motivo_1'], r['motivo_2'], r['motivo_3']) if m))] for _, r in top.iterrows()]
    story.append(_tabla(['#', 'Cliente', 'Lote', 'Prob.', 'Decil', 'Lo que más sube su probabilidad'], filas, [1.1, 2.4, 1.3, 1.5, 1.3, 9.4],
                        num={0, 3, 4}, parrafos={5}, peq=True, juntas=False))
    story.append(_lectura([
        f'El 20 % más propenso ({entero(cob["contactos"])} clientes) concentra el {pct(cob["pct_cubierto"], 0)} de los desembolsos: '
        'empezar por ahí rinde más que cualquier reparto parejo.',
        'Los motivos explican por qué cada cliente está arriba (uso de tarjetas, deuda en el sistema, ingreso): sirven para preparar la llamada.',
    ]))

    # ---- 7. validación
    story += _h1('7. Validación')
    v = d['validacion']
    bm, br, k = v.get('backtest_modelo') or [], v.get('backtest_regla') or [], v.get('kaggle') or []
    if bm:
        story += _h2('A · ¿Sabe el modelo quién? (cada mes, con un modelo que no lo vio)')
        story.append(_tabla(['Mes de corte', 'Tasa real', 'AUC', 'Error por lote: modelo', 'Misma prob. a todos', 'Contar si > 0,5', 'Piso por azar'],
                            [[b['mes_corte'], pct(b['tasa_real']), dec(b['auc'], 3), dec(b['MAE_modelo'], 1), dec(b['MAE_uniforme'], 1),
                              entero(b['MAE_corte_0_5']), dec(b['piso_azar'], 1)] for b in bm], [2.6, 2, 1.6, 2.6, 2.6, 2.2, 2.2], num={1, 2, 3, 4, 5, 6}))
    if br:
        story += _h2('B · ¿Acierta la regla de nivel con meses anteriores?')
        filas = [[b['mes_corte'], b['base'], 'regla completa' if b['regla'] == 'regla_completa' else 'solo último mes normal', pct(b['tasa_usada']),
                  pct(b['tasa_real']), decs(b['error_pts'], 2), dec(b['MAE_lote'], 1)] for b in br]
        story.append(_tabla(['Mes de corte', 'Mes base', 'Regla', 'Tasa usada', 'Tasa real', 'Error (pts)', 'Error por lote'], filas,
                            [2.3, 2.3, 3.8, 2, 2, 1.9, 2.1], num={3, 4, 5, 6}, alerta={i for i, b in enumerate(br) if abs(b['error_pts']) > 2}))
    if not bm and not br:
        story.append(_p('Esta corrida usó el modelo vigente: no se volvieron a correr los backtests. Para validarlo con datos nuevos, procese '
                        'una corrida en modo «Reentrenar con mis datos».'))
    if k:
        story += _h2('Resultados en Kaggle')
        story.append(_tabla(['Envío', 'Público', 'Privado'], [[nombre_escenario(x['escenario']) + (' (seleccionado)' if x.get('seleccionado') else ''),
                                                              dec(x['publico']), dec(x['privado'])] for x in k], [8, 3, 3], num={1, 2},
                            destacar={i for i, x in enumerate(k) if x.get('seleccionado')}))
    la = v.get('lotes_aleatorios') or {}
    if la:
        story += _h2('¿Los lotes están armados al azar?')
        story.append(_p(f'La dispersión de la propensión entre lotes es {dec(la["cociente"], 3)} veces la que darían lotes al azar '
                        f'({"son prácticamente al azar" if la["cociente"] < 1.5 else "hay diferencias reales entre lotes"}).'))
    story.append(_lectura([
        f'El modelo ordena bien (AUC {dec(min(aucs))}–{dec(max(aucs))}) y su error por lote queda cerca del piso que impone el azar.' if aucs else
        'La validación detallada está en la corrida que reentrenó el modelo.',
        'Lo que ninguna regla anticipa es un mes atípico como el pico: por eso se reporta como escenario de estrés y no como estimación.',
    ]))

    # ---- 8. calidad de datos
    story += _h1('8. Calidad de datos')
    cal = d['calidad']
    if not cal:
        story.append(_p('Este informe usa el modelo vigente y sus datos originales: no hubo una carga nueva que validar.'))
    else:
        story.append(_p(f'<b>{_x(cal["resumen"])}</b> {cal["errores"]} errores y {cal["advertencias"]} advertencias.'))
        if cal['hallazgos']:
            filas = [[{'error': 'Error', 'advertencia': 'Advertencia', 'info': 'Dato'}[h['nivel']], h['archivo'].replace('_', ' '), h['mensaje']]
                     for h in cal['hallazgos']]
            story.append(_tabla(['Nivel', 'Archivo', 'Mensaje'], filas, [2.2, 2.6, 12], alerta={i for i, h in enumerate(cal['hallazgos']) if h['nivel'] == 'error'},
                                destacar={i for i, h in enumerate(cal['hallazgos']) if h['nivel'] == 'advertencia'}))
        filas = []
        for rol, a in cal.get('archivos', {}).items():
            vac = ', '.join(f'{x["variable"]} {pct(x["pct"], 0)}' for x in a.get('vacios', [])[:3]) or 'ninguna'
            filas.append([rol.replace('_', ' '), a['nombre'], entero(a['filas']), str(a['columnas']), a['formato'].upper(), vac])
        if filas:
            story += _h2('Archivos recibidos')
            story.append(_tabla(['Archivo', 'Nombre', 'Filas', 'Columnas', 'Formato', 'Variables con más vacíos'], filas, [2.4, 3.6, 2, 1.8, 1.6, 5.6], num={2, 3}))
    story.append(_lectura([
        'Los errores bloquean el proceso; las advertencias se pueden aceptar. Ninguna corrida se procesa si la validación encuentra errores.'
        if cal else 'Para una carga nueva, la sección muestra errores, advertencias, filas y vacíos por archivo.',
        'Las categorías que el modelo nunca vio se tratan como dato faltante: no rompen la predicción, pero conviene revisarlas.',
    ]))

    # ---- anexo técnico
    story += _h1('Anexo técnico')
    m, par = d['manifiesto'], d['parametros']
    est = d['estado'] or {}
    filas = [['Versión de la solución', m.get('version_solucion') or __version__], ['Modelo entrenado el', fecha_iso(m.get('creado'))],
             ['Huella de la configuración', d['huella_config'] or ''], ['Corrida', d['corrida']], ['Escenario o tasa', d['vista_texto']],
             ['Generado', d['generado'].strftime('%d/%m/%Y %H:%M')]]
    if m.get('datos_entrenamiento'):
        de = m['datos_entrenamiento']
        filas.append(['Datos de entrenamiento', f'{de.get("archivo")} · {entero(de.get("filas", 0))} filas · huella {de.get("huella")}'])
    for rol, h in (est.get('huellas') or {}).items():
        filas.append([f'Huella de {rol.replace("_", " ")}', f'{h} · {entero((est.get("filas") or {}).get(rol, 0))} filas'])
    story.append(_tabla(['Dato', 'Valor'], filas, [5, 12]))
    story += _h2('Parámetros de LightGBM')
    filas = [[k, valor_param(v)] for k, v in (par.get('parametros') or {}).items()] + [['rondas', str(par.get('rondas'))],
                                                                               ['semillas', ', '.join(map(str, par.get('semillas') or []))]]
    story.append(_tabla(['Parámetro', 'Valor'], filas, [6, 11]))
    story += _h2('Glosario')
    story.append(_tabla(['Término', 'Significado'], [[a, b] for a, b in GLOSARIO], [4, 13]))

    buf = io.BytesIO()
    doc = _documento(buf, f'Tamaño de la oportunidad · {mes}', f'Informe general · {d["vista_texto"]}', pie)
    doc.multiBuild(story, canvasmaker=_lienzo())
    return buf.getvalue()


def sv_oficial(d: dict) -> str | None:
    return next((e['clave'] for e in d['escenarios'] if e.get('oficial')), None)


def nombre_general(d: dict) -> str:
    return f'informe_{d["vista"]}_{d["corrida"].replace(" ", "_")}.pdf'


# ================================================================ PDF de un lote
def pdf_lote(sv: 'Servicio', lote: str, escenario: str | None = None, tasa: float | None = None, corrida: str | None = None,
             supuestos: ConfigPersonal | None = None, filas_cola: int | None = None) -> tuple[bytes, str, dict]:
    """PDF del lote. La cola de llamadas va completa (una línea por cliente); con `filas_cola` solo las primeras."""
    from reportlab.platypus import Spacer
    supuestos = supuestos or sv.cfg.personal
    d = reunir_lote(sv, sv.exigir_lote(lote), escenario, tasa, corrida)
    r, cob = d['resumen'], d['cobertura']
    mes = _titulo_mes(d['corte'])
    fecha = datetime.now().astimezone().strftime('%d/%m/%Y %H:%M')
    pie = f'Corrida {corrida or "modelo vigente"} · {fecha}'
    asesores = supuestos.asesores(r['total'])
    dif = r['tasa_lote'] - r['tasa_total']

    story = _portada(f'Lote {lote}<br/><font color="{PETROLEO}">{mes}</font>', 'Informe para el supervisor del lote: cuántos desembolsarán, a quién llamar primero y con '
                     'cuánta gente', entero(r['total']), f'clientes del lote {lote} · {pct(r["tasa_lote"])}',
                     [('Corrida', corrida or 'modelo vigente'), ('Fecha', fecha), ('Escenario o tasa', d['vista_texto']),
                      ('Clientes del lote', entero(r['clientes'])), ('Total de todos los lotes', entero(r['total_corrida']))])

    # ---- 1. resumen frente al total
    story += _h1(f'1. El lote {lote} frente al total')
    story.append(_kpis([
        ('Desembolsos estimados', entero(r['total']), f'{dec(r["esperado"], 1)} sin redondear', PETROLEO),
        ('Margen por azar', f'±{entero(r["incertidumbre"])}', 'del lote'),
        ('Tasa del lote', pct(r['tasa_lote']), f'todos los lotes: {pct(r["tasa_total"])}', PETROLEO if dif >= 0 else CORAL),
        ('Posición', f'{_ordinal(r["posicion"])} de {r["n_lotes"]}', 'de mayor a menor tasa'),
        ('Frente al promedio', signo(round(r['esperado'] - r['promedio_esperado'])), f'promedio {entero(r["promedio_esperado"])} por lote'),
        ('Asesores necesarios', entero(asesores), f'{dec(supuestos.minutos, 0)} min por caso, {supuestos.dias} días'),
    ]))
    story.append(Spacer(1, 6))
    story += [_p_vineta(_x(x)) for x in resumen_lote(d)]
    story.append(_imagen(_grafico_lotes(d['lotes'], lote, 'tasa_lote'), 15.5, f'Tasa esperada de cada lote; en caléndula, el lote {lote}.'))
    story.append(_lectura([
        f'El lote {lote} está {dec(abs(dif) * 100, 2)} pts {"por encima" if dif > 0 else "por debajo"} de la tasa de todos los lotes: '
        f'{"una diferencia chica, dentro de lo que mueve el azar" if abs(r["esperado"] - r["promedio_esperado"]) <= r["incertidumbre"] else "una diferencia mayor que el azar"}.',
        f'Planifique para {entero(r["total"])} desembolsos (±{entero(r["incertidumbre"])}) con unos {entero(asesores)} asesores.',
    ]))

    # ---- 2. escenarios del lote
    story += _h1('2. Escenarios del lote')
    filas, destacar, alerta = [], set(), set()
    for i, e in enumerate(d['escenarios']):
        filas.append([e['nombre'] + (' (oficial)' if e['oficial'] else ''), pct(e['tasa']), entero(e['total_lote']), f'±{entero(e["inc_lote"])}',
                      entero(supuestos.asesores(e['total_lote'])), signo(e['total_lote'] - r['total'])])
        if d['escenario'] and e['escenario'] == d['escenario']:
            destacar.add(i)
        elif sv.cfg.escenarios[e['escenario']].tasa == 'pico_historico':
            alerta.add(i)
    story.append(_tabla(['Escenario', 'Tasa', f'Desembolsos {lote}', '± Azar', 'Asesores', 'Frente al informe'], filas, [4.6, 2, 2.8, 1.8, 2, 2.8],
                        num={1, 2, 3, 4, 5}, destacar=destacar, alerta=alerta))
    pico = next((e for e in d['escenarios'] if sv.cfg.escenarios[e['escenario']].tasa == 'pico_historico'), None)
    story.append(_lectura([
        f'Si el mes repite el pico ({pct(pico["tasa"])}), el lote tendría {entero(pico["total_lote"])} desembolsos '
        f'({signo(pico["total_lote"] - r["total"])}) y pediría {entero(supuestos.asesores(pico["total_lote"]))} asesores.' if pico else
        'No hay escenario de estrés: el historial no tuvo un mes atípico.',
        'Los escenarios mueven el total del lote, no el orden de los clientes: la cola de llamadas es la misma en todos.',
    ]))

    # ---- 3. capacidad y cobertura
    story += _h1('3. Capacidad y cobertura')
    story.append(_p(f'Llamando a los clientes del lote en orden de probabilidad, <b>{entero(cob["contactos_50"])}</b> contactos cubren la mitad '
                    f'de sus desembolsos esperados y <b>{entero(cob["contactos_80"])}</b> el 80 % (de {entero(cob["clientes"])} clientes). '
                    f'Supuestos de personal: {_supuestos_texto(supuestos)}.'))
    story.append(_imagen(_grafico_cobertura(cob, [(cob['contactos_50'] / cob['clientes'], '50 % de los desembolsos'),
                                                  (cob['contactos_80'] / cob['clientes'], '80 % de los desembolsos')]), 14.5,
                         f'Curva de cobertura del lote {lote} frente a llamar al azar.'))
    story.append(_lectura([
        f'Con {entero(cob["contactos_80"])} contactos ({pct(cob["contactos_80"] / cob["clientes"], 0)} del lote) se alcanza el 80 %: '
        'el resto de la lista aporta poco por llamada.',
        'Si el equipo no llega a cubrir la lista, conviene cortar por el final de la cola, nunca saltarse el principio.',
    ]))

    # ---- 4. perfil del lote
    story += _h1('4. Perfil del lote')
    story.append(_p('Tasa esperada de cada grupo dentro del lote, comparada con el mismo grupo en todos los lotes.'))
    for sgm in d['perfil']['segmentos']:
        filas = [[g['grupo'], entero(g['clientes']), pct(g['pct_clientes'], 1), pct(g['tasa'], 1), pct(g['tasa_total'], 1),
                  pts(g['tasa'] - g['tasa_total'], 1)] for g in sgm['grupos']]
        story += _bloque(sgm['titulo'], _tabla(['Grupo', 'Clientes del lote', '% del lote', 'Tasa en el lote', 'Tasa en todos', 'Diferencia'],
                                               filas, [4.4, 2.4, 2, 2.4, 2.4, 2.2], num={1, 2, 3, 4, 5}))
    story += _bloque(f'Qué explica la prioridad (los {d["n_top"]} primeros)',
                     _tabla(['Motivo', 'Clientes del top', '%', 'Como motivo principal'],
                            [[m['etiqueta'], entero(m['clientes']), pct(m['pct'], 0), entero(m['primero'])] for m in d['motivos_top'][:10]],
                            [8, 3, 2, 3.5], num={1, 2, 3}))
    story.append(_lectura([
        'El perfil sirve para preparar el discurso de la llamada; la prioridad ya la decide el modelo cliente por cliente.',
        f'El motivo más frecuente entre los primeros es «{d["motivos_top"][0]["etiqueta"]}».' if d['motivos_top'] else '',
    ]))

    # ---- 5. cola de llamadas completa (sin salto forzado: el título pide su espacio)
    completa = filas_cola is None or filas_cola >= len(d['cola'])
    story += _h1('5. Cola de llamadas completa' if completa else f'5. Cola de llamadas: los primeros {entero(filas_cola)}')
    c = d['cola'] if completa else d['cola'].head(filas_cola)
    cid = d['columnas']['id']
    story.append(_p(f'{"Los" if completa else "Los primeros"} {entero(len(c))} clientes del lote{"" if completa else f" (de {entero(len(d["cola"]))})"}, '
                    f'de mayor a menor probabilidad ({_x(d["vista_texto"])}). El decil es frente a todos los clientes (1 = el 10 % más propenso). '
                    'La lista completa también está en el Excel y el CSV del lote.', 'nota'))
    filas = [[entero(x.ranking_lote), str(getattr(x, cid)), pct(x.probabilidad, 1), str(int(x.decil)),
              _x(' · '.join(motivo_corto(m) for m in (x.motivo_1, x.motivo_2, x.motivo_3) if m))] for x in c.itertuples(index=False)]
    for i in range(0, len(filas), 80):                          # bloques: tablas grandes se cortan más rápido y con el encabezado repetido
        story.append(_tabla(['#', 'Cliente', 'Prob.', 'Decil', 'Lo que más sube su probabilidad'], filas[i:i + 80], [1.0, 2.1, 1.3, 1.3, 11.3],
                            num={0, 2, 3}, parrafos={4}, peq=True, juntas=False, compacta=True))

    # ---- anexo
    story += _h1('Anexo')
    a = d['anexo']
    story.append(_tabla(['Dato', 'Valor'], [['Lote', lote], ['Corrida', corrida or 'modelo vigente'], ['Escenario o tasa', d['vista_texto']],
                                            ['Versión de la solución', a['version']], ['Modelo entrenado el', fecha_iso(a['modelo_creado'])],
                                            ['Huella de la configuración', a['huella_config'] or ''], ['Supuestos de personal', _supuestos_texto(supuestos)],
                                            ['Generado', fecha]], [5, 12]))
    story += _h2('Glosario')
    story.append(_tabla(['Término', 'Significado'], [[x, y] for x, y in GLOSARIO if x in ('Margen por azar', 'Escenario', 'Decil', 'Motivo', 'Tasa del mes')],
                        [4, 13]))

    buf = io.BytesIO()
    doc = _documento(buf, f'Lote {lote} · {mes}', f'Informe del lote {lote} · {d["vista_texto"]}', pie)
    doc.build(story, canvasmaker=_lienzo())
    nombre = f'informe_{lote}_{d["vista"]}_{corrida or "vigente"}.pdf'
    return buf.getvalue(), nombre, d


def zip_lotes_pdf(sv: 'Servicio', escenario: str | None = None, tasa: float | None = None, corrida: str | None = None,
                  supuestos: ConfigPersonal | None = None) -> tuple[bytes, str]:
    buf, vista = io.BytesIO(), None
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for lote in sv.lotes_ids():
            contenido, nombre, d = pdf_lote(sv, lote, escenario, tasa, corrida, supuestos)
            vista = d['vista']
            z.writestr(nombre, contenido)
    return buf.getvalue(), f'informes_lotes_pdf_{vista}_{corrida or "vigente"}.zip'
