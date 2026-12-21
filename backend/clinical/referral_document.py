"""The typed case referral as a printable form, in Word and in PDF (21 Dec 2026).

One function collects what the form says (`collect`), two renderers lay it out
(`render_docx`, `render_pdf`), so the two files cannot differ. Nothing here is
stored. Every piece of text is escaped for the format it goes into, because the
referrer's name, office and the reason are typed by people.

A blank value prints a line to complete by hand, as the agency's other printed
forms do.
"""
import html
import io
import re
import zipfile
from xml.sax.saxutils import escape as xml_escape

from django.utils import timezone

from accounts.models import AgencyProfile
from scheduling.visibility import case_ref

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
BLANK_LINE = "_" * 40
# What cannot appear in XML 1.0 (and would make Word refuse the file).
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def written(day):
    """"December 21, 2026" - built by hand, never from the locale."""
    return f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


def filename(referral, ext):
    """Case number only: a file name travels in e-mail and chat."""
    return f"Case referral {case_ref(referral.child)}.{ext}"


def collect(referral):
    """The whole form as plain data.

    {"header": [lines], "title": str, "rows": [(label, value, blank_lines)],
     "entered": str, "signatures": [caption]}. `value` is "" when nothing is
    on file, and the renderer draws `blank_lines` lines to fill in by hand.
    """
    agency = AgencyProfile.load()
    child = referral.child
    header = [agency.agency_name.strip() or BLANK_LINE]
    header.append(agency.office_address.strip() or BLANK_LINE)
    header.append(agency.contact_details.strip() or BLANK_LINE)

    case_type = child.case_type
    if case_type and child.type_of_adoption:
        case_type = f"{case_type} ({child.type_of_adoption})"
    birth = written(child.birth_date) if child.birth_date else ""
    rows = [
        ("Case number", case_ref(child), 1),
        ("Name of child", child.fullname.strip(), 1),
        ("Date of Birth or Given Date of Birth", birth, 1),
        ("Case type", case_type, 1),
        ("Referral Source", child.referral_source, 1),
        ("Referred by", referral.referrer_name.strip(), 1),
        ("Role", referral.get_referrer_role_display() if referral.referrer_role else "", 1),
        ("Office or agency", referral.referrer_office.strip(), 1),
        ("Date of referral", written(referral.referred_on) if referral.referred_on else "", 1),
        ("Referral Reason", child.referral_reason.strip(), 4),
    ]
    entered_day = written(timezone.localtime(referral.created_at).date())
    by = ""
    if referral.uploaded_by_id:
        from accounts.display import entered_name
        by = entered_name(referral.uploaded_by).strip()
    entered = f"Entered by {by} on {entered_day}" if by else f"Entered on {entered_day}"
    return {"header": header, "title": "Case Referral", "rows": rows,
            "entered": entered,
            "signatures": ["Referred by (signature over printed name)",
                           "Social worker (signature over printed name)"]}


# ---------------------------------------------------------------- Word

_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"')


def _t(text):
    return xml_escape(_XML_BAD.sub("", text))


def _p(text="", bold=False, size=None, center=False, after=80):
    ppr = f'<w:spacing w:after="{after}"/>'
    if center:
        ppr += '<w:jc w:val="center"/>'
    rpr = ("<w:b/>" if bold else "") + (f'<w:sz w:val="{size}"/>' if size else "")
    rpr = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
    runs = ""
    if text:
        runs = f'<w:r>{rpr}<w:t xml:space="preserve">{_t(text)}</w:t></w:r>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"


def _label_value(label, value):
    lab = f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{_t(label)}: </w:t></w:r>'
    val = f'<w:r><w:t xml:space="preserve">{_t(value)}</w:t></w:r>'
    return f'<w:p><w:pPr><w:spacing w:after="80"/></w:pPr>{lab}{val}</w:p>'


def render_docx(referral):
    form = collect(referral)
    body = []
    for i, line in enumerate(form["header"]):
        body.append(_p(line, bold=(i == 0), size=26 if i == 0 else None, center=True, after=40))
    body.append(_p(form["title"], bold=True, size=36, center=True, after=240))
    for label, value, lines in form["rows"]:
        if lines > 1:
            body.append(_p(label + ":", bold=True, after=40))
            parts = [p.strip() for p in value.splitlines() if p.strip()] if value else []
            for part in parts or [BLANK_LINE] * lines:
                body.append(_p(part))
        else:
            body.append(_label_value(label, value or BLANK_LINE))
    body.append(_p(form["entered"], after=480))
    for caption in form["signatures"]:
        body.append(_p("_" * 45, after=0))
        body.append(_p(caption, after=360))
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" '
            'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:document {_NS}><w:body>{"".join(body)}{sect}</w:body></w:document>')
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>')
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)
    return out.getvalue()


# ----------------------------------------------------------------- PDF

def _h(text):
    # insert_htmlbox decodes entities a second time, so the ampersands of the
    # first escape are escaped again; typed text that looks like an entity
    # ("&amp;") then prints as typed.
    escaped = html.escape(_XML_BAD.sub("", text)).replace("&", "&amp;")
    return escaped.replace("\n", "<br>")


def render_pdf(referral):
    import fitz
    form = collect(referral)
    parts = []
    for i, line in enumerate(form["header"]):
        style = "font-size:14pt;font-weight:bold;" if i == 0 else "font-size:10pt;"
        parts.append(f'<p style="text-align:center;margin:0 0 2pt 0;{style}">{_h(line)}</p>')
    parts.append(f'<h1 style="text-align:center;font-size:20pt;margin:14pt 0 12pt 0;">{_h(form["title"])}</h1>')
    for label, value, lines in form["rows"]:
        if lines > 1:
            shown = _h(value) if value else "<br>".join([BLANK_LINE] * lines)
            parts.append(f'<p style="margin:0 0 6pt 0;"><b>{_h(label)}:</b><br>{shown}</p>')
        else:
            parts.append(f'<p style="margin:0 0 6pt 0;"><b>{_h(label)}:</b> {_h(value or BLANK_LINE)}</p>')
    parts.append(f'<p style="margin:12pt 0 0 0;">{_h(form["entered"])}</p>')
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    margin = 57
    rect = fitz.Rect(margin, margin, 595 - margin, 842 - 190)
    css = "body{font-family:sans-serif;font-size:11pt;}"
    page.insert_htmlbox(rect, "".join(parts), css=css, scale_low=0.5)
    # Signature lines sit at the foot of the page.
    y = 842 - 110
    for x0, caption in ((margin, form["signatures"][0]), (320, form["signatures"][1])):
        page.draw_line((x0, y), (x0 + 215, y), width=0.8)
        page.insert_textbox(fitz.Rect(x0, y + 3, x0 + 215, y + 40), caption,
                            fontsize=8.5, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data
