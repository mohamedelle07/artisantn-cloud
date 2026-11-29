// Boutique ArtisanTN : appelle les microservices via la passerelle Nginx (/api/...)
const API = { catalogue: '/api/catalogue', orders: '/api/orders' };
const state = { products: [], category: '', query: '', cart: {} };

const $ = (id) => document.getElementById(id);
const fmt = (n) => `${Number(n).toLocaleString('fr-FR', { minimumFractionDigits: 3, maximumFractionDigits: 3 })} TND`;
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function api(url, options = {}) {
  const res = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...options });
  const servedBy = res.headers.get('X-Served-By');
  const requestId = res.headers.get('X-Request-ID');
  if (servedBy) $('techInfo').innerHTML = `Dernière réponse servie par <code>${esc(servedBy)}</code> · X-Request-ID <code>${esc(requestId)}</code>`;
  let body = null;
  try { body = await res.json(); } catch (e) { /* reponse vide */ }
  return { ok: res.ok, status: res.status, body, requestId };
}

async function loadProducts() {
  const { ok, body } = await api(`${API.catalogue}/products`);
  if (!ok) {
    $('products').innerHTML = '<p class="notice err">Le service Catalogue est indisponible pour le moment.</p>';
    return;
  }
  state.products = body;
  renderFilters();
  renderProducts();
}

function renderFilters() {
  const cats = [...new Set(state.products.map((p) => p.category))];
  const box = $('filters');
  box.querySelectorAll('.chip').forEach((c) => c.remove());
  ['', ...cats].reverse().forEach((cat) => {
    const b = document.createElement('button');
    b.className = `chip${state.category === cat ? ' active' : ''}`;
    b.textContent = cat || 'Tout';
    b.onclick = () => { state.category = cat; renderFilters(); renderProducts(); };
    box.prepend(b);
  });
}

function renderProducts() {
  const q = state.query.toLowerCase();
  const list = state.products.filter((p) => (!state.category || p.category === state.category)
    && (!q || p.name.toLowerCase().includes(q) || p.description.toLowerCase().includes(q)));
  if (!list.length) { $('products').innerHTML = '<p class="muted">Aucun produit ne correspond.</p>'; return; }
  $('products').innerHTML = list.map((p) => {
    const inCart = state.cart[p.id] || 0;
    const left = p.stock - inCart;
    const cls = p.stock === 0 ? 'out' : p.stock <= 5 ? 'low' : '';
    const label = p.stock === 0 ? 'Rupture' : p.stock <= 5 ? `Plus que ${p.stock}` : `${p.stock} en stock`;
    return `<article class="card">
      <div class="emoji">${esc(p.image || '📦')}</div>
      <div class="cat">${esc(p.category)}</div>
      <h3>${esc(p.name)}</h3>
      <p>${esc(p.description)}</p>
      <div class="row"><span class="price">${fmt(p.price)}</span><span class="stock ${cls}">${label}</span></div>
      <button class="add" data-id="${p.id}" ${left <= 0 ? 'disabled' : ''}>${inCart ? `Ajouter (${inCart} au panier)` : 'Ajouter au panier'}</button>
    </article>`;
  }).join('');
  document.querySelectorAll('.add').forEach((b) => { b.onclick = () => addToCart(Number(b.dataset.id)); });
}

function addToCart(id, delta = 1) {
  const p = state.products.find((x) => x.id === id);
  const next = (state.cart[id] || 0) + delta;
  if (next <= 0) delete state.cart[id];
  else state.cart[id] = Math.min(next, p.stock);
  renderCart();
  renderProducts();
}

function renderCart() {
  const ids = Object.keys(state.cart).map(Number);
  $('cartCount').textContent = ids.reduce((n, id) => n + state.cart[id], 0);
  let total = 0;
  $('cartLines').innerHTML = ids.length ? ids.map((id) => {
    const p = state.products.find((x) => x.id === id);
    const line = p.price * state.cart[id];
    total += line;
    return `<div class="line"><div>${esc(p.image)} ${esc(p.name)}<br><small class="muted">${fmt(p.price)}</small></div>
      <div class="qty"><button data-id="${id}" data-d="-1">−</button>${state.cart[id]}<button data-id="${id}" data-d="1">+</button></div>
      <strong>${fmt(line)}</strong></div>`;
  }).join('') : '<p class="muted">Votre panier est vide.</p>';
  $('cartTotal').textContent = fmt(total);
  document.querySelectorAll('.qty button').forEach((b) => { b.onclick = () => addToCart(Number(b.dataset.id), Number(b.dataset.d)); });
}

function toggleCart(open) {
  $('drawer').classList.toggle('open', open);
  $('backdrop').classList.toggle('show', open);
}

async function checkout(e) {
  e.preventDefault();
  const items = Object.entries(state.cart).map(([id, quantity]) => ({ product_id: Number(id), quantity }));
  if (!items.length) { $('result').innerHTML = '<div class="notice err">Ajoutez au moins un produit.</div>'; return; }
  const customer = Object.fromEntries(new FormData(e.target).entries());
  $('orderBtn').disabled = true;
  const { ok, status, body, requestId } = await api(`${API.orders}/orders`, { method: 'POST', body: JSON.stringify({ customer, items }) });
  $('orderBtn').disabled = false;
  if (ok) {
    const notif = body.notification_status === 'SENT'
      ? `Un e-mail de confirmation a été envoyé à <strong>${esc(body.customer.email)}</strong>.`
      : 'La commande est enregistrée, mais la notification sera renvoyée plus tard (service Notifications indisponible).';
    $('result').innerHTML = `<div class="notice ok">✅ Commande <strong>${esc(body.reference)}</strong> confirmée – ${fmt(body.total)}.<br>${notif}<br><small>Trace : ${esc(requestId)}</small></div>`;
    state.cart = {};
    e.target.reset();
    renderCart();
    loadProducts();
  } else if (status === 429) {
    $('result').innerHTML = '<div class="notice err">Trop de requêtes, merci de patienter quelques secondes.</div>';
  } else {
    $('result').innerHTML = `<div class="notice err">❌ ${esc(body?.error || 'Erreur inattendue')}</div>`;
    loadProducts();
  }
}

$('cartBtn').onclick = () => toggleCart(true);
$('closeCart').onclick = () => toggleCart(false);
$('backdrop').onclick = () => toggleCart(false);
$('checkout').onsubmit = checkout;
$('search').oninput = (e) => { state.query = e.target.value; renderProducts(); };
loadProducts();
