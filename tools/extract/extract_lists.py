"""Extract the list sections of the SEQTRAK Data List (OS V2.00) into JSON tables.

Usage: python3 -I extract_lists.py <SEQTRAK_data_list_En_D0.pdf> <out_dir>

Produces tables/*.json. Every table records the PDF page(s) it came from so a
human can check any value against the official document.
"""
import json, os, re, sys
import pdfplumber
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdftables import page_tables

CHECK = ''  # the check-mark glyph used in the PDF

def clean(s):
    return re.sub(r'\s+', ' ', (s or '').replace('\n', ' ')).strip()

def write(out, name, obj):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write('\n')

def tables(pdf, a, b):
    for pn in range(a, b + 1):
        for t in pdf.pages[pn - 1].extract_tables():
            yield pn, t

def numbered_rows(pdf, a, b, ncols):
    """Rows whose first cell is an integer; returns (page, cells)."""
    for pn, t in tables(pdf, a, b):
        for r in t:
            r = [clean(c) for c in r]
            if r and r[0].isdigit():
                yield pn, r[:ncols]

def sound_list(pdf):
    sections = [("drum", 4, 13), ("synth", 14, 26), ("dx", 27, 28), ("sampler", 29, 33)]
    out = {}
    for key, a, b in sections:
        rows = sorted({(int(r[0]), r[1], r[2], pn) for pn, r in numbered_rows(pdf, a, b, 3)})
        out[key] = [{"no": n, "name": nm, "category": cat, "page": pn} for n, nm, cat, pn in rows]
    # category table, page 3
    cats = {"drum": [], "synth": [], "dx": [], "sampler": []}
    for pn, t in tables(pdf, 3, 3):
        for r in t:
            r = [clean(c) for c in r if c is not None]
            if r and r[0].isdigit() and len(r) >= 5:
                for k, v in zip(["drum", "synth", "dx", "sampler"], r[1:5]):
                    cats[k].append({"no": int(r[0]), "name": v})
    return out, cats

def wave_list(pdf):
    rows = sorted({(int(r[0]), r[1], r[2], r[3], pn) for pn, r in numbered_rows(pdf, 34, 58, 4)})
    return [{"no": n, "name": nm, "main_category": a, "sub_category": b, "page": pn} for n, nm, a, b, pn in rows]

def arp_presets(pdf):
    out = []
    for pn, t in tables(pdf, 59, 59):
        for r in t:
            r = [clean(c) for c in r if c is not None]
            if r and r[0].isdigit():
                out.append({"no": int(r[0]), "name": r[1], "type": r[2], "key_mode": r[3], "octave": r[4], "page": pn})
    return out

def effect_types(pdf):
    slots = ["chain", "single", "send", "master1", "master2", "master3", "master4"]
    out, cat = [], None
    for pn, t in tables(pdf, 61, 63):
        for r in t:
            if r is None or len(r) < 12: continue
            if r[2] is None or not re.fullmatch(r'[0-9A-F]{2}', (r[2] or '').strip()): continue
            if r[0]: cat = clean(r[0])
            name = clean(r[1])
            assign = {s: (CHECK in (r[5 + i] or '')) for i, s in enumerate(slots)}
            side_chain = assign.pop("chain")
            out.append({"category": cat, "name": name, "msb": int(r[2], 16), "lsb": int(r[3], 16),
                        "description": clean(r[4]), "side_chain": side_chain, "assignable": assign, "page": pn})
    return out

def lfo_destinations(pdf):
    out, group = [], None
    for pn, t in tables(pdf, 155, 156):
        for r in t:
            r0 = clean(r[0])
            if r0 and not r0.isdigit() and r[1] is None:
                group = r0; continue
            if r0.isdigit():
                out.append({"no": int(r0), "name": clean(r[3]), "group": group,
                            "awm_part": CHECK in (r[4] or ''), "dx_part": CHECK in (r[5] or ''), "page": pn})
    return out

def freq_table(pdf, a, b, label):
    rows = []
    for pn, t in tables(pdf, a, b):
        for r in t:
            r = [clean(c) for c in r]
            for i in range(0, len(r) - 3, 4):
                if r[i].isdigit() and re.fullmatch(r'[0-9A-F]{2}', r[i + 1]):
                    rows.append((int(r[i]), int(r[i + 1], 16), int(r[i + 2], 16), r[i + 3], pn))
    rows = sorted(set(rows))
    def hz(s):
        s = s.replace(',', '')
        return round(float(s[:-1]) * 1000, 3) if s.endswith('k') else float(s)
    return {"id": label, "entries": [{"raw": n, "msb": m, "lsb": l, "label": s, "hz": hz(s), "page": pn} for n, m, l, s, pn in rows]}

def effect_presets(pdf):
    groups = [("single", 104, 105, 0), ("send", 105, 105, 1), ("master", 106, 107, 0)]
    out = {"single": [], "send": [], "master": []}
    for pn in range(104, 108):
        ts = pdf.pages[pn - 1].extract_tables()
        for ti, t in enumerate(ts):
            kind = "master" if pn >= 106 else ("send" if (pn == 105 and ti == 1) else "single")
            cat = None
            for r in t:
                if r is None or len(r) < 7: continue
                if r[1] is None or not clean(r[1]).isdigit(): continue
                if r[0]: cat = clean(r[0])
                out[kind].append({"category": cat, "no": int(clean(r[1])), "name": clean(r[2]), "effect_type": clean(r[3]),
                                  "slider_params": [clean(r[4]), clean(r[5]), clean(r[6])], "page": pn})
    return out

def effect_params(pdf):
    """Per-effect parameter lists (pages 64-88). The effect name is the 9pt line just above each table."""
    out = []
    block = "single_master"
    for pn in range(64, 89):
        if pn >= 85: block = "send"
        if pn == 84: block = "eq"
        for t in page_tables(pdf, pn):
            names = [a['text'] for a in t['above'] if a['size'] == 9.0 and a['text'].strip()]
            title = names[-1] if names else None
            params, notes = [], []
            for r in t['rows'] + t['orphans']:
                r = [clean(c) for c in r]
                if not r or not r[0]: continue
                m = re.match(r'^(\d+)(?:\s*-\s*(\d+))?\s*(.*)$', r[0])
                if r[0].isdigit():
                    p = {"no": int(r[0]), "name": r[1], "range": r[2], "value": r[3].strip('()'),
                         "data_assign_table": r[4] if len(r) > 4 else '', "default_slider": r[5] if len(r) > 5 else ''}
                    # header text can leak into the first row's cells (see page 65)
                    for k in ("data_assign_table", "default_slider"):
                        p[k] = re.sub(r'(Table No\.|Assign No\.)', '', p[k]).strip()
                    params.append(p)
                elif m and m.group(2):
                    notes.append({"params": [int(m.group(1)), int(m.group(2))], "text": m.group(3) or ' '.join(r[1:])})
                elif r[0] not in ("No.",) and not r[0].startswith("Data"):
                    notes.append({"text": ' '.join(x for x in r if x)})
            out.append({"block": block, "title": title, "page": pn, "params": params, "notes": notes})
    return out

def data_assign_tables(pdf):
    out = {}
    for pn in range(89, 104):
        for t in page_tables(pdf, pn):
            heads = [a['text'] for a in t['above'] if a['text'].startswith('Table #')]
            if not heads: continue
            tid = int(re.search(r'#(\d+)', heads[-1]).group(1))
            idx = [i for i, a in enumerate(t['above']) if a['text'].startswith('Table #')][-1]
            title = ' '.join(a['text'] for a in t['above'][idx + 1:] if a['text'].strip()) or heads[-1].split(' ', 2)[-1]
            ent = out.setdefault(tid, {"id": tid, "title": clean(title), "pages": [], "entries": []})
            if pn not in ent["pages"]: ent["pages"].append(pn)
            for r in t['rows'] + t['orphans']:
                r = [clean(c) for c in r]
                for i in range(0, len(r) - 1, 2):
                    if r[i].isdigit() and r[i + 1] != '':
                        ent["entries"].append({"raw": int(r[i]), "label": r[i + 1]})
    for e in out.values():
        seen = {}
        for x in e["entries"]: seen[x["raw"]] = x["label"]
        e["entries"] = [{"raw": k, "label": v} for k, v in sorted(seen.items())]
    return [out[k] for k in sorted(out)]

def main():
    pdf = pdfplumber.open(sys.argv[1]); out = sys.argv[2]
    sounds, cats = sound_list(pdf)
    write(out, "sounds.json", {"source": "Data List pp.3-33", "categories": cats, "sounds": sounds})
    write(out, "waves.json", {"source": "Data List pp.34-58", "waves": wave_list(pdf)})
    write(out, "arp_presets.json", {"source": "Data List p.59", "presets": arp_presets(pdf)})
    write(out, "effect_types.json", {"source": "Data List pp.61-63", "types": effect_types(pdf)})
    write(out, "effect_params.json", {"source": "Data List pp.64-88", "effects": effect_params(pdf)})
    write(out, "effect_data_assign_tables.json", {"source": "Data List pp.89-103", "tables": data_assign_tables(pdf)})
    write(out, "effect_presets.json", {"source": "Data List pp.104-107", **effect_presets(pdf)})
    write(out, "lfo_destinations.json", {"source": "Data List pp.155-156", "destinations": lfo_destinations(pdf)})
    write(out, "eq_frequency_tables.json", {"source": "Data List pp.157-160", "tables": [
        freq_table(pdf, 157, 158, "eq3band_freq"), freq_table(pdf, 159, 160, "eq2band_freq")]})

if __name__ == '__main__':
    main()
