import { Repositories } from "./repositories";
import { Projects, ProjectReport } from "./projects";
import { api } from "./api.js";
import { Team, Timeline, Delivery } from "./team";
import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ShieldCheck,
  Cloud,
  KeyRound,
  ExternalLink,
  Network,
  GitCompareArrows,
  History,
  ChartNoAxesCombined,
  ArrowLeft,
  ArrowRight,
  Play,
  Plus,
  Trash2,
  GitBranch,
  Layers,
  GitPullRequest,
  ChevronDown,
  ChevronRight,
  FlaskConical,
  BookOpen,
  Download,
  CircleCheck,
  FileCode2,
  X,
  Terminal,
  LockKeyhole,
  CircleAlert,
} from "lucide-react";
import Prism from "prismjs";
import "prismjs/components/prism-python";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";

const j = JSON.stringify;
function download(obj, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
  );
  link.download = name + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function Editor({ label, value, change, icon: Icon }) {
  const overlay = useRef();
  const lines = value.split("\n");
  return (
    <div className="editor">
      <div className="edbar">
        <Icon size={16} />
        {label}
        <span>{lines.length} lines</span>
      </div>
      <div className="code">
        <pre ref={overlay} aria-hidden="true">
          {lines.map((line, i) => (
            <div key={i}>
              <em>{i + 1}</em>
              <span
                dangerouslySetInnerHTML={{
                  __html: Prism.highlight(
                    line,
                    Prism.languages.python,
                    "python",
                  ),
                }}
              />
            </div>
          ))}
        </pre>
        <textarea
          aria-label={label}
          spellCheck="false"
          wrap="off"
          value={value}
          onChange={(e) => change(e.target.value)}
          onScroll={(e) => {
            overlay.current.scrollTop = e.target.scrollTop;
            overlay.current.scrollLeft = e.target.scrollLeft;
          }}
          onKeyDown={(e) => {
            if (e.key === "Tab") {
              e.preventDefault();
              let t = e.currentTarget;
              let pos = t.selectionStart;
              change(
                value.slice(0, pos) + "    " + value.slice(t.selectionEnd),
              );
              requestAnimationFrame(() =>
                t.setSelectionRange(pos + 4, pos + 4),
              );
            }
          }}
        />
      </div>
    </div>
  );
}
function Dialog({ title, close, children }) {
  const ref = useRef();
  useEffect(() => {
    ref.current.showModal();
  }, []);
  return (
    <dialog ref={ref} onCancel={close}>
      <div className="row">
        <h2>{title}</h2>
        <button aria-label="Close" className="icon" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
function ProviderDialog({ config, close, connected, save }) {
  const [selected, choose] = useState(
    config.providers.find((p) => p.id === connected?.id) || config.providers[0],
  );
  const [model, setModel] = useState(connected?.model || selected.model);
  const [busy, wait] = useState("");
  const [models, setModels] = useState([]);
  const [error, err] = useState("");
  const input = useRef(null);
  const live = useRef(true);
  useEffect(
    () => () => {
      live.current = false;
    },
    [],
  );
  async function listModels() {
    if (!input.current.reportValidity()) return;
    wait("listing");
    err("");
    try {
      const result = await api(
        "provider/models",
        {},
        {
          id: selected.id,
          model: selected.model,
          key: input.current.value.trim(),
        },
      );
      if (live.current) setModels(result.models);
    } catch (e) {
      if (live.current) err(e.message);
    } finally {
      if (live.current) wait("");
    }
  }
  async function verify(e) {
    e.preventDefault();
    const provider = {
      id: selected.id,
      label: selected.label,
      model: model.trim(),
      key: input.current.value.trim(),
    };
    wait("testing");
    err("");
    try {
      await api("provider/check", {}, provider);
      if (live.current) save(provider);
    } catch (e) {
      if (live.current) {
        err(e.message);
        wait("");
      }
    }
  }
  return (
    <Dialog title="Connect AI provider" close={close}>
      <p>
        One key powers the Red, Blue, test and repair agents. Choose a model
        that supports JSON output.
      </p>
      <form onSubmit={verify} autoComplete="off">
        <label>
          Provider
          <select
            disabled={!!busy}
            value={selected.id}
            onChange={(e) => {
              const choice = config.providers.find(
                (p) => p.id === e.target.value,
              );
              setModels([]);
              choose(choice);
              setModel(choice.model);
              input.current.value = "";
              err("");
            }}
          >
            {config.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Model ID
          <input
            required
            disabled={!!busy}
            value={model}
            onChange={(e) => {
              err("");
              setModel(e.target.value);
            }}
            maxLength={150}
            spellCheck={false}
          />
        </label>
        <label>
          API key
          <input
            required
            disabled={!!busy}
            type="password"
            autoComplete="new-password"
            ref={input}
            onChange={() => {
              setModels([]);
              err("");
            }}
            minLength={8}
            maxLength={2048}
            placeholder={"Enter your " + selected.label + " key"}
          />
        </label>
        <div className="providerLinks">
          {selected.id === "groq" && (
            <button
              className="link"
              type="button"
              disabled={!!busy}
              onClick={listModels}
            >
              {busy === "listing" ? "Loading models…" : "List Groq models"}
            </button>
          )}
          <a
            className="keyLink"
            href={selected.keys}
            target="_blank"
            rel="noopener noreferrer"
          >
            Get a {selected.label} key <ExternalLink />
          </a>
        </div>
        {models.length > 0 && (
          <label>
            Models listed by Groq
            <select
              disabled={!!busy}
              value={models.includes(model) ? model : ""}
              onChange={(e) => {
                setModel(e.target.value);
                err("");
              }}
            >
              <option disabled value="">
                Choose a model
              </option>
              {models.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
            <small>
              Choose a chat model and test it to confirm access and JSON
              support.
            </small>
          </label>
        )}
        <p className="hint">
          The connection test sends a brief request without your code. Live
          reviews send code and tests to {selected.label}. Provider charges and
          limits apply.
        </p>
        <p className="hint">
          This tab keeps the key in memory. Refresh to clear it. Running reviews
          retain their key until they finish.
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="row">
          <button disabled={!!busy} className="primary">
            <KeyRound />
            {busy === "testing" ? "Testing…" : "Test & connect"}
          </button>
          {connected && (
            <button
              className="link"
              type="button"
              disabled={!!busy}
              onClick={() => save(null)}
            >
              Disconnect
            </button>
          )}
        </div>
      </form>
    </Dialog>
  );
}

function Import({ close, load }) {
  const [s, set] = useState({
    provider: "github",
    repo: "",
    ref: "",
    path: "",
    target: "",
  });
  const [error, err] = useState("");
  const [busy, wait] = useState(false);
  const [targets, found] = useState([]);
  return (
    <Dialog title="Import from repository" close={close}>
      <p>
        Load the same top-level Python function at two revisions. Add your own
        test cases after import.
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          wait(true);
          try {
            load(await api("import", s));
            close();
          } catch (e) {
            err(e.message);
            wait(false);
          }
        }}
      >
        <label>
          Provider
          <select
            value={s.provider}
            onChange={(e) => set({ ...s, provider: e.target.value })}
          >
            <option value="github">GitHub</option>
            <option value="gitlab">GitLab</option>
          </select>
        </label>
        {Object.entries({
          repo: ["Repository", "owner/project"],
          ref: [
            s.provider === "github"
              ? "Pull request number or full commit SHA"
              : "Merge request number or full commit SHA",
            "42",
          ],
          path: ["File path", "src/pricing.py"],
          target: ["Function", "shipping_fee"],
        }).map(([k, [l, h]]) => (
          <label key={k}>
            {l}
            <input
              list={k === "target" ? "functions" : undefined}
              required
              value={s[k]}
              placeholder={h}
              onChange={(e) => set({ ...s, [k]: e.target.value })}
            />
          </label>
        ))}
        <datalist id="functions">
          {targets.map((t) => (
            <option key={t} value={t} />
          ))}
        </datalist>
        <button
          type="button"
          className="link"
          disabled={busy}
          onClick={async () => {
            wait(true);
            err("");
            try {
              const { target, ...file } = s;
              const res = await api("functions", file);
              found(res.targets);
              if (!res.targets.length)
                err("No changed functions common to both revisions.");
              else set({ ...s, target: res.targets[0] });
            } catch (e) {
              err(e.message);
            } finally {
              wait(false);
            }
          }}
        >
          Find changed functions
        </button>
        {targets.length > 0 && (
          <div className="tabs">
            {targets.map((t) => (
              <button
                key={t}
                type="button"
                aria-pressed={s.target === t}
                onClick={() => set({ ...s, target: t })}
              >
                {t}
              </button>
            ))}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          {busy ? "Loading…" : "Import function"}
          <ArrowRight />
        </button>
      </form>
    </Dialog>
  );
}
const blank = {
  title: "",
  target: "",
  base: "",
  head: "",
  checks: [
    { args: [], expected: null },
    { args: [], expected: null },
  ],
};
const draft = (c) => ({
  ...c,
  mode: "model",
  rounds: c.rounds || 2,
  repair_limit: c.repair_limit || 3,
  infer: c.infer || false,
  patch: c.patch || "",
  checks: c.checks.map((t) => ({
    args: j(t.args),
    expected: j(t.expected),
    kind: t.kind || "preserve",
  })),
});
function Compose({ data, set, config, go, connected, connect }) {
  const [modal, show] = useState(false),
    [busy, wait] = useState(false),
    [error, err] = useState("");
  const setField = (k, v) => set({ ...data, [k]: v });
  const changeCheck = (i, key, val) =>
    setField(
      "checks",
      data.checks.map((t, a) => (i === a ? { ...t, [key]: val } : t)),
    );
  const run = async () => {
    if (!config.model) return connect();
    wait(true);
    err("");
    try {
      const checks = data.checks.map((c, i) => {
        try {
          const args = JSON.parse(c.args);
          if (!Array.isArray(args)) throw Error();
          return { ...c, args, expected: JSON.parse(c.expected) };
        } catch {
          throw Error(
            "Check " +
              (i + 1) +
              " needs a JSON argument list and expected value.",
          );
        }
      });
      const res = await api("reviews", { ...data, checks }, connected);
      go("review/" + res.id);
    } catch (e) {
      err(e.message);
      wait(false);
    }
  };
  const btn = (
    <button className="primary" disabled={busy} onClick={run}>
      {config.model ? (
        <>
          <Play fill="currentColor" />
          Start review
        </>
      ) : (
        <>
          <KeyRound />
          Connect AI provider
        </>
      )}
    </button>
  );
  return (
    <>
      <div className="heading">
        <div>
          <h1>New review</h1>
          <p>Debate a change, reproduce each claim and verify the repair.</p>
        </div>
        <div className="actions">
          <div className="samples">
            <FlaskConical />
            Examples
            <ChevronDown />
            <select
              aria-label="Load example"
              value=""
              onChange={(e) => {
                set(
                  draft(
                    e.target.value === "clear"
                      ? blank
                      : config.examples[e.target.value],
                  ),
                );
                err("");
              }}
            >
              <option disabled value="">
                Select an example
              </option>
              {config.examples.map((v, i) => (
                <option key={i} value={i}>
                  {v.title}
                </option>
              ))}
              <option value="clear">Start blank</option>
            </select>
          </div>
          {btn}
        </div>
      </div>
      <Team config={config} data={data} change={setField} go={go} />
      <section className="panel source">
        <div className="row">
          <h2>
            <GitCompareArrows />
            Code change
          </h2>
          <button className="link" onClick={() => show(true)}>
            <GitPullRequest />
            Import from repository
          </button>
        </div>
        <div className="fields">
          <label>
            Change description
            <input
              placeholder="Describe the intended change"
              value={data.title}
              onChange={(e) => setField("title", e.target.value)}
            />
          </label>
          <label>
            Function name
            <input
              className="mono"
              value={data.target}
              placeholder="function_name"
              onChange={(e) => setField("target", e.target.value)}
            />
          </label>
        </div>
        {data.origin && data.origin !== "Editor" && (
          <p className="origin">{data.origin}</p>
        )}
        <div className="editors">
          <Editor
            icon={GitBranch}
            label="Base revision"
            value={data.base}
            change={(v) => setField("base", v)}
          />
          <Editor
            icon={GitPullRequest}
            label="Proposed change"
            value={data.head}
            change={(v) => setField("head", v)}
          />
        </div>
        <details className="patch">
          <summary>
            <ChevronRight />
            Candidate patch <span>Optional</span>
          </summary>
          <Editor
            icon={FileCode2}
            label="Try this repair first"
            value={data.patch}
            change={(v) => setField("patch", v)}
          />
        </details>
      </section>
      <section className="panel">
        <div className="row">
          <h2>
            <FlaskConical />
            Test cases <b>{data.checks.length}</b>
          </h2>
          <button
            className="link"
            disabled={data.checks.length >= 24}
            onClick={() =>
              setField("checks", [
                ...data.checks,
                { kind: "preserve", args: "", expected: "" },
              ])
            }
          >
            <Plus />
            Add case
          </button>
        </div>
        <div className="tests">
          <div className="test labels">
            <span>#</span>
            <span>Arguments</span>
            <span>Expected output</span>
            <span>Behavior</span>
          </div>
          {data.checks.map((c, i) => (
            <div className="test" key={i}>
              <span>{i + 1}</span>
              {["args", "expected"].map((k) => (
                <input
                  className="mono"
                  key={k}
                  aria-label={k + " " + (i + 1)}
                  value={c[k]}
                  placeholder={k === "args" ? "[1, 2]" : "3"}
                  onChange={(e) => changeCheck(i, k, e.target.value)}
                />
              ))}
              <select
                aria-label={"Behavior " + (i + 1)}
                value={c.kind}
                onChange={(e) => changeCheck(i, "kind", e.target.value)}
              >
                <option value="preserve">Preserve</option>
                <option value="intent">New behavior</option>
              </select>
              <button
                className="icon"
                aria-label={"Delete case " + (i + 1)}

                onClick={() =>
                  setField(
                    "checks",
                    data.checks.filter((_, a) => a !== i),
                  )
                }
              >
                <Trash2 />
              </button>
            </div>
          ))}
        </div>
        <label className="auto">
          <input
            type="checkbox"
            checked={data.infer}
            onChange={(e) => setField("infer", e.target.checked)}
          />
          Generate additional examples and use existing return values as
          expectations. Enable only for behavior that should stay unchanged.
        </label>
        <p className="hint">
          Use JSON values. Preserve checks must pass on the base. New behavior
          must survive the repair.
        </p>
      </section>
      <div className="row bottom">
        <p className="hint">
          Code and examples go to the configured AI endpoint. Verify that you're
          allowed to share them.
        </p>
        {btn}
      </div>
      {modal && (
        <Import
          close={() => show(false)}
          load={(s) => set(draft({ ...blank, ...s, checks: [] }))}
        />
      )}
      {error && (
        <div className="toast" role="alert">
          {error}
          <button className="icon" onClick={() => err("")}>
            <X />
          </button>
        </div>
      )}
    </>
  );
}
function Badge({ status }) {
  return <span className={"badge " + status}>{status}</span>;
}
function List({ go }) {
  const [rows, set] = useState(null),
    [error, err] = useState("");
  useEffect(() => {
    const load = () =>
      api("reviews")
        .then((rows) => {
          err("");
          set(rows);
        })
        .catch((e) => err(e.message));
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, []);
  return (
    <>
      <div className="heading">
        <div>
          <h1>Review history</h1>
          <p>Latest 100 runs saved in this workspace.</p>
        </div>
        <button className="primary" onClick={() => go("new")}>
          <Plus />
          New review
        </button>
      </div>
      <section className="panel">
        {error ||
          (!rows
            ? "Loading…"
            : !rows.length
              ? "Run a review to see its evidence here."
              : rows.map((r) => (
                  <button
                    key={r.id}
                    className="history"
                    onClick={() => go("review/" + r.id)}
                  >
                    <span>
                      {r.title}
                      <small>{new Date(r.created).toLocaleString()}</small>
                    </span>
                    <Badge status={r.status} />
                    <ChevronRight />
                  </button>
                )))}
      </section>
    </>
  );
}
const showVal = (v) => (v === undefined ? "—" : v.exception || j(v.value));
function Report({ id, edit }) {
  const [job, set] = useState(null),
    [error, err] = useState("");
  useEffect(() => {
    let live = true,
      t;
    async function load() {
      try {
        const r = await api(id === "demo" ? "demo" : "reviews/" + id);
        if (live) {
          set(r);
          if (r.status === "running") t = setTimeout(load, 450);
        }
      } catch (e) {
        err(e.message);
      }
    }
    load();
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [id]);
  if (error)
    return (
      <section className="panel">
        <p role="alert">{error}</p>
        <button className="primary" onClick={() => location.reload()}>
          Reload review
        </button>
      </section>
    );
  if (!job || job.status === "running")
    return (
      <>
        <div className="heading">
          <div>
            <h1>{job?.title || "Review in progress"}</h1>
            <p>Progress is saved. You can return from History.</p>
          </div>
        </div>
        {job && <Timeline job={job} />}
      </>
    );
  if (job.submission.kind === "project" || job.submission.kind === "hook")
    return <ProjectReport job={job} edit={edit} download={download} />;
  const r = job.report,
    f = r?.findings[0],
    last = r?.attempts.at(-1);
  return (
    <>
      <button className="link" onClick={() => edit(job.submission)}>
        <ArrowLeft />
        Edit submission
      </button>
      <div className="heading">
        <div>
          <h1>{job.title}</h1>
          <p>
            {id === "demo" ? "Recorded run · " : ""}
            {job.submission.target} · {r?.model || "AI"}{" "}
            {r && "· " + r.ms + " ms"}
          </p>
        </div>
        {r && (
          <button onClick={() => download(job, "review-" + id)}>
            <Download />
            Audit JSON
          </button>
        )}
      </div>
      {!r ? (
        <>
          <p role="alert">{job.stage}</p>
          <Timeline job={job} />
        </>
      ) : (
        <>
          <section className="panel">
            <div className="row">
              <h2>
                {f ? <CircleCheck /> : <CircleAlert />}
                {f
                  ? r.findings.length +
                    " verified " +
                    (r.findings.length === 1 ? "finding" : "findings")
                  : "No feedback released"}
              </h2>
              <Badge status={r.status} />
            </div>
            <p>{r.reason}</p>
            {r.findings.map((v, i) => (
              <p key={i}>
                {v.claim_id} · {v.summary}{" "}
                {v.expectation === "base-derived"
                  ? "Based on inferred expectations."
                  : ""}
              </p>
            ))}
            <Delivery
              job={job}
              send={() => api("reviews/" + id + "/publish", {})}
            />
            {r.witnesses && (
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Arguments",
                        "Expected",
                        "Base",
                        "Proposed",
                        "Repair",
                        "Check",
                      ].map((k) => (
                        <th key={k}>{k}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {r.inputs.map((args, i) => {
                      const c = r.checks[i],
                        guard = r.guards.includes(i);
                      if (!c && !guard) return null;
                      return (
                        <tr key={i} className="mono">
                          <td>{j(args)}</td>
                          <td>{c ? j(c.expected) : showVal(r.base.rows[i])}</td>
                          <td>{showVal(r.base.rows[i])}</td>
                          <td className={r.witnesses.includes(i) ? "fail" : ""}>
                            {showVal(r.head.rows[i])}
                          </td>
                          <td className="pass">
                            {f ? showVal(last.run.rows[i]) : "—"}
                          </td>
                          <td>{c?.kind || "control"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          {f && (
            <section className="panel">
              <div className="row">
                <h2>
                  <FileCode2 />
                  Verified repair
                </h2>
                <button
                  className="link"
                  onClick={() => download({ findings: r.findings }, "feedback")}
                >
                  <Download />
                  Feedback JSON
                </button>
              </div>
              <pre className="diff">
                {f.patch.split("\n").map((l, i) => (
                  <div
                    key={i}
                    className={
                      l[0] === "+" ? "insert" : l[0] === "-" ? "remove" : ""
                    }
                  >
                    {l}
                  </div>
                ))}
              </pre>
              <p>
                Evidence applies to the listed inputs. Review the full
                application before merging.
              </p>
            </section>
          )}
          <Timeline job={job} />
          <section className="panel">
            <h2>
              <Terminal />
              Repair attempts and revisions
            </h2>

            {r.attempts.map((a, i) => (
              <details key={i}>
                <summary>
                  <ChevronRight />
                  Attempt {i + 1} · {a.source} · {a.reason || "Passed twice"}
                </summary>
                <pre className="diff">{a.code}</pre>
              </details>
            ))}
            <details>
              <summary>
                <ChevronRight />
                Revision and test identifiers
              </summary>
              <pre className="origin">
                {[
                  "Base " + (r.base?.revision || "unexecuted"),
                  "Head " + (r.head?.revision || "unexecuted"),
                  "Checks " + (r.suite || "unavailable"),
                  "Input " + r.input_hash,
                ].join("\n")}
              </pre>
            </details>
          </section>
        </>
      )}
    </>
  );
}
function Benchmark() {
  const [data, set] = useState(),
    [error, err] = useState("");
  useEffect(() => {
    api("benchmark")
      .then(set)
      .catch((e) => err(e.message));
  }, []);
  if (!data) return <p>{error || "Loading…"}</p>;
  const pct = (x) => (x == null ? "—" : (100 * x).toFixed(1) + "%");
  const released = data.rows.filter((r) => r.released),
    passed = released.filter((r) => r.holdout);
  return (
    <>
      <div className="heading">
        <div>
          <h1>Research benchmark</h1>
          <p>
            Model comparison and a separate rules baseline · Python{" "}
            {data.python}
          </p>
        </div>
        <button onClick={() => download(data, "benchmark")}>
          <Download />
          Results
        </button>
      </div>
      {data.external && (
        <section className="panel">
          <h2>
            <ChartNoAxesCombined />
            HumanEval mutation study · {data.external.observations} changes
          </h2>
          <p>
            Deterministic rules on 76 paired tasks. Each pair includes one
            synthetic regression and one behavior-preserving edit. Tasks were
            selected for runnable tests and detectable changes.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Decision",
                    "True alerts",
                    "False alerts",
                    "Missed",
                    "Precision",
                    "Recall",
                    "F1",
                  ].map((v) => (
                    <th key={v}>{v}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Object.entries({
                  candidate: "Initial proposal",
                  reproduced: "Execution reproduced",
                  released: "Repair verified",
                }).map(([key, label]) => {
                  const m = data.external.metrics[key];
                  return (
                    <tr key={key}>
                      <td>{label}</td>
                      <td>{m.tp}</td>
                      <td>{m.fp}</td>
                      <td>{m.fn}</td>
                      <td>{pct(m.precision)}</td>
                      <td>{pct(m.recall)}</td>
                      <td>{pct(m.f1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            Requiring a repair withheld {data.external.suppressed} reproduced
            defects. {data.external.hidden_pass} of{" "}
            {data.external.hidden_checked} released repairs passed one extra
            hidden example each. Median {data.external.median_ms} ms · 95th
            percentile {data.external.p95_ms} ms.
          </p>
        </section>
      )}
      {data.comparison && (
        <section className="panel">
          <h2>
            <Network />
            Model comparison
          </h2>
          <p>
            Recorded with {data.comparison.rows[0].trace.model} on{" "}
            {data.comparison.rows.length} synthetic changes. These runs
            demonstrate how each decision differs. They are too small to
            estimate performance.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Decision</th>
                  {data.comparison.rows.map((x) => (
                    <th key={x.title}>{x.title}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[
                  "Single proposal",
                  "Collaborative review",
                  "Adversarial debate",
                  "First verified repair",
                  "Bounded repair",
                ].map((label, i) => (
                  <tr key={i}>
                    <td>
                      E{i + 1} · {label}
                    </td>
                    {data.comparison.rows.map((x) => (
                      <td key={x.title}>
                        {x["E" + (i + 1)] ? "Flagged" : "No alert"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <section className="panel">
        <h2>
          <ChartNoAxesCombined />
          Rules baseline · {data.rows.length} cases
        </h2>
        <p>
          Each row scores a different decision on the same examples. The bundled
          synthetic pilot demonstrates the method. It cannot establish
          real-world accuracy.
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Decision",
                  "True alerts",
                  "False alerts",
                  "Missed",
                  "Precision",
                  "Recall",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries({
                candidate: "Initial proposal",
                debated: "After challenge",
                head_only: "Proposed revision only",
                reproduced: "Reproduced",
                first: "First repair",
                released: "Final release",
              }).map(([k, label]) => {
                let m = data.metrics[k];
                return (
                  <tr key={k}>
                    <td>{label}</td>
                    <td>{m.tp}</td>
                    <td>{m.fp}</td>
                    <td>{m.fn}</td>
                    <td>{pct(m.precision)}</td>
                    <td>{pct(m.recall)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p>
          {passed.length} of {released.length} released repairs passed the
          held-out examples. Median review took {data.median_ms} ms.
        </p>
      </section>
      <section className="panel">
        <h2>Case outcomes</h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Change</th>
                <th>Known regression</th>
                <th>Decision</th>
                <th>Holdout</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r, i) => (
                <tr key={i}>
                  <td>{r.title}</td>
                  <td>{r.label ? "Yes" : "No"}</td>
                  <td>
                    <Badge status={r.status} />
                  </td>
                  <td>
                    {r.holdout === null ? "—" : r.holdout ? "Pass" : "Fail"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
function App() {
  const [login, allowLogin] = useState(false);
  const [project, updateProject] = useState(null);
  const [connected, saveConnection] = useState(null),
    [selecting, selectProvider] = useState(false);
  const [route, setRoute] = useState(location.hash.slice(1) || "new"),
    [data, set] = useState(),
    [config, setup] = useState(),
    [error, err] = useState(""),
    [help, toggle] = useState(false);
  const go = (r) => {
    location.hash = r;
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    const change = () => {
      setRoute(location.hash.slice(1) || "new");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    api("config")
      .then((c) => {
        setup(c);
        set(draft(c.examples[0]));
      })
      .catch((e) => {
        err(e);
        if (e.needsToken)
          fetch("/healthz")
            .then((r) => r.json())
            .then((d) => allowLogin(d.github_login === true))
            .catch(() => {});
      });
    return () => window.removeEventListener("hashchange", change);
  }, []);
  if (error && !error.needsToken)
    return (
      <main>
        <section className="panel">
          <h2>Couldn’t load ExecutionGuard</h2>
          <p role="alert">{error.message}</p>
          <button className="primary" onClick={() => location.reload()}>
            Retry
          </button>
        </section>
      </main>
    );
  if (error)
    return (
      <main>
        <form
          className="panel"
          onSubmit={(e) => {
            e.preventDefault();
            sessionStorage.egKey = e.target.key.value.trim();
            location.reload();
          }}
        >
          <h2>
            <LockKeyhole />
            ExecutionGuard
          </h2>
          <p role="alert">{error.message}</p>
          <label>
            Workspace access token
            <input name="key" type="password" required autoComplete="off" />
            <small>
              Use your workspace token here. Enter provider keys only in AI
              settings.
            </small>
          </label>
          <button className="primary">Connect</button>
          {login && (
            <a className="githubSignin" href="/github/login">
              Sign in with GitHub
            </a>
          )}
        </form>
      </main>
    );
  if (!data) return <main>Loading workspace…</main>;
  const effective = connected
    ? {
        ...config,
        model: true,
        roles: Object.fromEntries(
          Object.keys(config.roles).map((role) => [role, connected.model]),
        ),
      }
    : config;
  const readOnly = config.account.role === "auditor";
  const connect = () => selectProvider(true);
  return (
    <>
      <header>
        <div className="nav">
          <a className="brand" href="#new">
            <span>
              <ShieldCheck />
            </span>
            ExecutionGuard
          </a>
          <nav>
            {[
              ["new", "New review", GitCompareArrows],
              ["projects", "Projects", Layers],
              ...(config.account.role === "admin"
                ? [["repositories", "Repositories", GitBranch]]
                : []),
              ["history", "History", History],
              ["benchmark", "Benchmark", ChartNoAxesCombined],
            ]
              .filter(
                ([key]) => !readOnly || ["history", "benchmark"].includes(key),
              )
              .map(([key, label, Icon]) => (
                <a
                  key={key}
                  className={
                    route === key ||
                    (key === "history" && route.startsWith("review/"))
                      ? "active"
                      : ""
                  }
                  href={"#" + key}
                >
                  <Icon />
                  {label}
                </a>
              ))}
          </nav>
          <div className="tools">
            {!readOnly && (
              <button className="cloudSwitch" onClick={connect}>
                <Cloud />
                {connected
                  ? connected.label
                  : config.model
                    ? "Server model"
                    : "AI settings"}
                {effective.model && <i />}
              </button>
            )}
            <button
              className="icon"
              aria-label="Review guide"
              title="Review guide"
              onClick={() => toggle(true)}
            >
              <BookOpen />
            </button>
          </div>
        </div>
      </header>
      <main>
        {readOnly && !route.startsWith("review/") && route !== "benchmark" ? (
          <List go={go} />
        ) : route === "repositories" && config.account.role === "admin" ? (
          <Repositories />
        ) : route === "projects" ? (
          <Projects
            project={project}
            update={updateProject}
            config={effective}
            connected={connected}
            go={go}
            connect={connect}
          />
        ) : route === "history" ? (
          <List go={go} />
        ) : route === "benchmark" ? (
          <Benchmark />
        ) : route.startsWith("review/") ? (
          <Report
            key={route}
            id={route.split("/")[1]}
            go={go}
            edit={(c) => {
              if (c.kind === "project") {
                updateProject(c);
                go("projects");
                return;
              }
              set(draft(c));
              go("new");
            }}
          />
        ) : (
          <Compose
            data={data}
            set={set}
            config={effective}
            go={go}
            connected={connected}
            connect={connect}
          />
        )}
      </main>
      {selecting && (
        <ProviderDialog
          config={config}
          connected={connected}
          close={() => selectProvider(false)}
          save={(provider) => {
            saveConnection(provider);
            selectProvider(false);
          }}
        />
      )}
      {help && (
        <Dialog title="Review guide" close={() => toggle(false)}>
          <p>
            Workspace · {config.account.name} · {config.account.role}
          </p>
          {(sessionStorage.egKey ||
            config.account.name.startsWith("github-")) && (
            <button
              onClick={async () => {
                if (config.account.name.startsWith("github-"))
                  await api("github/logout", {});
                sessionStorage.removeItem("egKey");
                location.replace(location.pathname);
                location.reload();
              }}
            >
              Sign out
            </button>
          )}
          <h3>Project reviews</h3>
          <p>
            In Projects, choose Agent example for a multi-file debate and
            generated repair. Privacy example replays supplied tests and a patch
            without calling a model. Both need a project runner.
          </p>
          <p>
            Try the shipping example first. The new premium rule should leave
            the existing 50-unit threshold intact.
          </p>
          <h3>1. Compare a function</h3>
          <p>
            Use the same plain Python function name in both editors. Use
            positional parameters, simple loops and standard arithmetic.
            Imports, annotations, classes and external dependencies are
            unsupported.
          </p>
          <h3>2. Define the contract</h3>
          <p>
            Enter JSON arguments such as [50, false] and an expected return
            value. Supply preserved examples or opt in to generated examples.
            Mark intended differences as new behavior.
          </p>
          <h3>3. Inspect the evidence</h3>
          <p>
            Only a preserved case passing on the base and failing on the change
            can trigger a repair. The repair must pass all checks twice. Other
            outcomes stay in the audit trail.
          </p>
          <p>
            Review uses separate model roles. Each surviving claim is tested
            independently. The benchmark distinguishes model runs from the
            rule-based comparison.
          </p>
        </Dialog>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
