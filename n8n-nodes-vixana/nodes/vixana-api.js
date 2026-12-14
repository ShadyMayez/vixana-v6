// Calls from Vixana's nodes to the Vixana app that started n8n (its address and token come in the environment).
'use strict';

function backend() {
  const url = process.env.VIXANA_BACKEND_URL;
  const token = process.env.VIXANA_NODE_TOKEN;
  if (!url || !token) throw new Error('This node works in the n8n that Vixana starts (open Automations in Vixana).');
  return { url: url.replace(/\/$/, ''), token };
}

async function call(ctx, method, path, body, qs, area = 'library') {
  const { url, token } = backend();
  try {
    return await ctx.helpers.httpRequest({
      method, url: `${url}/api/studio/${area}/node/${path}`, qs, body, json: true,
      headers: { 'X-Vixana-Node-Token': token }, timeout: 15 * 60 * 1000,
    });
  } catch (error) {
    const detail = error?.response?.body?.detail || error?.cause?.response?.data?.detail || error?.description;
    throw new Error(detail ? `Vixana: ${detail}` : `Vixana did not answer: ${error.message}`);
  }
}

module.exports = { call };
