"""Build the SeqTrak spec JSON files from the extracted PDF tables.

Usage: python3 -I build_spec.py <params_raw.json> <lists_dir> <spec_dir>

Layers (kept separate on purpose):
  protocol.json     raw wire protocol: message frames, checksum, byte encodings
  address_map.json  every SysEx parameter: block, address, size, encoding, raw range,
                    default, and its value meaning ("values")
  midi.json         channel messages: tracks/channels, CC map, RPN, bank/program map
  tables/*.json     value tables referenced by "values" (waves, sounds, effects, EQ ...)
"""
import json, os, re, sys, copy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _bytes import encode
from midi_spec import midi
from collections import OrderedDict

SRC = "SEQTRAK Data List, OS V2.00 (SEQTRAK_data_list_En_D0.pdf, published 01/2026)"

def clean(s): return re.sub(r'\s+', ' ', (s or '').replace('\n', ' ')).strip()
def snake(s):
    s = s.replace('+', ' plus ').replace('&', ' and ').replace('/', ' ').replace('%', ' pct ')
    s = re.sub(r'[^A-Za-z0-9]+', '_', s).strip('_').lower()
    return re.sub(r'_+', '_', s)

# ---------------------------------------------------------------- blocks
# Base addresses: Data List p.119 (Parameter Base Address), bulk sizes p.120-121.
# "mid" is the middle address byte as a template; variables are listed in "index".
BLOCKS = [
 ("system_general", "System / General", "00", "00", {}, "System"),
 ("project_general", "Project Common / General", "30", "40", {}, "Project"),
 ("send_reverb", "Project Common / Send Reverb", "30", "41", {}, "Project"),
 ("send_delay", "Project Common / Send Delay", "30", "42", {}, "Project"),
 ("master_effect", "Project Common / Master Effect 1-4", "30", "4n", {"n": {"values": [3, 4, 5, 6], "label": "Master Effect number: 3..6 = Master Effect 1..4"}}, "Project"),
 ("master_eq", "Project Common / Master EQ", "30", "47", {}, "Project"),
 ("ad_insertion_a", "Project Common / A/D Part Insertion A", "30", "49", {}, "Project"),
 ("ad_insertion_b", "Project Common / A/D Part Insertion B", "30", "4A", {}, "Project"),
 ("ad_general", "Project Common / A/D Part General", "30", "4B", {}, "Project"),
 ("usb_audio_input", "Project Common / USB Audio Input", "30", "4C", {}, "Project"),
 ("scale", "Project Common / Scale", "30", "4D", {}, "Project"),
 ("track_general", "Project Track / General", "30", "5p", {"p": {"values": list(range(11)), "label": "Part 0..10 = Track 1..11"}}, "Project"),
 ("chord_notes_1_4", "Project Track / Chord Notes of Scale 1-4", "30", "6p", {"p": {"values": [7, 8, 9], "label": "Part 7..9 (SYNTH 1, SYNTH 2, DX)"}}, "Project"),
 ("chord_notes_5_8", "Project Track / Chord Notes of Scale 5-8", "30", "7p", {"p": {"values": [7, 8, 9], "label": "Part 7..9 (SYNTH 1, SYNTH 2, DX)"}}, "Project"),
 ("sound_name", "Sound Common / Name", "31", "0p", {"p": {"values": list(range(11)), "label": "Part 0..10"}}, "Sound"),
 ("sound_general", "Sound Common / General", "31", "1p", {"p": {"values": list(range(11)), "label": "Part 0..10"}}, "Sound"),
 ("sound_insertion_a", "Sound Common / Insertion A", "31", "2p", {"p": {"values": list(range(11)), "label": "Part 0..10"}}, "Sound"),
 ("sound_insertion_b", "Sound Common / Insertion B", "31", "3p", {"p": {"values": list(range(11)), "label": "Part 0..10"}}, "Sound"),
 ("sound_lfo", "Sound Common / LFO", "31", "4p", {"p": {"values": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "label": "Part 0..10 (DL p.119 leaves out 9; a SEQTRAK DX dump includes 31 49 00, GAPS #42)"}}, "Sound"),
 ("sound_arpeggiator", "Sound Common / Arpeggiator", "31", "5p", {"p": {"values": [7, 8, 9], "label": "Part 7..9 (SYNTH 1, SYNTH 2, DX)"}}, "Sound"),
 ("awm_element_osc", "Sound Drum/Synth/SAMPLER (AWM element) / Oscillator, Amplitude, Pitch", "41", "ep",
  {"e": {"values": list(range(8)), "label": "Element 0..7 = Element 1..8 (SAMPLER part: element 0..6)"}, "p": {"values": [0, 1, 2, 3, 4, 5, 6, 7, 8, 10], "label": "Part 0..8, 10 (not DX)"}}, "Sound"),
 ("awm_element_filter", "Sound Drum/Synth/SAMPLER (AWM element) / Filter, EQ, LFO", "42", "ep",
  {"e": {"values": list(range(8)), "label": "Element 0..7"}, "p": {"values": [0, 1, 2, 3, 4, 5, 6, 7, 8, 10], "label": "Part 0..8, 10 (not DX)"}}, "Sound"),
 ("dx_common", "Sound DX (FM) / Common", "48", "09", {}, "Sound"),
 ("dx_operator", "Sound DX (FM) / Operator", "49", "o9", {"o": {"values": [0, 1, 2, 3], "label": "Operator 0..3 = Operator 1..4"}}, "Sound"),
 ("sampler_sample", "SAMPLER Sample / General", "50", "eA", {"e": {"values": list(range(7)), "label": "Element 0..6 = sampler pad 1..7"}}, "Sampler"),
]

def mid_expr(tmpl):
    """'5p' -> '0x50 | p', 'ep' -> '(e << 4) | p', '09' -> '0x09'"""
    hi, lo = tmpl[0], tmpl[1]
    def part(c, shift):
        if re.fullmatch(r'[0-9A-F]', c): return int(c, 16) << shift, None
        return 0, (c if shift == 0 else f"({c} << 4)")
    a, va = part(hi, 4); b, vb = part(lo, 0)
    const = a | b
    terms = [t for t in (va, vb) if t]
    vars_ = [{"name": c, "shift": sh} for c, sh in ((hi, 4), (lo, 0)) if not re.fullmatch(r'[0-9A-F]', c)]
    expr = f"0x{const:02X}" if not terms else ' | '.join(([f"0x{const:02X}"] if const else []) + terms)
    return {"const": const, "vars": vars_, "expr": expr}

# ---------------------------------------------------------------- encodings
ENCODINGS = OrderedDict([
 ("u7", {"bytes": 1, "description": "One data byte, value 0-127."}),
 ("u14_7bit", {"bytes": 2, "description": "Two data bytes, 7 bits each, most significant first: value = (b0 << 7) | b1. Data List wording: '1st bit6-0 -> bit13-7, 2nd bit6-0 -> bit6-0'."}),
 ("pair_msb_lsb", {"bytes": 2, "description": "Two independent 7-bit bytes (MSB, LSB) that together name an item, e.g. an effect type. Not combined arithmetically."}),
 ("u8_nibbles", {"bytes": 2, "description": "Two bytes carrying 4 bits each, most significant first: value = (b0 << 4) | b1 (8-bit result)."}),
 ("u16_nibbles", {"bytes": 4, "description": "Four bytes carrying 4 bits each, most significant first: value = (b0<<12)|(b1<<8)|(b2<<4)|b3."}),
 ("u24_7bit", {"bytes": 4, "description": "Four bytes: b0 carries bits 23-21 (3 bits), b1..b3 carry 7 bits each: value = (b0<<21)|(b1<<14)|(b2<<7)|b3."}),
 ("bitfield7", {"bytes": 1, "description": "One data byte whose bits are independent flags; see 'values.bits'."}),
 ("packed_8to7", {"bytes": None, "description": "8-to-7 packing of 8-bit data (Data List: 'UTF8 (7-bit encoded)'). Each group of up to 8 data bytes is one byte holding the top bits of the following up-to-7 bytes, then those 7 bytes with bit 7 cleared. Confirmed on hardware: 'hats08' arrives as 00 68 61 74 73 30 38 00 (GAPS #36). Which bit of the first byte belongs to which following byte is not yet known; ASCII text has all top bits 0."}),
])

def decode_example(enc):
    return None

# ---------------------------------------------------------------- value interpretation
NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
def note_name(n): return f"{NOTE_NAMES[n % 12]}{n // 12 - 2}"
def note_num(s):
    m = re.fullmatch(r'([A-G]#?)(-?\d)', s.strip())
    return NOTE_NAMES.index(m.group(1)) + (int(m.group(2)) + 2) * 12 if m else None

def parse_range(rng):
    """'00 - 7F' -> [(0,127)], '00, 24 - 60' -> [(0,0),(36,96)]"""
    out = []
    for part in re.split(r',', rng.replace('\n', ',')):
        part = part.strip()
        if not part: continue
        m = re.fullmatch(r'([0-9A-F]{2})\s*-\s*([0-9A-F]{2})', part)
        if m: out.append((int(m.group(1), 16), int(m.group(2), 16))); continue
        m = re.fullmatch(r'([0-9A-F]{2})', part)
        if m: out.append((int(m.group(1), 16),) * 2); continue
        return None
    return out or None

NUM = r'[-+]?\d+(?:\.\d+)?'
def num(s): return float(s.replace('+', ''))

def nice(x):
    return int(x) if abs(x - round(x)) < 1e-9 else round(x, 6)

def interpret(desc, lo, hi):
    """Turn a Description cell into a machine-readable value mapping, or None."""
    d = clean(desc)
    if d in ('', '˶'): return None
    unit = None
    mu = re.search(r'\[([^\]]+)\]', d)
    if mu: unit = mu.group(1)
    if d in ('Off, On',): return {"kind": "enum", "labels": ["Off", "On"]} if hi - lo == 1 else None
    if re.fullmatch(r'L6[34] \.\.\. C \.\.\. R63', d):
        return {"kind": "pan", "center": 64, "text": d}
    m = re.fullmatch(r'([A-G]#?-?\d) \.\.\. ([A-G]#?-?\d)', d)
    if m and note_num(m.group(1)) == lo and note_num(m.group(2)) == hi:
        return {"kind": "note", "convention": "C-2 = 0, C3 = 60"}
    m = re.fullmatch(r'0:off, 24 - 60:C1 \.\.\. C6', d)
    if m: return {"kind": "note", "convention": "C-2 = 0, C3 = 60", "special": {"0": "off"}}
    # explicit "n:label" lists
    if re.match(r'^\d+\s*:', d) or re.match(r'^0[0-9]:', d):
        items = re.findall(r'(\d+)\s*:\s*([^,]+?)(?=,\s*\d+\s*:|$)', d)
        if items:
            return {"kind": "enum", "map": {str(int(k)): v.strip() for k, v in items}}
    # numeric ranges, possibly with a parenthesised alternative
    core = re.sub(r'\[[^\]]+\]', '', d)
    # "40 - 64 - 88 (-12.00 - +12.00[dB])": raw low/centre/high followed by the real-world range
    m3 = re.fullmatch(rf'\s*(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*\(\s*({NUM})\s*-\s*({NUM})\s*\)\s*', core)
    if m3 and (int(m3.group(1)), int(m3.group(3))) == (lo, hi):
        a2, b2 = num(m3.group(4)), num(m3.group(5)); s2 = (b2 - a2) / (hi - lo)
        res = {"kind": "number", "scale": nice(round(s2, 6)), "offset": nice(round(a2 - lo * s2, 6))}
        if unit: res["unit"] = unit
        return res
    m = re.fullmatch(rf'\s*({NUM})\s*-\s*(?:0\s*-\s*)?({NUM})\s*(?:\((.*)\))?\s*', core)
    if m:
        a, b, alt = num(m.group(1)), num(m.group(2)), m.group(3)
        if hi == lo: return None
        step = (b - a) / (hi - lo)
        res = None
        if abs(step - round(step, 4)) < 1e-9 and step != 0:
            res = {"kind": "number", "scale": nice(round(step, 4)), "offset": nice(a - lo * round(step, 4))}
        if alt:
            ma = re.fullmatch(rf'\s*({NUM})\s*-\s*(?:{NUM}\s*-\s*)?({NUM})\s*', re.sub(r'\[[^\]]+\]', '', alt))
            if ma:
                a2, b2 = num(ma.group(1)), num(ma.group(2))
                # alternative is either the raw range in decimal (then ignore) or the real-world value
                if (a2, b2) != (lo, hi):
                    s2 = (b2 - a2) / (hi - lo)
                    res = {"kind": "number", "scale": nice(round(s2, 6)), "offset": nice(round(a2 - lo * s2, 6)),
                           "steps_text": f"{m.group(1)} - {m.group(2)}"}
        if res:
            if unit: res["unit"] = unit
            return res
    # plain comma separated label list matching the range size
    labels = [x.strip() for x in d.split(',')]
    if len(labels) == hi - lo + 1 and '...' not in d and '…' not in d and all(labels):
        return {"kind": "enum", "labels": labels}
    return None

# Hand-checked interpretations for rows the generic rules cannot read.
# Key: (block_id, offset). Each records the Data List text it encodes.
def enum_list(labels, first=0): return {"kind": "enum", "map": {str(first + i): l for i, l in enumerate(labels)}}
PART_LIST = {str(i): f"Part {i + 1}" for i in range(11)}
SIDE_CHAIN = {"kind": "enum", "map": {**PART_LIST, "16": "A/D", "17": "Master", "127": "Off"}}
TEMPO_LIST = ["16th", "8th/3", "16th.", "8th", "4th/3", "8th.", "4th", "2nd/3", "4th.", "2nd", "Whole/3", "2nd.", "4thX4", "4thX5", "4thX6", "4thX7", "4thX8", "4thX16", "4thX32", "4thX64"]
EQ2_TYPES = ["Thru", "LPF", "HPF", "Low Shelf", "Hi Shelf", "Peak/Dip"]
OVERRIDES = {
 ("system_general", 0x02): {"kind": "number", "scale": 0.1, "offset": -102.4, "unit": "cent", "note": "Data List: '-102.4 - +102.3', default 00 04 00 00 (=1024 -> 0.0). Raw 0..2047 in 4 nibbles. Unit not stated; assumed cents (see GAPS)."},
 ("system_general", 0x0B): {"kind": "bitfield", "bits": {"6": "Transmit Control Change", "5": "Transmit Bank Select", "4": "Transmit Program Change"}},
 ("system_general", 0x0F): {"kind": "bitfield", "bits": {"6": "Transmit Control Change", "5": "Transmit Bank Select", "4": "Transmit Program Change"}},
 ("system_general", 0x13): {"kind": "bitfield", "bits": {"6": "Transmit Control Change", "5": "Transmit Bank Select", "4": "Transmit Program Change"}},
 ("system_general", 0x26): {"kind": "number", "scale": 1, "offset": 1},
 ("system_general", 0x2E): enum_list(["Auto", "Fixed 0A", "Forbidden 500mA"]),
 ("system_general", 0x2F): {"kind": "number", "scale": 1, "offset": 0},
 ("project_general", 0x63): {"kind": "bitfield", "bits": {str(i): f"SAMPLER element {i + 1} mute" for i in range(7)}, "note": "Data List: 'bit6-0: element7-1 mute off,on'"},
 ("project_general", 0x68): {"kind": "enum", "map": {"0": "Off", **{str(i): f"Track {i}" for i in range(1, 12)}}},
 ("project_general", 0x75): {"kind": "enum", "map": {"5": "240"}, "note": "Fixed value; 240 = ARP synchro quantize in clocks (unit not stated)."},
 ("project_general", 0x76): {"kind": "number", "scale": 1, "offset": 0, "unit": "BPM", "note": "Raw 5..300; default 00 78 = 120."},
 ("send_reverb", 0x46): {"kind": "enum", "map": {"0": "Off", "1": "On"}, "note": "Range printed as 00 - 7F with labels 'Off, On'; values above 1 undefined."},
 ("project_general", 0x79): enum_list(["normal", "advanced"]),
 ("project_general", 0x7A): {"kind": "number", "scale": 1, "offset": 0, "unit": "steps"},
 ("project_general", 0x7C): {"kind": "number", "scale": 1, "offset": -128, "note": "Raw 70..186 -> -58..+58 assumed (centre 01 00 = 128, matching default). Exact raw limits not stated."},
 ("project_general", 0x7E): enum_list([f"Scale {i}" for i in range(1, 9)]),
 ("project_general", 0x7F): {"kind": "number", "scale": 1, "offset": -64, "note": "Key 0..+11 semitones (raw 0x40..0x4B)."},
 ("ad_general", 0x0B): enum_list(EQ2_TYPES), ("ad_general", 0x10): enum_list(EQ2_TYPES),
 ("ad_general", 0x0C): {"kind": "table", "table": "eq2band_freq"}, ("ad_general", 0x11): {"kind": "table", "table": "eq2band_freq"},
 ("ad_general", 0x06): {"kind": "bitfield", "bits": {"0": "Insertion A on", "1": "Insertion B on (fixed On)"}},
 ("ad_general", 0x16): {"kind": "enum", "map": {"0": "Main L&R", "1": "Direct Out", "125": "Off"}},
 ("usb_audio_input", 0x16): {"kind": "enum", "map": {"0": "Main L&R", "1": "Direct Out", "125": "Off"}},
 ("master_eq", 0x01): {"kind": "table", "table": "effect_data_assign/3", "note": "Raw 04..28 (32 Hz - 2.0 kHz). Data List gives only the endpoints; Effect Data Assign Table #3 (EQ Frequency) matches these endpoints. See GAPS."},
 ("master_eq", 0x05): {"kind": "table", "table": "effect_data_assign/3", "note": "Raw 0E..36 (100 Hz - 10.0 kHz); assumed Table #3."},
 ("master_eq", 0x09): {"kind": "table", "table": "effect_data_assign/3", "note": "As above."},
 ("master_eq", 0x0D): {"kind": "table", "table": "effect_data_assign/3", "note": "As above."},
 ("master_eq", 0x11): {"kind": "table", "table": "effect_data_assign/3", "note": "Raw 1C..3A (0.5 - 16.0 kHz); assumed Table #3."},
 ("master_eq", 0x03): enum_list(["Shelf", "Peak"]), ("master_eq", 0x13): enum_list(["Shelf", "Peak"]),
 ("track_general", 0x08): {"kind": "enum", "map": {"0": "Off", **{str(i): f"Group {i}" for i in range(1, 128)}}},
 ("track_general", 0x0C): {"kind": "number", "scale": 1, "offset": -64, "unit": "octave"},
 ("track_general", 0x0F): {"kind": "number", "scale": 1, "offset": 1, "note": "Pattern 1-6"},
 ("track_general", 0x29): {"kind": "enum", "map": {"0": "off", "125": "on"}},
 ("sound_general", 0x10): {"kind": "number", "scale": 1, "offset": -64, "unit": "semitones", "note": "Raw 10..58 -> -48..+24."},
 ("sound_general", 0x11): {"kind": "number", "scale": 1, "offset": -64, "unit": "semitones"},
 ("sound_general", 0x17): {"kind": "number", "scale": 0.1, "offset": -12.8, "unit": "Hz", "note": "Two nibbles -> 0..255; 0x80 = 0 Hz."},
 ("sound_general", 0x24): enum_list(["Equal Temperament", "Pure Major", "Pure Minor", "Werckmeister", "Kirnberger", "Valloti&Young", "1/4 Shift", "1/4 tone", "1/8 tone", "Indian", "Arabic 1", "Arabic 2", "Arabic 3"]),
 ("sound_general", 0x26): enum_list(NOTE_NAMES),
 ("sound_general", 0x28): {"kind": "enum", "map": {"1": "Ins A->B"}},
 ("sound_general", 0x29): {"kind": "bitfield", "bits": {"0": "Insertion A on", "1": "Insertion B on (fixed On)"}},
 ("sound_general", 0x39): {"kind": "table", "table": "eq3band_freq", "note": "Range 50.1 Hz - 2.00 kHz"},
 ("sound_general", 0x3D): {"kind": "table", "table": "eq3band_freq", "note": "Range 139.7 Hz - 10.1 kHz"},
 ("sound_general", 0x41): {"kind": "table", "table": "eq3band_freq", "note": "Range 503.8 Hz - 14.0 kHz"},
 ("sound_general", 0x40): {"kind": "number", "scale": 1, "offset": 0, "text": "0 - 31 (Q 0.7 - 10.3); Q per step not documented"},
 ("sound_general", 0x3B): {"kind": "number", "scale": 0.375, "offset": -24, "unit": "dB", "steps_text": "-32 - +32", "note": "Data List prints '(12.00 - +12.00[dB])'; the minus sign is taken to be missing."},
 ("sound_general", 0x45): enum_list(EQ2_TYPES), ("sound_general", 0x4A): enum_list(EQ2_TYPES),
 ("sound_general", 0x46): {"kind": "table", "table": "eq2band_freq", "note": "Range 63.0 Hz - 18.0 kHz"},
 ("sound_general", 0x4B): {"kind": "table", "table": "eq2band_freq", "note": "Range 63.0 Hz - 18.0 kHz"},
 ("sound_lfo", 0x00): enum_list(["0", "90", "120", "180", "240", "270"]),
 ("sound_lfo", 0x01): enum_list(["Triangle", "Triangle+", "Saw Up", "Saw Down", "Squ1/4", "Squ1/3", "Square", "Squ2/3", "Squ3/4", "Trapezoid", "S/H1", "S/H2", "User"]),
 ("sound_lfo", 0x03): enum_list(TEMPO_LIST, 5),
 ("sound_lfo", 0x07): {"kind": "number", "scale": 1, "offset": 0, "special": {"127": "Hold"}},
 ("sound_lfo", 0x0B): {"kind": "table", "table": "lfo_destinations"},
 ("sound_lfo", 0x0E): {"kind": "table", "table": "lfo_destinations"},
 ("sound_lfo", 0x11): {"kind": "table", "table": "lfo_destinations"},
 ("sound_lfo", 0x14): enum_list(["2 steps", "3 steps", "4 steps", "6 steps", "8 steps", "12 steps", "16 steps"]),
 ("sound_arpeggiator", 0x00): {"kind": "table", "table": "arp_presets", "note": "raw = preset No. - 1"},
 ("sound_arpeggiator", 0x08): enum_list(["50%", "66%", "75%", "100%", "133%", "150%", "200%", "266%", "300%", "400%"]),
 ("sound_arpeggiator", 0x10): {"kind": "enum", "map": {"3": "120"}},
 ("sound_arpeggiator", 0x12): {"kind": "number", "scale": 1, "offset": 0, "unit": "%"},
 ("sound_arpeggiator", 0x14): {"kind": "number", "scale": 1, "offset": 0, "unit": "%"},
 ("sound_arpeggiator", 0x16): {"kind": "number", "scale": 1, "offset": -128, "note": "-60..0..+60, centre 01 00 = 128 (default)."},
 ("sound_arpeggiator", 0x1E): enum_list(["Up", "Down", "Random", "Up Down 1", "Up Down 2", "Slap & Pop", "Unison", "Rhythm 1", "Rhythm 2"]),
 ("awm_element_osc", 0x01): enum_list(["Preset", "User"]),
 ("awm_element_osc", 0x02): {"kind": "number", "scale": 1, "offset": 1},
 ("awm_element_osc", 0x03): {"kind": "table", "table": "waves", "note": "Wave Number 1-4096 (User Wave 1-2048). Whether raw = No. or No. - 1 is not stated; see GAPS."},
 ("awm_element_osc", 0x0A): {"kind": "number", "scale": 1, "offset": 0, "special": {"0": "off"}},
 ("awm_element_osc", 0x0D): {"kind": "number", "scale": 1, "offset": -64, "text": "L64 ... C ... R63"},
 ("awm_element_osc", 0x0F): {"kind": "enum", "map": {"0": "Normal", "1": "Legato", "2": "Key Off", "3": "Cycle", "4": "Random"}, "note": "Range is 00-07 but only five labels are given."},
 ("awm_element_osc", 0x18): enum_list(["Thru", "InsA", "InsB"]),
 ("awm_element_osc", 0x19): {"kind": "enum", "map": {"0": "Main L&R"}},
 ("awm_element_osc", 0x27): {"kind": "number", "scale": 1, "offset": 0, "note": "0 - 415"},
 ("awm_element_osc", 0x2A): {"kind": "bitfield", "bits": {"0": "LFO box 1 on", "1": "LFO box 2 on", "2": "LFO box 3 on"}},
 ("awm_element_osc", 0x2B): enum_list(TEMPO_LIST[:17], 5),
 ("awm_element_osc", 0x31): {"kind": "number", "scale": 1, "offset": 0, "text": "Curve 0-4 (shapes not documented)"},
 ("awm_element_osc", 0x45): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_osc", 0x47): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_osc", 0x49): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_osc", 0x4B): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_osc", 0x54): {"kind": "number", "scale": 1, "offset": -64, "text": "-200 - +200[%]: mapping from raw not documented; offset shown is the raw step"},
 ("awm_element_osc", 0x5C): {"kind": "number", "scale": 1, "offset": -128, "text": "-128..+127 = -4800..+4800 cent"},
 ("awm_element_osc", 0x5E): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_osc", 0x60): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_osc", 0x62): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_osc", 0x64): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x00): enum_list(["LPF24D", "LPF24A", "LPF18", "LPF18s", "LPF12+HPF12", "LPF6+HPF12", "HPF24D", "HPF12", "BPF12D", "(reserved)", "BPFw", "BPF6", "BEF12", "BEF6", "DualLPF", "DualHPF", "DualBPF", "DualBEF", "(reserved)", "LPF12+BPF6", "(reserved)", "Thru"]),
 ("awm_element_filter", 0x0A): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x13): {"kind": "number", "scale": 1, "offset": -128, "text": "-128..+127 = -9600..+9600 cent"},
 ("awm_element_filter", 0x15): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_filter", 0x17): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x19): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_filter", 0x1B): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x28): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_filter", 0x2A): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x2C): {"kind": "number", "scale": 1, "offset": -128}, ("awm_element_filter", 0x2E): {"kind": "number", "scale": 1, "offset": -128},
 ("awm_element_filter", 0x30): {"kind": "number", "scale": 1, "offset": -64, "text": "-200 - +200[%]: mapping from raw not documented"},
 ("awm_element_filter", 0x31): {"kind": "number", "scale": 1, "offset": -64, "text": "-200 - +200[%]: mapping from raw not documented"},
 ("awm_element_filter", 0x33): {"kind": "number", "scale": 1, "offset": 0, "text": "0 - 31 (Q 0.7 - 10.3)"},
 ("awm_element_filter", 0x34): {"kind": "table", "table": "eq3band_freq", "note": "50.1 Hz - 2.00 kHz (2-band) / 139.7 Hz - 12.9 kHz (P.EQ)"},
 ("awm_element_filter", 0x37): {"kind": "table", "table": "eq3band_freq", "note": "503.8 Hz - 10.1 kHz"},
 ("awm_element_filter", 0x36): {"kind": "number", "scale": 0.375, "offset": -24, "unit": "dB", "steps_text": "-32 - +32"},
 ("awm_element_filter", 0x39): {"kind": "number", "scale": 0.375, "offset": -24, "unit": "dB", "steps_text": "-32 - +32"},
 ("awm_element_filter", 0x43): enum_list(["+0", "+90", "+120", "+180", "+240", "+270"]),
 ("dx_common", 0x00): {"kind": "number", "scale": 1, "offset": 1, "note": "Algorithm 1-12; diagrams are images on Data List p.161."},
 ("dx_common", 0x0E): {"kind": "number", "scale": 1, "offset": -64, "text": "-48..+48 = +/- 4 octaves (2 semitones/step? not stated)"},
 ("dx_common", 0x0F): {"kind": "number", "scale": 1, "offset": -64}, ("dx_common", 0x10): {"kind": "number", "scale": 1, "offset": -64}, ("dx_common", 0x11): {"kind": "number", "scale": 1, "offset": -64},
 ("dx_operator", 0x1C): {"kind": "number", "scale": 1, "offset": -64},
 **{("dx_operator", o): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True, "note": "Data List gives range and default only; no display value or curve."}
    for o in (0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0C, 0x0D, 0x11, 0x12, 0x13, 0x14)},
 ("dx_operator", 0x1A): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True, "note": "Freq. Coarse 0-31. Ratio/fixed frequency per value is not documented."},
 ("dx_operator", 0x1B): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True, "note": "Freq. Fine 0-99. Not documented further."},
 ("sampler_sample", 0x60): {"kind": "number", "scale": 1, "offset": 0, "note": "0x50 - 0xFFFFFF (default 0 = no loop data). Unit not stated (probably sample frames)."},
 ("sampler_sample", 0x66): {"kind": "number", "scale": 1, "offset": 0, "note": "0x000000 - 0xFFFFFF"},
 ("sampler_sample", 0x6A): {"kind": "number", "scale": 1, "offset": 0, "note": "0x000000, 0x00000F - 0xFFFFFF; bit3-0 always on; 00 00 00 00 = empty."},
}
for blk in ("master_effect", "ad_insertion_a", "sound_insertion_a"):
    OVERRIDES[(blk, 0x43)] = SIDE_CHAIN

# Raw ranges that the byte-wise Range column states too loosely (the Description gives the real limits).
# Readings from other official Yamaha documents, applied only after a SEQTRAK hardware test confirmed them
# (Chris, 2026-12-16, tests T1-T8). Each carries "confirmed" with the source document and the test.
def _hw(source, test):
    return {"source_doc": source, "test": test, "on": "SEQTRAK, 2026-12-16"}
OVERRIDES.update({
 ("dx_common", 0x04): {"kind": "enum", "labels": ["Sine", "Triangle", "Saw Up", "Saw Down", "Square", "S&H 8", "S&H"],
                       "confirmed": _hw("reface DX Data List p.9", "T1, T3: values 3-6 accepted and audibly correct")},
 **{("dx_common", o): {"kind": "number", "scale": 1, "offset": -64, "unit": "semitones",
                        "text": "-48..+48 semitones = +/- 4 octaves, 1 semitone per step",
                        "confirmed": _hw("reface DX Data List p.9, Reference Manual p.9", "T2: raw 76 = +1 octave, 88 = +2 octaves")}
    for o in (0x0E, 0x0F, 0x10, 0x11)},
 ("dx_operator", 0x1A): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True,
                         "note": "Ratio mode: 0 = 0.50, 1 = 1.00, 2 = 2.00 (confirmed); range 0.50-31.99. Fixed mode: 1-9772 Hz and the pitch ignores the key. The step formula is not documented.",
                         "confirmed": _hw("reface DX Reference Manual p.3", "T4")},
 ("dx_operator", 0x0C): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True,
                         "note": "Depth below the break point C3; with -LIN, notes below C3 fade. No curve values.",
                         "confirmed": _hw("reface DX Reference Manual p.4", "T5")},
 ("dx_operator", 0x0D): {"kind": "number", "scale": 1, "offset": 0, "undocumented": True,
                         "note": "Depth above the break point C3. No curve values.",
                         "confirmed": _hw("reface DX Reference Manual p.4", "T5 (break point)")},
 ("dx_operator", 0x15): {"kind": "enum", "map": {"0": "SAW", "1": "SQUARE"},
                         "confirmed": _hw("SEQTRAK Data List p.152", "T5: 0 = saw, 1 = square by ear")},
 ("awm_element_osc", 0x0F): {"kind": "enum", "map": {"0": "Normal", "1": "Legato", "2": "Key Off", "3": "Cycle", "4": "Random",
                             "5": "A.SW Off", "6": "A.SW1 On", "7": "A.SW2 On"},
                             "note": "5-7 are accepted and read back, with their MODX meaning; they have no audible function on SEQTRAK.",
                             "confirmed": _hw("MODX/MODX+ Data List (XA Control)", "T6")},
 ("awm_element_osc", 0x54): {"kind": "number", "scale": 3.125, "offset": -200, "unit": "%",
                             "text": "Linear, 32 steps per 100 %: 64 = 0 % (every key the same pitch), 96 = +100 %",
                             "confirmed": _hw("MODX+ Data List and Synthesizer Parameter Manual p.10", "T7 on SYNTH 1")},
 ("awm_element_osc", 0x03): {"kind": "table", "table": "waves", "note": "raw = Wave List No. (1-based, 1-4096; User Wave 1-2048). The device changes raw 0 to 1.",
                             "confirmed": _hw("SEQTRAK Data List p.148", "T8")},
})

# Bytes documented as "reserved" whose meaning a SEQTRAK hardware test established (Chris, 2026-12-16).
HW_PARAMS = {
 ("sound_name", 0x65): {"id": "sound_type", "name": "Sound Type (device-set)", "encoding": "u7", "range": [0, 127], "default": 0,
                        "values": {"kind": "enum", "map": {"0": "(not set)", "1": "Drum", "2": "Synth", "3": "Drum Kit", "4": "DX"},
                                   "note": "Set by the SEQTRAK itself from sound_group and the track; a value sent here is ignored. 3 was seen on a drum kit edit buffer.",
                                   "confirmed": {"test": "P1, P4, P6", "on": "SEQTRAK, 2026-12-16"}}},
 ("sound_name", 0x66): {"id": "sound_group", "name": "Sound Group", "encoding": "u7", "range": [0, 2], "default": 0,
                        "values": {"kind": "enum", "labels": ["Drum", "Synth", "DX"],
                                   "note": "Selects which category list sound_category refers to (tables/sounds.json categories drum / synth / dx).",
                                   "confirmed": {"test": "P1, P4, P6: the SEQTRAK app files the sound by this byte", "on": "SEQTRAK, 2026-12-16"}}},
 ("sound_name", 0x67): {"id": "sound_category", "name": "Sound Category", "encoding": "u7", "range": [0, 127], "default": 0,
                        "values": {"kind": "number", "scale": 1, "offset": 1,
                                   "text": "Category No. in the Sound List minus 1, within the list chosen by sound_group (raw 5 with group Synth = Pad).",
                                   "confirmed": {"test": "P6: group 01, category 05 shown as Synth 1 / Pad in the SEQTRAK app", "on": "SEQTRAK, 2026-12-16"}}},
}

RANGE_OVERRIDES = {
 ("system_general", 0x02): [0, 2047], ("project_general", 0x76): [5, 300], ("project_general", 0x7A): [1, 128],
 ("project_general", 0x7C): [70, 186], ("sound_arpeggiator", 0x12): [0, 200], ("sound_arpeggiator", 0x14): [0, 200],
 ("sound_arpeggiator", 0x16): [68, 188], ("awm_element_osc", 0x27): [0, 415], ("sound_general", 0x17): [0, 255],
 ("sound_general", 0x24): [0, 12], ("sound_arpeggiator", 0x1E): [0, 8], ("sampler_sample", 0x60): [0x50, 0xFFFFFF],
 ("sampler_sample", 0x66): [0, 0xFFFFFF], ("sampler_sample", 0x6A): [0, 0xFFFFFF],
 ("awm_element_osc", 0x45): [0, 255], ("awm_element_osc", 0x47): [0, 255], ("awm_element_osc", 0x49): [0, 255], ("awm_element_osc", 0x4B): [0, 255],
}

# ---------------------------------------------------------------- availability notes
def availability(notes):
    n = clean(notes)
    out = {}
    m = re.search(r'Not available for ([A-Za-z/ ]+?) track', n)
    if m: out["not_for"] = [snake(x) for x in m.group(1).split('/')]
    m = re.search(r'Available for ([A-Za-z/ ]+?) track', n)
    if m: out["only_for"] = [snake(x) for x in m.group(1).split('/')]
    return out

# ---------------------------------------------------------------- main build
def build_address_map(rows):
    by = OrderedDict()
    for r in rows: by.setdefault((r['h'], r['m']), []).append(r)
    keymap = {(b[2], b[3]): b for b in BLOCKS}
    blocks_out = []
    unresolved = []
    for key, rs in by.items():
        bid, title, h, m, idx, group = keymap[key]
        params, i, prev_desc, reserved = [], 0, None, []
        while i < len(rs):
            r = rs[i]; off = int(r['l'], 16); name = clean(r['name'])
            # name strings: consecutive "<X> Name N" one-byte rows -> one string field
            mm = re.fullmatch(r'(.*?Name) (\d+)', name)
            if mm and r['size'] == 1:
                j = i
                while j < len(rs) and re.fullmatch(re.escape(mm.group(1)) + r' \d+', clean(rs[j]['name'])): j += 1
                n = j - i
                params.append({"id": snake(mm.group(1)), "name": mm.group(1), "offset": off, "size": n,
                               "encoding": "packed_8to7", "range": [0, 127], "default": 0,
                               "values": {"kind": "string", "length": n - (n + 7) // 8, "bytes": n,
                                          "text": "UTF-8 text, 8-to-7 packed (GAPS #36); length = max characters if the whole field is packed, terminated/padded with 00"},
                               "source": {"page": r['page']}})
                i = j; continue
            i += 1
            if name.lower() == 'reserved' and (bid, off) in HW_PARAMS:
                params.append(dict(HW_PARAMS[(bid, off)], offset=off, size=r['size'], source={"page": r['page'], "documented_as": "reserved"}))
                continue
            if name.lower() == 'reserved':
                db = [int(x, 16) for x in re.findall(r'\b[0-9A-F]{2}\b', clean(r['default']))]
                reserved.append({"offset": off, "size": r['size'], "default_bytes": (db + [0] * r['size'])[:r['size']]})
                continue
            lines = [clean(x) for x in r['name'].split('\n') if clean(x)]
            base = re.sub(r'\s+(MSB|LSB)$', '', lines[0]) if lines else name
            if clean(r['desc']) == '˶' and prev_desc is not None and not re.search(r'Parameter ?\d+|Template', base):
                r = dict(r, desc=prev_desc)
            desc_lines = [clean(x) for x in r['desc'].split('\n')]
            desc = clean(r['desc'])
            if desc != '˶': prev_desc = r['desc']
            enc = "u7"
            if r['size'] == 2:
                if 'bit3-0' in desc: enc = "u8_nibbles"
                elif re.search(r'Type MSB', r['name']): enc = "pair_msb_lsb"
                else: enc = "u14_7bit"
            elif r['size'] == 4:
                enc = "u16_nibbles" if 'bit3-0' in desc and 'bit2-0' not in desc else "u24_7bit"
            elif 'bit' in desc and re.search(r'bit\s?\d', desc):
                enc = "bitfield7"
            # raw range
            rng_lines = [clean(x) for x in r['range'].split('\n') if clean(x)]
            rng = None
            if enc == "u7" or enc == "bitfield7":
                pr = parse_range(r['range'])
                if pr: rng = [pr[0][0], pr[-1][1]]; allowed = pr
            elif enc in ("u14_7bit",) and len(rng_lines) == 2:
                a, b = parse_range(rng_lines[0]), parse_range(rng_lines[1])
                if a and b: rng = [(a[0][0] << 7) | b[0][0], (a[-1][1] << 7) | b[-1][1]]; allowed = None
                md = re.match(rf'\s*(\d+)\s*-\s*(\d+)', desc_lines[0] if 'bit6-0' not in desc_lines[0] else (desc_lines[1] if len(desc_lines) > 1 else ''))
                if md and rng and int(md.group(1)) >= rng[0] and int(md.group(2)) <= rng[1] and (bid, off) not in OVERRIDES:
                    rng = [int(md.group(1)), int(md.group(2))]
            elif enc == "u8_nibbles" and len(rng_lines) == 2:
                rng = [0, 255]
            elif enc == "pair_msb_lsb":
                rng = None
            if enc == "u7" and r['range'] and rng is None and r['range'].strip() not in ('',):
                unresolved.append((bid, hex(off), name, r['range']))
            if (bid, off) in RANGE_OVERRIDES: rng = RANGE_OVERRIDES[(bid, off)]
            # default
            dflt_txt = clean(r['default'])
            dbytes = [int(x, 16) for x in re.findall(r'\b[0-9A-F]{2}\b', dflt_txt.split('(')[0])]
            default = None
            if dbytes:
                if enc == "u14_7bit" and len(dbytes) == 2: default = (dbytes[0] << 7) | dbytes[1]
                elif enc == "u8_nibbles" and len(dbytes) == 2: default = (dbytes[0] << 4) | dbytes[1]
                elif enc == "u16_nibbles" and len(dbytes) == 4: default = (dbytes[0] << 12) | (dbytes[1] << 8) | (dbytes[2] << 4) | dbytes[3]
                elif enc == "u24_7bit" and len(dbytes) == 4: default = (dbytes[0] << 21) | (dbytes[1] << 14) | (dbytes[2] << 7) | dbytes[3]
                elif enc == "pair_msb_lsb" and len(dbytes) == 2: default = dbytes
                elif len(dbytes) == 1: default = dbytes[0]
                elif enc == "u14_7bit" and len(dbytes) == 1: default = dbytes[0]
            # values
            values = OVERRIDES.get((bid, off))
            pname = base
            if values is None:
                if re.search(r'Type$', base) and enc == "pair_msb_lsb":
                    values = {"kind": "effect_type"}
                elif re.search(r'Template Number$', base):
                    values = {"kind": "effect_template", "note": "Refer to Effect Parameter List / Effect Preset List; numbering of templates per effect type is not documented."}
                elif re.search(r'Parameter ?\d+$', base):
                    k = int(re.search(r'(\d+)$', base).group(1))
                    values = {"kind": "effect_param", "param_no": k, "note": "Meaning depends on the selected effect type; see tables/effect_params.json"}
                else:
                    if rng and enc in ("u7", "bitfield7"):
                        values = interpret(desc_lines[0] if enc == "u7" else desc, rng[0], rng[1])
                    elif rng and enc == "u14_7bit":
                        dl = [x for x in desc_lines if 'bit6-0' not in x]
                        values = interpret(' '.join(dl), rng[0], rng[1]) if dl else None
            if values is None:
                values = {"kind": "raw", "text": desc or None}
                if desc not in ('', '˶'): unresolved.append((bid, hex(off), pname, desc[:80]))
            p = {"id": snake(pname), "name": pname, "offset": off, "size": r['size'], "encoding": enc,
                 "range": rng, "default": default, "values": values, "source": {"page": r['page']}}
            if enc == "u7" and rng and 'allowed' in dir() and allowed and len(allowed) > 1:
                p["allowed"] = [list(a) for a in allowed]
            av = availability(r['notes'])
            if av: p["availability"] = av
            if clean(r['notes']): p["notes"] = clean(r['notes'])
            if dflt_txt and default is None: p["default_text"] = dflt_txt
            params.append(p)
        last = rs[-1]
        size = int(last['l'], 16) + last['size']
        # disambiguate duplicate ids inside a block
        seen = {}
        for p in params:
            if p['id'] in seen: p['id'] = f"{p['id']}_{p['offset']:02x}"
            seen[p['id']] = 1
        img = [0] * size
        for rv in reserved: img[rv['offset']:rv['offset'] + rv['size']] = rv['default_bytes']
        for p in params:
            if p['default'] is None: continue
            try: bs = encode(p['encoding'], p['default'])
            except Exception: continue
            if len(bs) == p['size']: img[p['offset']:p['offset'] + p['size']] = bs
        mx = mid_expr(m)
        blocks_out.append(OrderedDict([("id", bid), ("title", title), ("group", group),
            ("address", {"high": int(h, 16), "mid": {"const": mx["const"], "vars": mx["vars"], "expr": mx["expr"]}, "low": 0}),
            ("index", idx), ("size", size), ("bulk_byte_count", size + 4),
            ("pages", sorted({x['page'] for x in rs})),
            ("default_image", bytes(img).hex(' ').upper()),
            ("reserved", [r for r in reserved if any(r['default_bytes'])]), ("params", params)]))
    return blocks_out, unresolved

# ---------------------------------------------------------------- protocol (Data List pp.111-121)
def frame(*parts): return list(parts)
PROTOCOL = OrderedDict([
 ("source", SRC),
 ("manufacturer_id", 0x43),
 ("group_id", [0x7F, 0x1C]),
 ("model_id", 0x0C),
 ("device_number", {"description": "Low nibble n of the 3rd byte (0x1n, 0x0n, 0x2n, 0x3n). The Data List does not say which value the SEQTRAK answers to; n = 0 works on hardware (GAPS #39).", "range": [0, 15], "use": 0}),
 ("identity", OrderedDict([
   ("request", {"bytes": "F0 7E 0n 06 01 F7", "note": "n ignored"}),
   ("reply", {"bytes": "F0 7E 7F 06 02 43 00 41 64 06 mm 00 00 7F F7", "family_code": [0x64, 0x06],
              "version_byte": "mm = (version - 1.0) * 10, e.g. 1.5 -> 5"}),
 ])),
 ("messages", OrderedDict([
   ("parameter_change", {"direction": "both", "template": "F0 43 1n 7F 1C 0C ah am al dd... F7",
                          "note": "Parameters of size > 1 send all of their data bytes in one message."}),
   ("parameter_request", {"direction": "receive", "template": "F0 43 3n 7F 1C 0C ah am al F7",
                          "reply": "parameter_change"}),
   ("bulk_dump", {"direction": "both", "template": "F0 43 0n 7F 1C bh bl 0C ah am al dd... cc F7",
                  "byte_count": "bh,bl: 7-bit each, count = (bh<<7)|bl = number of bytes from Model ID up to (not including) the checksum = block size + 4",
                  "checksum": "cc = (-(sum of 0C, ah, am, al and all dd)) & 0x7F, so the 7-bit sum of those bytes plus cc is 0. The byte count is NOT included: confirmed on hardware (GAPS #35), although the Data List p.115 says it is. The reface DX Data List (Bulk Dump) documents the same rule."}),
   ("dump_request", {"direction": "receive", "template": "F0 43 2n 7F 1C 0C ah am al F7",
                     "note": "To dump one whole Project, Sound or Sampler Element, request its Bulk Header address (11 mm nn)."}),
 ])),
 ("transmit_switches", "SysEx is only transmitted when the System switch for that port is on: Legacy 00 00 0C, USB 00 00 10, Bluetooth 00 00 14 (all default Off). Receiving is not affected."),
 ("bulk", OrderedDict([
   ("header", {"address": "11 mm nn", "size": 0, "note": "Bulk Header and Footer frame a set of blocks. Blocks between them may arrive in any order and may be partial; an unrelated block makes the set invalid."}),
   ("footer", {"address": "12 mm nn"}),
   ("targets", [
     {"mm": 0x00, "target": "project_edit_buffer", "nn": [0, 0]},
     {"mm": 0x01, "target": "project_user", "nn": [0, 7], "label": "Project User 1, nn = project 0-7"},
     {"mm": 0x02, "target": "sound_edit_buffer", "nn": [0, 10], "label": "Sound Edit Buffer, nn = part 0-10; only blocks of part p == nn are valid"},
     *[{"mm": 0x03 + i, "target": "sound_user", "bank": i + 1, "nn": [0, 127], "label": f"Sound User {i + 1}, nn = program 0-127; blocks use part p = 0"} for i in range(16)],
     {"mm": 0x13, "target": "sampler_element_edit_buffer", "nn": [0, 6], "label": "Sampler Element Edit Buffer, nn = element 0-6"},
     *[{"mm": 0x14 + i, "target": "sampler_element_user", "bank": i + 1, "nn": [0, 127], "label": f"Sampler Element User {i + 1}; blocks use element 0"} for i in range(8)],
   ]),
   ("format_version_block", {"address": "00 7F 00", "byte_count": 8, "size": 4, "observed": [1, 1, 0, 0], "note": "Sent in every bulk set. Not documented; a SEQTRAK sent 01 01 00 00 (GAPS #37)."}),
 ])),
])

# What one Sound bulk dump contains (Data List p.120, "SOUND").
SOUND_PATCH = OrderedDict([
 ("description", "A Sound is everything a track's sound consists of. Read it with a Dump Request to 11 02 p (edit buffer of part p); store it with a bulk set Header 11 mm nn ... Footer 12 mm nn."),
 ("engines", OrderedDict([
   ("awm2", {"parts": [0, 1, 2, 3, 4, 5, 6, 7, 8], "label": "Drum tracks 1-7 and SYNTH 1/2 (AWM2 sample playback, up to 8 elements)",
             "blocks": ["sound_name", "sound_general", "sound_insertion_a", "sound_insertion_b", "sound_lfo", "sound_arpeggiator*", "awm_element_osc[e=0..7]", "awm_element_filter[e=0..7]"]}),
   ("fm", {"parts": [9], "label": "DX track (4-operator FM)",
           "blocks": ["sound_name", "sound_general", "sound_insertion_a", "sound_insertion_b", "sound_lfo", "sound_arpeggiator", "dx_common", "dx_operator[o=0..3]"]}),
   ("sampler", {"parts": [10], "label": "SAMPLER track (AWM2 elements on user waves)",
                "blocks": ["sound_name", "sound_general", "sound_insertion_a", "sound_insertion_b", "sound_lfo", "awm_element_osc[e=0..6]", "awm_element_filter[e=0..6]", "sampler_sample[e=0..6]"]}),
 ])),
 ("user_memory", "A Sound User dump contains sound_arpeggiator (at part 0) for SYNTH and DX sounds and none for drum sounds (GAPS #38): store it the same way. dx_common and dx_operator keep their fixed addresses 48 09 00 and 49 o9 00 in a user-memory set (GAPS #34)."),
 ("block_order", ["format_version", "sound_name", "sound_general", "sound_insertion_a", "sound_insertion_b", "sound_lfo", "sound_arpeggiator",
                  "awm_element_osc", "awm_element_filter", "dx_common", "dx_operator", "sampler_sample"]),
 ("notes", ["sound_arpeggiator exists only for parts 7-9 (Data List p.119); its own table says part 0-9 (see GAPS).",
            "Edit buffer: only blocks for part p == nn are accepted. User memory: blocks are addressed as part 0.",
            "An init patch is built from each parameter's 'default' in address_map.json."]),
])

# ---------------------------------------------------------------- effects
TYPE_ALIASES = {"UNI COMP DOWN": "UNIVERSAL COMPRESSOR DOWN", "UNI COMP UP": "UNIVERSAL COMPRESSOR UP",
                "PARALLEL COMP": "PARALLEL COMPRESSOR", "S PIRALIZER P": "SPIRALIZER P"}

def effect_param_values(p):
    """Interpret one effect parameter row: raw range from the 'Value' column plus a display rule."""
    v = p["value"].replace('–', '-')
    nums = [int(x) for x in re.findall(r'\d+', v)]
    out = {"raw_range": [nums[0], nums[-1]] if nums else None}
    if p["data_assign_table"]:
        ids = [int(x) for x in re.findall(r'\d+', p["data_assign_table"])]
        out["values"] = {"kind": "table", "table": "effect_data_assign/" + str(ids[0])}
        if len(ids) > 1: out["values"]["alternatives"] = ["effect_data_assign/" + str(i) for i in ids[1:]]
        return out
    if not nums: return out
    lo, hi = nums[0], nums[-1]
    rt = p["range"].replace('–', '-').replace('= ', '=')
    mb = re.fullmatch(r'([A-Z])63>([A-Z]) - \1=\2 - \1<\2(63)', rt)
    if mb and (lo, hi) == (1, 127):
        out["values"] = {"kind": "balance", "center": 64, "left": mb.group(1), "right": mb.group(2),
                         "text": "1 = " + mb.group(1) + "63>" + mb.group(2) + ", 64 = " + mb.group(1) + "=" + mb.group(2) + ", 127 = " + mb.group(1) + "<" + mb.group(2) + "63"}
        return out
    mo = re.fullmatch(r'Off, (\d+(?:\.\d+)?) - (\d+(?:\.\d+)?)', rt)
    if mo and lo == 0 and hi > 1:
        a, b = float(mo.group(1)), float(mo.group(2)); sc = (b - a) / (hi - 1)
        out["values"] = {"kind": "number", "scale": nice(round(sc, 6)), "offset": nice(round(a - sc, 6)), "special": {"0": "Off"}}
        return out
    mn = re.fullmatch(r'([A-G]#?-?\d) - ([A-G]#?-?\d)', rt)
    if mn and note_num(mn.group(1)) == lo and note_num(mn.group(2)) == hi:
        out["values"] = {"kind": "note", "convention": "C-2 = 0, C3 = 60"}; return out
    if rt == 'L63 - C - R63' and (lo, hi) == (1, 127):
        out["values"] = {"kind": "pan", "center": 64, "text": "L63 ... C ... R63"}; return out
    if rt == 'Off - On' and (lo, hi) == (0, 1):
        out["values"] = {"kind": "enum", "map": {"0": "Off", "1": "On"}}; return out
    ml = re.fullmatch(r'([A-Z]) - ([A-Z])', rt)
    if ml and ord(ml.group(2)) - ord(ml.group(1)) == hi - lo:
        out["values"] = {"kind": "enum", "map": {str(lo + i): chr(ord(ml.group(1)) + i) for i in range(hi - lo + 1)}}; return out
    labels = [x.strip() for x in rt.split(',')]
    if len(labels) == hi - lo + 1 and len(labels) > 1 and ' - ' not in rt:
        out["values"] = {"kind": "enum", "map": {str(lo + i): l for i, l in enumerate(labels)}}; return out
    rt = re.sub(r'(-?\d+(?:\.\d+)?)\s?(semitones|cent|deg)', r'\1[\2]', rt)
    vi = interpret(rt.replace('dB', '[dB]').replace('ms', '[ms]').replace('%', '[%]'), lo, hi)
    if vi and vi.get("kind") == "number": out["values"] = vi
    return out

def build_effects(lists_dir):
    E = json.load(open(os.path.join(lists_dir, "effect_params.json")))["effects"]
    T = json.load(open(os.path.join(lists_dir, "effect_types.json")))["types"]
    for t in T: t["name"] = TYPE_ALIASES.get(t["name"], t["name"])
    # resolve "n - m Same as the parameters shaded in gray in CROSS DELAY" (the shaded rows are CROSS DELAY 13-16, Data List p.65/87)
    cross = {e["block"]: e for e in E if e["title"] == "CROSS DELAY"}
    lists = []
    for e in E:
        params = {p["no"]: p for p in e["params"]}
        notes = []
        for n in e["notes"]:
            if "params" in n and "CROSS DELAY" in n["text"]:
                a, b = n["params"]; src = cross[e["block"] if e["block"] in cross else "single_master"]
                shaded = [q for q in src["params"] if 13 <= q["no"] <= 16]
                for k, q in zip(range(a, b + 1), shaded): params[k] = dict(q, no=k, inherited_from="CROSS DELAY #" + str(q["no"]))
            else:
                notes.append(n["text"])
        rows = []
        for k in sorted(params):
            q = params[k]
            if q["name"] in ("---", ""): continue
            row = OrderedDict([("no", k), ("name", clean(q["name"])), ("range_text", clean(q["range"])), ("value_text", q["value"])])
            row.update(effect_param_values(q))
            if q.get("default_slider"): row["default_slider"] = [int(x) for x in re.findall(r'\d+', q["default_slider"])]
            if q.get("inherited_from"): row["inherited_from"] = q["inherited_from"]
            row["page"] = e["page"]
            rows.append(row)
        names = [TYPE_ALIASES.get(n.strip(), n.strip()) for n in re.split(r', | / ', e["title"])]
        lists.append(OrderedDict([("block", e["block"]), ("types", names), ("page", e["page"]), ("notes", notes), ("params", rows)]))
    index = {(l["block"], n): i for i, l in enumerate(lists) for n in l["types"]}
    for t in T:
        t["param_list"] = {}
        if (("single_master", t["name"])) in index: t["param_list"]["single_master"] = index[("single_master", t["name"])]
        if (("send", t["name"])) in index: t["param_list"]["send"] = index[("send", t["name"])]
    return T, lists

def main():
    rows = json.load(open(sys.argv[1])); lists = sys.argv[2]; out = sys.argv[3]
    blocks, unresolved = build_address_map(rows)
    os.makedirs(out, exist_ok=True)
    am = OrderedDict([("$schema", "./schema/address_map.schema.json"), ("spec_version", "0.1.0"), ("source", SRC),
                      ("address_rule", "SysEx address of a parameter = [address.high, mid, address.low + offset], where mid = address.mid.const OR'ed with each index variable shifted left by its 'shift'."),
                      ("blocks", blocks)])
    with open(os.path.join(out, "address_map.json"), "w") as f: json.dump(am, f, ensure_ascii=False, indent=1); f.write("\n")
    with open(os.path.join(out, "encodings.json"), "w") as f: json.dump({"encodings": ENCODINGS}, f, ensure_ascii=False, indent=1); f.write("\n")
    with open(os.path.join(out, "protocol.json"), "w") as f: json.dump(PROTOCOL, f, ensure_ascii=False, indent=1); f.write("\n")
    with open(os.path.join(out, "sound_patch.json"), "w") as f: json.dump(SOUND_PATCH, f, ensure_ascii=False, indent=1); f.write("\n")
    with open(os.path.join(out, "midi.json"), "w") as f: json.dump(midi(), f, ensure_ascii=False, indent=1); f.write("\n")
    T, L = build_effects(lists)
    tdir = os.path.join(out, "tables"); os.makedirs(tdir, exist_ok=True)
    with open(os.path.join(tdir, "effect_types.json"), "w") as f:
        json.dump({"source": "Data List pp.61-63", "note": "param_list gives the index into effect_params.json 'lists' for the Single/Master and Send blocks. Type is sent as the (MSB, LSB) pair.", "types": T}, f, ensure_ascii=False, indent=1); f.write("\n")
    with open(os.path.join(tdir, "effect_params.json"), "w") as f:
        json.dump({"source": "Data List pp.64-88", "note": "Parameter n of an effect is written to '<slot> Parameter n' (2 bytes, u14_7bit). raw_range comes from the Value column.", "lists": L}, f, ensure_ascii=False, indent=1); f.write("\n")
    for u in unresolved: print("UNRESOLVED", u)
    print(len(blocks), "blocks", sum(len(b['params']) for b in blocks), "params")

if __name__ == '__main__':
    main()
