# seqtrak-editor

The shared, language-neutral description of the Yamaha SEQTRAK's MIDI/SysEx protocol, for sound editors on any
platform (browser, microcontrollers, TouchOSC, DAW).

- [`spec/`](spec/README.md): the SysEx/MIDI spec as JSON, with schema, value tables and a list of documentation gaps.
- [`docs/flows.md`](docs/flows.md): language-neutral, step-by-step flows (load a sound for editing, edit live, create an init sound, store it, select it) with exact bytes and test vectors.
- `tools/`: build tooling only: the extractor that builds `spec/` from Yamaha's official Data List PDF, and a validator.

This repository contains specifications and documentation only. Editors (browser, microcontroller, TouchOSC, DAW)
live in their own repositories and implement the flows described here.

Only official Yamaha documentation is used as a source.
