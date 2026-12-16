import { useCallback, useEffect, useState } from "react";
import { Check, CircleAlert, ExternalLink } from "lucide-react";
import { api, type AssistantAgent, type AssistantProvider } from "../lib/api";
import { PageHead } from "../components/Shell";
import { AgentRow } from "../components/AgentRow";
import { SkillPacks } from "../components/SkillPacks";

function ProviderRow({ p, onSaved }: { p: AssistantProvider; onSaved: (p: AssistantProvider) => void }) {
  const [key, setKey] = useState("");
  const [url, setUrl] = useState(p.base_url);
  const [model, setModel] = useState(p.model);
  const [models, setModels] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(extra: { clear_key?: boolean } = {}) {
    setBusy(true);
    setNote(null);
    try {
      const saved = await api.setProvider(p.id, { ...(key ? { api_key: key } : {}), ...extra,
        ...(p.custom_url || p.id === "ollama" ? { base_url: url } : {}), model });
      setKey("");
      onSaved(saved);
      setNote({ ok: true, text: extra.clear_key ? "Key removed." : "Saved." });
    } catch (exc) {
      setNote({ ok: false, text: exc instanceof Error ? exc.message : String(exc) });
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    setBusy(true);
    setNote(null);
    try {
      const list = (await api.providerModels(p.id)).models;
      setModels(list);
      setNote({ ok: true, text: `Connected: ${list.length} models.` });
    } catch (exc) {
      setNote({ ok: false, text: exc instanceof Error ? exc.message : String(exc) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ai-row">
      <div className="ai-row-head">
        <strong>{p.label}</strong>
        {p.ready ? <span className="badge ok"><span className="dot" />Ready</span> : <span className="badge"><span className="dot" />Not set up</span>}
        <span className="spacer" />
        {p.keys_url && <a className="btn quiet small" href={p.keys_url} target="_blank" rel="noreferrer">Get a key <ExternalLink size={13} /></a>}
      </div>
      <div className="ai-fields">
        {p.needs_key && (
          <label className="field">
            <span>API key {p.key_set && <span className="faint">(saved, ends in {p.key_tail || "…"})</span>}</span>
            <input className="input mono" type="password" autoComplete="off" spellCheck={false} value={key}
              placeholder={p.key_set ? "Type a new key to replace it" : p.key_hint} onChange={(e) => setKey(e.target.value)} />
          </label>
        )}
        {(p.custom_url || p.id === "ollama") && (
          <label className="field">
            <span>Address</span>
            <input className="input mono" value={url} placeholder="https://…/v1" onChange={(e) => setUrl(e.target.value)} spellCheck={false} />
          </label>
        )}
        <label className="field">
          <span>Default model</span>
          <input className="input mono" list={`models-${p.id}`} value={model} onChange={(e) => setModel(e.target.value)} spellCheck={false}
            placeholder={models ? "Pick from the list" : "Press Check to list the models"} />
          <datalist id={`models-${p.id}`}>{(models ?? []).map((m) => <option key={m} value={m} />)}</datalist>
        </label>
      </div>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn small primary" onClick={() => void save()} disabled={busy}>Save</button>
        <button className="btn small" onClick={() => void check()} disabled={busy || (!p.key_set && p.needs_key)}>Check</button>
        {p.key_set && <button className="btn small quiet danger" onClick={() => void save({ clear_key: true })} disabled={busy}>Remove key</button>}
        {note && <span className={note.ok ? "faint" : "bad-text"}>{note.ok ? <Check size={13} /> : <CircleAlert size={13} />} {note.text}</span>}
      </div>
    </div>
  );
}

/** One agent program: is it installed and signed in; Install and Sign in run the vendor's own tools, live. */
export function AiSettings() {
  const [agents, setAgents] = useState<AssistantAgent[] | null>(null);
  const [providers, setProviders] = useState<AssistantProvider[]>([]);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => {
    api.assistantAgents().then((r) => {
      setAgents(r.agents);
      setProviders(r.providers);
    }).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  }, []);
  useEffect(() => reload(), [reload]);
  return (
    <>
      <PageHead title="AI agents" subtitle="The assistant in notebooks and automations can use an agent installed on this computer, or a model through an API key. Keys stay on this computer." />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      <section className="panel" style={{ marginBottom: 18 }}>
        <h2>Coding agents</h2>
        <p className="muted" style={{ marginTop: 0 }}>Install an agent, sign in with your own account, and it can work in your notebooks and
          automations: Vixana gives it access to the notebook, its results and the automation editor. Your password and tokens stay
          with the agent; Vixana never sees them.</p>
        <div className="ai-agents">
          {(agents ?? []).map((a) => <AgentRow key={a.id} agent={a} onInstalled={reload} />)}
          {agents === null && <p className="faint">Looking…</p>}
        </div>
      </section>
      <section className="panel">
        <h2>API providers</h2>
        <p className="muted" style={{ marginTop: 0 }}>Vixana runs the agent itself and calls the model with your key. Choose the model per chat in the assistant.</p>
        {providers.map((p) => <ProviderRow key={p.id} p={p} onSaved={(saved) => setProviders((ps) => ps.map((x) => (x.id === saved.id ? saved : x)))} />)}
      </section>
      <SkillPacks />
    </>
  );
}
