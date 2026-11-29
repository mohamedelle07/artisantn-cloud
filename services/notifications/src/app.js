'use strict';
/**
 * Service Notifications - envoi (simule) et historique des notifications.
 *
 *   POST /notify                  envoyer une notification
 *   GET  /notifications           historique (?recipient= & ?type= & ?limit=)
 *   GET  /notifications/stats     nombre de notifications par type
 *   GET  /notifications/:id       detail
 *   GET  /health                  etat du service + MongoDB
 *   GET  /metrics                 metriques Prometheus
 */
const crypto = require('crypto');
const express = require('express');
const client = require('prom-client');
const { logger: defaultLogger, INSTANCE } = require('./logger');

const CHANNELS = ['email', 'sms', 'push'];
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const CHANNEL_ICONS = { email: '📧 EMAIL', sms: '📱 SMS', push: '🔔 PUSH' };

function createApp({ store, logger = defaultLogger, registry = new client.Registry() }) {
  const app = express();
  app.use(express.json({ limit: '100kb' }));

  // ---------------------------------------------------------------- metriques
  const requests = new client.Counter({
    name: 'http_requests_total',
    help: 'Nombre de requetes HTTP',
    labelNames: ['service', 'method', 'endpoint', 'status'],
    registers: [registry],
  });
  const latency = new client.Histogram({
    name: 'http_request_duration_seconds',
    help: 'Duree des requetes HTTP',
    labelNames: ['service', 'endpoint'],
    registers: [registry],
  });
  const sent = new client.Counter({
    name: 'notifications_sent_total',
    help: 'Notifications envoyees',
    labelNames: ['type', 'channel'],
    registers: [registry],
  });

  // ------------------------------------------- correlation + logs d'acces
  app.use((req, res, next) => {
    req.id = req.get('X-Request-ID') || crypto.randomUUID();
    res.set('X-Request-ID', req.id);
    res.set('X-Served-By', `notifications@${INSTANCE}`);
    const start = process.hrtime.bigint();
    res.on('finish', () => {
      if (req.path === '/metrics') return;
      const seconds = Number(process.hrtime.bigint() - start) / 1e9;
      const endpoint = req.route ? req.route.path : 'unmatched';
      requests.labels('notifications', req.method, endpoint, String(res.statusCode)).inc();
      latency.labels('notifications', endpoint).observe(seconds);
      logger.info(`${req.method} ${req.originalUrl} -> ${res.statusCode} (${(seconds * 1000).toFixed(1)} ms)`, req.id);
    });
    next();
  });

  const wrap = (fn) => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

  // ---------------------------------------------------------------- routes
  app.get('/health', wrap(async (req, res) => {
    let database = 'up';
    try {
      await store.ping();
    } catch (e) {
      database = 'down';
    }
    res.status(database === 'up' ? 200 : 503).json({
      service: 'notifications',
      status: database === 'up' ? 'ok' : 'degraded',
      database,
      instance: INSTANCE,
    });
  }));

  app.post('/notify', wrap(async (req, res) => {
    const body = req.body || {};
    const channel = body.channel || 'email';
    const errors = [];
    if (!body.recipient) errors.push('recipient est obligatoire');
    if (!body.message) errors.push('message est obligatoire');
    if (!CHANNELS.includes(channel)) errors.push(`channel doit valoir ${CHANNELS.join(', ')}`);
    if (channel === 'email' && body.recipient && !EMAIL_RE.test(body.recipient)) errors.push('email invalide');
    if (errors.length) return res.status(400).json({ error: errors.join(' ; ') });

    const doc = {
      type: String(body.type || 'GENERIC').toUpperCase(),
      channel,
      recipient: String(body.recipient).toLowerCase(),
      subject: body.subject || '',
      message: String(body.message),
      metadata: body.metadata || {},
      status: 'SENT',
      requestId: req.id,
      createdAt: new Date(),
    };
    // Envoi simule : en production on brancherait ici un fournisseur SaaS (SendGrid, Brevo, SMS...)
    logger.info(`${CHANNEL_ICONS[channel]} -> ${doc.recipient} | ${doc.subject || doc.type} | ${doc.message}`, req.id);
    const saved = await store.insert(doc);
    sent.labels(doc.type, channel).inc();
    return res.status(201).json({ id: String(saved._id), ...doc, _id: undefined });
  }));

  app.get('/notifications', wrap(async (req, res) => {
    const limit = Math.min(Math.max(parseInt(req.query.limit, 10) || 100, 1), 1000);
    const docs = await store.find({
      recipient: req.query.recipient ? String(req.query.recipient).toLowerCase() : undefined,
      type: req.query.type ? String(req.query.type).toUpperCase() : undefined,
      limit,
    });
    res.json(docs.map(({ _id, ...rest }) => ({ id: String(_id), ...rest })));
  }));

  app.get('/notifications/stats', wrap(async (req, res) => {
    res.json(await store.statsByType());
  }));

  app.get('/notifications/:id', wrap(async (req, res) => {
    const doc = await store.findById(req.params.id);
    if (!doc) return res.status(404).json({ error: 'Notification introuvable' });
    const { _id, ...rest } = doc;
    return res.json({ id: String(_id), ...rest });
  }));

  app.get('/metrics', wrap(async (req, res) => {
    res.set('Content-Type', registry.contentType);
    res.send(await registry.metrics());
  }));

  app.use((req, res) => res.status(404).json({ error: 'Ressource introuvable' }));

  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, next) => {
    if (err.type === 'entity.parse.failed') return res.status(400).json({ error: 'JSON invalide' });
    logger.error(`Erreur interne : ${err.message}`, req.id);
    return res.status(500).json({ error: 'Erreur interne du service notifications' });
  });

  return app;
}

module.exports = { createApp };
