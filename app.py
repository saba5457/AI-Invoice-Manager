from flask import Flask, render_template, request, jsonify, send_file
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_RIGHT, TA_CENTER, TA_LEFT
import io, datetime, os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv("../LangChain/.env")
llm = ChatGroq(api_key=os.getenv("GROQ_API_KEY"), model="llama-3.1-8b-instant", temperature=0.7)
suggest_prompt = ChatPromptTemplate.from_messages([
    ("system", "You are a professional business consultant. Give short, practical suggestions."),
    ("human", "{query}")
])
suggest_chain = suggest_prompt | llm | StrOutputParser()

app = Flask(__name__)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/generate-invoice", methods=["POST"])
def generate_invoice():
    data = request.json
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(buffer, pagesize=A4,
        rightMargin=18*mm, leftMargin=18*mm,
        topMargin=12*mm, bottomMargin=18*mm)

    PURPLE     = colors.HexColor('#4F46E5')
    PURPLE_DARK= colors.HexColor('#3730A3')
    LIGHT_BG   = colors.HexColor('#F8F9FF')
    BORDER     = colors.HexColor('#E2E8F0')
    DARK       = colors.HexColor('#1E293B')
    GRAY       = colors.HexColor('#64748B')
    LIGHT_GRAY = colors.HexColor('#94A3B8')
    WHITE      = colors.white
    ROW_ALT    = colors.HexColor('#F0F4FF')

    def st(name, size=10, bold=False, color=None, align=TA_LEFT, leading=14):
        return ParagraphStyle(name,
            fontName='Helvetica-Bold' if bold else 'Helvetica',
            fontSize=size,
            textColor=color or DARK,
            alignment=align,
            leading=leading,
            spaceAfter=0)

    elements = []
    W = 174*mm  # usable width

    # ── TOP HEADER BAR ─────────────────────────────
    biz = data.get('business_name', 'My Business')
    inv_no  = data.get('invoice_no', f"INV-{datetime.datetime.now().strftime('%Y%m%d')}")
    date_str= data.get('date', datetime.date.today().strftime('%Y-%m-%d'))
    due_str = data.get('due_date', '')

    header = Table([[
        Paragraph(f'<font size=22><b>{biz}</b></font>', st('h1', color=WHITE)),
        Table([[
            Paragraph('INVOICE', st('inv', size=13, bold=True, color=WHITE, align=TA_RIGHT)),
        ],[
            Paragraph(f'<font size=9>#{inv_no}</font>', st('ino', size=9, color=colors.HexColor('#C7D2FE'), align=TA_RIGHT)),
        ]], colWidths=[60*mm])
    ]], colWidths=[110*mm, 60*mm])
    header.setStyle(TableStyle([
        ('BACKGROUND', (0,0),(-1,-1), PURPLE),
        ('PADDING',    (0,0),(-1,-1), 16),
        ('VALIGN',     (0,0),(-1,-1), 'MIDDLE'),
        ('ROUNDEDCORNERS', [6,6,0,0]),
    ]))
    elements.append(header)

    # ── META ROW: Bill To + Invoice Details ────────
    meta_left = Table([
        [Paragraph('BILL TO', st('bl', size=7, color=LIGHT_GRAY))],
        [Paragraph(f'<b>{data.get("client_name","Client")}</b>', st('cn', size=13, bold=True))],
        [Paragraph(data.get('client_email',''), st('ce', size=9, color=GRAY))],
        [Paragraph(data.get('client_address','').replace('\n','<br/>'), st('ca', size=9, color=GRAY, leading=13))],
    ], colWidths=[85*mm])
    meta_left.setStyle(TableStyle([
        ('PADDING', (0,0),(-1,-1), 3),
        ('TOPPADDING', (0,0),(-1,-1), 4),
    ]))

    meta_right = Table([
        [Paragraph('Invoice Date', st('id_l', size=9, color=LIGHT_GRAY, align=TA_RIGHT)),
         Paragraph(date_str, st('id_v', size=9, bold=True, align=TA_RIGHT))],
        [Paragraph('Due Date', st('dd_l', size=9, color=LIGHT_GRAY, align=TA_RIGHT)),
         Paragraph(due_str or '—', st('dd_v', size=9, bold=True, align=TA_RIGHT))],
        [Paragraph('Status', st('st_l', size=9, color=LIGHT_GRAY, align=TA_RIGHT)),
         Paragraph('<font color="#16A34A"><b>UNPAID</b></font>', st('st_v', size=9, align=TA_RIGHT))],
    ], colWidths=[28*mm, 52*mm])
    meta_right.setStyle(TableStyle([
        ('PADDING',  (0,0),(-1,-1), 4),
        ('LINEBELOW',(0,0),(-1,-2), 0.5, BORDER),
    ]))

    meta = Table([[meta_left, meta_right]], colWidths=[90*mm, 84*mm])
    meta.setStyle(TableStyle([
        ('BACKGROUND', (0,0),(-1,-1), LIGHT_BG),
        ('PADDING',    (0,0),(-1,-1), 14),
        ('VALIGN',     (0,0),(-1,-1), 'TOP'),
        ('BOX',        (0,0),(-1,-1), 1, BORDER),
    ]))
    elements.append(meta)
    elements.append(Spacer(1, 6*mm))

    # ── ITEMS TABLE ────────────────────────────────
    items = data.get('items', [])
    thead = [
        Paragraph('DESCRIPTION', st('th1', size=8, bold=True, color=WHITE)),
        Paragraph('QTY',         st('th2', size=8, bold=True, color=WHITE, align=TA_CENTER)),
        Paragraph('RATE',        st('th3', size=8, bold=True, color=WHITE, align=TA_RIGHT)),
        Paragraph('AMOUNT',      st('th4', size=8, bold=True, color=WHITE, align=TA_RIGHT)),
    ]
    table_rows = [thead]
    subtotal = 0

    for i, item in enumerate(items):
        qty    = float(item.get('qty', 1))
        rate   = float(item.get('rate', 0))
        amount = qty * rate
        subtotal += amount
        bg = WHITE if i % 2 == 0 else ROW_ALT
        table_rows.append([
            Paragraph(item.get('desc',''), st(f'd{i}', size=10)),
            Paragraph(str(int(qty)),       st(f'q{i}', size=10, align=TA_CENTER)),
            Paragraph(f'Rs {rate:,.0f}',   st(f'r{i}', size=10, align=TA_RIGHT)),
            Paragraph(f'Rs {amount:,.0f}', st(f'a{i}', size=10, bold=True, align=TA_RIGHT)),
        ])

    # empty padding rows
    for _ in range(max(0, 4 - len(items))):
        table_rows.append([Paragraph('', st('e')), '', '', ''])

    col_w = [100*mm, 18*mm, 28*mm, 28*mm]
    itbl = Table(table_rows, colWidths=col_w, repeatRows=1)
    style_cmds = [
        ('BACKGROUND',  (0,0), (-1,0),  PURPLE),
        ('FONTNAME',    (0,0), (-1,0),  'Helvetica-Bold'),
        ('FONTSIZE',    (0,0), (-1,0),  8),
        ('ROWBACKGROUNDS', (0,1),(-1,-1), [WHITE, ROW_ALT]),
        ('ALIGN',       (1,0), (-1,-1), 'RIGHT'),
        ('ALIGN',       (1,0), (1,-1),  'CENTER'),
        ('TOPPADDING',  (0,0), (-1,-1), 9),
        ('BOTTOMPADDING',(0,0),(-1,-1), 9),
        ('LEFTPADDING', (0,0), (0,-1),  10),
        ('RIGHTPADDING',(-1,0),(-1,-1), 10),
        ('LINEBELOW',   (0,0), (-1,-1), 0.5, BORDER),
        ('BOX',         (0,0), (-1,-1), 1,   BORDER),
    ]
    itbl.setStyle(TableStyle(style_cmds))
    elements.append(itbl)
    elements.append(Spacer(1, 5*mm))

    # ── TOTALS ─────────────────────────────────────
    tax_pct  = float(data.get('tax', 0))
    tax_amt  = subtotal * tax_pct / 100
    discount = float(data.get('discount', 0))
    total    = subtotal + tax_amt - discount

    tax_pct  = float(data.get('tax', 0))
    tax_amt  = subtotal * tax_pct / 100
    discount = float(data.get('discount', 0))
    total    = subtotal + tax_amt - discount

    payment_info = Table([
        [Paragraph('<b>Payment Information</b>', st('pi', size=9, bold=True, color=PURPLE))],
        [Paragraph('Bank: HBL / Meezan Bank', st('pb', size=9, color=GRAY))],
        [Paragraph('Account Title: ' + biz, st('pa', size=9, color=GRAY))],
        [Paragraph('IBAN: PK00 XXXX 0000 0000 0000 00', st('pi2', size=9, color=GRAY))],
        [Paragraph(' ', st('ps', size=6))],
        [Paragraph('<b>Payment Terms</b>', st('pt', size=9, bold=True, color=PURPLE))],
        [Paragraph('Due within 30 days of invoice date.', st('ptv', size=9, color=GRAY))],
        [Paragraph('Late payments subject to 5% penalty.', st('ptv2', size=9, color=GRAY))],
    ], colWidths=[80*mm])
    payment_info.setStyle(TableStyle([
        ('BACKGROUND', (0,0),(-1,-1), LIGHT_BG),
        ('BOX',        (0,0),(-1,-1), 1, BORDER),
        ('LINEBEFORE',  (0,0),(0,-1), 3, PURPLE),
        ('PADDING',    (0,0),(-1,-1), 8),
        ('TOPPADDING', (0,0),(0,0),   12),
    ]))

    totals_inner = Table([
        [Paragraph('Subtotal',              st('tl1', size=9, color=GRAY, align=TA_RIGHT)),
         Paragraph(f'Rs {subtotal:,.0f}',   st('tv1', size=9, align=TA_RIGHT))],
        [Paragraph(f'Tax ({tax_pct:.0f}%)', st('tl2', size=9, color=GRAY, align=TA_RIGHT)),
         Paragraph(f'Rs {tax_amt:,.0f}',    st('tv2', size=9, align=TA_RIGHT))],
        [Paragraph('Discount',              st('tl3', size=9, color=GRAY, align=TA_RIGHT)),
         Paragraph(f'- Rs {discount:,.0f}', st('tv3', size=9, align=TA_RIGHT))],
    ], colWidths=[50*mm, 38*mm])
    totals_inner.setStyle(TableStyle([
        ('BACKGROUND', (0,0),(-1,-1), LIGHT_BG),
        ('PADDING',    (0,0),(-1,-1), 8),
        ('LINEBELOW',  (0,0),(-1,-2), 0.5, BORDER),
    ]))

    total_row_tbl = Table([[
        Paragraph('TOTAL DUE', st('tot', size=11, bold=True, color=WHITE, align=TA_RIGHT)),
        Paragraph(f'Rs {total:,.0f}', st('tamt', size=12, bold=True, color=WHITE, align=TA_RIGHT)),
    ]], colWidths=[50*mm, 38*mm])
    total_row_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0,0),(-1,-1), PURPLE),
        ('PADDING',    (0,0),(-1,-1), 10),
    ]))

    right_col = Table([
        [totals_inner],
        [total_row_tbl],
    ], colWidths=[88*mm])
    right_col.setStyle(TableStyle([
        ('PADDING', (0,0),(-1,-1), 0),
        ('BOX',     (0,0),(-1,-1), 1, BORDER),
    ]))

    totals_tbl = Table([[payment_info, right_col]], colWidths=[82*mm, 92*mm])
    totals_tbl.setStyle(TableStyle([
        ('VALIGN',  (0,0),(-1,-1), 'TOP'),
        ('PADDING', (0,0),(-1,-1), 0),
        ('LEFTPADDING', (1,0),(1,-1), 6),
    ]))
    elements.append(totals_tbl)
    elements.append(Spacer(1, 8*mm))

    # ── NOTES + FOOTER ─────────────────────────────
    if data.get('notes'):
        notes_tbl = Table([[
            Paragraph('<b>Notes</b>', st('nl', size=9, color=PURPLE, bold=True)),
            Paragraph(data['notes'],  st('nv', size=9, color=GRAY, leading=14)),
        ]], colWidths=[20*mm, 154*mm])
        notes_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0,0),(-1,-1), LIGHT_BG),
            ('PADDING',    (0,0),(-1,-1), 10),
            ('BOX',        (0,0),(-1,-1),  1, BORDER),
            ('LINEBEFORE', (1,0),(1,-1),   2, PURPLE),
        ]))
        elements.append(notes_tbl)
        elements.append(Spacer(1, 6*mm))

    elements.append(HRFlowable(width='100%', thickness=1, color=BORDER))
    elements.append(Spacer(1, 4*mm))
    elements.append(Paragraph(
        'Thank you for your business!',
        st('foot', size=10, bold=True, color=PURPLE, align=TA_CENTER)))
    elements.append(Spacer(1, 2*mm))
    elements.append(Paragraph(
        'For questions contact us at your business email.',
        st('foot2', size=8, color=LIGHT_GRAY, align=TA_CENTER)))

    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True,
        download_name=f"Invoice_{data['client_name'].replace(' ','_')}_{inv_no}.pdf",
        mimetype='application/pdf')

@app.route("/ai-suggest", methods=["POST"])
def ai_suggest():
    data = request.json
    result = suggest_chain.invoke({"query": data.get("query","")})
    return jsonify({"suggestion": result})

if __name__ == "__main__":
    app.run(debug=True, port=5004)