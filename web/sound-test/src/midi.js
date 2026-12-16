// midi.js — thin Web MIDI wrapper for the test page.
// Web MIDI with SysEx works in Chrome, Edge and Opera, on https:// or http://localhost.

import { parseMessage, dumpRequest, hex } from './sysex.js';

export class Midi {
  constructor(log = () => {}) {
    this.log = log;
    this.access = null;
    this.input = null;
    this.output = null;
    this.listeners = new Set();
  }

  async open() {
    if (!navigator.requestMIDIAccess) throw new Error('This browser has no Web MIDI. Use Chrome or Edge.');
    this.access = await navigator.requestMIDIAccess({ sysex: true });
    this.access.onstatechange = () => this.onPortsChanged && this.onPortsChanged();
    return this.access;
  }

  ports() {
    return {
      inputs: [...this.access.inputs.values()],
      outputs: [...this.access.outputs.values()],
    };
  }

  /** Select ports by id; null clears. */
  use(inputId, outputId) {
    if (this.input) this.input.onmidimessage = null;
    this.input = inputId ? this.access.inputs.get(inputId) : null;
    this.output = outputId ? this.access.outputs.get(outputId) : null;
    if (this.input) {
      this.input.onmidimessage = (e) => {
        const bytes = Array.from(e.data);
        if (bytes[0] !== 0xf0) return; // this page only cares about SysEx
        this.log('in', bytes);
        const msg = parseMessage(bytes);
        for (const fn of this.listeners) fn(msg);
      };
    }
  }

  send(bytes) {
    if (!this.output) throw new Error('No MIDI output selected');
    this.log('out', bytes);
    this.output.send(bytes);
  }

  /**
   * Collect messages until `isLast(msg)` or until no message has arrived for `idleMs`.
   * Resolves with all messages received (it never rejects on timeout; the caller checks).
   */
  collect(isLast, { idleMs = 1500, maxMs = 10000 } = {}) {
    return new Promise((resolve) => {
      const got = [];
      let idle;
      const done = () => {
        clearTimeout(idle);
        clearTimeout(hard);
        this.listeners.delete(fn);
        resolve(got);
      };
      const fn = (msg) => {
        got.push(msg);
        clearTimeout(idle);
        if (isLast(msg)) done();
        else idle = setTimeout(done, idleMs);
      };
      idle = setTimeout(done, idleMs * 2);
      const hard = setTimeout(done, maxMs);
      this.listeners.add(fn);
    });
  }

  /** Dump request for the sound edit buffer of a part (11 02 nn). */
  async requestSound(part, device = 0) {
    const footer = (m) => m.type === 'bulk' && m.addr[0] === 0x12 && m.addr[1] === 0x02 && m.addr[2] === part;
    const wait = this.collect(footer);
    this.send(dumpRequest([0x11, 0x02, part], device));
    return (await wait).filter((m) => m.type === 'bulk');
  }

  /** Send messages with a small gap so the device's input buffer keeps up. */
  async sendAll(messages, gapMs = 20) {
    for (const m of messages) {
      this.send(m);
      await new Promise((r) => setTimeout(r, gapMs));
    }
  }
}

export { hex };
