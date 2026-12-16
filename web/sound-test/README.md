# SEQTRAK sound test page

A browser page that shows and edits every AWM2 and FM (DX) sound parameter of the SEQTRAK over SysEx. It is a
test bench for the shared spec in [`/spec`](../../spec), not the final editor: everything it knows about
addresses, sizes, ranges, defaults and value tables comes from those JSON files, which were built from the
official Yamaha SEQTRAK Data List only.

What it does:

- **Read the current sound** of a track (the sound edit buffer `11 02 pp`) and show every parameter.
- **New init patch**: an AWM2 or FM sound at the Data List defaults (the spec's `default_image` per block,
  reserved bytes included), with the init rules the Data List gives as notes: element 1 on and elements 2-8 off,
  Trigger/Gate = Gate on synth tracks, and FM operators 2 and 3 at output level 0.
- **Edit**: every parameter, with live edit (one parameter change per move) or "send whole patch to track".
- **Store to a user slot** (`11 03..12 nn`, Sound User 1-16). This overwrites the slot on the SEQTRAK, so the page
  asks for confirmation first.
- **Import / export `.syx`** of a whole sound (header, blocks, footer).
- A **MIDI log** with every byte sent and received.

Scope: parts 0-9 (drum tracks, SYNTH 1/2, DX). The SAMPLER track, sequences, project, effects outside the sound
and the mixer are out of scope for now.

## Running it

Web MIDI with SysEx only works in Chrome or Edge, and only on `localhost` or `https`. There is no build step.
Serve the **repository root** (the page loads `/spec/...`):

```sh
cd seqtrak-editor
python3 -m http.server 8000
# open http://localhost:8000/web/sound-test/
```

Connect the SEQTRAK by USB, click **Enable MIDI**, allow SysEx when the browser asks, and pick the SEQTRAK ports.

Tests for the core modules (no browser or hardware needed):

```sh
node --test web/sound-test/test/*.test.mjs
```

## Code layout

| File | What it does |
|---|---|
| `src/codec.js` | Encodes and decodes one parameter value in a block's bytes (all spec encodings). |
| `src/sysex.js` | Builds and parses SysEx: parameter change, dump request, bulk dump, checksum. |
| `src/spec.js` | Loads the JSON spec; block and parameter addresses; display text for values. |
| `src/patch.js` | A sound as a set of block byte images: init, from received bulks, to bulks. |
| `src/midi.js` | Web MIDI wrapper: send, log, collect a bulk dump. |
| `src/app.js`, `index.html`, `style.css` | The page. |

`codec.js`, `sysex.js`, `spec.js` and `patch.js` have no browser dependencies, so they are the start of the
"seqtrak API" and can be ported to C++ for the microcontroller library.

## Hardware test checklist

The official documents leave some protocol details open (see [`spec/GAPS.md`](../../spec/GAPS.md)). The page is
built to answer them on a real SEQTRAK. Please note what you see for each step.

1. **Identity request.** Click it. Does the SEQTRAK answer? (Shows its family/model bytes in the log.)
2. **Device number** (GAPS #1). Leave it at 0 first. If the SEQTRAK ignores requests, try 1..15.
3. **SysEx transmit** (GAPS #4). It is Off by default. Click **Turn on USB SysEx transmit** (writes System
   `00 00 10` = 1). Turning a knob on the SEQTRAK should then show parameter changes in the log.
4. **Read the current sound** of SYNTH 1, then DX, then a drum track. Check the name and a few values against
   the SEQTRAK screen or app.
5. **Checksum mode.** After a read, the note above the editor says which checksum mode matched all blocks
   (`withModel` or `withoutModel`). Set the Checksum select to that mode before sending anything.
6. **Format Version** (GAPS #2). The same note shows the 4 data bytes if the SEQTRAK sent them. Please copy them here.
7. **Init patch to a track.** Pick SYNTH 1, click **New init patch**, then **Send whole patch to track**. Does
   it play a plain sound? Repeat with the DX track for the FM init.
8. **Live edit.** Turn on live edit and move a few sliders (filter cutoff, an FM operator level). Does the sound
   follow?
9. **Wave number base** (GAPS #10). Set element 1's wave to a known preset number and listen whether it is that
   wave or the one before it.
10. **Store to a user slot** (GAPS #5). Use a slot you do not need. Store the init patch, then load that user
    sound on the SEQTRAK. For FM, check whether the DX blocks (`48 09`, `49 o9`, which have no part in their
    address) end up in the user slot or only change the DX track.

## Known gaps

- Effect parameters show their raw value and the label from the effect's parameter list; data-assign tables
  give display text where the Data List has one. Some insertion types share one list, and a few lists have
  unnamed slots.
- Envelope times, LFO speeds and FM frequencies show raw values: the Data List gives no time or Hz tables.
- Names are sent one 7-bit character per byte; characters outside ASCII become `?` (GAPS #3).
