'use strict';
// Vixana Deploy: redeploy an application on your server (through the Coolify you connected in Vixana).
const { call } = require('../vixana-api');

class VixanaDeploy {
  constructor() {
    this.description = {
      displayName: 'Vixana Deploy',
      name: 'vixanaDeploy',
      icon: 'file:vixana.svg',
      group: ['output'],
      version: 1,
      description: 'Redeploy an application on your server through Coolify',
      defaults: { name: 'Vixana Deploy' },
      inputs: ['main'],
      outputs: ['main'],
      properties: [
        { displayName: 'Connect Coolify and create applications in Vixana: <a href="/deploy" target="_top">open Deploy</a>.', name: 'notice', type: 'notice', default: '' },
        { displayName: 'Application', name: 'application', type: 'options', typeOptions: { loadOptionsMethod: 'getApplications' }, default: '', required: true },
      ],
    };
    this.methods = {
      loadOptions: {
        async getApplications() {
          const res = await call(this, 'GET', 'applications', undefined, undefined, 'deploy');
          return (res.applications || []).map((a) => ({ name: a.name, value: a.uuid, description: [a.repository, a.status].filter(Boolean).join(' · ') }));
        },
      },
    };
  }

  async execute() {
    const application = this.getNodeParameter('application', 0);
    try {
      const res = await call(this, 'POST', `redeploy/${encodeURIComponent(application)}`, {}, undefined, 'deploy');
      return [[{ json: res, pairedItem: { item: 0 } }]];
    } catch (error) {
      if (this.continueOnFail()) return [[{ json: { error: error.message }, pairedItem: { item: 0 } }]];
      throw error;
    }
  }
}

module.exports = { VixanaDeploy };
