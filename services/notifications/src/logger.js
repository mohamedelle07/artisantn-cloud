'use strict';
const os = require('os');

const INSTANCE = os.hostname();

function line(level, msg, requestId = '-') {
  return JSON.stringify({
    ts: new Date().toISOString().slice(0, 19),
    level,
    service: 'notifications',
    instance: INSTANCE,
    request_id: requestId,
    msg,
  });
}

const logger = {
  info: (msg, rid) => console.log(line('INFO', msg, rid)),
  warn: (msg, rid) => console.log(line('WARNING', msg, rid)),
  error: (msg, rid) => console.error(line('ERROR', msg, rid)),
};

module.exports = { logger, INSTANCE };
