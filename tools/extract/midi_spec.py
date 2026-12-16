"""Channel-message part of the spec (Data List pp.2, 108-117; User Guide ch.18.3). Hand-transcribed and checked."""
from collections import OrderedDict

TRACKS = [
 {"track": 1, "name": "KICK", "group": "drum", "channel": 1, "part": 0, "engine": "awm2"},
 {"track": 2, "name": "SNARE", "group": "drum", "channel": 2, "part": 1, "engine": "awm2"},
 {"track": 3, "name": "CLAP", "group": "drum", "channel": 3, "part": 2, "engine": "awm2"},
 {"track": 4, "name": "HAT 1", "group": "drum", "channel": 4, "part": 3, "engine": "awm2"},
 {"track": 5, "name": "HAT 2", "group": "drum", "channel": 5, "part": 4, "engine": "awm2"},
 {"track": 6, "name": "PERC 1", "group": "drum", "channel": 6, "part": 5, "engine": "awm2"},
 {"track": 7, "name": "PERC 2", "group": "drum", "channel": 7, "part": 6, "engine": "awm2"},
 {"track": 8, "name": "SYNTH 1", "group": "synth", "channel": 8, "part": 7, "engine": "awm2"},
 {"track": 9, "name": "SYNTH 2", "group": "synth", "channel": 9, "part": 8, "engine": "awm2"},
 {"track": 10, "name": "DX", "group": "dx", "channel": 10, "part": 9, "engine": "fm"},
 {"track": 11, "name": "SAMPLER", "group": "sampler", "channel": 11, "part": 10, "engine": "awm2_sampler"},
]

def cc(n, name, rng, tx=True, rx=True, tracks="all", values=None, note=None, sysex=None):
    d = OrderedDict([("cc", n), ("name", name), ("range", rng), ("transmit", tx), ("receive", rx), ("tracks", tracks)])
    if values: d["values"] = values
    if note: d["note"] = note
    if sysex: d["sysex_equivalent"] = sysex
    return d

OFFSET64 = {"kind": "number", "scale": 1, "offset": -64, "text": "0:-64 - 64:0 - 127:+63 (relative offset)"}
CONTROL_CHANGES = [
 cc(0, "Bank Select MSB", [0, 127], note="Executed when the following Program Change arrives."),
 cc(32, "Bank Select LSB", [0, 127]),
 cc(5, "Portamento Time", [0, 127], tracks=["synth", "dx"], sysex="sound_general.portamento_time"),
 cc(6, "Data Entry MSB", [0, 127], tx=False, note="RPN only"),
 cc(38, "Data Entry LSB", [0, 127], tx=False, note="RPN only"),
 cc(7, "Track Volume", [0, 127], sysex="track_general.volume"),
 cc(10, "Pan", [0, 127], values={"kind": "pan", "center": 64}, sysex="track_general.pan"),
 cc(11, "Expression", [0, 127], tx=False),
 cc(20, "EQ High Gain", [40, 88], values={"kind": "number", "scale": 0.5, "offset": -32, "unit": "dB"}, note="40:-12dB - 64:0 - 88:+12dB"),
 cc(21, "EQ Low Gain", [40, 88], values={"kind": "number", "scale": 0.5, "offset": -32, "unit": "dB"}, note="40:-12dB - 64:0 - 88:+12dB"),
 cc(23, "Mute", [0, 127], tx=False, values={"kind": "threshold", "map": {"0-63": "Off", "64-127": "On"}}),
 cc(24, "Solo", [0, 11], tx=False, values={"kind": "enum", "map": {"0": "Off", **{str(i): f"Track {i}" for i in range(1, 12)}}}),
 cc(25, "Drum Pitch", [40, 88], tracks=["drum"], values={"kind": "number", "scale": 1, "offset": -64, "unit": "semitones"}),
 cc(26, "Mono/Poly/Chord", [0, 2], tracks=["synth", "dx"], values={"kind": "enum", "map": {"0": "Mono", "1": "Poly", "2": "Chord"}}, sysex="sound_general.mono_poly_mode"),
 cc(27, "Arp Template", [0, 15], tracks=["synth", "dx"], values={"kind": "table", "table": "arp_presets", "note": "0 = Off"}, note="User Guide says 0-16 (see GAPS)", sysex="sound_arpeggiator.arp_template"),
 cc(28, "Arp Gate", [0, 127], tracks=["synth", "dx"], note="0:0% - 127:200%"),
 cc(29, "Arp Speed", [0, 9], tracks=["synth", "dx"], note="0:200% - 3:100% - 9:25%; matches ARP Unit Multiply order reversed? not stated (see GAPS)"),
 cc(64, "Sustain Switch", [0, 127], tx=False),
 cc(65, "Portamento Switch", [0, 1], values={"kind": "enum", "map": {"0": "Off", "1": "On"}}, sysex="sound_general.portamento_switch"),
 cc(66, "Sostenuto", [0, 127], tx=False, values={"kind": "threshold", "map": {"0-63": "Off", "64-127": "On"}}),
 cc(71, "Filter Resonance", [0, 127], values=OFFSET64, sysex="sound_general.filter_resonance_width"),
 cc(73, "EG Attack Time", [0, 127], values=OFFSET64, sysex="sound_general.aeg_attack_time"),
 cc(74, "Filter Cutoff", [0, 127], values=OFFSET64, sysex="sound_general.filter_cutoff_frequency"),
 cc(75, "EG Decay/Release Time", [0, 127], values=OFFSET64, note="Synth/DX: AEG Decay/Release Offset; Drum: AEG Decay Time (Data List pp.108-109)"),
 cc(91, "Reverb Send", [0, 127], sysex="sound_general.reverb_send"),
 cc(94, "Delay Send", [0, 127], sysex="sound_general.variation_send"),
 cc(96, "Data Entry Increment", [127, 127], tx=False),
 cc(97, "Data Entry Decrement", [127, 127], tx=False),
 cc(102, "Master Effect 1 - Assigned Parameter 1", [0, 127], tracks="channel 1"),
 cc(103, "Master Effect 1 - Assigned Parameter 2", [0, 127], tracks="channel 1"),
 cc(104, "Master Effect 1 - Assigned Parameter 3", [0, 127], tracks="channel 1"),
 cc(105, "Master Effect 2 - Assigned Parameter 1", [0, 127], tracks="channel 1"),
 cc(106, "Master Effect 3 - Assigned Parameter 1", [0, 127], tracks="channel 1"),
 cc(107, "Single Effect - Assigned Parameter 1", [0, 127]),
 cc(108, "Single Effect - Assigned Parameter 2", [0, 127]),
 cc(109, "Single Effect - Assigned Parameter 3", [0, 127]),
 cc(110, "Send Reverb - Assigned Parameter 1", [0, 127], tracks="channel 1"),
 cc(111, "Send Reverb - Assigned Parameter 2", [0, 127], tracks="channel 1"),
 cc(112, "Send Reverb - Assigned Parameter 3", [0, 127], tracks="channel 1"),
 cc(113, "Send Delay - Assigned Parameter 1", [0, 127], tracks="channel 1"),
 cc(114, "Send Delay - Assigned Parameter 2", [0, 127], tracks="channel 1"),
 cc(115, "Send Delay - Assigned Parameter 3", [0, 127], tracks="channel 1"),
 cc(116, "FM Algorithm", [0, 11], tracks=["dx"], note="Data List 0-11; User Guide 0-127 (see GAPS)", sysex="dx_common.algorithm"),
 cc(117, "FM Modulation Amount", [0, 127], tracks=["dx"], sysex="sound_general.mod_amount_offset"),
 cc(118, "FM Modulator Frequency", [0, 127], tracks=["dx"], sysex="sound_general.freq_ratio_offset"),
 cc(119, "FM Modulator Feedback", [0, 127], tracks=["dx"], sysex="sound_general.feedback_offset"),
]

RPN = [
 {"lsb": 0x00, "msb": 0x00, "name": "Pitch Bend Sensitivity", "data": "MSB 0x00-0x18 = 0-24 semitones"},
 {"lsb": 0x01, "msb": 0x00, "name": "Master Fine Tune", "data": "{MSB,LSB} 00,00 - 40,00 - 7F,7F = -100 - 0 - +99.99 cent"},
 {"lsb": 0x02, "msb": 0x00, "name": "Master Coarse Tune", "data": "MSB 0x28-0x40-0x58 = -24 - 0 - +24 semitones"},
 {"lsb": 0x7F, "msb": 0x7F, "name": "RPN Reset"},
]

BANKS = [
 {"msb": 64, "lsb": [0, 0], "program": [0, 8], "type": "project", "memory": "User 1", "note": "Program 8 = temporary project; channel ignored"},
 {"msb": 63, "lsb": [0, 31], "program": [0, 127], "type": "drum_synth_dx_sound", "memory": "Preset 1-32"},
 {"msb": 63, "lsb": [32, 47], "program": [0, 127], "type": "drum_synth_dx_sound", "memory": "User 1-16"},
 {"msb": 62, "lsb": [0, 3], "program": [0, 127], "type": "sampler_element", "memory": "Preset 1-4", "note": "MIDI channel selects the element"},
 {"msb": 62, "lsb": [4, 11], "program": [0, 127], "type": "sampler_element", "memory": "User 1-8", "note": "Program 72-127 of User 8 are temporary areas for the sampler"},
 {"msb": "0x20 | p", "msb_range": [32, 38], "lsb": [0, 31], "program": [0, 127], "type": "drumkit_sound", "memory": "Preset 1-32", "note": "p = drum part 0-6; channel selects the element"},
 {"msb": "0x20 | p", "msb_range": [32, 38], "lsb": [32, 47], "program": [0, 127], "type": "drumkit_sound", "memory": "User 1-16"},
]

def midi():
    return OrderedDict([
        ("source", "Data List pp.2, 111-117, 162; User Guide ch.18.3"),
        ("tracks", TRACKS),
        ("note_range", [0, 127]),
        ("note_convention", "0 = C-2, 60 = C3, 127 = G8"),
        ("control_changes", sorted(CONTROL_CHANGES, key=lambda c: c["cc"])),
        ("rpn", RPN),
        ("bank_select", BANKS),
        ("sound_number_to_bank", {"inferred": True, "rule": "msb = 63, lsb = (no - 1) // 128, program = (no - 1) % 128",
                                  "note": "Sound List numbers run 1-2032 across Drum, Synth and DX (Data List pp.4-28) and Preset banks hold 32 x 128. The Data List does not state this mapping; verify on hardware."}),
    ])
