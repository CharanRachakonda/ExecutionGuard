import { ApplyFix } from "./repositories";
import React, { useState } from "react";
import {
  ArrowLeft,
  Layers,
  Download,
  FileCode2,
  GitBranch,
  Plus,
  Play,
  Trash2,
  ShieldCheck,
} from "lucide-react";
import { api } from "./api";
import { Delivery, Timeline } from "./team";
import "./projects.css";

const languages = {
  python: "Python",
  javascript: "JavaScript",
  typescript: "TypeScript",
  java: "Java",
  cpp: "C++",
  c: "C",
};
const groups = {
  base: "Base",
  head: "Proposed",
  tests: "Preserve",
  intent: "New behavior",
  patch: "Repair",
};
const tips = {
  base: "Original source files and their dependencies.",
  head: "Changed source files and their dependencies.",
  tests:
    "Each test must pass on the original code. Mark any required privacy or access checks as policy tests.",
  intent: "Tests for intended new behavior. A repair must satisfy these too.",
  patch:
    "Optional replacements for proposed source files. Use the same file paths.",
};
const runners = {
  python: "unittest.TestCase",
  javascript: "node:test",
  typescript: "node:test with erasable types",
  java: "default-package class with a main method and assertions",
  cpp: "C++17 main returning zero on success",
  c: "C11 main returning zero on success",
};

export function Projects({ config, connected, connect, go, project, update }) {
  const p = project || config.project_example;
  const [tab, select] = useState("head"),
    [focus, choose] = useState(""),
    [path, enter] = useState(""),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  const [repo, change] = useState({
    provider: "github",
    repo: "",
    ref: "",
    directory: "",
    language: "python",
  });
  const patch = (fields) => update({ ...p, ...fields });
  const files = p[tab] || {},
    key = Object.hasOwn(files, focus) ? focus : Object.keys(files)[0];
  function write(name, value) {
    patch({ [tab]: { ...files, [name]: value } });
    choose(name);
  }
  function remove() {
    const next = { ...files };
    delete next[key];
    patch({
      [tab]: next,
      ...(tab === "tests"
        ? { policies: (p.policies || []).filter((k) => k !== key) }
        : {}),
    });
    choose("");
  }
  async function perform(fn) {
    setBusy(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  function load(value) {
    update(value);
    select("head");
    choose("");
    enter("");
    fail("");
  }
  const run = () =>
    perform(async () => {
      if (p.mode === "model" && !config.model) return connect();
      const res = await api(
        "projects",
        p,
        p.mode === "model" ? connected : null,
      );
      go("review/" + res.id);
    });
  return (
    <div className="project">
      <div className="heading">
        <div>
          <h1>Project review</h1>
          <p>Compare modules, replay existing tests and verify a repair.</p>
          {config.python_only && (
            <p>
              Hosted Python · Use unittest and self-contained modules. Other
              languages require a Docker runner.
            </p>
          )}
        </div>
        <div className="actions">
          <button onClick={() => load(config.project_example)}>
            Privacy example
          </button>
          <button
            onClick={() =>
              load({
                ...config.project_example,
                mode: "model",
                patch: {},
                generate: true,
              })
            }
          >
            Agent example
          </button>
          <button
            onClick={() =>
              load({
                kind: "project",
                title: "",
                language: p.language,
                mode: "model",
                base: {},
                head: {},
                tests: {},
                patch: {},
                intent: {},
              })
            }
          >
            <Plus />
            New project
          </button>
        </div>
      </div>
      <details className="panel">
        <summary>
          <GitBranch />
          Import a pull request, merge request or commit
        </summary>
        <form
          className="repoFields"
          onSubmit={(e) => {
            e.preventDefault();
            perform(async () => {
              const data = await api("project-import", repo);
              load({ ...data, mode: "model" });
            });
          }}
        >
          <label>
            Provider
            <select
              value={repo.provider}
              onChange={(e) => change({ ...repo, provider: e.target.value })}
            >
              <option value="github">GitHub</option>
              <option value="gitlab">GitLab</option>
            </select>
          </label>
          {Object.entries({
            repo: "Owner / repository",
            ref: "Number or full SHA",
            directory: "Source folder (optional)",
          }).map(([name, label]) => (
            <label key={name}>
              {label}
              <input
                required={name !== "directory"}
                value={repo[name]}
                onChange={(e) =>
                  change({ ...repo, [name]: e.target.value.trim() })
                }
              />
            </label>
          ))}
          <label>
            Language
            <select
              value={repo.language}
              onChange={(e) => change({ ...repo, language: e.target.value })}
            >
              {Object.entries(languages).map(([k, v]) => (
                <option
                  disabled={config.python_only && k !== "python"}
                  key={k}
                  value={k}
                >
                  {v}
                </option>
              ))}
            </select>
          </label>
          <button disabled={busy}>Import files</button>
        </form>
        <p>
          Imports up to 48 source and test files per revision. Review the
          selected files before sending them to your provider.
        </p>
      </details>
      {p.source && (
        <p className="pin">
          {p.source.repo} · {p.source.directory || "/"} ·{" "}
          {p.revisions.map((s) => s.slice(0, 10)).join(" → ")}
        </p>
      )}
      <section className="panel">
        <div className="row">
          <h2>
            <Layers />
            Workspace
          </h2>
          <span>
            {languages[p.language]} · {Object.keys(p.head).length} proposed
            files
          </span>
        </div>
        <div className="fields">
          <label>
            Change description
            <input
              value={p.title}
              onChange={(e) => patch({ title: e.target.value })}
            />
          </label>
          <label>
            Language
            <select
              disabled={!!p.source}
              value={p.language}
              onChange={(e) => patch({ language: e.target.value })}
            >
              {Object.entries(languages).map(([k, v]) => (
                <option
                  disabled={config.python_only && k !== "python"}
                  key={k}
                  value={k}
                >
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="tabs">
          {Object.entries(groups).map(([k, v]) => (
            <button
              key={k}
              aria-pressed={k === tab}
              onClick={() => {
                select(k);
                choose("");
                enter("");
              }}
            >
              {v} · {Object.keys(p[k] || {}).length}
            </button>
          ))}
        </div>
        <p>{tips[tab]}</p>
        <div className="fileArea">
          <aside>
            {Object.keys(files).map((name) => (
              <button
                key={name}
                aria-pressed={key === name}
                onClick={() => choose(name)}
              >
                <FileCode2 />
                {name}
              </button>
            ))}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!path.trim() || Object.hasOwn(files, path.trim())) return;
                write(path.trim(), "");
                enter("");
              }}
            >
              <input
                aria-label="New file path"
                placeholder="Path to new file"
                value={path}
                onChange={(e) => enter(e.target.value)}
              />
              <button aria-label="Add file">
                <Plus />
              </button>
            </form>
            {tab === "base" && (
              <button
                onClick={() => {
                  patch({ head: { ...p.base, ...p.head } });
                  select("head");
                }}
              >
                Copy missing to proposal
              </button>
            )}
          </aside>
          <div className="sourcePane">
            {key ? (
              <>
                <div className="row">
                  <code>{key}</code>
                  <div className="actions">
                    {tab === "tests" && (
                      <label className="tick">
                        <input
                          type="checkbox"
                          checked={(p.policies || []).includes(key)}
                          onChange={(e) =>
                            patch({
                              policies: e.target.checked
                                ? [...(p.policies || []), key]
                                : p.policies.filter((k) => k !== key),
                            })
                          }
                        />
                        Policy
                      </label>
                    )}
                    {tab === "head" && (
                      <button
                        onClick={() => {
                          patch({ patch: { [key]: files[key], ...p.patch } });
                          choose(key);
                          select("patch");
                        }}
                      >
                        Edit repair
                      </button>
                    )}
                    <button aria-label="Remove file" onClick={remove}>
                      <Trash2 />
                    </button>
                  </div>
                </div>
                <textarea
                  key={tab + key}
                  aria-label={"Edit " + key}
                  spellCheck={false}
                  value={files[key]}
                  onChange={(e) => write(key, e.target.value)}
                />
              </>
            ) : (
              <p>Add a file to this section to start editing.</p>
            )}
          </div>
        </div>
        <p>
          Test format · {runners[p.language]}. Each test file runs separately
          with the source files in a fresh{" "}
          {config.python_only ? "Python process" : "container"}.
        </p>
      </section>
      <section className="panel">
        <h2>
          <ShieldCheck />
          Verification
        </h2>
        <div className="repoFields">
          <label>
            Review mode
            <select
              value={p.mode}
              onChange={(e) => patch({ mode: e.target.value, generate: false })}
            >
              <option value="model">Agent debate & repair</option>
              <option value="verify">Run supplied tests & repair</option>
            </select>
          </label>
          {p.mode === "model" && (
            <>
              <label>
                Debate rounds
                <select
                  value={p.rounds || 2}
                  onChange={(e) => patch({ rounds: +e.target.value })}
                >
                  {[2, 3, 4].map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
              <label>
                Repair attempts
                <select
                  value={p.repair_limit || 2}
                  onChange={(e) => patch({ repair_limit: +e.target.value })}
                >
                  {[1, 2, 3, 4, 5].map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
              <label className="tick">
                <input
                  type="checkbox"
                  checked={!!p.generate}
                  onChange={(e) => patch({ generate: e.target.checked })}
                />
                Generate one additional test
              </label>
            </>
          )}
          <button
            disabled={
              busy || !config.projects || config.account.role === "auditor"
            }
            className="primary"
            onClick={run}
          >
            <Play />
            {busy
              ? "Submitting…"
              : p.mode === "model" && !config.model
                ? "Connect AI provider"
                : "Run project"}
          </button>
        </div>
        <p>
          {p.mode === "model"
            ? "The provider receives source, tests and diagnostics. Remove secrets first. Model charges may apply."
            : "Uses only the submitted source, tests and optional repair. No model calls."}
        </p>
        {p.mode === "model" && Object.keys(p.patch || {}).length > 0 && (
          <p>
            We'll try your supplied repair first. Remove it in the Repair tab to
            have the agent write the first patch.
          </p>
        )}
        {!config.projects && (
          <p role="alert">
            The project runner is offline. Set up Docker using the project guide
            in the repository.
          </p>
        )}
      </section>
      {error && (
        <div className="projectError" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function ProjectReport({ job, edit, download }) {
  const r = job.report;
  if (!r)
    return (
      <section className="panel">
        <h2>Review unavailable</h2>
        <p role="alert">{job.stage}</p>
        <Timeline job={job} />
      </section>
    );
  const runs = [
    ["Base", r.base],
    ["Proposal", r.head],
    ...r.attempts.map((a, i) => ["Repair " + (i + 1), a.run]),
  ].filter(([, v]) => v);
  return (
    <div className="project">
      <button className="link" onClick={() => edit(job.submission)}>
        <ArrowLeft />
        Edit project
      </button>
      <div className="heading">
        <div>
          <h1>{job.title}</h1>
          <p>
            {languages[r.language]} · {r.model || "Supplied tests"} ·{" "}
            {(r.ms / 1000).toFixed(1)} seconds
          </p>
        </div>
        <button onClick={() => download(job, "project-" + job.id)}>
          <Download />
          Audit JSON
        </button>
      </div>
      <section className="panel">
        <h2>
          <ShieldCheck />
          {r.status === "verified"
            ? "Verified repair"
            : "No feedback released"}{" "}
          <b>{r.status}</b>
        </h2>
        <p>{r.reason}</p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Test file</th>
                {runs.map(([name]) => (
                  <th key={name}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.keys({ ...r.tests, ...job.submission.intent }).map(
                (name) => (
                  <tr key={name}>
                    <td>
                      {name}{" "}
                      {r.policies.includes(name)
                        ? "· policy"
                        : name === r.generated
                          ? "· generated"
                          : job.submission.intent[name]
                            ? "· new"
                            : ""}
                    </td>
                    {runs.map(([k, v]) => (
                      <td key={k}>
                        <strong
                          className={
                            v.results[name]?.status === "pass"
                              ? "passText"
                              : "failText"
                          }
                        >
                          {v.results[name]?.status || "—"}
                        </strong>
                        {v.replay?.results[name] &&
                          " · replay " + v.replay.results[name].status}
                      </td>
                    ))}
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
        {r.findings.length > 0 && (
          <>
            <h2>Suggested patch</h2>
            <pre>{r.findings[0].patch}</pre>
            <ApplyFix job={job} />
            <Delivery
              job={job}
              send={() => api("reviews/" + job.id + "/publish", {})}
            />
          </>
        )}
      </section>
      <section className="panel">
        <h2>Execution details</h2>
        {r.attempts.map(
          (a, i) =>
            a.reason && (
              <p key={i}>
                Repair {i + 1} · {a.reason}
              </p>
            ),
        )}
        {runs.map(([name, v]) => (
          <details key={name}>
            <summary>
              {name} · {v.revision.slice(0, 12)}
            </summary>
            {Object.entries(v.results).map(([file, row]) => (
              <pre key={file}>
                {file} · {row.ms} ms{"\n"}
                {row.detail || row.status}
              </pre>
            ))}
          </details>
        ))}
        <details>
          <summary>Changed files and dependencies</summary>
          <pre>{r.changes}</pre>
          <pre>{JSON.stringify(r.dependencies, null, 2)}</pre>
        </details>
        {r.generated && (
          <details>
            <summary>Generated test</summary>
            <pre>{r.tests[r.generated]}</pre>
          </details>
        )}
      </section>
      <Timeline job={job} />
    </div>
  );
}
