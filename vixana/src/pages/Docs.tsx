import { PageHead } from "../components/Shell";

// The in-app guide: how to use the Studio and the command line, and how a run works. Plain content, no fetching,
// so it opens instantly and works offline.

const SECTIONS = [
  ["start", "Start here"],
  ["how", "How a run works"],
  ["engines", "The two engines"],
  ["results", "Reading an experiment"],
  ["predict", "Predicting new rows"],
  ["automations", "Automations"],
  ["agents", "Set up your agents"],
  ["assistant", "The assistant"],
  ["notebooks", "Notebooks"],
  ["cli", "The command line"],
  ["data", "Your data"],
  ["help", "When something goes wrong"],
] as const;

const COMMANDS: [string, string][] = [
  ["vixana", "open the interactive session (history, tab completion, /help)"],
  ["vixana fit data.csv -t price", "train on a table and save the model as a .vixana file"],
  ["vixana predict model.vixana new.csv", "write predictions for new rows"],
  ["vixana evaluate model.vixana test.csv", "score a model on rows that have the target"],
  ["vixana info model.vixana", "show a model's summary and leaderboard"],
  ["vixana compare list", "show the other AutoML systems and whether they are installed"],
  ["vixana compare install flaml270", "install a system to compare with (or: all)"],
  ["vixana compare run data.csv -t price --with flaml270,h2o", "train Vixana and those systems on the same rows, ranked"],
  ["vixana doctor", "check this computer and the engine install"],
  ["vixana login", "sign in to your Vixana account through the website"],
  ["vixana whoami / logout", "show who is signed in, or sign out"],
];

export function Docs() {
  return (
    <>
      <PageHead title="Docs" subtitle="How to use Vixana, and what it does with your table." />
      <div className="docs">
        <nav className="docs-toc" aria-label="On this page">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} onClick={(e) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: "smooth" }); }}>
              {label}
            </a>
          ))}
        </nav>
        <article className="docs-body">
          <section id="start">
            <h2>Start here</h2>
            <p>Vixana learns to predict one column of a table from the other columns. You need a table (CSV) with a
              header row, and one column you want to predict: a category such as <em>churn yes/no</em>, or a number such
              as <em>price</em>.</p>
            <ol className="docs-steps">
              <li><strong>Add your table.</strong> On Home, drop a CSV file or press <em>Choose file</em>. You can also
                start from <em>Experiments</em> and <em>New experiment</em>.</li>
              <li><strong>Pick the target.</strong> Choose the column to predict. Vixana works out whether it is a
                classification or a regression problem; you can change it.</li>
              <li><strong>Choose the engine and the time.</strong> Pick CPU or GPU and the maximum runtime in minutes.
                Five minutes is a good first run; longer runs try more models.</li>
              <li><strong>Create.</strong> Training runs on this computer. Follow it on <em>Home</em> (Training now) or in
                <em>Experiments</em>, then open the experiment to see the result.</li>
            </ol>
          </section>

          <section id="how">
            <h2>How a run works</h2>
            <p>Every run goes through the same five steps, inside the time you gave it.</p>
            <dl className="docs-defs">
              <div><dt>Screen</dt><dd>Every candidate model gets a short trial on your data. Weak ones stop there.</dd></div>
              <div><dt>Validate</dt><dd>The rest train on folds of the table and are scored only on rows they did not
                see, so the scores are honest.</dd></div>
              <div><dt>Stack</dt><dd>A second level of models learns from the first level's predictions on unseen rows.</dd></div>
              <div><dt>Select</dt><dd>Ensemble selection keeps the blend of models that scores best and drops the others.</dd></div>
              <div><dt>Calibrate</dt><dd>Probabilities are tuned so that 0.8 means right about eight times in ten.</dd></div>
            </dl>
            <p>The result is one model file that holds the whole blend. It predicts with one call, like any single model.</p>
          </section>

          <section id="engines">
            <h2>The two engines</h2>
            <dl className="docs-defs">
              <div><dt>CPU</dt><dd><strong>Vixana Core 5.7.1.</strong> Runs on any computer: gradient-boosted trees,
                neural networks and a pretrained tabular model, stacked and blended.</dd></div>
              <div><dt>GPU</dt><dd><strong>Vixana G-final.</strong> The same pipeline plus a tabular foundation model on an
                NVIDIA GPU with 4 GB or more. It needs the GPU environment installed.</dd></div>
            </dl>
            <p>The bottom of the sidebar shows whether each engine can run now. If the GPU engine says
              <em> unavailable</em>, hover over it to see why (for example, another program is using the GPU).</p>
          </section>

          <section id="results">
            <h2>Reading an experiment</h2>
            <dl className="docs-defs">
              <div><dt>Overview</dt><dd>The score on unseen rows, the problem type, how long it took, and the best model.</dd></div>
              <div><dt>Model leaderboard</dt><dd>Every candidate that ran, ranked by its score on unseen rows.</dd></div>
              <div><dt>Metrics</dt><dd>The detailed scores for the final model.</dd></div>
              <div><dt>Outputs</dt><dd>The files the run wrote: the leaderboard, predictions and the model, ready to download.</dd></div>
              <div><dt>Predict</dt><dd>Upload new rows and get predictions from this experiment's model.</dd></div>
              <div><dt>Job profile</dt><dd>What the run did, step by step, and the settings it used.</dd></div>
            </dl>
            <p>Lower is better for losses (log loss, RMSE); higher is better for accuracy-type scores. Very short runs on
              big tables can rank models less reliably: give them more time.</p>
          </section>

          <section id="predict">
            <h2>Predicting new rows</h2>
            <p>Finished experiments register their model under <em>Models</em>. To score new data, open a model in
              <em> Models</em> (or the <em>Predict</em> tab of its experiment) and upload a CSV with the same columns (the
              target column is not needed). Predictions run on this computer and are saved as CSV.</p>
          </section>

          <section id="automations">
            <h2>Automations</h2>
            <p>In the desktop app, <em>Automations</em> puts your trained models to work on their own. An automation is a
              chain of steps on a canvas: a trigger, then steps that read, change and send rows, with your models among
              them. Drag steps in from the list on the left, and drag from a step's right-hand dot to another step to
              connect them. Select a step to set it up.</p>
            <dl className="docs-defs">
              <div><dt>Triggers</dt><dd><strong>Manual</strong> (the Run button), <strong>Schedule</strong> (every few
                minutes, or daily at a set time), <strong>Webhook</strong> (another program on this computer posts JSON rows
                to the step's address and gets the result back), <strong>Folder</strong> (each new CSV in a folder).</dd></div>
              <div><dt>Vixana model</dt><dd>Predicts with an experiment's model, the same model you can try in <em>Models</em>,
                without retraining. It adds a prediction column (and, for classes, a probability per class) named after
                the step, so several models can run one after another or side by side.</dd></div>
              <div><dt>Other steps</dt><dd>Read and write files, call a URL, keep or rename columns, filter rows, add a column
                from a formula, sort, merge two branches, and send rows to <em>true</em> or <em>false</em> with a
                condition.</dd></div>
            </dl>
            <p>Switch an automation <em>On</em> and it runs by itself while Vixana is open. Every run is kept with each
              step's rows, time and errors: press a run in the lower panel, then a step. Automations run only on this
              computer, and only in the desktop app.</p>
          </section>

          <section id="agents">
            <h2>Set up your agents</h2>
            <p>An agent is the AI that helps you build: <strong>Claude Code</strong>, <strong>Codex</strong> or
              <strong> Antigravity</strong>, each on your own account. Set one up once; the assistant in Automations and
              Notebooks, and VS Code under <em>Code</em>, use the same sign-in. Vixana never sees your password.</p>
            <ol className="docs-steps">
              <li><strong>Open <a href="/settings/ai">AI agents</a></strong> (account menu, or <em>Sign in to agents</em> in
                <em> Code</em>).</li>
              <li><strong>Press Install</strong> if the agent is not on this computer yet. It uses the maker's own installer.</li>
              <li><strong>Press Sign in.</strong> Your browser opens on the maker's sign-in page: a Claude account for Claude
                Code, a ChatGPT account for Codex, a Google account for Antigravity. If it shows a code, paste it back into
                the box in Vixana.</li>
              <li><strong>Come back.</strong> The agent shows <em>Signed in</em>. Pick it in <em>Automations › settings</em>.</li>
            </ol>
            <p>No account with them? Paste an API key under <em>API providers</em> on the same page (OpenRouter, OpenAI,
              Anthropic, xAI and others), press <em>Save</em>, then <em>Check</em>.</p>
            <p><strong>In VS Code:</strong> open <em>Code</em>, press <em>Trust</em> for your folder, and choose the Claude
              Code or Codex panel. They can see your Vixana models, data and automations.</p>
            <h3>If an agent does not answer</h3>
            <dl className="docs-defs">
              <div><dt>Claude Code</dt><dd>If <code>~/.claude/settings.json</code> has <code>ANTHROPIC_BASE_URL</code> pointing
                to a program on this computer that is not running, the assistant skips it and uses your account. The Claude
                Code panel in VS Code still reads the file: start that program, or delete the
                <code> ANTHROPIC_BASE_URL</code> and <code>ANTHROPIC_AUTH_TOKEN</code> lines.</dd></div>
              <div><dt>Codex</dt><dd>"Model is not supported": the assistant retries without your settings file. In the
                VS Code panel, choose another model, or delete the <code>model</code> line in
                <code> ~/.codex/config.toml</code>.</dd></div>
              <div><dt>Any agent</dt><dd>Press <em>Sign in again</em> on the AI agents page.</dd></div>
            </dl>
          </section>

          <section id="assistant">
            <h2>The assistant</h2>
            <p>In the desktop app, notebooks and automations have an <em>Assistant</em> (Ctrl+I in a notebook): an AI agent
              you chat with, working next to you.</p>
            <dl className="docs-defs">
              <div><dt>In a notebook</dt><dd>When you want better results than an experiment reached, ask: “improve this
                score”. It reads the cells and their outputs, writes and runs code here (feature engineering, tuning, other
                models), reads what came out and tries again. It scores with the notebook's own cross-validation and metric
                and reports before and after. Vixana's engine itself is not changed.</dd></div>
              <div><dt>In an automation</dt><dd>Describe what you want (“score new files in this folder with my best churn
                model and keep the likely churners”). It picks the model, adds and connects the steps, sets them up, tests
                them and fixes what fails. It leaves the automation off until you ask.</dd></div>
              <div><dt>Which agent</dt><dd>One installed on this computer: <strong>Claude Code</strong>, <strong>Codex</strong>,
                <strong>Antigravity</strong> or <strong>OpenCode</strong>, each with its own sign-in. Or a model through an API
                key (<em>Settings › AI agents</em>, in the account menu): OpenRouter, Anthropic, OpenAI, xAI Grok, Groq, Google
                Gemini, Ollama on this computer, or any OpenAI-compatible address. Keys stay on this computer.</dd></div>
              <div><dt>Ask or Auto</dt><dd>In <em>Ask</em> mode the assistant waits for your Allow before it runs code, runs
                an automation, or switches one on; edits appear at once and you can change them back. <em>Auto</em> runs
                without asking.</dd></div>
            </dl>
          </section>

          <section id="notebooks">
            <h2>Notebooks</h2>
            <p>Notebooks are Python next to your experiments: load a table, inspect a trained model, try an idea. They are
              standard <code>.ipynb</code> files.</p>
            <p>Every experiment also writes a results notebook, found under <em>From experiments</em> or in the experiment's
              <em>Outputs</em>. It starts with what Vixana found, then redoes the work in ordinary code without Vixana: the
              same data preparation in pandas, the chosen models with their exact settings in scikit-learn, LightGBM,
              CatBoost or XGBoost, and a five-fold cross-validated evaluation. Press <em>Run all</em>: it shows its own
              score next to Vixana's, with the difference. Members it cannot write as plain code (Vixana's own neural
              network, the pretrained TabICL model) are listed and left out.</p>
          </section>

          <section id="cli">
            <h2>The command line</h2>
            <p>The same engines run from a terminal. Install the command line from the Vixana website, then:</p>
            <table className="docs-table">
              <tbody>
                {COMMANDS.map(([cmd, what]) => (
                  <tr key={cmd}><td><code>{cmd}</code></td><td>{what}</td></tr>
                ))}
              </tbody>
            </table>
            <p>Add <code>--engine gpu</code> to <code>fit</code> for the GPU engine, <code>--time 10m</code> for the time
              budget, and <code>--json</code> to any command for machine-readable output.</p>
          </section>

          <section id="data">
            <h2>Your data</h2>
            <p>Your tables, models and predictions stay on this computer. Vixana uses the network only to set itself up the
              first time and to sign you in. Its files are in <code>~/.local/share/vixana</code> on Linux and macOS and in
              <code> %LOCALAPPDATA%\Vixana</code> on Windows.</p>
          </section>

          <section id="help">
            <h2>When something goes wrong</h2>
            <ul>
              <li><strong>First start is slow.</strong> The app prepares its Python environment once; later starts take
                seconds.</li>
              <li><strong>An engine is unavailable.</strong> Hover over it at the bottom of the sidebar for the reason, or run
                <code> vixana doctor</code> in a terminal.</li>
              <li><strong>A run failed.</strong> Its <em>Job profile</em> shows where. The app's log is
                <code> logs/desktop-backend.log</code> in the folder above.</li>
            </ul>
          </section>
        </article>
      </div>
    </>
  );
}
