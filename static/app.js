const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const fmt = n => Number(n).toLocaleString('fr-FR', {minimumFractionDigits: 3, maximumFractionDigits: 3});
const tnd = n => fmt(n) + ' TND';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fdate = s => s ? s.split('-').reverse().join('/') : '–';
const STATUTS = {portefeuille: 'En portefeuille', escompte: 'Escompté', encaisse: 'Encaissé', impaye: 'Impayé'};
const state = {banks: [], effetId: null, charts: {}, view: 'dashboard'};

async function api(url, opt = {}) {
  const r = await fetch(url, {headers: {'Content-Type': 'application/json'}, ...opt, body: opt.body ? JSON.stringify(opt.body) : undefined});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Erreur serveur');
  return j;
}
let tt;
function toast(msg, err) {
  const t = $('#toast'); t.textContent = msg; t.className = 'show' + (err ? ' err' : '');
  clearTimeout(tt); tt = setTimeout(() => t.className = '', 3200);
}
const safe = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); } };
const iso = d => d.toISOString().slice(0, 10);
const plusDays = n => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };

/* ---------- navigation ---------- */
const TITLES = {dashboard: 'Tableau de bord', comparateur: 'Comparateur d’offres', effets: 'Effets de commerce', comptes: 'Comptes bancaires'};
function show(v) {
  state.view = v;
  $$('.view').forEach(s => s.hidden = s.id !== 'view-' + v);
  $$('.nav button').forEach(b => b.classList.toggle('active', b.dataset.view === v));
  $('#title').textContent = TITLES[v];
  ({dashboard: loadDashboard, comparateur: compare, effets: loadEffets, comptes: loadComptes})[v]();
}
$$('.nav button').forEach(b => b.onclick = () => show(b.dataset.view));
$$('[data-close]').forEach(b => b.onclick = () => b.closest('dialog').close());

/* ---------- tableau de bord ---------- */
const ETATS = [
  ['portefeuille', 'En portefeuille', () => 'Pas encore escomptés'],
  ['escompte', 'Escomptés', e => 'Net reçu : ' + tnd(e.net)],
  ['encaisse', 'Encaissés', () => 'Réglés à l’échéance'],
  ['impaye', 'Impayés', () => 'À relancer'],
];
const moveRows = (tx, n) => '<thead><tr><th>Date</th><th>Libellé</th>' + (n ? '<th>Compte</th>' : '') + '<th class="num">Montant</th><th class="num">Solde après</th></tr></thead><tbody>' +
  (tx.map(t => `<tr><td>${fdate(t.date)}</td><td>${esc(t.libelle)}</td>${n ? `<td>${esc(t.banque)}</td>` : ''}<td class="num ${t.montant >= 0 ? 'pos' : 'neg'}">${t.montant >= 0 ? '+' : ''}${fmt(t.montant)}</td><td class="num">${fmt(t.solde_apres)}</td></tr>`).join('')
    || `<tr><td colspan="5" class="empty">Aucun mouvement.</td></tr>`) + '</tbody>';
const loadDashboard = safe(async () => {
  const d = await api('/api/dashboard'), k = d.kpis;
  $('#resp').textContent = d.responsable;
  $('#avatar').textContent = d.responsable.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase();
  $('#subtitle').textContent = 'Situation au ' + new Date(d.today).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long', year: 'numeric'});
  $('#kpis').innerHTML = `<div class="kpi main-kpi"><small>Solde total</small><strong>${k.comptes_nb ? tnd(k.solde_total) : '–'}</strong><span>${k.comptes_nb ? 'Varie avec vos opérations et les nets reçus' : 'Aucun compte connecté'}</span></div>` +
    ETATS.map(([key, nom, sub]) => { const e = k.etats[key];
      return `<div class="kpi etat e-${key}"><small>${nom}</small><strong>${tnd(e.montant)}</strong><span>${e.nb} effet(s)</span><em>${sub(e)}</em></div>`; }).join('');
  const [eff, tx] = await Promise.all([api('/api/effets?limit=6'), api('/api/transactions?limit=6')]);
  $('#recent').innerHTML = '<thead><tr><th>Client</th><th>Échéance</th><th class="num">Montant</th><th>État</th></tr></thead><tbody>' +
    (eff.map(e => `<tr><td>${esc(e.client)}</td><td>${fdate(e.echeance)}</td><td class="num">${fmt(e.montant)}</td><td><span class="badge b-${e.statut}">${STATUTS[e.statut]}</span></td></tr>`).join('') || '<tr><td colspan="4" class="empty">Aucun effet.</td></tr>') + '</tbody>';
  $('#moves').innerHTML = moveRows(tx, false);
});

function chartJs(id, cfg) {
  if (state.charts[id]) state.charts[id].destroy();
  Chart.defaults.font.family = 'IBM Plex Sans';
  state.charts[id] = new Chart($('#' + id), {...cfg, options: {responsive: true, maintainAspectRatio: false, ...cfg.options}});
}
/* ---------- comparateur ---------- */
const COLORS = ['#0e5a63', '#c8871a', '#6a4c93', '#2a7a4b', '#b3261e'];
let cmpTimer, last = null, chosen = null;
const compare = safe(async () => {
  const body = {montant: +$('#c-montant').value, date_remise: $('#c-remise').value, echeance: $('#c-ech').value};
  last = await api('/api/compare', {method: 'POST', body});
  last.body = body; renderCmp();
});
const compareSoon = () => { clearTimeout(cmpTimer); cmpTimer = setTimeout(compare, 250); };
['c-montant', 'c-remise', 'c-ech'].forEach(id => $('#' + id).addEventListener('input', compareSoon));

function renderCmp() {
  const r = last; chosen = null; $('#confirm').hidden = true;
  $('#c-jours').textContent = r.jours > 0 ? r.jours + ' jours' : 'Dates invalides';
  const bx = $('#best'), ok = r.offres.filter(o => o.ok).sort((a, b) => b.net - a.net);
  bx.classList.toggle('none', !ok.length);
  bx.innerHTML = !ok.length ? 'Aucune banque n’accepte cette échéance. Choisissez une date plus proche.'
    : ok.length === 1 ? `Seule <b>${esc(ok[0].name)}</b> accepte cette échéance : vous recevez <b>${tnd(ok[0].net)}</b>.`
    : `Meilleure offre : <b>${esc(ok[0].name)}</b>. Vous recevez <b>${tnd(ok[0].net)}</b>, soit <b>${tnd(r.gain_max)}</b> de plus qu’avec ${esc(r.pire)}, la moins avantageuse.`;
  $('#cmpBody').innerHTML = r.offres.map(o => {
    const b = state.banks.find(x => x.id === o.bank_id) || {};
    const inp = (k, step) => `<input class="mini" type="number" step="${step}" min="0" data-id="${o.bank_id}" data-k="${k}" value="${b[k]}" aria-label="${k} ${esc(o.name)}">`;
    return `<tr class="${o.ok ? '' : 'off'} ${o.bank_id === r.meilleure ? 'best-row' : ''}"><td><b>${esc(o.name)}</b>${o.bank_id === r.meilleure ? '<span class="tag">Meilleure offre</span>' : ''}</td>
      <td>${inp('taux', .05)}</td><td>${inp('commission', .01)}</td><td>${inp('frais_fixes', .5)}</td><td>${inp('echeance_max', 1)}</td>
      <td class="num">${o.ok ? fmt(o.agios) : esc(o.raison)}</td><td class="num">${o.ok ? fmt(o.commissions) : '–'}</td>
      <td class="num">${o.ok ? o.taeg.toFixed(2) + ' %' : '–'}</td><td class="num"><b>${o.ok ? fmt(o.net) : '–'}</b></td>
      <td><button class="btn ghost sm" data-choose="${o.bank_id}" ${o.ok ? '' : 'disabled'}>Choisir</button></td></tr>`;
  }).join('');
  const okb = r.offres.filter(o => o.ok);
  chartJs('chart-net', {type: 'bar', data: {labels: okb.map(o => o.name), datasets: [{data: okb.map(o => o.net),
    backgroundColor: okb.map(o => o.bank_id === r.meilleure ? '#2a7a4b' : '#9fc0c5'), borderRadius: 6}]},
    options: {plugins: {legend: {display: false}, tooltip: {callbacks: {label: c => tnd(c.parsed.y)}}}, scales: {y: {min: okb.length ? Math.min(...okb.map(o => o.net)) * .99 : 0}}}});
  const marker = {id: 'marker', afterDatasetsDraw(c) {
    const i = r.courbe.jours.findIndex(j => j >= r.jours); if (i < 0) return;
    const x = c.scales.x.getPixelForValue(i), {top, bottom} = c.chartArea, g = c.ctx;
    g.save(); g.strokeStyle = '#c8871a'; g.setLineDash([5, 4]); g.beginPath(); g.moveTo(x, top); g.lineTo(x, bottom); g.stroke(); g.restore();
  }};
  chartJs('chart-curve', {type: 'line', plugins: [marker], data: {labels: r.courbe.jours.map(j => j + ' j'),
    datasets: r.courbe.series.map((s, i) => ({label: s.name, data: s.values, borderColor: COLORS[i % 5], backgroundColor: COLORS[i % 5], borderWidth: 2, pointRadius: 0, tension: .2}))},
    options: {interaction: {mode: 'index', intersect: false}, plugins: {tooltip: {callbacks: {label: c => c.parsed.y == null ? null : `${c.dataset.label} : ${tnd(c.parsed.y)}`}}}}});
}
$('#cmpBody').addEventListener('change', safe(async e => {
  const k = e.target.dataset.k; if (!k) return;
  const b = state.banks.find(x => x.id === +e.target.dataset.id); b[k] = +e.target.value;
  await api('/api/banks/' + b.id, {method: 'PUT', body: b});
  toast('Conditions de ' + b.name + ' enregistrées'); await compare();
}));
$('#cmpBody').addEventListener('click', e => {
  const id = e.target.dataset.choose; if (!id) return;
  chosen = last.offres.find(o => o.bank_id === +id);
  const box = $('#confirm'); box.hidden = false;
  box.innerHTML = `<div>Escompte chez <b>${esc(chosen.name)}</b>, échéance le ${fdate(last.body.echeance)} : net de <b>${tnd(chosen.net)}</b> (agios ${tnd(chosen.agios)}).</div>
    <div class="row-actions"><button class="btn" id="validate">Valider l’escompte</button><button class="btn ghost" id="cancel">Annuler</button></div>`;
  $('#cancel').onclick = () => box.hidden = true;
  $('#validate').onclick = safe(async () => {
    const r = await api('/api/escompte', {method: 'POST', body: {effet_id: state.effetId, client: $('#c-client').value, montant: last.body.montant,
      date_remise: last.body.date_remise, echeance: last.body.echeance, bank_id: chosen.bank_id}});
    state.effetId = null;
    box.innerHTML = `<div><b>Escompte validé chez ${esc(r.banque)}</b> (${esc(r.numero)}). ${r.nouveau_solde != null ? 'Nouveau solde : ' + tnd(r.nouveau_solde) + '.' : 'Aucun compte connecté dans cette banque pour créditer le net.'}</div>`;
    toast('Escompte enregistré');
  });
});

/* ---------- effets ---------- */
const loadEffets = safe(async () => {
  const eff = await api('/api/effets');
  $('#effets').innerHTML = '<thead><tr><th>N° effet</th><th>Client</th><th>Échéance</th><th class="num">Montant</th><th>Banque</th><th class="num">Net reçu</th><th>Statut</th><th></th></tr></thead><tbody>' +
    (eff.map(e => `<tr><td>${esc(e.numero)}</td><td>${esc(e.client)}</td><td>${fdate(e.echeance)}</td><td class="num">${fmt(e.montant)}</td><td>${esc(e.banque) || '–'}</td>
      <td class="num">${e.net != null ? fmt(e.net) : '–'}</td><td><span class="badge b-${e.statut}">${STATUTS[e.statut]}</span></td>
      <td><div class="row-actions">${e.statut === 'portefeuille' ? `<button class="btn sm" data-esc="${e.id}">Escompter</button>` : ''}
      ${e.statut === 'escompte' ? `<button class="btn ghost sm" data-st="encaisse" data-id="${e.id}">Encaissé</button><button class="btn danger sm" data-st="impaye" data-id="${e.id}">Impayé</button>` : ''}
      <button class="btn danger sm" data-del="${e.id}" aria-label="Supprimer ${esc(e.numero)}">Supprimer</button></div></td></tr>`).join('') || '<tr><td colspan="8" class="empty">Aucun effet. Ajoutez-en un.</td></tr>') + '</tbody>';
  state.effets = eff;
});
$('#effets').addEventListener('click', safe(async e => {
  const t = e.target;
  if (t.dataset.esc) {
    const ef = state.effets.find(x => x.id === +t.dataset.esc); state.effetId = ef.id;
    $('#c-client').value = ef.client; $('#c-montant').value = ef.montant; $('#c-ech').value = ef.echeance; $('#c-remise').value = iso(new Date());
    show('comparateur');
  } else if (t.dataset.st) { const r = await api(`/api/effets/${t.dataset.id}/statut`, {method: 'POST', body: {statut: t.dataset.st}}); toast(r.nouveau_solde != null ? 'Impayé : montant débité, nouveau solde ' + tnd(r.nouveau_solde) : 'Statut mis à jour'); loadEffets(); }
  else if (t.dataset.del && confirm('Supprimer cet effet ?')) { await api('/api/effets/' + t.dataset.del, {method: 'DELETE'}); toast('Effet supprimé'); loadEffets(); }
}));
$('#addEffet').onclick = () => { $('#f-effet').reset(); $('#e-ech').value = plusDays(60); $('#dlg-effet').showModal(); };
$('#f-effet').onsubmit = safe(async e => {
  e.preventDefault();
  await api('/api/effets', {method: 'POST', body: {client: $('#e-client').value, montant: +$('#e-montant').value, echeance: $('#e-ech').value}});
  $('#dlg-effet').close(); toast('Effet ajouté'); loadEffets();
});

/* ---------- comptes ---------- */
const loadComptes = safe(async () => {
  const a = await api('/api/accounts');
  $('#comptes').innerHTML = a.map(c => `<div class="acct"><small>${esc(c.banque)}</small><b>${esc(c.name)}</b><small>${esc(c.iban_masque)}</small>
    <span class="sold">${tnd(c.solde)}</span><div class="row-actions"><button class="btn ghost sm" data-op="${c.id}">Opération</button><button class="btn danger sm" data-del="${c.id}">Déconnecter</button></div></div>`).join('') ||
    '<p class="empty">Aucun compte connecté. Connectez un compte pour suivre votre solde.</p>';
  $('#moves-all').innerHTML = moveRows(await api('/api/transactions?limit=40'), true);
});
let opAccount = null;
$('#f-op').onsubmit = safe(async e => {
  e.preventDefault();
  const r = await api(`/api/accounts/${opAccount}/transactions`, {method: 'POST', body: {type: $('#o-type').value, libelle: $('#o-lib').value, montant: +$('#o-montant').value, date: $('#o-date').value}});
  $('#dlg-op').close(); toast('Opération enregistrée. Nouveau solde : ' + tnd(r.nouveau_solde)); loadComptes();
});
$('#addCompte').onclick = () => { $('#f-compte').reset(); $('#dlg-compte').showModal(); };
$('#f-compte').onsubmit = safe(async e => {
  e.preventDefault();
  await api('/api/accounts', {method: 'POST', body: {bank_id: +$('#a-bank').value, name: $('#a-name').value, iban: $('#a-iban').value, solde: +$('#a-solde').value}});
  $('#dlg-compte').close(); toast('Compte connecté'); loadComptes();
});
$('#comptes').addEventListener('click', safe(async e => {
  if (e.target.dataset.op) { opAccount = e.target.dataset.op; $('#f-op').reset(); $('#o-date').value = iso(new Date()); return $('#dlg-op').showModal(); }
  const id = e.target.dataset.del;
  if (id && confirm('Déconnecter ce compte ? Son historique sera supprimé.')) { await api('/api/accounts/' + id, {method: 'DELETE'}); toast('Compte déconnecté'); loadComptes(); }
}));

/* ---------- export PDF ---------- */
$$('[data-pdf]').forEach(b => b.onclick = safe(async () => {
  $('.menu').open = false;
  if (b.dataset.pdf === 'bordereau') {
    const l = await api('/api/bordereaux');
    $('#b-sel').innerHTML = l.map(x => `<option value="${x.bank_id}|${x.date_remise}">${esc(x.banque)} · ${fdate(x.date_remise)} · ${x.nb} effet(s) · ${tnd(x.total)}</option>`).join('');
    $('#b-empty').hidden = l.length > 0; $('#b-ok').disabled = !l.length; $('#b-sel').disabled = !l.length;
    return $('#dlg-bdx').showModal();
  }
  const q = new URLSearchParams({type: b.dataset.pdf, montant: $('#c-montant').value, remise: $('#c-remise').value, echeance: $('#c-ech').value});
  window.location.href = '/api/export/pdf?' + q;
}));
$('#f-bdx').onsubmit = e => {
  e.preventDefault();
  const [bank, date] = $('#b-sel').value.split('|');
  $('#dlg-bdx').close(); window.location.href = '/api/export/pdf?' + new URLSearchParams({type: 'bordereau', bank_id: bank, date_remise: date});
};

/* ---------- démarrage ---------- */
safe(async () => {
  $('#c-remise').value = iso(new Date()); $('#c-ech').value = plusDays(60);
  state.banks = await api('/api/banks');
  $('#a-bank').innerHTML = state.banks.map(b => `<option value="${b.id}">${esc(b.name)}</option>`).join('');
  show('dashboard');
})();
