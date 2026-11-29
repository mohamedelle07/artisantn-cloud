'use strict';
const client = require('prom-client');
const { createApp } = require('./app');
const { MongoStore, MemoryStore } = require('./store');
const { logger } = require('./logger');

const PORT = parseInt(process.env.PORT || '3000', 10);
const MONGO_URL = process.env.MONGO_URL || 'mongodb://localhost:27017';
const MONGO_DB = process.env.MONGO_DB || 'notifications';
const STORE = process.env.STORE || 'mongo';

async function main() {
  const store = STORE === 'memory' ? new MemoryStore() : new MongoStore(MONGO_URL, MONGO_DB);
  await store.connect({ log: logger });

  const registry = new client.Registry();
  client.collectDefaultMetrics({ register: registry });
  const app = createApp({ store, registry });

  const server = app.listen(PORT, () => logger.info(`Service notifications a l'ecoute sur le port ${PORT} (store=${STORE})`));

  const shutdown = (signal) => {
    logger.info(`${signal} recu, arret propre...`);
    server.close(async () => {
      if (store.client) await store.client.close();
      process.exit(0);
    });
  };
  process.on('SIGTERM', () => shutdown('SIGTERM'));
  process.on('SIGINT', () => shutdown('SIGINT'));
}

main().catch((err) => {
  logger.error(`Demarrage impossible : ${err.message}`);
  process.exit(1);
});
