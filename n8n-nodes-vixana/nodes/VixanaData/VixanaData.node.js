'use strict';
// Vixana Data: read a dataset from Vixana's Data section (CSV, Excel, Parquet, JSON, …) as items, or save items there.
const { call } = require('../vixana-api');

class VixanaData {
  constructor() {
    this.description = {
      displayName: 'Vixana Data',
      name: 'vixanaData',
      icon: 'file:vixana.svg',
      group: ['input', 'output'],
      version: 1,
      subtitle: '={{$parameter["operation"] === "save" ? "save dataset" : "get rows"}}',
      description: 'Read a dataset from Vixana or save items to it',
      defaults: { name: 'Vixana Data' },
      inputs: ['main'],
      outputs: ['main'],
      usableAsTool: true,
      properties: [
        {
          displayName: 'Operation',
          name: 'operation',
          type: 'options',
          noDataExpression: true,
          options: [
            { name: 'Get Rows', value: 'read', action: 'Get rows of a dataset', description: 'Each row becomes an item' },
            { name: 'Save Rows', value: 'save', action: 'Save items as a dataset', description: 'Keep the items in Data › Datasets' },
          ],
          default: 'read',
        },
        {
          displayName: 'Dataset',
          name: 'dataset',
          type: 'options',
          typeOptions: { loadOptionsMethod: 'getDatasets' },
          default: '',
          required: true,
          displayOptions: { show: { operation: ['read'] } },
        },
        {
          displayName: 'Sheet',
          name: 'sheet',
          type: 'string',
          default: '',
          placeholder: 'Sheet1',
          description: 'For Excel files; empty means the first sheet',
          displayOptions: { show: { operation: ['read'] } },
        },
        {
          displayName: 'Limit',
          name: 'limit',
          type: 'number',
          typeOptions: { minValue: 0 },
          default: 0,
          description: 'Max number of rows to return; 0 returns them all',
          displayOptions: { show: { operation: ['read'] } },
        },
        {
          displayName: 'Dataset Name',
          name: 'name',
          type: 'string',
          default: '',
          required: true,
          placeholder: 'scored-customers',
          displayOptions: { show: { operation: ['save'] } },
        },
        {
          displayName: 'If It Exists',
          name: 'mode',
          type: 'options',
          options: [
            { name: 'Save as New', value: 'new' },
            { name: 'Replace It', value: 'replace' },
            { name: 'Append the Rows', value: 'append' },
          ],
          default: 'new',
          displayOptions: { show: { operation: ['save'] } },
        },
        {
          displayName: 'File Format',
          name: 'format',
          type: 'options',
          options: [
            { name: 'CSV', value: 'csv' },
            { name: 'Excel', value: 'xlsx' },
            { name: 'Parquet', value: 'parquet' },
            { name: 'JSON', value: 'json' },
          ],
          default: 'csv',
          displayOptions: { show: { operation: ['save'] } },
        },
      ],
    };
    this.methods = {
      loadOptions: {
        async getDatasets() {
          const res = await call(this, 'GET', 'datasets');
          return (res.datasets || []).map((d) => ({
            name: d.name,
            value: d.id,
            description: [d.source, d.rows != null && `${d.rows} rows`].filter(Boolean).join(' · '),
          }));
        },
      },
    };
  }

  async execute() {
    const items = this.getInputData();
    const operation = this.getNodeParameter('operation', 0);
    try {
      if (operation === 'read') {
        const res = await call(this, 'GET', 'datasets/rows', undefined, {
          id: this.getNodeParameter('dataset', 0),
          limit: this.getNodeParameter('limit', 0, 0),
          sheet: this.getNodeParameter('sheet', 0, '') || undefined,
        });
        return [(res.rows || []).map((json) => ({ json, pairedItem: { item: 0 } }))];
      }
      const saved = await call(this, 'POST', 'datasets/save', {
        name: this.getNodeParameter('name', 0),
        mode: this.getNodeParameter('mode', 0, 'new'),
        format: this.getNodeParameter('format', 0, 'csv'),
        rows: items.map((item) => item.json),
      });
      return [[{ json: saved, pairedItem: items.map((_, i) => ({ item: i })) }]];
    } catch (error) {
      if (this.continueOnFail()) return [[{ json: { error: error.message }, pairedItem: { item: 0 } }]];
      throw error;
    }
  }
}

module.exports = { VixanaData };
