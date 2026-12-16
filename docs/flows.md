# SEQTRAK sound flows

How a program reads, creates, edits and stores a SEQTRAK sound, using only the SysEx spec in [`spec/`](../spec).
The steps are written for any language: a browser page, a microcontroller, a TouchOSC script or a DAW plug-in.
Byte values are hexadecimal. `n` is the device number (low nibble), `p` the part (track), `e` an AWM element
(0-7) and `o` an FM operator (0-3).

Scope: the AWM2 sounds (drum tracks 1-7 = parts 0-6, SYNTH 1/2 = parts 7-8) and the FM sound (DX = part 9).
The SAMPLER (part 10) is left out for now.

A working implementation of all five flows is the SEQTRAK driver in
[patch-synth-browser](https://github.com/LarsLinux93/patch-synth-browser) (`synths/seqtrak/`).

## 0. Building blocks

| Message | Bytes | Source |
|---|---|---|
| Parameter change | `F0 43 1n 7F 1C 0C ah am al dd.. F7` | `protocol.json` messages |
| Dump request | `F0 43 2n 7F 1C 0C ah am al F7` | |
| Bulk dump | `F0 43 0n 7F 1C bh bl 0C ah am al dd.. cc F7` | |
| Identity request | `F0 7E 0n 06 01 F7` | `protocol.json` identity |

- **Byte count** `(bh << 7) | bl` = block size + 4. Header and footer have size 0, so their count is 4.
- **Checksum** `cc = (0 - (sum of the bytes from bh up to the last data byte)) & 7F`. Whether the sum includes the
  model ID `0C` is not certain (GAPS). Check it in flow 1 and use the mode that matches from then on.
- **A sound is a set of blocks** framed by a bulk header `11 mm nn` and footer `12 mm nn` (both with no data).
  `sound_patch.json` lists the blocks of each engine. `address_map.json` gives each block's address, size,
  parameters and `default_image`.
- **Block addresses** come from `address.high`, `address.mid` (a constant plus variables shifted into it) and
  `address.low` = 0. For example, AWM element filter is `42 (e<<4 | p) 00`.

| Target of a set | Header | `nn` | Part used in block addresses |
|---|---|---|---|
| Sound edit buffer of track `p` | `11 02 pp` | `p` | `p` |
| Sound User bank `b` (1-16), program `k` (0-127) | `11 (02+b) kk` | `k` | `0` |

## 1. Load the sound a track plays now (for editing)

1. Optional: send the Identity request. A SEQTRAK answers with a Yamaha identity reply.
2. Send a dump request for the header address of the edit buffer: `F0 43 2n 7F 1C 0C 11 02 pp F7`.
3. Collect SysEx messages until the footer `12 02 pp` arrives. If nothing arrives for about 1.5 s, stop.
   - If nothing arrives at all, check the MIDI ports, then try other device numbers (GAPS #1).
4. For each bulk dump:
   - Check that the byte count matches the data length.
   - Check the checksum in both modes and note which mode matches.
5. Skip the header and the footer. Keep the Format Version block (`00 7F 00`, 4 bytes, content undocumented) as is.
6. For every other block, find it by address (`high`, then the constant part of `mid`), read its variables (`e`, `o`,
   `p`) from `mid`, and keep its data bytes **unchanged**, reserved bytes included.
7. Engine: FM if any `dx_` block arrived (or `p` = 9), otherwise AWM2.
8. Compare the blocks you got with the engine's block list in `sound_patch.json` and report any missing blocks.
9. To show a parameter, decode it from its block's bytes using its `offset`, `size` and `encoding`
   (`encodings.json`). Its `values` tell how to display it.

Keeping whole blocks (rather than only the decoded values) means anything undocumented survives a round trip.

## 2. Create a new "init" sound

1. Pick the engine from the target track: parts 0-8 are AWM2, part 9 is FM.
2. For every block in that engine's list in `sound_patch.json`, start from the block's `default_image`.
   - Skip `sound_arpeggiator` on parts 0-6 (it exists only for parts 7-9).
   - Repeat `awm_element_osc` and `awm_element_filter` for `e` = 0..7, and `dx_operator` for `o` = 0..3.
3. Apply the init rules that the Data List gives as notes rather than in the Default column:
   - AWM2: Element Assign on for element 1 only. Elements 2-8 are off.
   - AWM2 on SYNTH tracks: Trigger/Gate Mode = 1 (Gate).
   - FM: operators 2 and 3 have Output Level 0, so only operators 1 and 4 sound.
4. Write a name into `sound_name` (one 7-bit character per byte, padded with 00).

Nothing has been sent yet. Use flow 3 to hear it, or flow 5 to keep it.

## 3. Send a whole sound to a track

1. Send the header `11 02 pp`.
2. Send every block in `block_order` (from `sound_patch.json`), each addressed with part `p` where its address has
   one. DX blocks have no part in their address.
3. Send the footer `12 02 pp`.
4. Leave about 20 ms between messages so the SEQTRAK's input buffer keeps up.
5. To check what arrived, read the track back with flow 1.

The Format Version block is optional. Send it only if a read returned one, and only with the bytes that were read.

## 4. Edit one parameter live

1. Change the value in your copy of the block (encode it into the block bytes).
2. Send a parameter change to the parameter's own address: the block address with its variables, plus the
   parameter's `offset` in the low byte. The data bytes are the encoded value: 1 byte for `u7`, 2 for
   `pair_msb_lsb` and so on.
3. While a slider moves, send at most one message every 30-50 ms, then always send the final value.

To see edits made on the SEQTRAK itself, turn on "Transmit System Exclusive" for USB (System `00 00 10` = 1).
It is off by default (GAPS #4). The SEQTRAK then sends parameter changes. Find the block by the address, the
parameter by the low byte (offset), and update your copy.

## 5. Store a sound to user memory

This overwrites the user slot. Ask the user to confirm first.

1. Send the header `11 (02+b) kk` for User bank `b` (1-16), program `k` (0-127).
2. Send every block as in flow 3, but addressed with **part 0**.
3. Send the footer `12 (02+b) kk`.
4. The stored sound can then be selected as Bank MSB 63, LSB 31+b, program `k`.

Still open: DX blocks have no part in their address. Whether they are filed into the user slot or only change the
DX track has to be tested on a SEQTRAK (GAPS #5).

## Hardware checks still needed

These flows follow the Data List, but a few details can only be settled on a device: device number, checksum
mode, Format Version content, the wave number base (GAPS #10) and DX user-store addressing. Record the results in
`spec/GAPS.md` when they are known.
