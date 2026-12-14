'use strict';
// Vixana Data Preparation: clean and reshape items the way you did in Vixana's Data editor. Apply a saved recipe,
// or steps set here. Vixana does the work (the same engine as the editor), so the results match.
const { call } = require('../vixana-api');

const column = { displayName: 'Column', name: 'column', type: 'string', default: '', placeholder: 'age' };
const columns = { displayName: 'Columns', name: 'columns', type: 'string', default: '', placeholder: 'age, plan', description: 'Separated by commas' };

class VixanaPrepare {
  constructor() {
    this.description = {
      displayName: 'Vixana Data Preparation',
      name: 'vixanaDataPreparation',
      icon: 'file:vixana.svg',
      group: ['transform'],
      version: 1,
      subtitle: '={{$parameter["recipe"] ? "recipe" : "steps"}}',
      description: 'Clean and reshape items: filter, fill, compute, remove duplicates, or apply a recipe saved in Vixana',
      defaults: { name: 'Data Preparation' },
      inputs: ['main'],
      outputs: ['main'],
      usableAsTool: true,
      properties: [
        { displayName: 'Edit data as a spreadsheet in Vixana: <a href="/data" target="_top">open Data</a>. A version you save there can be picked below as a recipe.', name: 'notice', type: 'notice', default: '' },
        { displayName: 'Saved Recipe', name: 'recipe', type: 'options', typeOptions: { loadOptionsMethod: 'getRecipes' }, default: '',
          description: 'The steps of a version saved in the Data editor. Edits of single rows are not repeated on new data.' },
        { displayName: 'Steps', name: 'steps', type: 'fixedCollection', typeOptions: { multipleValues: true, sortable: true }, default: {},
          placeholder: 'Add step',
          options: [
            { displayName: 'Filter Rows', name: 'filter_rows', values: [column,
              { displayName: 'Comparison', name: 'operator', type: 'options', default: '=',
                options: ['=', '≠', '<', '≤', '>', '≥', 'contains', 'is empty', 'is not empty'].map((o) => ({ name: o, value: o })) },
              { displayName: 'Value', name: 'value', type: 'string', default: '' },
              { displayName: 'Keep Matching Rows', name: 'keep', type: 'boolean', default: true, description: 'Whether to keep the matching rows (off removes them)' }] },
            { displayName: 'Keep Columns', name: 'keep_columns', values: [columns] },
            { displayName: 'Remove Columns', name: 'drop_columns', values: [columns] },
            { displayName: 'New Column', name: 'add_column', values: [
              { displayName: 'Name', name: 'name', type: 'string', default: '' },
              { displayName: 'Formula', name: 'formula', type: 'string', default: '', placeholder: 'monthly_charge * 12' }] },
            { displayName: 'Fill Empty Cells', name: 'fill_missing', values: [column,
              { displayName: 'With', name: 'method', type: 'options', default: 'value',
                options: [{ name: 'A Value', value: 'value' }, { name: 'The Mean', value: 'mean' }, { name: 'The Median', value: 'median' }, { name: 'The Most Common', value: 'mode' }] },
              { displayName: 'Value', name: 'value', type: 'string', default: '' }] },
            { displayName: 'Change Type', name: 'set_type', values: [column,
              { displayName: 'Type', name: 'type', type: 'options', default: 'number',
                options: ['number', 'text', 'boolean', 'date'].map((o) => ({ name: o, value: o })) }] },
            { displayName: 'Remove Duplicate Rows', name: 'drop_duplicates', values: [columns] },
            { displayName: 'Remove Rows With Empty Cells', name: 'drop_missing', values: [columns] },
            { displayName: 'Sort', name: 'sort', values: [column, { displayName: 'Ascending', name: 'ascending', type: 'boolean', default: true }] },
          ],
        },
      ],
    };
    this.methods = {
      loadOptions: {
        async getRecipes() {
          const res = await call(this, 'GET', 'recipes');
          return [{ name: 'None', value: '' },
            ...(res.recipes || []).map((r) => ({ name: r.name, value: r.id, description: `${r.steps} steps` }))];
        },
      },
    };
  }

  async execute() {
    const items = this.getInputData();
    const chosen = this.getNodeParameter('steps', 0, {});
    const steps = [];
    // the node's collection groups steps by kind; apply them in this order
    for (const op of ['set_type', 'fill_missing', 'drop_missing', 'drop_duplicates', 'filter_rows', 'add_column', 'sort', 'keep_columns', 'drop_columns']) {
      for (const values of chosen[op] || []) {
        const step = { op, ...values };
        if (typeof step.columns === 'string') step.columns = step.columns.split(',').map((s) => s.trim()).filter(Boolean);
        steps.push(step);
      }
    }
    try {
      const rowOf = (json) => (json && json.body && typeof json.body === 'object' && !Array.isArray(json.body)
        && 'headers' in json ? json.body : json);
      const res = await call(this, 'POST', 'prepare', {
        rows: items.map((item) => rowOf(item.json)),
        recipe: this.getNodeParameter('recipe', 0, ''),
        steps,
      });
      return [(res.rows || []).map((json) => ({ json, pairedItem: items.map((_, i) => ({ item: i })) }))];
    } catch (error) {
      if (this.continueOnFail()) return [[{ json: { error: error.message }, pairedItem: { item: 0 } }]];
      throw error;
    }
  }
}

module.exports = { VixanaPrepare };
