// app.js — the test page UI. All protocol and data logic lives in the other modules.

import { loadSpec, TRACK_NAMES, trackGroup } from './spec.js';
import { Patch, engineForPart } from './patch.js';
import { Midi } from './midi.js';
import { parameterChange, identityRequest, splitSysex, parseMessage, hex } from './sysex.js';
import { isStringParam } from './codec.js';

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  for (const k of kids) if (k !== null && k !== undefined) e.append(k);
  return e;
};

// Algorithm paths, read from the chart on Data List p.161 ("a>b" = a modulates b).
const DX_ALGORITHMS = [
  '4>3>2>1', '3>2, 4>2, 2>1', '3>2>1, 4>1', '4>2>1, 4>3>1', '2>1, 3>1, 4>1', '1 alone; 4>3>2',
  '4>3, 3>1, 3>2', '2>1; 4>3', '4>1, 4>2, 4>3', '1 alone; 4>2, 4>3', '1, 2 alone; 4>3', '1 2 3 4 (all carriers)',
];

const state = { spec: null, midi: null, patch: null, tab: 'common', changed: new Set() };

// ---------- log ----------
function log(dir, bytes) {
  const line = el('div', { class: dir }, `${new Date().toLocaleTimeString()} ${dir === 'in' ? '<-' : dir === 'out' ? '->' : '!!'} ${Array.isArray(bytes) ? hex(bytes) : bytes}`);
  const box = $('log');
  box.append(line);
  while (box.childNodes.length > 400) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
}
const note = (text) => log('note', text);

function setStatus(text, kind = '') {
  $('status').textContent = text;
  $('status').className = `status ${kind}`;
}

const device = () => Number($('inp-device').value) & 0x0f;
const checksumMode = () => $('sel-checksum').value;

// ---------- connection ----------
function fillPorts() {
  const { inputs, outputs } = state.midi.ports();
  const fill = (sel, ports) => {
    const prev = sel.value;
    sel.replaceChildren(el('option', { value: '' }, '(none)'), ...ports.map((p) => el('option', { value: p.id }, p.name)));
    const guess = ports.find((p) => /seqtrak/i.test(p.name));
    sel.value = ports.some((p) => p.id === prev) ? prev : guess ? guess.id : '';
  };
  fill($('sel-in'), inputs);
  fill($('sel-out'), outputs);
  applyPorts();
}

function applyPorts() {
  state.midi.use($('sel-in').value || null, $('sel-out').value || null);
  const ok = state.midi.input && state.midi.output;
  setStatus(ok ? `Connected: ${state.midi.output.name}` : 'Pick a MIDI input and output', ok ? 'ok' : '');
}

async function enableMidi() {
  try {
    state.midi = new Midi(log);
    await state.midi.open();
    state.midi.onPortsChanged = fillPorts;
    state.midi.listeners.add(onUnsolicited);
    fillPorts();
  } catch (e) {
    setStatus(e.message, 'bad');
  }
}

/** Messages that arrive outside a request, e.g. parameter changes from turning a knob. */
function onUnsolicited(msg) {
  if (msg.type === 'identity') {
    note(msg.isSeqtrak ? `Identity: SEQTRAK, firmware byte ${msg.versionByte} (version ${msg.version.toFixed(1)})` : 'Identity reply from another device');
  }
  if (msg.type === 'parameter' && state.patch) {
    const hit = state.spec.identifyAddress([msg.addr[0], msg.addr[1], 0]);
    if (hit) note(`Device changed ${hit.block.id} ${JSON.stringify(hit.vars)} offset 0x${msg.addr[2].toString(16)} = ${hex(msg.data)}`);
  }
}

function requireOutput() {
  if (!state.midi || !state.midi.output) {
    alert('Enable MIDI and pick the SEQTRAK output first.');
    return false;
  }
  return true;
}

// ---------- loading ----------
async function readFromDevice() {
  if (!requireOutput()) return;
  const part = Number($('sel-part').value);
  setStatus(`Requesting ${TRACK_NAMES[part]}…`);
  const bulks = await state.midi.requestSound(part, device());
  if (!bulks.length) {
    setStatus('No reply. Check the device number, the MIDI ports, and the log.', 'bad');
    return;
  }
  const p = Patch.fromBulks(state.spec, bulks, part);
  const warnings = [];
  const badCount = bulks.filter((b) => !b.countMatches).length;
  const ck = Object.keys(bulks[0].checksumOk).map((mode) => `${mode}: ${bulks.filter((b) => b.checksumOk[mode]).length}/${bulks.length}`);
  warnings.push(`Received ${bulks.length} bulk messages. Checksums valid, ${ck.join(', ')}.`);
  if (badCount) warnings.push(`${badCount} messages have a byte count that does not match their length.`);
  const missing = p.missingBlocks();
  if (missing.length) warnings.push(`Missing blocks: ${missing.join(', ')}`);
  if (p.skipped.length) warnings.push(`Not used: ${p.skipped.map((s) => (Array.isArray(s) ? hex(s) : `${s.addr} (${s.reason})`)).join('; ')}`);
  if (!p.formatVersion) warnings.push('No Format Version block was received.');
  else warnings.push(`Format Version data: ${hex(p.formatVersion)}`);
  loadPatch(p, warnings);
  setStatus(`Read "${p.name}" from ${TRACK_NAMES[part]}`, 'ok');
}

function newInit() {
  const part = Number($('sel-part').value);
  const engine = engineForPart(part);
  loadPatch(Patch.init(state.spec, engine, part), [
    'Built from the Data List defaults. Nothing has been sent yet.',
  ]);
}

async function importSyx(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const msgs = splitSysex(bytes).map(parseMessage).filter((m) => m.type === 'bulk');
  const header = msgs.find((m) => m.addr[0] === 0x11);
  const part = header && header.addr[1] === 0x02 ? header.addr[2] : Number($('sel-part').value);
  const p = Patch.fromBulks(state.spec, msgs, part);
  loadPatch(p, [`Imported ${msgs.length} bulk messages from ${file.name}.`, ...p.missingBlocks().map((k) => `Missing block: ${k}`)]);
}

function loadPatch(p, warnings = []) {
  state.patch = p;
  state.changed.clear();
  state.tab = 'common';
  $('patch-panel').hidden = false;
  $('inp-name').value = p.name;
  $('patch-info').textContent = `${p.engine === 'fm' ? 'FM (4-op)' : 'AWM2'} · track ${TRACK_NAMES[p.part]} (part ${p.part}) · ${p.blocks.size} blocks`;
  $('patch-warnings').replaceChildren(...warnings.map((w) => el('div', {}, w)));
  renderTabs();
  renderEditor();
}

// ---------- editor ----------
function tabsFor(p) {
  const tabs = [['common', 'Common']];
  if (p.engine === 'fm') {
    tabs.push(['dx', 'FM common']);
    for (let o = 0; o < 4; o++) tabs.push([`op${o}`, `Operator ${o + 1}`]);
  } else {
    for (let e = 0; e < 8; e++) {
      const on = p.instance('awm_element_osc', { e }) && p.get('awm_element_osc', { e }, 'element_assign');
      tabs.push([`el${e}`, `Element ${e + 1}${on ? '' : ' (off)'}`]);
    }
  }
  return tabs;
}

function renderTabs() {
  $('tabs').replaceChildren(
    ...tabsFor(state.patch).map(([id, label]) =>
      el('button', { class: id === state.tab ? 'active' : '', onclick: () => { state.tab = id; renderTabs(); renderEditor(); } }, label),
    ),
  );
}

function renderEditor() {
  const p = state.patch;
  const t = state.tab;
  const sections = [];
  if (t === 'common') {
    for (const id of ['sound_general', 'sound_insertion_a', 'sound_insertion_b', 'sound_lfo', 'sound_arpeggiator']) {
      if (p.instance(id)) sections.push(renderBlock(id, {}));
    }
  } else if (t === 'dx') {
    const algo = p.get('dx_common', {}, 'algorithm');
    sections.push(el('p', { class: 'algo', id: 'algo-text' }, `Algorithm ${algo + 1}: ${DX_ALGORITHMS[algo] ?? '?'}  (carriers are the operators nothing points to)`));
    sections.push(renderBlock('dx_common', {}));
  } else if (t.startsWith('op')) {
    sections.push(renderBlock('dx_operator', { o: Number(t.slice(2)) }));
  } else if (t.startsWith('el')) {
    const e = Number(t.slice(2));
    sections.push(renderBlock('awm_element_osc', { e }), renderBlock('awm_element_filter', { e }));
  }
  $('editor').replaceChildren(...sections);
}

function renderBlock(blockId, vars) {
  const p = state.patch;
  const block = state.spec.block(blockId);
  const inst = p.instance(blockId, vars);
  if (!inst) return el('div', { class: 'block' }, el('h3', {}, `${block.title}: not in this patch`));
  const addr = state.spec.blockAddress(blockId, block.address.mid.vars.some((v) => v.name === 'p') ? { ...vars, p: p.part } : vars);
  let fxNames = null;
  const typeParam = block.params.find((x) => x.values.kind === 'effect_type');
  if (typeParam) fxNames = state.spec.effectParamNames(p.get(blockId, vars, typeParam.id));
  const rows = block.params.filter((x) => !isStringParam(x)).map((param) => renderParam(blockId, vars, param, fxNames));
  return el('div', { class: 'block' },
    el('h3', {}, `${block.title} `, el('code', {}, `${hex(addr)} · ${block.size} bytes · DL p.${block.pages.join(', ')}`)),
    el('div', { class: 'params' }, ...rows));
}

function paramLabel(param, fxNames) {
  if (param.values.kind === 'effect_param' && fxNames) {
    const fx = fxNames.find((x) => x.no === param.values.param_no);
    if (fx && fx.name !== '---') return `P${param.values.param_no}: ${fx.name}`;
    if (fx) return `P${param.values.param_no}: (unused)`;
  }
  return param.name;
}

function effectParamText(param, value, fxNames) {
  const fx = fxNames && fxNames.find((x) => x.no === param.values.param_no);
  if (!fx || !fx.data_assign_table) return String(value);
  return state.spec.formatTable(`effect_data_assign/${fx.data_assign_table}`, value);
}

function renderParam(blockId, vars, param, fxNames) {
  const p = state.patch;
  const value = p.get(blockId, vars, param.id);
  const available = state.spec.isAvailable(param, trackGroup(p.part));
  const key = `${blockId}|${JSON.stringify(vars)}|${param.id}`;
  const display = el('span', { class: 'val' });
  const showValue = (v) => {
    display.textContent = param.values.kind === 'effect_param' ? effectParamText(param, v, fxNames) : state.spec.format(param, v);
    display.title = `raw ${Array.isArray(v) ? v.join(' ') : v}`;
  };
  showValue(value);

  const commit = (v) => {
    p.set(blockId, vars, param.id, v);
    state.changed.add(key);
    row.classList.add('changed');
    showValue(v);
    if ($('chk-live').checked && state.midi && state.midi.output) {
      state.midi.send(p.parameterChangeFor(blockId, vars, param.id, p.part, device()));
    }
    if (param.values.kind === 'effect_type' || param.id === 'algorithm' || param.id === 'element_assign') {
      renderTabs();
      renderEditor();
    }
  };

  let ctl;
  const v = param.values;
  if (param.encoding === 'pair_msb_lsb' && v.kind === 'effect_type') {
    const slot = blockId.endsWith('_a') ? 'single' : null;
    const types = state.spec.effectTypes.filter((t) => !slot || t.assignable[slot]);
    const sel = el('select', { onchange: () => commit(sel.value.split(',').map(Number)) },
      ...types.map((t) => el('option', { value: `${t.msb},${t.lsb}` }, `${t.category === '--' ? '' : t.category + ' / '}${t.name}`)));
    sel.value = value.join(',');
    if (sel.value !== value.join(',')) sel.prepend(el('option', { value: value.join(','), selected: '' }, `unlisted ${hex(value)}`));
    ctl = sel;
  } else if (v.kind === 'enum' || (v.kind === 'table' && v.table === 'arp_presets')) {
    const [lo, hi] = param.range || [0, 127];
    const opts = [];
    for (let i = lo; i <= hi; i++) opts.push(el('option', { value: i }, `${i}: ${state.spec.format(param, i)}`));
    const sel = el('select', { onchange: () => commit(Number(sel.value)) }, ...opts);
    sel.value = value;
    ctl = sel;
  } else {
    const [lo, hi] = param.range || [0, 127];
    const num = el('input', { type: 'number', min: lo, max: hi, value });
    const rng = el('input', { type: 'range', min: lo, max: hi, value });
    num.addEventListener('change', () => {
      const n = Math.min(hi, Math.max(lo, Number(num.value) || 0));
      num.value = n;
      rng.value = n;
      commit(n);
    });
    rng.addEventListener('input', () => { num.value = rng.value; showValue(Number(rng.value)); });
    rng.addEventListener('change', () => commit(Number(rng.value)));
    ctl = el('span', { class: 'ctl' }, rng, num);
  }
  const tip = [
    `${param.id} · offset 0x${param.offset.toString(16).toUpperCase()} · ${param.size} byte(s) · ${param.encoding}`,
    `default ${Array.isArray(param.default) ? param.default.join(' ') : param.default}${param.range ? ` · range ${param.range.join('..')}` : ''}`,
    param.notes, v.note, v.text, available ? null : 'Not available on this track type (Data List)',
  ].filter(Boolean).join('\n');
  const row = el('div', { class: `param${available ? '' : ' na'}${state.changed.has(key) ? ' changed' : ''}`, title: tip },
    el('span', { class: 'name' }, paramLabel(param, fxNames)), el('span', { class: 'ctl' }, ctl), display);
  return row;
}

// ---------- sending ----------
async function sendToTrack() {
  if (!requireOutput()) return;
  const msgs = state.patch.toBulks({ kind: 'editBuffer', part: state.patch.part }, sendOpts());
  await state.midi.sendAll(msgs);
  note(`Sent ${msgs.length} messages to the edit buffer of ${TRACK_NAMES[state.patch.part]}. Read it back to check what arrived.`);
}

async function storeToUser() {
  if (!requireOutput()) return;
  const bank = Number($('sel-bank').value);
  const slot = Math.min(128, Math.max(1, Number($('inp-slot').value) || 1));
  const ok = confirm(`Overwrite User ${bank}, slot ${slot} on the SEQTRAK with "${state.patch.name}"?\n\nWhatever is stored there now is replaced and cannot be restored from this page.`);
  if (!ok) return;
  const msgs = state.patch.toBulks({ kind: 'user', bank, program: slot - 1 }, sendOpts());
  await state.midi.sendAll(msgs);
  note(`Stored "${state.patch.name}" to User ${bank} slot ${slot} (${msgs.length} messages). It should appear after the presets in sound select (Bank MSB 63, LSB ${31 + bank}, PC ${slot - 1}).`);
}

function sendOpts() {
  return { device: device(), checksumMode: checksumMode(), includeFormatVersion: $('chk-fv').checked };
}

function exportSyx() {
  const msgs = state.patch.toBulks({ kind: 'editBuffer', part: state.patch.part }, sendOpts());
  const blob = new Blob([new Uint8Array(msgs.flat())], { type: 'application/octet-stream' });
  const a = el('a', { href: URL.createObjectURL(blob), download: `${(state.patch.name || 'patch').replace(/[^\w-]+/g, '_')}.syx` });
  a.click();
  URL.revokeObjectURL(a.href);
}

// ---------- boot ----------
async function boot() {
  $('sel-part').replaceChildren(...TRACK_NAMES.slice(0, 10).map((n, i) => el('option', { value: i }, `${i + 1} ${n}`)));
  $('sel-part').value = 7;
  $('sel-bank').replaceChildren(...Array.from({ length: 16 }, (_, i) => el('option', { value: i + 1 }, `User ${i + 1}`)));
  try {
    state.spec = await loadSpec(async (path) => {
      const r = await fetch(`../../spec/${path}`);
      if (!r.ok) throw new Error(`spec/${path}: HTTP ${r.status}`);
      return r.json();
    });
  } catch (e) {
    setStatus(`Could not load the spec (${e.message}). Serve the repository root, not this folder.`, 'bad');
    return;
  }
  $('btn-midi').onclick = enableMidi;
  $('sel-in').onchange = applyPorts;
  $('sel-out').onchange = applyPorts;
  $('btn-identity').onclick = () => requireOutput() && state.midi.send(identityRequest());
  $('btn-sysex-tx').onclick = () => {
    if (!requireOutput()) return;
    const param = state.spec.block('system_general').params.find((x) => x.offset === 0x10);
    state.midi.send(parameterChange([0x00, 0x00, param ? param.offset : 0x10], [0x01], device()));
    note('Sent USB MIDI Transmit System Exclusive = On (System 00 00 10).');
  };
  $('btn-read').onclick = readFromDevice;
  $('btn-init').onclick = newInit;
  $('inp-import').onchange = (e) => e.target.files[0] && importSyx(e.target.files[0]);
  $('inp-name').onchange = () => {
    state.patch.set('sound_name', {}, 'sound_name', $('inp-name').value);
    if ($('chk-live').checked && state.midi && state.midi.output) {
      state.midi.send(state.patch.parameterChangeFor('sound_name', {}, 'sound_name', state.patch.part, device()));
    }
  };
  $('btn-send').onclick = sendToTrack;
  $('btn-store').onclick = storeToUser;
  $('btn-export').onclick = exportSyx;
  $('btn-clear').onclick = () => $('log').replaceChildren();
  setStatus('Spec loaded. Enable MIDI to connect.');
}

boot();
