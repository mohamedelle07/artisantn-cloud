'use strict';
const { test, before, after } = require('node:test');
const assert = require('node:assert');
const { createApp } = require('../src/app');
const { MemoryStore } = require('../src/store');

const silent = { info() {}, warn() {}, error() {} };
let server;
let base;

before(async () => {
  const app = createApp({ store: new MemoryStore(), logger: silent });
  await new Promise((resolve) => {
    server = app.listen(0, resolve);
  });
  base = `http://127.0.0.1:${server.address().port}`;
});

after(() => server.close());

const post = (body, headers = {}) => fetch(`${base}/notify`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', ...headers },
  body: JSON.stringify(body),
});

test('health repond 200', async () => {
  const r = await fetch(`${base}/health`);
  assert.strictEqual(r.status, 200);
  assert.strictEqual((await r.json()).database, 'up');
});

test('POST /notify cree une notification', async () => {
  const r = await post({ type: 'order_confirmed', recipient: 'Client@Test.tn', message: 'Merci', metadata: { order_id: 1 } });
  assert.strictEqual(r.status, 201);
  const body = await r.json();
  assert.strictEqual(body.type, 'ORDER_CONFIRMED');
  assert.strictEqual(body.recipient, 'client@test.tn');
  assert.strictEqual(body.status, 'SENT');
  assert.ok(body.id);
});

test('validation des champs', async () => {
  assert.strictEqual((await post({ message: 'x' })).status, 400);
  assert.strictEqual((await post({ recipient: 'pas-un-email', message: 'x' })).status, 400);
  assert.strictEqual((await post({ recipient: 'a@b.tn', message: 'x', channel: 'pigeon' })).status, 400);
  assert.strictEqual((await post({ recipient: '+21620000000', message: 'x', channel: 'sms' })).status, 201);
});

test('JSON invalide -> 400', async () => {
  const r = await fetch(`${base}/notify`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{oops' });
  assert.strictEqual(r.status, 400);
});

test('historique, filtres, stats et detail', async () => {
  await post({ type: 'LOW_STOCK', recipient: 'stock@artisantn.tn', message: 'Stock faible' });
  const list = await (await fetch(`${base}/notifications?recipient=client@test.tn`)).json();
  assert.strictEqual(list.length, 1);
  const stats = await (await fetch(`${base}/notifications/stats`)).json();
  assert.strictEqual(stats.LOW_STOCK, 1);
  const one = await fetch(`${base}/notifications/${list[0].id}`);
  assert.strictEqual(one.status, 200);
  assert.strictEqual((await fetch(`${base}/notifications/inconnu`)).status, 404);
});

test('propagation du X-Request-ID et metriques', async () => {
  const r = await post({ recipient: 'a@b.tn', message: 'x' }, { 'X-Request-ID': 'trace-42' });
  assert.strictEqual(r.headers.get('x-request-id'), 'trace-42');
  const metrics = await (await fetch(`${base}/metrics`)).text();
  assert.match(metrics, /notifications_sent_total/);
});
