"""Validate the spec: JSON Schema plus cross-file consistency checks.

Usage: python3 -I tools/validate.py [spec_dir]     (exit code 1 on any error)
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'extract'))
from _bytes import encode, decode, checksum, bulk_dump, parameter_change, parameter_request, dump_request

spec = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'spec')
load = lambda *p: json.load(open(os.path.join(spec, *p)))
errors, warnings = [], []
def err(m): errors.append(m)
def warn(m): warnings.append(m)

am = load('address_map.json')
try:
    import jsonschema
    jsonschema.validate(am, load('schema', 'address_map.schema.json'))
except ImportError:
    warn("jsonschema not installed: schema check skipped (pip install jsonschema)")
except Exception as e:
    err(f"schema: {str(e).splitlines()[0]}")

enc = load('encodings.json')['encodings']
tables = {"waves", "sounds", "arp_presets", "lfo_destinations"}
tables |= {t['id'] for t in load('tables', 'eq_frequency_tables.json')['tables']}
tables |= {f"effect_data_assign/{t['id']}" for t in load('tables', 'effect_data_assign_tables.json')['tables']}

ids = set()
for b in am['blocks']:
    if b['id'] in ids: err(f"duplicate block id {b['id']}")
    ids.add(b['id'])
    if b['bulk_byte_count'] != b['size'] + 4: err(f"{b['id']}: bulk_byte_count != size + 4")
    img = b['default_image'].split()
    if len(img) != b['size']: err(f"{b['id']}: default_image has {len(img)} bytes, size is {b['size']}")
    used = [None] * b['size']
    pids = set()
    for p in b['params']:
        where = f"{b['id']}.{p['id']} @{p['offset']:02X}"
        if p['id'] in pids: err(f"{where}: duplicate param id")
        pids.add(p['id'])
        if p['encoding'] not in ('ascii7_char', 'packed_8to7') and enc[p['encoding']]['bytes'] != p['size']:
            err(f"{where}: size {p['size']} does not match encoding {p['encoding']}")
        for k in range(p['offset'], p['offset'] + p['size']):
            if k >= b['size']: err(f"{where}: runs past block end"); break
            if used[k]: err(f"{where}: overlaps {used[k]}")
            used[k] = p['id']
        r, d, v = p.get('range'), p.get('default'), p['values']
        if r and isinstance(d, int) and not (r[0] <= d <= r[1]):
            # some documented defaults sit outside the documented range: report, do not fail
            warn(f"{where}: default {d} outside range {r}")
        if isinstance(d, int) and p['encoding'] not in ('ascii7_char', 'packed_8to7'):
            bs = encode(p['encoding'], d)
            if decode(p['encoding'], bs) != d: err(f"{where}: codec round trip failed for {d}")
            if any(x > 127 for x in bs): err(f"{where}: encoded byte > 127")
        if v['kind'] == 'table' and v['table'] not in tables: err(f"{where}: unknown table {v['table']}")
        if v['kind'] == 'enum' and r and 'labels' in v and len(v['labels']) != r[1] - r[0] + 1:
            err(f"{where}: {len(v['labels'])} labels for range {r}")
        if v['kind'] == 'enum' and 'map' in v and isinstance(d, int) and r and str(d) not in v['map'] and not ('labels' in v):
            warn(f"{where}: default {d} has no label")

# effect lists
T = load('tables', 'effect_types.json')['types']
L = load('tables', 'effect_params.json')['lists']
for t in T:
    for blk, i in t['param_list'].items():
        if not (0 <= i < len(L)) or t['name'] not in L[i]['types']: err(f"effect type {t['name']}: bad param_list {blk}={i}")
    if not t['param_list'] and t['name'] != 'No Effect / Thru': err(f"effect type {t['name']} has no parameter list")
for l in L:
    for p in l['params']:
        if p.get('raw_range') and not (0 <= p['raw_range'][0] <= p['raw_range'][1] <= 16383): err(f"{l['types'][0]} #{p['no']}: raw range {p['raw_range']}")
        v = p.get('values')
        if v and v['kind'] == 'table' and v['table'] not in tables: err(f"{l['types'][0]} #{p['no']}: unknown table {v['table']}")

# lookup tables: contiguous numbering
w = load('tables', 'waves.json')['waves']
if [x['no'] for x in w] != list(range(1, len(w) + 1)): err("waves: numbering not contiguous")
s = load('tables', 'sounds.json')['sounds']
allno = [x['no'] for k in ('drum', 'synth', 'dx') for x in s[k]]
if allno != list(range(1, len(allno) + 1)): err("sounds: drum/synth/dx numbering not contiguous")
for t in load('tables', 'eq_frequency_tables.json')['tables']:
    if [e['raw'] for e in t['entries']] != list(range(256)): err(f"{t['id']}: not 256 entries")
    if any(e['raw'] != (e['msb'] << 7 | e['lsb']) for e in t['entries']): err(f"{t['id']}: msb/lsb mismatch")
    hz = [e['hz'] for e in t['entries']]
    if hz != sorted(hz): err(f"{t['id']}: frequencies not increasing")

# protocol test vector: checksum of a bulk dump built from a default image sums to 0 (mod 128)
blk = next(b for b in am['blocks'] if b['id'] == 'dx_common')
msg = bulk_dump([blk['address']['high'], blk['address']['mid']['const'], 0], bytes.fromhex(blk['default_image']))
if sum(msg[7:-1]) & 0x7F: err("checksum test vector failed")
# hardware capture (GAPS #35): the SEQTRAK sent this header
if bulk_dump([0x11, 0x02, 0x07], []) != [0xF0, 0x43, 0x00, 0x7F, 0x1C, 0x00, 0x04, 0x0C, 0x11, 0x02, 0x07, 0x5A, 0xF7]:
    err("checksum does not reproduce the captured SEQTRAK header")
pc = parameter_change(blk, blk['params'][0], 5)
if pc != [0xF0, 0x43, 0x10, 0x7F, 0x1C, 0x0C, 0x48, 0x09, 0x00, 0x05, 0xF7]: err(f"parameter change test vector: {pc}")

# test vectors printed in docs/flows.md must match the spec
import re
flows = open(os.path.join(spec, '..', 'docs', 'flows.md')).read()
B = {b['id']: b for b in am['blocks']}
filt = B['awm_element_filter']; cut = next(p for p in filt['params'] if p['id'] == 'filter_cutoff_frequency')
hx = lambda l: ' '.join(f'{x:02X}' for x in l)
vectors = [hx(bulk_dump([0x11, 0x02, 0x07], [])), hx(bulk_dump([0x12, 0x02, 0x07], [])),
           hx(parameter_change(filt, cut, 200, e=1, p=7)), hx(parameter_request(filt, cut, e=1, p=7)),
           hx(dump_request([0x11, 0x02, 0x07])), hx(bulk_dump([0x11, 0x03, 0x05], []))]
flat = re.sub(r'\s+', ' ', flows)
for v in vectors:
    if v not in flat: err(f"docs/flows.md: test vector missing or wrong: {v}")
dx = hx(bulk_dump([0x48, 0x09, 0x00], bytes.fromhex(B['dx_common']['default_image'])))
if dx not in flat: err("docs/flows.md: dx_common example dump does not match the spec")

for m in warnings: print("warning:", m)
for m in errors: print("ERROR:", m)
print(f"{len(am['blocks'])} blocks, {sum(len(b['params']) for b in am['blocks'])} parameters, {len(T)} effect types, "
      f"{len(errors)} errors, {len(warnings)} warnings")
sys.exit(1 if errors else 0)
