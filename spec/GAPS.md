# What the official documents leave open

The spec is built only from Yamaha's *SEQTRAK Data List* (OS V2.00, published 01/2026) and *SEQTRAK User Guide*.
Below is everything those documents do not settle. Items marked **(assumed)** are encoded in the spec with a
`note`, and must be confirmed on hardware before anyone relies on them. Page numbers refer to the Data List (DL)
or User Guide (UG).

## Protocol

1. **Device number `n`.** Every SysEx message carries a device number in the low nibble of byte 3. The DL never
   says which value the SEQTRAK answers to, or whether it ignores it. Test with `n = 0` first.
2. **Format Version block (`00 7F 00`).** Every bulk set includes it (byte count 8, so 4 data bytes), but its
   contents are not documented (DL p.119-120).
3. **Name encoding.** Project, Sound and Sample names are "UTF8 (7-bit encoded)" (DL p.124, 140, 153). How
   UTF-8 bytes of 0x80 and above are packed into 7-bit data is not described. ASCII names work as plain bytes.
4. **SysEx transmit is off by default.** System `00 00 0C`/`10`/`14` (Legacy/USB/Bluetooth "Transmit System
   Exclusive Message") all default to Off. Whether *replies* to dump/parameter requests are blocked by these
   switches is not stated. Check before concluding the device is silent.
5. **Edit buffer vs. user memory.** Writing a Sound bulk to `11 03..12 nn` (Sound User 1-16) is documented as a
   receivable block, but not whether it is written to flash immediately, nor how it relates to the current project.
6. **Bulk ordering.** DL p.120 says blocks between header and footer "can be received regardless of their order" and
   "even if all of them are not transmitted". Whether a partial set leaves the rest of the sound untouched or
   reset to defaults is not stated.

## Address map

7. **Which parts have chord notes and an arpeggiator.** The base-address table (DL p.119) says parts 7-9; the block
   tables (DL p.136-139, 147) say "Part 1-10 (Drum, Synth, DX)". The spec follows p.119 (parts 7-9).
8. **LFO Box 2/3 destination.** Range printed as `00 - 45` (0-69) but described as 0-68 (DL p.146). The LFO
   destination table (DL p.155-156) has entries 0-23, 32-55 and 64-68 only.
9. **XA Control.** Range `00 - 07`, five labels (DL p.148). Values 5-7 undefined.
   **Resolved on hardware (T6):** 5-7 are accepted; MODX meaning A.SW Off / A.SW1 On / A.SW2 On, no audible function.
10. **Wave Number.** "1 - 4096" stored in 2 bytes with range `00 00 - 1F 7F` and default `00 01` (DL p.148).
    Whether raw value = Wave List No. or No. − 1 is not stated. **(assumed: raw = No.)** User waves: 1-2048.
    **Confirmed on hardware (T8):** raw = Wave List No.; the device changes raw 0 to 1.
11. **Sound number → Bank/Program.** The Sound List numbers Drum, Synth and DX sounds 1-2032 continuously
    (DL p.4-28) and Preset banks are MSB 63 / LSB 0-31. The mapping `lsb = (no-1)//128, program = (no-1)%128`
    is **(assumed)**. DrumKit banks (MSB 0x20+p) have no name list at all.
12. **Defaults outside their range.** Sampler Loop Length default 0 vs range 0x50-0xFFFFFF (DL p.154): 0 seems to mean
    "no sample".
13. **Master EQ frequencies** give only the endpoints (e.g. "32 - 2000[Hz]", raw 04-28; DL p.129). The spec points them
    at Effect Data Assign Table #3 (EQ Frequency), whose entries match those endpoints. **(assumed)**
14. **3-band EQ Low Gain** is printed "(12.00 - +12.00[dB])" (missing minus). Taken as -12..+12 dB like Mid/High.
15. **Master Tune unit.** "-102.4 - +102.3" with no unit (DL p.123). **(assumed: cents, 0.1 per step, centre 1024)**
16. **Swing Offset raw limits.** Project "-58 - 0 - +58" and Arpeggiator "-60 - 0 - +60" are 2-byte values with
    default `01 00` (=128). The spec assumes centre 128 and ±58/±60 steps. **(assumed)**

## Values documented as a range only (no real-world meaning)

17. **FM operator parameters** (DL p.152): EG Rate 1-4, EG Level 1-4, Keyboard Rate Scaling, Keyboard Level
    Scaling depths, LFO AMD, Level Velocity Sensitivity, Output Level, Feedback Level, **Freq. Coarse (0-31) and
    Fine (0-99)**: no ratio/Hz tables. Marked `"undocumented": true`. Fixed-mode frequency is not documented at all.
    **Partly resolved (T4, T5; reface DX Reference Manual p.3-4):** Coarse 0/1/2 = ratio 0.50/1.00/2.00, ratio range
    0.50-31.99, fixed range 1-9772 Hz (fixed ignores the key); level scaling break point is C3; feedback type 0 = saw,
    1 = square. The coarse/fine step formula is still unknown.
18. **DX PEG Level** "-48 - 0 - 48 ... +/- 4Oct" (DL p.152): step size between the two is unclear.
    **Resolved on hardware (T2; reface DX DL p.9):** 1 semitone per step, raw 64 = 0, 76 = +12, 88 = +24.
19. **DX algorithm diagrams** (DL p.161) are images; the spec has only "Algorithm 1-12".
20. **AWM filter**: Cutoff 0-255, HPF Cutoff 0-255, Filter Gain 0-255 have no Hz/dB mapping (DL p.150).
21. **Key-follow percentages**: "Pitch Key Follow Sensitivity", "Filter Cutoff Key Follow", "HPF Cutoff Key Follow"
    are 0-127 for "-200 - +200[%]" (DL p.149-151). The step is not stated (default 0x40 vs 0x60/0x4A suggests a
    non-linear or offset mapping).
    **Pitch Key Follow resolved (T7, on SYNTH 1; MODX+ Synthesizer Parameter Manual p.10):** linear, 32 steps per
    100 %, 64 = 0 %, 96 = +100 %. The two filter key follows are still untested.
22. **Q tables**: "0 - 31 (0.7 - 10.3)" for 3-band Mid Q and element EQ Q; per-step values not listed.
23. **Curves** "0-4" (Level Sens Key Curve, PEG/FEG Depth Velocity Sensitivity Curve) have no shape description.
24. **LFO / EG times** (0-127) have no millisecond tables.

## Effects

25. **Effect parameter slots**: SysEx has 24 parameter slots per effect; the Effect Parameter List documents 16
    (a few go to 17, 18 or 20). Slots above that are assumed unused.
26. **Effect Template Number** (`... Template Number`, 1 byte) is "Refer to Effect Parameter List", which has no
    template numbers. The Effect Preset List numbers presets per category, not per type. Relationship unknown.
27. **Uninterpreted effect values** (range text kept in `range_text`): LP-HP FILTER Cutoff (0-256-512) and Resonance,
    BIT CRUSHER Sample Rate (0-16383 → 0-100.00), BEAT REPEAT Play Speed, NOISE GATE+COMP+EQ attack/release,
    2 Band EQ "EQ2 Q" (printed "0.1 - -12.0").
28. **Table #23/#24** (Rev Hall/Room Time) are both listed for one parameter; which applies to which type is not stated.
29. **Table #40** is "(reserved)".

## MIDI channel messages (DL vs UG)

30. **CC 116 FM Algorithm**: DL 0-11, UG 0-127.
31. **CC 27 Arp Template**: DL 0-15, UG 0-16.
32. **CC 29 Arp Speed**: only three points given ("0:200% - 3:100% - 9:25%").
33. **CC 75 Decay/Release** targets different parameters per track type (DL p.108-110); there is no single SysEx equivalent.

## Sound storage

34. **DX blocks in a user-memory set.** DL p.120 says that in a Sound User bulk set "only the Part No. 0 is
    available", but `dx_common` (`48 09 00`) and `dx_operator` (`49 o9 00`) have the DX part (9) fixed in their
    address. How an FM sound is addressed when stored to user memory is not stated.
    **Resolved on hardware (#43):** they keep their fixed addresses.

## Hardware findings (SEQTRAK, Chris, 2026-12-16)

These come from the patch-synth-browser load/save checks on a real SEQTRAK. They override the readings above
where the two differ. `protocol.json`, `encodings.json`, `docs/flows.md` (1.4 and its hex examples) and
`spec/README.md` still describe the earlier readings and need updating.

35. **Bulk checksum covers model ID + address + data, not the byte count.** Captured replies:
    `F0 43 00 7F 1C 00 04 0C 11 02 07 5A F7` (`0C+11+02+07 = 26`, `128-26 = 5A`), and the `31 07 00` name block
    (`cc = 1D`, which also matches only this rule). Bulk sets sent with the byte count included in the sum were
    ignored, while Parameter Changes (no checksum) worked. The reface DX Data List (same `7F 1C` group, Bulk Dump)
    documents this rule: Model ID, Start Address, Data and checksum add up to 0 in the lower 7 bits.
36. **Name encoding (#3) is 8-to-7 packing.** "hats08" arrives as `00 68 61 74 73 30 38 00`: a byte holding the top
    bits of the next 7 bytes, then 7 bytes. Which bit belongs to which byte is still unknown, because ASCII leaves
    them all 0.
37. **Format Version (#2)** read from a SEQTRAK: `01 01 00 00`.
38. **The arpeggiator block in user memory depends on the sound.** User 16 slot 128 holding a drum sound ("kicks04")
    returned the header (`11 12 7F`), Format Version, `31 00`/`10`/`20`/`30`/`40`, `41 e0`, `42 e0` (e 0-7) and the
    footer, with no `31 5p` block. After a synth sound (BASS) was stored to the same slot, its dump did contain the
    arpeggiator block at part 0 (`31 50 00`). So: include `sound_arpeggiator` (part 0) for SYNTH and DX sounds, leave
    it out for drum sounds.
40. **Byte 0x65 of sound_name** (documented as reserved) is set by the device: 2 on SYNTH 1 sounds, 1 after a store
    into a slot that had held a drum sound. Possibly a sound-type marker; unconfirmed.
41. **Some reserved bytes stay 0.** The device keeps sound_lfo 0D/10/13 and awm_element_filter 04/09 at 0, even when
    the Data List defaults (0F, 02, 40) are sent.
39. **Device number (#1):** `n = 0` works for dump requests and parameter changes.
42. **The DX track has an LFO block.** DL p.119 lists sound_lfo for parts 0-8 and 10, but a dump of part 9 includes
    `31 49 00`, and a user slot holding an FM sound returns sound_lfo at part 0. sound_lfo is now listed for part 9
    and in the FM engine.
43. **DX blocks in user memory (#34):** dx_common and dx_operator keep their fixed addresses `48 09 00` and
    `49 o9 00` in a user-memory set. An FM sound stored that way dumped back with the same data.
44. **sound_name byte 0x65 looks like a sound-type marker (#40):** 1 on a drum sound, 2 on a synth sound, 4 on a DX
    sound. Unconfirmed.
45. **Unsolicited bulks at high address `0C` (undocumented).** After an init FM sound was sent to the DX track, and
    before the reply to its dump request, the device sent valid bulk dumps at `0C 12 00` and several at `0C 02 0F`
    (data starting `00 03 00 nn`, nn = chunk index). The payload looks like a list of sound entries with packed
    names and tags. The same happened after an init AWM2 sound was sent to SYNTH 1 (`0C 11 00`, `0C 01 0F`), so it
    is not DX-only. Neither the Data List nor the User Guide mentions high byte `0C`: programs should ignore these
    messages.
46. **Receipt after a bulk set (undocumented).** After the footer `12 02 09`, the SEQTRAK sent a bulk at `01 20 00`
    with 6 data bytes `00 12 02 09 00 00`: `F0 43 00 7F 1C 00 0A 0C 01 20 00 00 12 02 09 00 00 36 F7`. It repeats
    the footer address, so it looks like a receipt with a status byte (`00` probably means OK). The checksum
    follows #35. The meaning of the bytes is a guess.
47. **Parameter Change echoes after a bulk set.** With SysEx transmit On, the SEQTRAK then sent many Parameter
    Changes for the received values, including addresses with high byte `01` that are not documented
    (`01 19 33`, `01 19 30`, `01 10 20`).
48. **A block left out of a bulk set keeps its old values.** An init FM sound sent without `sound_lfo` read back
    with the previous sound's LFO (`31 49 00`), not the default image. An init sound must include every block.
49. **DX LFO Wave labels** (DL p.152 lists only Sin/Tri/Saw-Up for 0-6): values 3-6 are Saw Down, Square, S&H 8, S&H
    (reface DX Data List p.9). **Confirmed on hardware (T1, T3).**
50. **sound_name bytes 0x65-0x67 (documented as reserved) are identified** (tests P1, P4, P5, P6):
    `0x66` = sound group (0 Drum, 1 Synth, 2 DX), `0x67` = Sound List category No. − 1 in that group's list,
    `0x65` = type set by the device (1 Drum, 2 Synth, 3 Drum Kit on the edit buffer, 4 DX; values sent are ignored).
    The SEQTRAK app files a stored sound by `0x66`/`0x67` (group 1, category 5 = Synth 1 / Pad); with `00 00` it is
    filed as Drum / Kick. A Drum Kit sound stores to a user slot and reads back unchanged, filed as drum. This
    settles #40 and #44. They are now the parameters `sound_type`, `sound_group` and `sound_category`.
51. **A dump request for an empty user slot is not empty** (test P7). The SEQTRAK replies with a complete bulk set
    whose header and footer carry the requested slot (e.g. `11 12 31` for User 16 slot 50), but whose blocks are
    those of the user slot read or written just before. Reading slot 120 then empty slot 50 returned slot 120's
    sound; reading slot 121 then slot 50 returned slot 121's sound. A program cannot tell an empty slot from its
    reply alone. How to detect one is open.
