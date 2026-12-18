import { drawPreview } from "./preview.js";

const $ = (selector) => document.querySelector(selector);
const form = $('#settings');
const duration = form.elements.namedItem('duration');
const canvas = $('#preview');
const status = $('#status');
const progress = $('#progress');
const exportLink = $('#download');
const stopButton = $('#stop');
const background = new Image();
let job = null;
let media = null;
let busy = false;

function settings() {
  const values = {};
  for (const input of form.elements) {
    if (!input.name) continue;
    const keys = input.name.split('.');
    const leaf = keys.pop();
    let target = values;
    for (const key of keys) target = target[key] ??= {};
    target[leaf] = input.type === 'number' ? (input.value ? input.valueAsNumber : null) : input.value;
  }
  return values;
}

function paint() {
  const config = settings();
  drawPreview(canvas, config, $('#seek').valueAsNumber, config.duration ?? media?.duration,
    media ? background : null, paint);
}

async function api(url, options) {
  const response = await fetch(url, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

function postForm(url, field, value) {
  const body = new FormData();
  body.set(field, value);
  return api(url, { method: 'POST', body });
}

async function poll(id, activeStates, onUpdate) {
  for (;;) {
    const info = await api(`/jobs/${id}`);
    if (info.error) throw new Error(info.error);
    onUpdate?.(info);
    if (!activeStates.includes(info.state)) return info;
    await new Promise(resolve => setTimeout(resolve, 750));
  }
}

function setBusy(value) {
  busy = value;
  $('#render').disabled = value || !media;
  $('#upload').disabled = $('#youtube').disabled = $('#import button').disabled = value;
}

async function acquire(field, value) {
  if (busy) return;
  setBusy(true);
  status.textContent = field === 'url' ? 'Importing from YouTube…' : 'Uploading and reading media…';
  try {
    const { id } = await postForm('/jobs', field, value);
    const info = await poll(id, ['importing']);
    job = id;
    exportLink.hidden = progress.hidden = true;
    background.src = `/jobs/${job}/preview.jpg`;
    media = info;
    duration.required = info.kind === 'image';
    duration.placeholder = info.duration ? `Source: ${info.duration.toFixed(2)} s` : 'Required for images';
    status.textContent = info.kind === 'image'
      ? 'Image ready. Set a countdown duration.'
      : (info.has_audio ? 'Video ready.' : 'Video ready. This source is silent.');
    paint();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    $('#upload').value = '';
    setBusy(false);
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (busy || !media) return;
  setBusy(true);
  status.textContent = 'Rendering…';
  try {
    await api(`/jobs/${job}/render`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings()),
    });
    exportLink.hidden = true;
    progress.hidden = false;
    progress.value = 0;
    stopButton.disabled = false;
    const result = await poll(job, ['rendering', 'stopping'], (info) => {
      progress.value = info.progress ?? 0;
      status.textContent = info.state === 'stopping' ? 'Stopping…' : `Rendering… ${progress.value}%`;
    });
    if (result.state === 'stopped') {
      progress.hidden = true;
      status.textContent = 'Rendering stopped.';
    } else {
      exportLink.href = `/jobs/${job}/countdown.mp4`;
      exportLink.hidden = false;
      status.textContent = 'MP4 ready.';
    }
  } catch (error) {
    progress.hidden = true;
    status.textContent = error.message;
  } finally {
    stopButton.disabled = true;
    setBusy(false);
  }
});

stopButton.addEventListener('click', async () => {
  stopButton.disabled = true;
  try {
    await api(`/jobs/${job}/stop`, { method: 'POST' });
  } catch (error) {
    status.textContent = error.message;
    stopButton.disabled = !busy;
  }
});

async function uploadAsset(input, folder, target) {
  const file = input.files[0];
  if (!file) return;
  const message = $('#asset-status');
  message.hidden = false;
  message.textContent = `Uploading ${file.name}…`;
  input.disabled = true;
  try {
    const asset = await postForm(`/assets/${folder}`, 'file', file);
    for (const select of form.querySelectorAll(folder === 'logos' ? '[name$=".file"]' : '[name$=".font"]')) {
      select.add(new Option(asset.label, asset.name));
    }
    form.elements.namedItem(target).value = asset.name;
    message.textContent = `Added ${asset.label}.`;
    paint();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    input.value = '';
    input.disabled = false;
  }
}

$('#logo-upload').addEventListener('change', (event) => {
  uploadAsset(event.target, 'logos', `logos.${$('#logo-corner').value}.file`);
});
$('#font-upload').addEventListener('change', (event) => {
  uploadAsset(event.target, 'fonts', `${$('#font-layer').value}.font`);
});

$('#import').addEventListener('submit', (event) => {
  event.preventDefault();
  acquire('url', $('#youtube').value);
});
$('#upload').addEventListener('change', (event) => {
  if (event.target.files.length) acquire('file', event.target.files[0]);
});
const drop = $('#drop');
drop.addEventListener('dragover', (event) => {
  event.preventDefault();
  if (!busy) drop.classList.add('active');
});
drop.addEventListener('dragleave', () => drop.classList.remove('active'));
drop.addEventListener('drop', (event) => {
  event.preventDefault();
  drop.classList.remove('active');
  if (event.dataTransfer.files.length) acquire('file', event.dataTransfer.files[0]);
});
background.onload = paint;
form.addEventListener('input', paint);
$('#seek').addEventListener('input', paint);
paint();
