"""Table extraction helpers: pdfplumber tables plus 'orphan' rows that fall just below a table's ruled box."""
import pdfplumber

def lines_of(words):
    lines = {}
    for w in words:
        lines.setdefault(round(w['top']), []).append(w)
    return [sorted(v, key=lambda w: w['x0']) for k, v in sorted(lines.items())]

def table_with_orphans(page, t, words, max_gap=9.5):
    rows = [[(c or '').strip() if c is not None else None for c in r] for r in t.extract()]
    x0, top, x1, bottom = t.bbox
    # column boundaries from the widest row of cells
    cols = None
    for r in t.rows:
        cs = [c for c in r.cells]
        if all(c is not None for c in cs):
            cols = [(c[0], c[2]) for c in cs]; break
    if cols is None:
        cols = [(c[0], c[2]) for c in t.rows[-1].cells if c is not None]
    orphan = []
    y = bottom
    while True:
        band = [w for w in words if y - 1 <= w['top'] <= y + max_gap and w['x0'] >= x0 - 2 and w['x1'] <= x1 + 2 and w.get('size', 6) < 7.5]
        if not band: break
        ls = lines_of(band)
        first = ls[0]
        row = [''] * len(cols)
        for w in first:
            cx = (w['x0'] + w['x1']) / 2
            for i, (a, b) in enumerate(cols):
                if a - 1 <= cx <= b + 1:
                    row[i] = (row[i] + ' ' + w['text']).strip(); break
        orphan.append(row)
        y = max(w['bottom'] for w in first) + 0.5
        if len(orphan) > 3: break
    return rows, orphan, t.bbox

def page_tables(pdf, pn):
    p = pdf.pages[pn - 1]
    words = p.extract_words(keep_blank_chars=False, x_tolerance=1.5, extra_attrs=['fontname', 'size'])
    out = []
    for t in p.find_tables():
        rows, orphan, bbox = table_with_orphans(p, t, words)
        x0, top, x1, bottom = bbox
        above = [w for w in words if top - 45 < w['bottom'] <= top + 1 and w['x0'] < x1 and w['x1'] > x0 - 5]
        out.append({"page": pn, "bbox": [round(v, 1) for v in bbox], "rows": rows, "orphans": orphan,
                    "above": [{"text": ' '.join(w['text'] for w in l), "font": l[0]['fontname'], "size": round(l[0]['size'], 1)} for l in lines_of(above)]})
    return out
