# Higher-level flows

How a program uses the spec to load, edit, create and store a SEQTRAK sound. This file has no code in any
programming language. It describes the steps and the exact bytes, so the flows can be implemented the same
way in a browser, on a microcontroller, in TouchOSC or in a plugin.

All byte values are hexadecimal. `n` is the device number (low nibble), shown as `0` in the examples.
Device number 0 works on hardware (see [GAPS.md](../spec/GAPS.md) #1 and #39). The examples were computed from the spec files and can be used as test vectors.

Contents:
1. [Building blocks](#1-building-blocks)
2. [Connect and identify](#2-connect-and-identify)
3. [Load the current sound of a track for editing](#3-load-the-current-sound-of-a-track-for-editing)
4. [Edit one parameter live](#4-edit-one-parameter-live)
5. [Create a new init sound](#5-create-a-new-init-sound)
6. [Store a sound to user memory](#6-store-a-sound-to-user-memory)
7. [Select a stored sound](#7-select-a-stored-sound)

---

## 1. Building blocks

### 1.1 Parameter address

For a parameter `P` in block `B` (both from `spec/address_map.json`) and the block's index variables
(`p` = part, `e` = element, `o` = operator, `n` = master effect number):

| byte | value |
|---|---|
| high | `B.address.high` |
| mid | `B.address.mid.const`, then for each entry `v` of `B.address.mid.vars`: OR in (value of `v.name`) shifted left by `v.shift` bits |
| low | `B.address.low + P.offset` |

Example: Filter Cutoff (`awm_element_filter`, offset `01`) of element 2 (`e = 1`) on SYNTH 1 (`p = 7`):
high `42`, mid `(1 << 4) OR 7 = 17`, low `01`.

### 1.2 Value to data bytes

A raw value becomes `P.size` data bytes according to `P.encoding` (rules in `spec/encodings.json`):

| encoding | bytes, most significant first |
|---|---|
| `u7`, `bitfield7` | `v` |
| `u14_7bit` | `v >> 7`, `v AND 7F` |
| `pair_msb_lsb` | `msb`, `lsb` (two separate numbers) |
| `u8_nibbles` | `v >> 4`, `v AND 0F` |
| `u16_nibbles` | `(v >> 12) AND 0F`, `(v >> 8) AND 0F`, `(v >> 4) AND 0F`, `v AND 0F` |
| `u24_7bit` | `(v >> 21) AND 07`, `(v >> 14) AND 7F`, `(v >> 7) AND 7F`, `v AND 7F` |
| `packed_8to7` (names) | groups of up to 8 bytes: one byte with the top bits of the next up-to-7 bytes, then those bytes with bit 7 cleared. ASCII "hats08" = `00 68 61 74 73 30 38 00`. The bit order of the first byte is not known yet (GAPS.md #36); for ASCII it is `00`. |

Decoding is the reverse. Before sending, check `P.range` (and `P.allowed` where present).

### 1.3 Raw value to display value

Use `P.values` (see the table in [spec/README.md](../spec/README.md#core-ideas-in-5-minutes)). Example: Filter
Cutoff Velocity Sensitivity raw `50` with `{kind: number, scale: 1, offset: -64}` shows as `+16`.

### 1.4 Messages

| message | bytes |
|---|---|
| Parameter Change | `F0 43 1n 7F 1C 0C ah am al <data bytes> F7` |
| Parameter Request | `F0 43 3n 7F 1C 0C ah am al F7` (answered by a Parameter Change) |
| Bulk Dump | `F0 43 0n 7F 1C bh bl 0C ah am al <data> cc F7` |
| Dump Request | `F0 43 2n 7F 1C 0C ah am al F7` (answered by Bulk Dumps) |

**Byte count:** `bh = count >> 7`, `bl = count AND 7F`, where `count` = number of data bytes + 4.
**Checksum:** add `0C`, `ah`, `am`, `al` and every data byte; `cc = (128 - (sum AND 7F)) AND 7F`.
The byte count `bh bl` is **not** part of the sum. The Data List says it is, but the SEQTRAK sends and expects
the sum without it (GAPS.md #35).
A received dump is valid when the same sum including `cc` is a multiple of 128.

Test vectors:

```
Bulk Header, sound edit buffer part 7:   F0 43 00 7F 1C 00 04 0C 11 02 07 5A F7   (captured from a SEQTRAK)
Bulk Footer, sound edit buffer part 7:   F0 43 00 7F 1C 00 04 0C 12 02 07 59 F7
Parameter Change, cutoff e=1 p=7 = 200:  F0 43 10 7F 1C 0C 42 17 01 01 48 F7
Parameter Request, same parameter:       F0 43 30 7F 1C 0C 42 17 01 F7
```

### 1.5 Bulk sets

A sound travels as a **bulk set**: a Bulk Header dump, a Format Version dump, the sound's blocks, and a
Bulk Footer dump. The header and footer address is `11 mm nn` / `12 mm nn`; `mm`/`nn` choose the destination
(`spec/protocol.json` → `bulk.targets`):

| mm | destination | nn |
|---|---|---|
| `02` | Sound edit buffer (what the track plays now) | part 0-10; blocks inside must use the same part |
| `03`-`12` | Sound User 1-16 | program 0-127; blocks inside use **part 0** |

Header and footer dumps have no data bytes (byte count 4).

When sending a set, leave a short gap (about 20 ms) between dumps so the SEQTRAK's MIDI input keeps up.
The Data List gives no timing; adjust after testing on a device.

### 1.6 Which blocks make up a sound

From `spec/sound_patch.json` and the track list in `spec/midi.json`:

| track | part `p` | engine | blocks (in this order) |
|---|---|---|---|
| KICK ... PERC 2 | 0-6 | AWM2 | sound_name, sound_general, sound_insertion_a, sound_insertion_b, sound_lfo, awm_element_osc ×8 (e 0-7), awm_element_filter ×8 |
| SYNTH 1, SYNTH 2 | 7, 8 | AWM2 | as above, plus sound_arpeggiator |
| DX | 9 | FM | sound_name, sound_general, sound_insertion_a, sound_insertion_b, sound_lfo, sound_arpeggiator, dx_common, dx_operator ×4 (o 0-3) |
| SAMPLER | 10 | AWM2 | sound_name, sound_general, sound_insertion_a, sound_insertion_b, sound_lfo, awm_element_osc ×7 (e 0-6), awm_element_filter ×7, sampler_sample ×7 |

Note: `dx_common` and `dx_operator` have a fixed part `9` in their address. The sampler blocks use part `A` (10).

---

## 2. Connect and identify

1. Open the MIDI input and output of the SEQTRAK (USB, Bluetooth or the 3.5 mm MIDI port).
2. Send Identity Request `F0 7E 00 06 01 F7`.
3. Expect `F0 7E 7F 06 02 43 00 41 64 06 mm 00 00 7F F7`. `64 06` identifies a SEQTRAK; firmware version =
   `1.0 + mm / 10`.
4. If nothing comes back to a SysEx request later on, the System switch "USB/Bluetooth/Legacy MIDI Transmit
   System Exclusive Message" may be Off (default). It can be turned on with a Parameter Change to `00 00 10`
   (USB), `00 00 14` (Bluetooth) or `00 00 0C` (Legacy) with data `01`. Ask the user before changing it.

## 3. Load the current sound of a track for editing

1. Pick the track; its part `p` is in `spec/midi.json` → `tracks`.
2. Send Dump Request to the sound edit buffer header: `F0 43 20 7F 1C 0C 11 02 pp F7`.
   Example for SYNTH 1: `F0 43 20 7F 1C 0C 11 02 07 F7`.
3. Receive Bulk Dumps until the Bulk Footer `12 02 pp` arrives. For each dump:
   1. Check the checksum (1.4). Discard the set if any dump fails.
   2. Find the block by `high` and by `mid` with its variables removed. Recover `e`/`o`/`p` from `mid`
      (`mid >> 4` and `mid AND 0F` for two-variable blocks).
   3. Store the data bytes as that block's current image.
   Ignore bulks whose address high byte is `0C`: the SEQTRAK can send these unasked, and they are undocumented
   (GAPS.md #45).
4. For each parameter of each received block, decode its bytes (1.2) and show its display value (1.3).
5. Keep the images: they are the editor's copy of the sound.

Which sound is selected on the track is not part of the dump. If needed, listen for Bank Select and Program
Change on the track's channel (sent when "Transmit Bank Select/Program Change" is On), and turn the numbers into a
sound name with `spec/midi.json` → `sound_number_to_bank` and `spec/tables/sounds.json` (mapping marked as assumed).

## 4. Edit one parameter live

1. Validate the new raw value against `P.range`.
2. Encode it (1.2) and send a Parameter Change to its address (1.1). The SEQTRAK applies it at once.
   While a slider or knob moves, send at most one Parameter Change every 30-50 ms, and always send the final value.
3. Update the editor's block image at `P.offset`.
4. To confirm, send a Parameter Request for the same address and compare the returned bytes.

Parameters that depend on others:
- **Effects.** An `effect_type` parameter selects the effect, then each `effect_param` slot means what
  `spec/tables/effect_params.json` says for that type (`effect_types.json` → `param_list`). After changing the
  type, read the block again: the SEQTRAK may reset the slots.
- **Availability.** Hide parameters whose `availability.not_for` includes the track's group (`drum`, `synth`,
  `dx`, `sampler`).

## 5. Create a new init sound

1. Choose the target track (part `p`) and its engine (1.6).
2. For every block of that engine, start from `B.default_image` (all documented defaults, reserved bytes included).
3. Apply the three init values that the Data List gives in its Notes column instead of the Default column.
   `default_image` does not include them:
   - `awm_element_osc` `element_assign` (offset `00`): `01` for element 1 (e 0), `00` for elements 2-8
     ("Init value for Element 2 - 8 is Off", Data List p.148).
   - `awm_element_osc` `trigger_gate_mode` (offset `08`): `01` (Gate) on SYNTH 1 and SYNTH 2 (Notes column, p.148).
   - `dx_operator` `level_output_level` (offset `13`): `00` for operators 2 and 3 (o 1, 2)
     ("Init value for Operator2/3 is 0", p.152).
4. Optional: set a name. Encode the text with `packed_8to7` (1.2) into `sound_name` from offset 0 and pad with
   `00`. Use plain ASCII until the bit order is known (GAPS.md #36). Set `sound_group` (offset `66`: 0 Drum,
   1 Synth, 2 DX) and `sound_category` (offset `67`: Sound List category No. − 1) so that the SEQTRAK app files the
   sound in the right category; left at `00 00` it is filed as Drum / Kick. The device sets `sound_type` (`65`)
   itself (GAPS.md #50).
5. Optional: change any parameter in the images (1.2).
6. Send the bulk set to the edit buffer of track `p`:
   1. Bulk Header `11 02 pp`.
   2. Format Version `00 7F 00` with 4 data bytes. Their meaning is undocumented; a SEQTRAK sends `01 01 00 00`
      (GAPS.md #37). Prefer the bytes received from the same SEQTRAK (flow 3):
      `F0 43 00 7F 1C 00 08 0C 00 7F 00 01 01 00 00 73 F7`.
   3. One Bulk Dump per block and element/operator, addressed with part `p`. Send every block of the engine,
      `sound_lfo` included: a block left out keeps the previous sound's values (GAPS.md #48).
   4. Bulk Footer `12 02 pp`.
   5. The SEQTRAK answers with an undocumented bulk at `01 20 00` that repeats the footer address, for example
      `F0 43 00 7F 1C 00 0A 0C 01 20 00 00 12 02 09 00 00 36 F7` (GAPS.md #46). Treat it as a receipt, not
      as part of the sound. With SysEx transmit On, Parameter Changes for the new values may follow (GAPS.md #47).
7. Read the sound back (flow 3) and compare it with what was sent.

Example dump (FM `dx_common` at defaults, block address `48 09 00`, 24 data bytes):

```
F0 43 00 7F 1C 00 1C 0C 48 09 00
   00 00 42 00 00 40 00 00 00 00 40 40 40 40 40 40 40 40 00 00 00 00 00 00
   21 F7
```

## 6. Store a sound to user memory

1. Have the sound's block images (from flow 3 or 5). Storing overwrites the user slot, so ask the user to
   confirm first.
2. Choose a user bank `1-16` and program `0-127`: `mm = 02 + bank`, `nn = program`.
3. Send the bulk set as in flow 5, but with header `11 mm nn`, footer `12 mm nn` and **part 0** in every
   block address. Include `sound_arpeggiator` (at part 0) for SYNTH and DX sounds and leave it out for
   drum sounds: that is what the SEQTRAK's own user-memory dumps contain (GAPS.md #38). The DX blocks `dx_common` and `dx_operator` keep their
   fixed addresses (`48 09 00`, `49 o9 00`) in a user-memory set (GAPS.md #43).
   Example header for User 1, program 5: `F0 43 00 7F 1C 00 04 0C 11 03 05 5B F7`.
4. Confirm by Dump Request to `11 mm nn` and comparing the result.
   Caution: a dump request for an empty user slot returns the blocks of the user slot read just before, under the
   requested header, so a reply alone does not show whether a slot is empty (GAPS.md #51). Ignore reserved bytes when comparing: the device sets
   `sound_type` (sound_name byte 65) itself and keeps some reserved bytes at 0 (GAPS.md #40, #41).

Whether this writes to permanent memory at once is not documented (GAPS.md #5).

## 7. Select a stored sound

Send on the track's MIDI channel (`spec/midi.json` → `tracks[].channel`): Bank Select MSB `3F` (CC `00`),
Bank Select LSB `1F + bank` (CC `20`; User 1-16 = `20`-`2F`), then Program Change `program`.
The SEQTRAK applies the bank when the Program Change arrives.
