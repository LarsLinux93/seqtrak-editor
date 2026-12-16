"""Internal helper for the build and validation scripts only (not a library for editors).

Turns values into data bytes per spec/encodings.json so build_spec.py can write default images and
validate.py can check them and the test vectors in docs/flows.md. Editors implement docs/flows.md themselves.
"""

def encode(enc, v):
    if enc in ("u7", "bitfield7", "ascii7_char"):
        return [v & 0x7F]
    if enc == "u14_7bit":
        return [(v >> 7) & 0x7F, v & 0x7F]
    if enc == "pair_msb_lsb":
        return [v[0] & 0x7F, v[1] & 0x7F]
    if enc == "u8_nibbles":
        return [(v >> 4) & 0x0F, v & 0x0F]
    if enc == "u16_nibbles":
        return [(v >> 12) & 0x0F, (v >> 8) & 0x0F, (v >> 4) & 0x0F, v & 0x0F]
    if enc == "u24_7bit":
        return [(v >> 21) & 0x07, (v >> 14) & 0x7F, (v >> 7) & 0x7F, v & 0x7F]
    raise ValueError(enc)

def decode(enc, b):
    if enc in ("u7", "bitfield7", "ascii7_char"):
        return b[0]
    if enc == "u14_7bit":
        return (b[0] << 7) | b[1]
    if enc == "pair_msb_lsb":
        return [b[0], b[1]]
    if enc == "u8_nibbles":
        return (b[0] << 4) | b[1]
    if enc == "u16_nibbles":
        return (b[0] << 12) | (b[1] << 8) | (b[2] << 4) | b[3]
    if enc == "u24_7bit":
        return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]
    raise ValueError(enc)

def checksum(data):
    """Bulk checksum over model ID, address and data (NOT the byte count; hardware finding, GAPS #35)."""
    return (-sum(data)) & 0x7F

def mid_byte(block, **idx):
    m = block["address"]["mid"]["const"]
    for v in block["address"]["mid"]["vars"]:
        m |= idx[v["name"]] << v["shift"]
    return m

def parameter_change(block, param, value, device=0, **idx):
    addr = [block["address"]["high"], mid_byte(block, **idx), block["address"]["low"] + param["offset"]]
    return [0xF0, 0x43, 0x10 | device, 0x7F, 0x1C, 0x0C] + addr + encode(param["encoding"], value) + [0xF7]

def parameter_request(block, param, device=0, **idx):
    addr = [block["address"]["high"], mid_byte(block, **idx), block["address"]["low"] + param["offset"]]
    return [0xF0, 0x43, 0x30 | device, 0x7F, 0x1C, 0x0C] + addr + [0xF7]

def bulk_dump(addr, data, device=0):
    count = len(data) + 4
    summed = [0x0C] + list(addr) + list(data)
    return [0xF0, 0x43, 0x00 | device, 0x7F, 0x1C, (count >> 7) & 0x7F, count & 0x7F] + summed + [checksum(summed), 0xF7]

def dump_request(addr, device=0):
    return [0xF0, 0x43, 0x20 | device, 0x7F, 0x1C, 0x0C] + list(addr) + [0xF7]
