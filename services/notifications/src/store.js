'use strict';
/**
 * Persistance des notifications.
 *  - MongoStore  : production (conteneur MongoDB, base propre au service)
 *  - MemoryStore : tests unitaires et mode degrade sans base
 */
const { MongoClient, ObjectId } = require('mongodb');

class MongoStore {
  constructor(url, dbName = 'notifications') {
    this.client = new MongoClient(url, { serverSelectionTimeoutMS: 3000 });
    this.dbName = dbName;
  }

  async connect({ attempts = 30, delayMs = 2000, log = console } = {}) {
    for (let i = 1; i <= attempts; i += 1) {
      try {
        await this.client.connect();
        this.collection = this.client.db(this.dbName).collection('notifications');
        await this.collection.createIndex({ recipient: 1, createdAt: -1 });
        await this.collection.createIndex({ type: 1 });
        log.info('Connexion a MongoDB etablie');
        return;
      } catch (err) {
        log.warn(`MongoDB indisponible (tentative ${i}/${attempts}) : ${err.name}`);
        await new Promise((r) => setTimeout(r, delayMs));
      }
    }
    throw new Error('Impossible de se connecter a MongoDB');
  }

  async insert(doc) {
    const { insertedId } = await this.collection.insertOne(doc);
    return { ...doc, _id: insertedId };
  }

  async find({ recipient, type, limit = 100 }) {
    const filter = {};
    if (recipient) filter.recipient = recipient;
    if (type) filter.type = type;
    return this.collection.find(filter).sort({ createdAt: -1 }).limit(limit).toArray();
  }

  async findById(id) {
    if (!ObjectId.isValid(id)) return null;
    return this.collection.findOne({ _id: new ObjectId(id) });
  }

  async statsByType() {
    const rows = await this.collection.aggregate([{ $group: { _id: '$type', count: { $sum: 1 } } }]).toArray();
    return Object.fromEntries(rows.map((r) => [r._id, r.count]));
  }

  async ping() {
    await this.client.db(this.dbName).command({ ping: 1 });
    return true;
  }
}

class MemoryStore {
  constructor() {
    this.docs = [];
    this.seq = 0;
  }

  async connect() {}

  async insert(doc) {
    this.seq += 1;
    const saved = { ...doc, _id: String(this.seq) };
    this.docs.push(saved);
    return saved;
  }

  async find({ recipient, type, limit = 100 }) {
    return this.docs
      .filter((d) => (!recipient || d.recipient === recipient) && (!type || d.type === type))
      .sort((a, b) => b.createdAt - a.createdAt)
      .slice(0, limit);
  }

  async findById(id) {
    return this.docs.find((d) => d._id === id) || null;
  }

  async statsByType() {
    return this.docs.reduce((acc, d) => ({ ...acc, [d.type]: (acc[d.type] || 0) + 1 }), {});
  }

  async ping() {
    return true;
  }
}

module.exports = { MongoStore, MemoryStore };
