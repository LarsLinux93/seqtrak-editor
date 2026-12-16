# SeqTrak SysEx spec

A machine-readable description of the Yamaha SEQTRAK MIDI/SysEx protocol, so that any program (browser, JUCE,
CLAP, Arduino, Lua/TouchOSC) can read and write every sound parameter and show its exact meaning: wave names,
EQ frequencies in Hz, effect types and their parameters, and so on.

**Source rule:** everything here comes from Yamaha's own *SEQTRAK Data List (OS V2.00)* and *User Guide*. No
third-party reverse-engineering. Every parameter carries the Data List page it came from (`source.page`).
A few value meanings come from other official Yamaha documents (reface DX, MODX/MODX+) and are used only after a
test on a SEQTRAK confirmed them: those values carry `confirmed` with the source document and the test.
What the documents leave open is listed in [GAPS.md](GAPS.md).

## Files

| File | Layer | What it holds |
|---|---|---|
| `protocol.json` | wire | Message frames (parameter change/request, bulk dump/request, identity), checksum rule, bulk header targets |
| `encodings.json` | wire | How a value becomes data bytes (`u7`, `u14_7bit`, `u8_nibbles`, ...) |
| `address_map.json` | wire + meaning | All 25 parameter blocks and 870 parameters: address, size, encoding, raw range, default, value meaning |
| `sound_patch.json` | model | Which blocks make up a sound for each engine (AWM2, FM, sampler) and how to read/store one |
| `midi.json` | channel | Tracks and MIDI channels, Control Change map (with SysEx equivalents), RPN, Bank Select/Program map |
| `tables/*.json` | lookup | Waves (2024), sounds (2424), effect types (95), effect parameter lists, effect value tables (#1-#64), EQ frequency tables, LFO destinations, arpeggio presets, effect presets |
| `schema/address_map.schema.json` | check | JSON Schema for `address_map.json` |

The raw protocol (bytes, addresses, encodings) is kept apart from meaning (`values`), so a microcontroller can
use only addresses and ranges while an editor also reads labels and units.

## Core ideas in 5 minutes

**Address.** A parameter lives at three address bytes `[high, mid, low]`:

```
high = block.address.high
mid  = block.address.mid.const | (each index variable << its shift)
low  = block.address.low + param.offset
```

Index variables are `p` (part/track 0-10), `e` (element), `o` (FM operator), `n` (master effect 3-6).
Example: AWM element 2 (`e=1`) of SYNTH 1 (`p=7`), Filter Cutoff (`awm_element_filter`, offset 0x01):
`high=0x42, mid=(1<<4)|7=0x17, low=0x01`.

**Value.** `param.range` and `param.default` are *raw* numbers after decoding the bytes with `param.encoding`.
`param.values` says what a raw number means:

| `kind` | meaning | display |
|---|---|---|
| `number` | linear | `raw * scale + offset` (+ `unit`); `special` names single raw values (e.g. `0: "Off"`) |
| `enum` | list | `labels[raw - range[0]]` or `map[raw]` |
| `note` | MIDI note | 0 = C-2, 60 = C3 |
| `pan` | pan | 64 = centre, 1 = L63, 127 = R63 |
| `table` | lookup | `table` names a file in `tables/` (`waves`, `eq2band_freq`, `effect_data_assign/3`, ...) |
| `bitfield` | flags | `bits` maps bit number → meaning |
| `string` | text | one character per byte, `length` bytes |
| `effect_type` | effect | (MSB, LSB) pair; look up in `tables/effect_types.json` |
| `effect_param` | effect | meaning depends on the selected type; see below |
| `raw` | unknown | the Data List gives no meaning; see GAPS.md |

`availability` lists track groups for which the Data List says a parameter is (not) available.

**Effects.** An insertion/master/send block stores the type as an (MSB, LSB) pair followed by up to 24
"Parameter n" slots (2 bytes each, `u14_7bit`). To show them: find the type in `tables/effect_types.json`, take
`param_list.single_master` (or `.send` for Send Reverb/Delay) as an index into `tables/effect_params.json` `lists`,
and use parameter `n`'s `raw_range` and `values`.

## Reading and writing a sound (summary; full steps in docs/flows.md)

1. Turn on SysEx transmit in the System block if the SEQTRAK does not answer (see GAPS.md #4).
2. **Read the sound on track `p`:** send Dump Request to the Bulk Header address of the sound edit buffer,
   `F0 43 20 7F 1C 0C 11 02 pp F7`. The SEQTRAK answers with a header, the blocks listed in `sound_patch.json`, and a footer.
3. **Change one parameter live:** Parameter Change `F0 43 10 7F 1C 0C ah am al <data bytes> F7`.
4. **Create an init sound:** every block has `default_image`, its full byte image with all documented defaults
   (reserved bytes included). Send Header `11 02 pp`, the default image of each block of that engine, Footer `12 02 pp`.
5. **Store to user memory:** send the same set with header `11 mm nn` where `mm = 0x03..0x12` (Sound User 1-16) and
   `nn` = program 0-127; inside a user-memory set the blocks are addressed as part 0. A user-memory dump holds the arpeggiator block
   (part 0) only for SYNTH and DX sounds (hardware finding, GAPS #38).

Bulk dump frame: `F0 43 0n 7F 1C bh bl 0C ah am al data... cc F7`, with byte count `(bh<<7)|bl = size + 4` and
checksum `cc = (-(0x0C + ah + am + al + sum(data))) & 0x7F`. The byte count is not summed: that is what the
SEQTRAK does, although the Data List says otherwise (GAPS.md #35).

Step-by-step flows with exact bytes and test vectors (connect, load, edit, create an init sound, store, select)
are in [docs/flows.md](../docs/flows.md). This repository deliberately contains no editor code: implementations
live in their own repositories and follow those flows.

## Generating code from the spec

The files are plain JSON with stable ids (`block.id`, `param.id` in snake_case), so a generator can emit:

- **C/C++:** `#define` or `constexpr` addresses and ranges per block/param; value tables as `const` arrays in flash.
- **JavaScript:** import the JSON directly.
- **Lua (TouchOSC):** convert the JSON to a Lua table once at build time.

For small microcontrollers, generate only the blocks you need: `tables/` is large (waves and sounds) and is only
needed for display names.

## Regenerating and checking

```
pip install -r tools/requirements.txt
tools/extract/build_all.sh /path/to/SEQTRAK_data_list_En_D0.pdf   # rebuild spec/ from the PDF
python3 tools/validate.py                                          # schema + consistency checks
```

The PDF is not stored in the repository. The extractor keeps the raw text of each table cell where the meaning was
not certain (`range_text`, `default_text`, `notes`), and hand-checked interpretations live in `OVERRIDES` in
`tools/extract/build_spec.py`, each with the Data List wording it encodes.

## Licence note

The repository is CC0, but the names, tables and descriptions in `spec/tables` and the parameter names are copied
from Yamaha's copyrighted Data List. Keep that in mind before making the repository public.
