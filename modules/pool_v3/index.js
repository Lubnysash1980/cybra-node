'use strict';

// Explicitly safe module boundary. Pool creation remains an interactive,
// separately reviewed operation; this module must never submit transactions.
module.exports = {
  name: 'pool_v3',
  async run(ctx = {}) {
    if (ctx === null || typeof ctx !== 'object' || Array.isArray(ctx)) {
      throw new TypeError('pool_v3.run expects a context object');
    }
    return {
      name: 'pool_v3',
      success: false,
      status: 'not_configured',
      message: 'Pool creation is not wired to the module runner. Use the reviewed interactive CLI explicitly.'
    };
  }
};
