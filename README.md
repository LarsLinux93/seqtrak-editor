# seqtrak-editor

Sound editors for the Yamaha SEQTRAK on several platforms (browser, microcontrollers, TouchOSC, DAW), built on
one shared, language-neutral description of the instrument's MIDI/SysEx protocol.

- [`spec/`](spec/README.md): the SysEx/MIDI spec as JSON, with schema, value tables and a list of documentation gaps.
- `tools/`: the extractor that builds `spec/` from Yamaha's official Data List PDF, a reference Python codec and a validator.

Only official Yamaha documentation is used as a source.
