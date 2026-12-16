"""Extract the Parameter Change Table (Data List pp.122-154) into raw rows.

Usage: python3 -I extract_params.py <SEQTRAK_data_list_En_D0.pdf> <out.json>
Each row is copied verbatim from the PDF (cell text, page number). Interpretation
happens in build_spec.py so this step stays a faithful copy.
"""
import json, re, sys
import pdfplumber

def main():
    pdf = pdfplumber.open(sys.argv[1])
    rows, cur = [], None
    for pg in range(122, 155):
        for t in pdf.pages[pg - 1].extract_tables():
            for r in t:
                if r is None or len(r) < 9: continue
                r = [(c or '').strip() for c in r]
                h, m, l, size = r[0], r[1], r[2], r[3]
                if not re.fullmatch(r'[0-9A-F]{2}', l) or not size.isdigit(): continue
                if h and m: cur = (h, m)
                rows.append({"page": pg, "h": cur[0], "m": cur[1], "l": l, "size": int(size), "range": r[4],
                             "name": r[5], "desc": r[6], "default": r[7], "notes": r[8]})
    with open(sys.argv[2], 'w') as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)

if __name__ == '__main__':
    main()
