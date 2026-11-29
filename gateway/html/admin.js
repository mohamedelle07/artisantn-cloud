// Tableau de bord ArtisanTN : supervision des services + indicateurs metier
const $ = (id) => document.getElementById(id);
const fmt = (n) => `${Number(n).toLocaleString('fr-FR', { minimumFractionDigits: 3, maximumFractionDigits: 3 })} TND`;
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const STATUS_FR = { CONFIRMED: 'Confirmée', SHIPPED: 'Expédiée', DELIVERED: 'Livrée', CANCELLED: 'Annulée' };
const SERVICES = [
  { name: 'gateway', url: '/gateway/health' },
  { name: 'catalogue', url: '/api/catalogue/health' },
  { name: 'orders', url: '/api/orders/health' },
  { name: 'notifications', url: '/api/notifications/health' },
  { name: 'analytics', url: '/api/analytics/health' },
];

const host = window.location.hostname;
$('grafanaLink').href = `http://${host}:3001`;
$('promLink').href = `http://${host}:9090`;
try { $('apiKey').value = sessionStorage.getItem('apiKey') || ''; } catch (e) { /* stockage indisponible */ }
$('apiKey').onchange = (e) => { try { sessionStorage.setItem('apiKey', e.target.value); } catch (err) { /* ignore */ } };

async function getJSON(url) {
  const start = performance.now();
  try {
    const res = await fetch(url);
    const body = await res.json().catch(() => null);
    return { ok: res.ok, status: res.status, body, ms: Math.round(performance.now() - start) };
  } catch (e) {
    return { ok: false, status: 0, body: null, ms: 0 };
  }
}

function hbars(obj, money = true) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return '<p class="muted">Pas encore de données.</p>';
  const max = Math.max(...entries.map(([, v]) => v)) || 1;
  return entries.map(([k, v]) => `<div class="hbar"><div class="meta"><span>${esc(k)}</span><strong>${money ? fmt(v) : v}</strong></div>
    <div class="track"><div class="fill" style="width:${(v / max) * 100}%"></div></div></div>`).join('');
}

async function renderServices() {
  const results = await Promise.all(SERVICES.map((s) => getJSON(s.url)));
  $('services').innerHTML = SERVICES.map((s, i) => {
    const r = results[i];
    const state = r.ok ? 'up' : r.status === 503 && r.body?.service ? 'degraded' : 'down';
    const db = r.body?.database ? ` · base : ${esc(r.body.database)}` : '';
    return `<div class="svc"><div class="name"><span class="dot ${state}"></span>${s.name}</div>
      <div class="meta">${state === 'down' ? 'injoignable' : `${r.ms} ms${db}`}</div>
      <div class="meta">${esc(r.body?.instance || '')}</div></div>`;
  }).join('');
  const deps = await getJSON('/api/orders/health/dependencies');
  if (deps.ok) {
    $('deps').innerHTML = `Communication inter-services vue depuis <code>orders@${esc(deps.body.instance)}</code> : `
      + deps.body.dependencies.map((d) => `<span class="dot ${d.status}"></span>${d.service} ${d.latency_ms ?? '–'} ms`).join(' &nbsp; ');
  } else {
    $('deps').textContent = 'Service Commandes injoignable : impossible de tester ses dépendances.';
  }
}

async function renderAnalytics() {
  const { ok, body: s } = await getJSON('/api/analytics/analytics/summary');
  if (!ok) { $('kpis').innerHTML = '<p class="notice err">Service Analytics indisponible.</p>'; return; }
  const kpis = [
    ['Chiffre d\'affaires', fmt(s.revenue_tnd)],
    ['Commandes', s.orders_count],
    ['Panier moyen', fmt(s.average_basket_tnd)],
    ['Clients uniques', s.unique_customers],
    ['Taux de réachat', `${Math.round(s.repeat_customer_rate * 100)} %`],
    ['Valeur du stock', fmt(s.stock_value_tnd)],
  ];
  $('kpis').innerHTML = kpis.map(([l, v]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div></div>`).join('');

  const days = s.orders_last_14_days;
  const max = Math.max(1, ...days.map((d) => d.orders));
  $('perDay').innerHTML = days.map((d) => `<div class="bar" style="height:${(d.orders / max) * 100}%"><span>${d.orders || ''}</span></div>`).join('');
  $('perDayLabels').innerHTML = days.map((d) => `<div>${d.date.slice(8)}/${d.date.slice(5, 7)}</div>`).join('');
  $('byCity').innerHTML = hbars(s.revenue_by_city);
  $('byCategory').innerHTML = hbars(s.revenue_by_category);
  $('topProducts').innerHTML = s.top_products.length
    ? `<table><tr><th>Produit</th><th>Qté</th><th>CA</th></tr>${s.top_products.map((p) => `<tr><td>${esc(p.name)}</td><td>${p.quantity}</td><td>${fmt(p.revenue_tnd)}</td></tr>`).join('')}</table>`
    : '<p class="muted">Pas encore de ventes.</p>';
  $('lowStock').innerHTML = s.low_stock.length
    ? `<table><tr><th>Produit</th><th>Stock</th></tr>${s.low_stock.map((p) => `<tr><td>${esc(p.name)}</td><td><span class="stock low">${p.stock}</span></td></tr>`).join('')}</table>`
    : '<p class="muted">Aucun produit sous le seuil d\'alerte.</p>';

  const c = await getJSON('/api/analytics/analytics/customers');
  if (c.ok) {
    $('customers').innerHTML = c.body.customers.length
      ? `<table><tr><th>Client</th><th>Cmd</th><th>Dépensé</th><th>Segment</th></tr>${c.body.customers.slice(0, 8).map((x) => `<tr><td>${esc(x.name)}<br><small class="muted">${esc(x.city)}</small></td><td>${x.orders}</td><td>${fmt(x.total_spent_tnd)}</td><td><span class="badge ${x.segment === 'VIP' ? 'VIP' : ''}">${esc(x.segment)}</span></td></tr>`).join('')}</table>`
      : '<p class="muted">Aucun client pour le moment.</p>';
  }
}

async function renderOrders() {
  const { ok, body } = await getJSON('/api/orders/orders?limit=15');
  if (!ok) { $('orders').innerHTML = '<p class="notice err">Service Commandes indisponible.</p>'; return; }
  if (!body.length) { $('orders').innerHTML = '<p class="muted">Aucune commande. Passez-en une depuis la boutique !</p>'; return; }
  $('orders').innerHTML = `<table><tr><th>Référence</th><th>Client</th><th>Articles</th><th>Total</th><th>Statut</th><th>Notification</th><th>Actions</th></tr>
    ${body.map((o) => `<tr>
      <td><strong>${esc(o.reference)}</strong><br><small class="muted">${new Date(o.created_at).toLocaleString('fr-TN')}</small></td>
      <td>${esc(o.customer.name)}<br><small class="muted">${esc(o.customer.city)}</small></td>
      <td>${o.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join('<br>')}</td>
      <td>${fmt(o.total)}</td>
      <td><span class="badge ${o.status}">${STATUS_FR[o.status] || o.status}</span></td>
      <td><span class="badge ${o.notification_status}">${esc(o.notification_status)}</span></td>
      <td class="actions">${actionsFor(o)}</td></tr>`).join('')}</table>`;
  document.querySelectorAll('[data-order]').forEach((b) => { b.onclick = () => changeStatus(b.dataset.order, b.dataset.status); });
}

function actionsFor(o) {
  const next = { CONFIRMED: [['SHIPPED', 'Expédier'], ['CANCELLED', 'Annuler']], SHIPPED: [['DELIVERED', 'Livrée']] }[o.status] || [];
  return next.map(([s, l]) => `<button data-order="${o.id}" data-status="${s}">${l}</button>`).join('') || '<span class="muted">—</span>';
}

async function changeStatus(id, status) {
  const key = $('apiKey').value;
  if (!key) { alert('Renseignez la clé API admin (variable ADMIN_API_KEY) en haut de la page.'); return; }
  const res = await fetch(`/api/orders/orders/${id}/status`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-API-Key': key }, body: JSON.stringify({ status }),
  });
  if (!res.ok) { const b = await res.json().catch(() => ({})); alert(b.error || `Erreur ${res.status}`); }
  refresh();
}

async function renderNotifications() {
  const { ok, body } = await getJSON('/api/notifications/notifications?limit=20');
  if (!ok) { $('notifications').innerHTML = '<p class="notice err">Service Notifications indisponible.</p>'; return; }
  $('notifications').innerHTML = body.length ? body.map((n) => `<div class="item">
      <strong>${esc(n.type)}</strong> → ${esc(n.recipient)} <span class="badge SENT">${esc(n.channel)}</span><br>
      ${esc(n.message)}<br><small>${new Date(n.createdAt).toLocaleString('fr-TN')} · trace ${esc((n.requestId || '').slice(0, 8))}</small></div>`).join('')
    : '<p class="muted">Aucune notification envoyée.</p>';
}

async function refresh() {
  await Promise.all([renderServices(), renderAnalytics(), renderOrders(), renderNotifications()]);
  $('refreshInfo').textContent = `Mis à jour à ${new Date().toLocaleTimeString('fr-TN')} · actualisation toutes les 10 s`;
}

refresh();
setInterval(refresh, 10000);
