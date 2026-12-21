import { language, locale, t } from './i18n.js';

const $ = id => document.getElementById(id);
const dash = '—';
const interval = 1000 * Number(document.body.dataset.refresh);
const busy = new Set();
let state, timer, notice, tab = 'all', revision = 0;
let view = localStorage.getItem('view') || 'large';

function el(tag, cls = '', ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children);
  return node;
}
function button(label, action, cls = '', disabled = false) {
  const b = el('button', cls, label);
  b.type = 'button';
  b.disabled = disabled;
  b.onclick = action;
  return b;
}
const row = (name, value) => el('div', 'row', el('span', 'muted', name), el('span', '', value ?? dash));
const title = d => d.alias || d.device_name || d.hostname || d.model || d.ip;
const date = s => s ? new Date(s).toLocaleString(locale) : dash;
const measure = (v, unit) => v == null ? dash : `${Number(v).toLocaleString(locale, {maximumFractionDigits: 2})} ${unit}`;
const duration = s => s == null ? dash : `${Math.floor(s / 86400)}d ${Math.floor(s / 3600) % 24}h ${Math.floor(s / 60) % 60}m`;
const path = d => `api/device/${d.ip}`;
const issues = d => d.health_issues.map(t).join(' · ');
const firmware = d => [d.firmware_current || dash, d.firmware_latest].filter(Boolean).join(' → ');
const web = d => `${t(d.web_auth_required ? 'auth' : d.web_status || 'unknown')} · ${d.web_code ?? dash} · ${measure(d.web_latency_ms, 'ms')}`;

function toast(text, error = false) {
  const node = $('toast');
  ($('modal').open ? $('modal') : document.body).append(node);
  node.textContent = text;
  node.className = error ? 'danger' : '';
  node.hidden = false;
  clearTimeout(notice);
  notice = setTimeout(() => node.hidden = true, error ? 6500 : 3000);
}

async function request(url, method = 'GET', body) {
  const response = await fetch(url, {
    method, signal: AbortSignal.timeout(method === 'GET' ? 15000 : 240000),
    headers: body ? {'Content-Type': 'application/json'} : {},
    body: JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok || data.success === false) throw new Error(data.error || data.message || `HTTP ${response.status}`);
  return data;
}

async function send(url, method = 'POST', data, close = false, ip) {
  if (ip && busy.has(ip)) return;
  if (ip) busy.add(ip);
  if (close) $('modal').close();
  render();
  try {
    const result = await request(url, method, data);
    toast(result.ok && method === 'POST' ? t('queued') : t('ok'));
  } catch (e) {
    toast(`${t('failed')}: ${e.message}`, true);
  } finally {
    busy.delete(ip);
    load();
  }
}

async function load() {
  const version = ++revision;
  clearTimeout(timer);
  try {
    const next = await request('api/devices');
    if (version !== revision) return;
    if (state && next.events[0] && next.events[0].at !== state.events[0]?.at && $('toast').hidden) {
      toast(`${t('notifications')}: ${t(next.events[0].kind)} · ${next.events[0].uid}`);
    }
    state = next;
    $('warning').hidden = !state.job_error;
    $('warning').textContent = `${t('failed')}: ${state.job_error}`;
    render();
  } catch (e) {
    if (version !== revision) return;
    $('warning').textContent = `${t('failed')}: ${e.message} · ${t('stale')}`;
    $('warning').hidden = false;
  } finally {
    if (version === revision) {
      const active = state?.job || state?.devices.some(d => d.pending);
      timer = setTimeout(load, active ? 1000 : Math.min(interval, 30000));
    }
  }
}

function card(d) {
  const pending = busy.has(d.ip) || d.pending;
  const head = el('div', 'head',
    el('div', '', el('h3', '', title(d)), el('small', '', `${d.ip} · ${d.model || dash} · Gen ${d.generation ?? dash}`)),
    el('span', `badge ${d.status}`, pending ? t('pending') : `● ${t(d.status)}`));
  const readings = el('div', 'readings');
  for (const [k, v] of [['power', measure(d.total_power_w, 'W')], ['energy', measure(d.energy_wh, 'Wh')], ['health', measure(d.health_score, '%')]]) {
    readings.append(el('div', '', el('small', '', t(k)), el('strong', k === 'health' ? d.health_level : '', v)));
  }
  const article = el('article', 'card', head, readings);
  if (d.last_seen && (!d.online || d.error)) article.append(el('small','warn',`${t('stale')} · ${date(d.last_seen)}`));
  if (view === 'large' || $('sort').value === 'firmware_current') {
    article.append(row(t('firmware'), `${firmware(d)} · ${t(d.firmware_status)}`));
  }
  if (view === 'large') {
    article.append(row('Wi-Fi', measure(d.wifi_rssi, 'dBm')), row('Ethernet', d.eth_ip),
      row(t('uptime'), duration(d.uptime)), row('Web UI', web(d)));
  }
  if (d.health_issues.length) article.append(el('div', 'problems', issues(d)));
  if (tab === 'issues') {
    for (const key of ['availability', 'connectivity', 'completeness']) article.append(row(t(key), measure(d[key], '%')));
    article.append(row(t('recent'), `${d.incidents_24h.restarts} / ${d.incidents_24h.outages}`));
    article.append(row(t('maintenance'), t(d.maintenance)));
    for (const msg of [d.error, d.config_error, d.firmware_error, d.web_error]) {
      if (msg) article.append(el('small', 'danger', msg));
    }
  }
  if (d.switches.length) {
    const channels = el('div', 'channels');
    for (const sw of d.switches) {
      const label = sw.name ? `${sw.name} (${sw.id})` : `${t('channel')} ${sw.id}`;
      const action = sw.is_on ? 'off' : 'on';
      const control = button(sw.is_on ? 'ON' : 'OFF',
        () => send(`${path(d)}/relay/${sw.id}/${action}`, 'POST', undefined, false, d.ip), '',
        Boolean(pending || !d.online || d.error || state.read_only));
      control.setAttribute('role', 'switch');
      control.setAttribute('aria-label', `${title(d)} · ${label}`);
      control.setAttribute('aria-checked', sw.is_on);
      channels.append(row(label + (sw.power_w == null ? '' : ` · ${measure(sw.power_w, 'W')}`), control));
    }
    article.append(channels);
  }
  const link = el('a', '', t('panel'));
  link.href = `http://${d.ip}/`;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  const controls = el('div', 'controls', button(t('details'), () => details(d)));
  if (!state.read_only) {
    const star = button(d.favorite ? '★' : '☆', () => send(path(d), 'PATCH', {favorite: !d.favorite}, false, d.ip),
      d.favorite ? 'favorite' : '', Boolean(pending));
    star.setAttribute('aria-label', t('favorite'));
    controls.append(star);
  }
  controls.append(link);
  article.append(controls);
  return article;
}

function events(rows) {
  const list = el('div');
  if (!rows.length) list.append(el('p', 'empty', t('empty')));
  for (const event of rows) {
    const d = state.devices.find(item => (item.uid || item.ip) === event.uid);
    list.append(el('div', 'event', el('strong', '', d ? title(d) : event.uid),
      el('span', '', `${t(event.kind)} · ${t(event.value)}`), el('time', '', date(event.at))));
  }
  return list;
}

function render() {
  if (!state) return;
  $('stamp').textContent = [`${t('stamp')}: ${date(state.last_refresh)}`, state.job && `${t(state.job)}…`,
    state.read_only && t('readonly')].filter(Boolean).join(' · ');
  $('add').hidden = state.read_only;
  document.querySelectorAll('[data-task]').forEach(b => b.disabled = Boolean(state.job));
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === tab));
  document.querySelectorAll('[data-view]').forEach(b => b.setAttribute('aria-pressed', b.dataset.view === view));
  $('stats').replaceChildren();
  const sum = state.summary;
  for (const [key, cls] of Object.entries({total:'', online:'online', offline:'offline', power:'blue', updates:'warn', issues:'warn'})) {
    const b = button('', () => {
      tab = key === 'issues' ? key : 'all';
      $('filter').value = ['online', 'offline', 'updates'].includes(key) ? key : 'all';
      if (key === 'power') $('sort').value = 'total_power_w';
      $('search').value = '';
      render();
    }, 'stat');
    const value = key === 'issues' ? sum.health_issues : key === 'power' ? measure(sum.power, 'W') : sum[key];
    b.append(el('span', 'muted', t(key)), el('strong', value === 0 ? '' : cls, value));
    if (key === 'power') b.title = `${t('sampling')}: ${sum.power_devices}/${sum.total}`;
    $('stats').append(b);
  }
  $('ignored').hidden = !state.ignored.length || state.read_only;
  $('ignored').querySelector('div').replaceChildren(...state.ignored.map(ip =>
    row(ip, button(t('restore'), () => send(`api/device/${ip}`, 'PATCH', {ignored:false})))));
  $('toolbar').hidden = tab === 'events';
  const grid = $('grid');
  grid.className = view;
  grid.replaceChildren();
  if (tab === 'events') return grid.append(events(state.events));
  const query = $('search').value.trim().toLowerCase();
  const filter = $('filter').value;
  const sort = $('sort').value;
  const matches = state.devices.filter(d => {
    if (tab === 'favorite' && !d.favorite || tab === 'issues' && !d.health_issues.length) return false;
    if (filter !== 'all' && !(filter === 'online' ? d.online : filter === 'updates' ? d.has_update : d.status === filter)) return false;
    return [title(d), d.device_name, d.model, d.ip, d.room, d.hostname, d.uid].join(' ').toLowerCase().includes(query);
  });
  matches.sort((a,b) => {
    if ($('group').checked && a.room !== b.room) return a.room.localeCompare(b.room, locale);
    if (sort === 'name') return title(a).localeCompare(title(b), locale, {numeric:true});
    if (a[sort] == null || b[sort] == null) return Number(a[sort] == null) - Number(b[sort] == null);
    if (sort === 'firmware_current') return a[sort].localeCompare(b[sort], locale, {numeric:true});
    return sort === 'total_power_w' ? b[sort] - a[sort] : a[sort] - b[sort];
  });
  let room, cards;
  for (const d of matches) {
    if (!cards || ($('group').checked && room !== d.room)) {
      room = d.room;
      if ($('group').checked) grid.append(el('h2', 'room', room || t('unassigned')));
      cards = el('div', 'cards');
      grid.append(cards);
    }
    cards.append(card(d));
  }
  if (!matches.length) grid.append(el('p','empty',t(state.devices.length || state.read_only ? 'empty' : 'start')));
}

function chart(samples, key, unit) {
  const values = samples.map(s => s[key]).filter(v => v != null);
  if (!values.length) return el('small','muted',`${t(key)}: ${t('noData')}`);
  const lo = Math.min(...values), hi = Math.max(...values);
  const canvas = el('canvas');
  canvas.width = 960;
  canvas.height = 176;
  const ctx = canvas.getContext('2d');
  ctx.strokeStyle = getComputedStyle(document.body).getPropertyValue('--accent');
  ctx.lineWidth = 3;
  let previous;
  const first = samples[0].at, last = samples.at(-1).at;
  for (const s of samples) {
    if (s[key] == null) {previous = null; continue;}
    const x = 5 + 950 * (s.at - first) / (last - first || 1);
    const y = hi === lo ? 88 : 166 - 156 * (s[key] - lo) / (hi - lo);
    if (!previous || s.at - previous > 600) ctx.moveTo(x, y);
    ctx.lineTo(x + 1, y);
    previous = s.at;
  }
  ctx.stroke();
  return el('div', 'chart', row(t(key), `${measure(lo, unit)} – ${measure(hi, unit)}`), canvas,
    el('small', 'muted', `${date(first * 1000)} – ${date(last * 1000)}`));
}

function field(key, value = '') {
  const input = el('input');
  input.value = value;
  input.maxLength = 80;
  return el('label', '', t(key), input);
}
async function details(d) {
  const content = $('content');
  content.replaceChildren(el('h2', '', title(d)));
  for (const [k,v] of [['ip',d.ip], ['ID',d.uid], ['Hostname', d.hostname], ['model',d.model], ['seen',date(d.last_seen)],
    ['recent',`${d.incidents_24h.restarts} / ${d.incidents_24h.outages}`],
    ['Wi-Fi', d.wifi_ssid], ['temperature',measure(d.temperature, '°C')], ['compare',firmware(d)],
    ['firmware',`${t(d.firmware_status)} · ${date(d.firmware_checked_at)}`], ['Web UI',web(d)],
    ['availability',measure(d.availability,'%')], ['connectivity',measure(d.connectivity,'%')],
    ['completeness',measure(d.completeness,'%')]]) content.append(row(t(k),v || dash));
  for (const msg of [d.error, d.config_error, d.firmware_error, d.web_error]) {
    if (msg) content.append(el('p','danger',msg));
  }
  const tools = el('div','tools');
  for (const task of ['firmware','web']) {
    tools.append(button(t(task), () => send(`${path(d)}/${task}/check`, 'POST', undefined, true, d.ip), '', !d.uid || !!d.pending));
  }
  content.append(tools);
  if (!state.read_only) {
    const alias = field('name',d.alias), room = field('room',d.room);
    const edit = changes => send(path(d),'PATCH',changes,true,d.ip);
    content.append(alias,room,el('div','tools',
      button(t('save'), () => edit({alias:alias.lastChild.value,room:room.lastChild.value}),'primary'),
      button(t('ignore'), () => edit({ignored:true})),
      button(t('remove'), () => {if (confirm(t('confirm'))) send(path(d),'DELETE',undefined,true,d.ip);}, 'danger')));
  }
  const history = el('div','', t('loading'));
  content.append(el('h3','',t('history')),history);
  $('modal').showModal();
  try {
    const data = await request(`${path(d)}/history`);
    const available = data.samples.filter(s => s.online).length;
    history.replaceChildren(row(t('historyOnline'), `${available} / ${data.samples.length}`),
      chart(data.samples,'power','W'),chart(data.samples,'energy','Wh'),events(data.events));
  } catch (e) {history.textContent = `${t('failed')}: ${e.message}`;}
}

$('add').onclick = () => {
  const input = field('ip');
  const form = el('form', '', input, el('button','primary',t('add')));
  input.lastChild.required = true;
  form.onsubmit = e => {
    e.preventDefault();
    send('api/devices/add','POST',{ip:input.lastChild.value.trim()},true);
  };
  $('content').replaceChildren(el('h2','',t('add')),form);
  $('modal').showModal();
  input.lastChild.focus();
};
function translate() {
  language($('lang').value);
  document.querySelectorAll('[data-t]').forEach(node => node.textContent = t(node.dataset.t));
  document.querySelectorAll('[data-label]').forEach(node => node.setAttribute('aria-label',t(node.dataset.label)));
  $('search').placeholder = t('search');
  $('theme').title = t('theme');
  render();
}
document.querySelectorAll('[data-task]').forEach(b => b.onclick = () => send(`api/${b.dataset.task}`));
document.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => {
  tab = b.dataset.tab;
  $('filter').value = 'all';
  $('search').value = '';
  render();
});
document.querySelectorAll('[data-view]').forEach(b => b.onclick = () => {
  view = b.dataset.view;
  localStorage.setItem('view', view);
  render();
});
$('toolbar').oninput = render;
$('group').checked = localStorage.getItem('group') === 'true';
$('group').onchange = () => localStorage.setItem('group', $('group').checked);
$('lang').value = localStorage.getItem('lang') || 'auto';
$('lang').onchange = () => {localStorage.setItem('lang',$('lang').value); translate();};
const root = document.documentElement;
root.dataset.theme = localStorage.getItem('theme') || 'dark';
$('theme').onclick = () => {
  root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
  localStorage.setItem('theme',root.dataset.theme);
};
translate();
load();
