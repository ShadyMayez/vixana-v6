'use strict';
// Vixana Model: predict with a model from Vixana's Data section. It can be one you trained in Vixana, or one you
// uploaded: a .vixana file, scikit-learn, ONNX, or Hugging Face. Trained models replay their fitted state; nothing
// is refitted.
const { call } = require('../vixana-api');

class VixanaModel {
  constructor() {
    this.description = {
      displayName: 'Vixana Model',
      name: 'vixanaModel',
      icon: 'file:vixana.svg',
      group: ['transform'],
      version: 1,
      subtitle: '={{"predict"}}',
      description: 'Predict with a model you trained in Vixana or uploaded to its Data section',
      defaults: { name: 'Vixana Model' },
      inputs: ['main'],
      outputs: ['main'],
      usableAsTool: true,
      properties: [
        {
          displayName: 'Model',
          name: 'model',
          type: 'options',
          typeOptions: { loadOptionsMethod: 'getModels' },
          default: '',
          required: true,
          description: 'Trained in Vixana, or uploaded in Data › Models',
        },
        {
          displayName: 'Input Column',
          name: 'textColumn',
          type: 'string',
          default: '',
          placeholder: 'text',
          description: 'For Hugging Face models: the field that holds the text. Table models use the fields that match their features.',
        },
        {
          displayName: 'Options',
          name: 'options',
          type: 'collection',
          placeholder: 'Add option',
          default: {},
          options: [
            { displayName: 'Include Probabilities', name: 'probabilities', type: 'boolean', default: true,
              description: 'Whether to add one probability field per class (classification models)' },
            { displayName: 'Field Prefix', name: 'prefix', type: 'string', default: '',
              description: 'Put this before the new field names, e.g. churn_ gives churn_prediction' },
            { displayName: 'Candidate Labels', name: 'labels', type: 'string', default: '',
              description: 'For zero-shot classification: labels separated by commas' },
          ],
        },
      ],
    };
    this.methods = {
      loadOptions: {
        async getModels() {
          const res = await call(this, 'GET', 'models');
          return (res.models || []).map((m) => ({
            name: `${m.name}${m.source === 'uploaded' ? ` (${m.kind})` : ''}`,
            value: m.id,
            description: [m.source === 'trained' ? 'trained in Vixana' : 'uploaded', m.task, m.target && `target ${m.target}`]
              .filter(Boolean).join(' · '),
          }));
        },
      },
    };
  }

  async execute() {
    const items = this.getInputData();
    const model = this.getNodeParameter('model', 0);
    const textColumn = this.getNodeParameter('textColumn', 0, '');
    const options = this.getNodeParameter('options', 0, {});
    try {
      // a Webhook item carries the caller's data under "body" (with headers, params, query): predict on that
      const rowOf = (json) => (json && json.body && typeof json.body === 'object' && !Array.isArray(json.body)
        && 'headers' in json ? json.body : json);
      const res = await call(this, 'POST', 'predict', {
        rows: items.map((item) => rowOf(item.json)),
        probabilities: options.probabilities !== false,
        prefix: options.prefix || '',
        text_column: textColumn,
        labels: String(options.labels || '').split(',').map((s) => s.trim()).filter(Boolean),
      }, { id: model });
      return [(res.rows || []).map((json, i) => ({ json, pairedItem: { item: i } }))];
    } catch (error) {
      if (this.continueOnFail()) return [items.map((item, i) => ({ json: { ...item.json, error: error.message }, pairedItem: { item: i } }))];
      throw error;
    }
  }
}

module.exports = { VixanaModel };
