'use strict';
const $ = (id) => document.getElementById(id);
const icons = {
  screen: 'M3 4h18v13H3z M8 21h8 M12 17v4',
  download: 'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
  expand: 'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6',
  image: 'M3 4h18v16H3z M3 16l5-5 5 5 3-3 5 5 M16 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  sound: 'M3 9h4l5-4v14l-5-4H3z M16 8q4 4 0 8 M19 5q7 7 0 14',
  grid: 'M3 3h18v18H3z M3 9h18 M3 15h18 M9 3v18 M15 3v18',
  path: 'M6 6h11a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h10 M3 6a2 2 0 1 1 4 0 2 2 0 1 1-4 0 M17 18a2 2 0 1 1 4 0 2 2 0 1 1-4 0',
  minus: 'M5 12h14',
  plus: 'M5 12h14M12 5v14',
  focus: 'M12 2v5m0 10v5M2 12h5m10 0h5 M4 12a8 8 0 1 1 16 0 8 8 0 1 1-16 0',
  terminal: 'M4 6l6 6-6 6m9 0h7',
  pause: 'M8 5v14m8-14v14',
  play: 'M6 4l13 8-13 8z',
  clear: 'M3 6h18 M5 6l1 15h12l1-15M9 6V3h6v3 M10 10v7 M14 10v7',
  sliders: 'M3 6h4m4 0h10M3 18h10m4 0h4M7 3v6h4V3z M13 15v6h4v-6z',
  tap: 'M4 3l16 9-7 1 5 6-3 2-5-6-3 6z',
  hand: 'M6 13V6a1.5 1.5 0 0 1 3 0v6-8a1.5 1.5 0 0 1 3 0v8-7a1.5 1.5 0 0 1 3 0v7-5a1.5 1.5 0 0 1 3 0v8a6 6 0 0 1-6 6h-1q-3 0-5-3l-3-5q-1-3 3 0z',
  remote:
    'M7 6h10q3 0 4 8l.5 3q-.5 4-4 1l-2-3h-7l-2 3q-4 3-4-1l.5-3Q4 6 7 6z M6 10.5h4M8 8.5v4 M15 11h.2m2-2h.2',
  mic: 'M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1 M12 18v4',
  person: 'M10 5a2 2 0 1 1 4 0 2 2 0 1 1-4 0 M4 9l8 2 8-2 M12 11v4l-5 6m5-6 5 6',
  send: 'M3 10l18-7-7 18-3-8z M11 13 21 3',
  fault: 'M12 3l10 17H2z M12 9v4m0 3v.5',
  arrow: 'M5 19 19 5 M6 5h13v13',
};
function addIcon(node, name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', 17);
  svg.setAttribute('height', 17);
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.7');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS(svg.namespaceURI, 'path');
  line.setAttribute('d', icons[name]);
  svg.append(line);
  node.prepend(svg);
}
document.querySelectorAll('[data-icon]').forEach((el) => addIcon(el, el.dataset.icon));
for (const tab of document.querySelectorAll('#panels button')) {
  tab.onclick = () => {
    document.querySelector('main').dataset.panel = tab.dataset.panel;
    for (const item of tab.parentElement.children) item.setAttribute('aria-pressed', item === tab);
    if (!paused) $('timeline').scrollTop = $('timeline').scrollHeight;
  };
}
let state,
  error = '',
  errorDetail = '',
  links = '',
  displayedImage;
function warn(key, detail = '') {
  error = key;
  errorDetail = detail;
  const message = [t(key), detail].filter(Boolean).join(' · ');
  $('alert').textContent = [message, ...(state?.warnings || [])].filter(Boolean).join(' · ');
  $('alert').hidden = !$('alert').textContent;
}
function connection(on) {
  $('gwLinks').hidden = !on;
  $('connection').textContent = on ? t('Connected') : t('Disconnected. Retrying…');
  $('connection').classList.toggle('live', on);
  document.querySelectorAll('.controls button,.controls input').forEach((el) => (el.disabled = !on));
}
async function inject(payload) {
  try {
    const result = await fetch('./api/inject', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const reply = await result.json();
    if (!result.ok || !reply.ok) throw Error(reply.error || result.status);
    warn('');
    render(reply.state);
    if (payload.action === 'bev_obstacle') refreshMap();
    return true;
  } catch (e) {
    warn('Input failed', e.message);
    return false;
  }
}
const sliders = [
  [
    'soc',
    (s) => s.battery.soc_percent,
    (v) => +v.toFixed(1) + '%',
    (soc_percent) => ({ action: 'battery', soc_percent }),
  ],
  ['obsX', (s) => s.obstacle_x_m, (v) => v.toFixed(2) + ' m', (x_m) => ({ action: 'bev_obstacle', x_m })],
  [
    'depth',
    (s) => s.depth.distance_mm,
    (v) => v + ' mm',
    (distance_mm) => ({ action: 'depth_distance', distance_mm }),
  ],
].map(([id, read, format, payload]) => {
  const input = $(id + 'Slider');
  let editing = false;
  function show(value) {
    $(id + 'Val').textContent = value == null ? '—' : format(value);
    input.style.setProperty('--fill', ((input.value - input.min) / (input.max - input.min)) * 100 + '%');
  }
  input.oninput = () => {
    editing = true;
    show(+input.value);
  };
  input.onchange = async () => {
    await inject(payload(+input.value));
    editing = false;
  };
  input.onblur = input.onpointercancel = () => {
    editing = false;
  };
  return (s) => {
    if (editing) return;
    const value = read(s);
    if (value != null) input.value = value;
    show(value);
  };
});
document.querySelectorAll('[data-action]').forEach((button) => {
  button.onclick = () => {
    const action = button.dataset.action;
    const value = { action };
    if (action === 'posture') value.posture = button.value;
    if (action === 'screen_cover') value.covered = !state.screen.covered;
    if (action === 'depth_calib') value.enabled = !state.depth.calibrated;
    inject(value);
  };
});
$('asrForm').onsubmit = async (e) => {
  e.preventDefault();
  const text = $('asr').value.trim();
  if (text && (await inject({ action: 'asr', text })) && $('asr').value.trim() === text) $('asr').value = '';
};
$('expand').onclick = async () => {
  try {
    await $('display').requestFullscreen();
  } catch {
    warn('Full screen is unavailable in this browser.');
  }
};

// Filtering and clearing are local to this view. The exported audit remains complete.
const kinds = {
  runtime: 'App',
  http: 'HTTP',
  inject: 'Manual input',
  scenario: 'Scenario',
  operation: 'Action',
  screen: 'Display',
  teleop: 'Teleop',
  tts: 'Speech',
};
let paused = false,
  pausedEvents = null,
  clearedAt = 0,
  lastLog = '';
function eventSummary(ev) {
  if (ev.kind !== 'inject') return ev.summary;
  const [label, ...values] = ev.summary.split(' · ');
  if (label === 'Depth calibration' || label === 'Screen cover') values[0] = t(values[0]);
  return [t(label), ...values].join(' · ');
}
function timeline() {
  if (!state || (paused && lastLog)) return;
  const filter = $('filter').value;
  const list = (pausedEvents || state.timeline).filter((ev) => {
    const group = ['http', 'runtime'].includes(ev.kind)
      ? 'system'
      : ['inject', 'scenario'].includes(ev.kind)
        ? ev.kind
        : 'outputs';
    return ev.ts_ns > clearedAt && (!filter || group === filter);
  });
  const key = [filter, list.length, list.at(-1)?.ts_ns, clearedAt].join('/');
  if (key === lastLog) return;
  lastLog = key;
  const log = $('timeline');
  const nodes = list.map((ev) => {
    const row = document.createElement('div');
    row.className = 'event';
    row.dataset.type = ev.kind;
    const date = new Date(ev.ts_ns / 1e6);
    const stamp = date.toTimeString().slice(0, 8) + '.' + String(date.getMilliseconds()).padStart(3, '0');
    for (const [tag, value] of [
      ['time', stamp],
      ['strong', t(kinds[ev.kind] || ev.kind)],
      ['span', eventSummary(ev)],
    ]) {
      const cell = document.createElement(tag);
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  });
  if (!nodes.length) {
    const message = document.createElement('p');
    message.className = 'placeholder';
    message.textContent = filter ? t('No matching events') : t('Waiting for events');
    nodes.push(message);
  }
  const scroll = log.scrollTop;
  log.replaceChildren(...nodes);
  log.scrollTop = paused ? scroll : log.scrollHeight;
}
function setPaused(enabled) {
  if (enabled !== paused) pausedEvents = enabled ? state?.timeline || [] : null;
  paused = enabled;
  const button = $('pause');
  button.replaceChildren();
  addIcon(button, paused ? 'play' : 'pause');
  button.title = paused ? t('Resume scrolling') : t('Pause scrolling');
  button.setAttribute('aria-label', button.title);
  timeline();
}
$('filter').onchange = () => setPaused(false);
$('pause').onclick = () => setPaused(!paused);
$('clear').onclick = () => {
  clearedAt = state?.timeline.at(-1)?.ts_ns || 0;
  setPaused(false);
};
// The simulator serves the source, before the device worker rotates it into panel space.
const sample = $('sample'),
  liveImage = $('screenImg');
let sampleURL;
function screenInfo() {
  const local = !!sampleURL;
  const screen = state?.screen;
  const image = local ? sample : liveImage;
  const badge = $('screenBadge');
  badge.textContent = local
    ? t('Local preview')
    : screen?.covered
      ? t('Covered')
      : !image.hidden
        ? t('Active')
        : state?.expression
          ? t('System expression')
          : t('Idle');
  badge.parentElement.classList.toggle(
    'active',
    !local && !screen?.covered && (!image.hidden || !!state?.expression),
  );
  const meta = $('screenMeta');
  meta.hidden = image.hidden || !image.complete || !image.naturalWidth;
  const sizing = image.style.objectFit === 'cover' ? t('Center crop') : t('Fit image');
  meta.textContent = t('Original') + ' ' + image.naturalWidth + ' × ' + image.naturalHeight + ' · ' + sizing;
  $('sampleTools').hidden = !local;
}
function fitSample(crop) {
  sample.style.objectFit = crop ? 'cover' : 'contain';
  $('contain').setAttribute('aria-pressed', !crop);
  $('crop').setAttribute('aria-pressed', crop);
  screenInfo();
}
function endSample() {
  sample.hidden = true;
  sample.removeAttribute('src');
  if (sampleURL) URL.revokeObjectURL(sampleURL);
  sampleURL = null;
  $('imageError').hidden = true;
  screenInfo();
}
function imageError(message) {
  const node = $('imageError');
  node.dataset.message = message;
  node.textContent = t(message);
  node.hidden = false;
}
function tryImage(file) {
  if (!file) return;
  endSample();
  if (!['image/png', 'image/jpeg', 'image/gif'].includes(file.type) || file.size > 32 * 1024 ** 2) {
    imageError('Use a PNG, JPEG or GIF up to 32 MiB.');
    return;
  }
  sampleURL = URL.createObjectURL(file);
  sample.src = sampleURL;
  sample.hidden = false;
  fitSample(false);
}
sample.onerror = () => {
  endSample();
  imageError('Could not decode the image. Check the file.');
};
sample.onload = liveImage.onload = screenInfo;
$('tryImage').onclick = () => $('imageFile').click();
$('imageFile').onchange = (e) => {
  tryImage(e.target.files[0]);
  e.target.value = '';
};
$('screenFrame').ondragover = (e) => e.preventDefault();
$('screenFrame').ondrop = (e) => {
  e.preventDefault();
  tryImage(e.dataTransfer.files[0]);
};
$('contain').onclick = () => fitSample(false);
$('crop').onclick = () => fitSample(true);
$('resumeScreen').onclick = endSample;

function renderScreen(s) {
  const screen = s.screen,
    content = screen.content;
  const image = screen.has_image && content?.state !== 'ended';
  const id = image ? [s.run_id, content?.content_id, content?.generation, content?.index].join('/') : '';
  if (id !== displayedImage) {
    displayedImage = id;
    if (image) {
      liveImage.style.objectFit = content?.fit === 'cover' ? 'cover' : 'contain';
      liveImage.style.backgroundColor = '#' + (content?.background || '000000');
      liveImage.src = './api/screen/current?t=' + Date.now();
    } else liveImage.removeAttribute('src');
  }
  liveImage.hidden = !image;
  $('screenOverlay').hidden = !!image;
  $('screenText').textContent = s.expression?.name || t('Waiting for an image');
  $('cover').hidden = !screen.covered;
  screenInfo();
}
function render(s) {
  state = s;
  const services = Object.entries(s.gateway_urls);
  const current = JSON.stringify([services, s.http_states]);
  if (links !== current) {
    links = current;
    $('gwLinks').replaceChildren();
    for (const [name, url] of services) {
      if (s.http_states[name] !== 'ready') continue;
      const a = document.createElement('a');
      a.className = 'button';
      a.textContent = services.length === 1 ? t('Preview') : name;
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener';
      addIcon(a, 'arrow');
      $('gwLinks').append(a);
    }
  }
  $('appBadge').textContent = s.app_id;
  $('session').textContent = t('Run') + ' ' + s.run_id.slice(0, 8);
  $('transport').textContent = s.transport === 'tcp' ? 'TCP · 127.0.0.1' : 'Unix socket';
  $('readyBadge').textContent = services.length
    ? services.map(([name]) => name + ' · ' + t(s.http_states[name])).join('  ')
    : 'v' + s.app_version;
  $('report').download = s.app_id + '-report.json';
  warn(error, errorDetail);
  const light = s.ear_light;
  const rgb = [light.red, light.green, light.blue].join(', ');
  $('earRing').style.background = light.mode === 'OFF' ? '' : 'rgb(' + rgb + ')';
  $('earMode').textContent = light.mode === 'OFF' ? t('Off') : light.mode + ' · ' + rgb;
  $('actName').textContent = s.action ? s.action.name + ' · ' + s.action.components : '—';
  $('exprName').textContent = s.expression?.name || '—';
  $('headPos').textContent = 'P ' + s.head.pitch.toFixed(2) + '  Y ' + s.head.yaw.toFixed(2);
  $('ttsBox').textContent = s.last_tts?.text || t('No speech yet');
  renderScreen(s);
  for (const update of sliders) update(s);
  document.querySelectorAll('[data-action="posture"]').forEach((button) => {
    button.setAttribute('aria-pressed', button.value === s.posture);
  });
  document.querySelector('[data-action="screen_cover"]').setAttribute('aria-checked', s.screen.covered);
  document.querySelector('[data-action="depth_calib"]').setAttribute('aria-checked', !s.depth.calibrated);
  $('depthInfo').textContent =
    t('Center depth') + ' ' + s.depth.distance_mm + ' mm' + (s.depth.calibrated ? '' : ' · ' + t('Uncalibrated'));
  $('px').textContent = s.robot_pose.x.toFixed(2);
  $('py').textContent = s.robot_pose.y.toFixed(2);
  $('yaw').textContent = ((s.robot_pose.yaw * 180) / Math.PI).toFixed(1);
  timeline();
  draw();
}

const canvas = $('map'),
  scene = new MapScene(canvas);
const view = { bev: true };
let frame;
function draw() {
  if (frame || !state) return;
  frame = requestAnimationFrame(() => {
    frame = 0;
    scene.draw(state, view);
  });
}
function adjustZoom(value) {
  view.zoom = Math.max(0.25, Math.min(4, value));
  $('fit').textContent = Math.round(view.zoom * 100) + '%';
  $('out').disabled = view.zoom <= 0.25;
  $('in').disabled = view.zoom >= 4;
  draw();
}
function reset(top = !view.bev) {
  Object.assign(view, { panX: 0, panY: 0, azimuth: 0.5, elevation: 0.3, top });
  $('topView').setAttribute('aria-pressed', top);
  viewLabels();
  adjustZoom(1);
}
function viewLabels() {
  const top = view.top;
  $('topView').textContent = top ? '3D' : t('Top view');
  $('gesture').textContent = top ? t('Drag to pan · Scroll to zoom') : t('Drag to rotate · Right-drag to pan · Scroll to zoom');
}
function selectView(bev) {
  view.bev = bev;
  $('bevTab').setAttribute('aria-pressed', bev);
  $('odomTab').setAttribute('aria-pressed', !bev);
  $('reference').textContent = bev ? 'base_link' : 'odometry';
  $('topView').hidden = $('legend').hidden = !bev;
  reset();
  if (bev) refreshMap();
}
function move(dx, dy, pan) {
  if (view.top || pan) {
    view.panX += dx;
    view.panY += dy;
  } else {
    view.azimuth += dx * 0.009;
    view.elevation = Math.min(1.5, Math.max(0.12, view.elevation + dy * 0.008));
  }
  draw();
}
$('bevTab').onclick = () => selectView(true);
$('odomTab').onclick = () => selectView(false);
$('out').onclick = () => adjustZoom(view.zoom / 1.25);
$('in').onclick = () => adjustZoom(view.zoom * 1.25);
$('topView').onclick = () => reset(!view.top);
$('fit').onclick = $('reset').onclick = canvas.ondblclick = () => reset();
canvas.oncontextmenu = (e) => e.preventDefault();
canvas.onwheel = (e) => {
  e.preventDefault();
  adjustZoom(view.zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12));
};
canvas.onkeydown = (e) => {
  const delta = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, -12], ArrowDown: [0, 12] }[e.key];
  if (delta) move(...delta, e.shiftKey);
  else if (e.key === 'Home') reset();
  else if (e.key === '+' || e.key === '=') $('in').click();
  else if (e.key === '-') $('out').click();
  else return;
  e.preventDefault();
};
const pointers = new Map();
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, e);
};
canvas.onpointermove = (e) => {
  const last = pointers.get(e.pointerId);
  if (!last) return;
  pointers.set(e.pointerId, e);
  const other = Array.from(pointers.values()).find((p) => p.pointerId !== e.pointerId);
  if (other) {
    const distance = (p) => Math.hypot(other.clientX - p.clientX, other.clientY - p.clientY);
    adjustZoom((view.zoom * distance(e)) / Math.max(1, distance(last)));
  } else move(e.clientX - last.clientX, e.clientY - last.clientY, e.shiftKey || e.buttons !== 1);
};
canvas.onlostpointercapture = canvas.onpointercancel = canvas.onpointerup = (e) => pointers.delete(e.pointerId);

let fetching = false;
async function refreshMap() {
  if (fetching || document.hidden || !state) return;
  fetching = true;
  try {
    const res = await fetch('./api/bev');
    if (!res.ok) throw Error(res.status);
    scene.setGrid(await res.json());
    if (error === 'Could not load the map') warn('');
    draw();
  } catch (e) {
    warn('Could not load the map', e.message);
  } finally {
    fetching = false;
  }
}
reset();
loadRobot()
  .then((parts) => {
    scene.parts = parts;
    draw();
  })
  .catch((e) => warn('Could not load the model', e.message));
new ResizeObserver(draw).observe(canvas);
document.addEventListener('vpp-language-change', () => {
  connection($('connection').classList.contains('live'));
  links = lastLog = '';
  viewLabels();
  setPaused(paused);
  if (!$('imageError').hidden) imageError($('imageError').dataset.message);
  if (state) render(state);
});
connection(false);
const stream = new EventSource('./api/stream');
stream.onmessage = (e) => {
  const next = JSON.parse(e.data).state;
  const changed = state && next.run_id !== state.run_id;
  const initial = changed || !state || !$('connection').classList.contains('live');
  if (changed) {
    clearedAt = 0;
    lastLog = '';
    error = errorDetail = '';
    endSample();
    setPaused(false);
  }
  if (initial) connection(true);
  render(next);
  if (initial) refreshMap();
};
stream.onerror = () => connection(false);
setInterval(() => {
  if (view.bev && stream.readyState === EventSource.OPEN) refreshMap();
}, 1100);
