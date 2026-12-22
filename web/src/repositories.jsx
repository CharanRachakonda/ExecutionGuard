import React, { useEffect, useState } from "react";
import {
  Github,
  GitPullRequest,
  GitBranch,
  Settings2,
  ShieldCheck,
  RefreshCw,
  Plus,
  LockKeyhole,
  Check,
  Copy,
  ExternalLink,
  Pause,
  Play,
} from "lucide-react";
import { api } from "./api";
import "./repositories.css";

const languages = {
  python: "Python",
  javascript: "JavaScript",
  typescript: "TypeScript",
  java: "Java",
  cpp: "C++",
  c: "C",
};
function Editor({ draft, change, config, busy, save, close }) {
  function update(field, value) {
    const next = { ...draft, [field]: value };
    if (!next.repair) next.generate = false;
    if (!next.pulls || !next.repair) next.comments = next.apply = false;
    change(next);
  }
  const toggles = [
    [
      "pulls",
      "Pull requests",
      "Review new, reopened and updated PRs when ready for review.",
    ],
    [
      "pushes",
      "Branch pushes",
      "Compare the previous branch tip with the latest commit. A push to a PR can trigger two reviews.",
    ],
    [
      "repair",
      "AI debate and repair",
      "Send the selected source and tests to the server model. Model usage counts against the server account.",
      !config.model,
    ],
    [
      "generate",
      "Generate a test",
      "Ask the test designer to add one preservation check. Required if the folder has no tests.",
      !draft.repair,
    ],
    [
      "comments",
      "Post verified PR comments",
      "Automatically post evidence and a patch to the reviewed PR after successful replay.",
      !draft.repair || !draft.pulls,
    ],
    [
      "apply",
      "Allow approved fixes",
      "Show Apply fix for verified PRs. Each commit requires separate confirmation.",
      !draft.repair || !draft.pulls,
    ],
  ];
  return (
    <form
      className="panel ruleEditor"
      onSubmit={(e) => {
        e.preventDefault();
        save(draft);
      }}
    >
      <h2>
        <Settings2 />
        {draft.repo}
      </h2>
      <div className="ruleFields">
        <label>
          Language
          <select
            value={draft.language}
            onChange={(e) => update("language", e.target.value)}
          >
            {Object.entries(languages).map(([k, name]) => (
              <option
                key={k}
                value={k}
                disabled={config.python_only && k !== "python"}
              >
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Source and test folder
          <input
            value={draft.directory}
            onChange={(e) => update("directory", e.target.value)}
            placeholder="Repository root"
          />
        </label>
      </div>
      <p>
        Include source files and tests in the selected folder. Use trusted
        repositories only. Maximum 48 files and 65 kB per revision.
      </p>
      {toggles.map(([key, name, description, disabled]) => (
        <label className="ruleLine" key={key}>
          <input
            type="checkbox"
            checked={draft[key]}
            disabled={!!disabled}
            onChange={(e) => update(key, e.target.checked)}
          />
          <span>
            {name}
            <small>{description}</small>
          </span>
        </label>
      ))}
      {!config.model && (
        <p>
          Test-only mode is available. For unattended AI, set EG_MODEL_URL,
          EG_MODEL and EG_MODEL_KEY on the server. Browser keys are temporary.
        </p>
      )}
      <div className="repoActions">
        <button
          type="submit"
          className="primary"
          disabled={busy || !(draft.pulls || draft.pushes)}
        >
          <Check />
          Save monitoring
        </button>
        <button type="button" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function Repositories() {
  const [data, set] = useState(null),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [repos, list] = useState(null),
    [draft, edit] = useState(null),
    [notice, notify] = useState("");
  async function act(work) {
    wait(true);
    fail("");
    notify("");
    try {
      await work();
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function refresh() {
    set(await api("github"));
  }
  useEffect(() => {
    act(refresh);
  }, []);
  async function register() {
    const result = await api("github/register", {});
    const destination = new URL(result.action);
    if (
      destination.origin !== "https://github.com" ||
      destination.pathname !== "/settings/apps/new"
    )
      throw new Error("Invalid registration destination.");
    const form = document.createElement("form");
    form.action = result.action;
    form.method = "post";
    const field = document.createElement("input");
    field.name = "manifest";
    field.type = "hidden";
    field.value = JSON.stringify(result.manifest);
    form.appendChild(field);
    document.body.appendChild(form);
    form.submit();
  }
  function save(rule) {
    act(async () => {
      await api("github/monitors", rule);
      edit(null);
      list(null);
      await refresh();
      notify(
        rule.enabled
          ? "Monitoring saved. Open a PR or push a commit to test it."
          : "Monitoring paused.",
      );
    });
  }
  function disconnect(repo) {
    if (
      confirm(
        "Stop monitoring " +
          repo +
          "? This preserves review history. To revoke GitHub permissions, also remove access in GitHub.",
      )
    )
      act(async () => {
        await api("github/disconnect", { repo });
        edit(null);
        list(null);
        await refresh();
        notify("Monitoring removed.");
      });
  }
  function choose(r) {
    const old = data.rules.find(
      (item) => item.settings.repo === r.repo,
    )?.settings;
    const lang = Object.keys(languages).find(
      (key) => languages[key] === r.language,
    );
    edit({
      language: data.python_only ? "python" : lang || "python",
      directory: "",
      pulls: true,
      pushes: false,
      repair: false,
      comments: false,
      generate: false,
      apply: false,
      ...old,
      repo: r.repo,
      repo_id: r.repo_id,
      installation: r.installation,
      enabled: true,
    });
    list(null);
  }
  if (!data)
    return (
      <section className="panel">
        <p role="status">{error || "Loading repositories…"}</p>
        {error && <button onClick={() => act(refresh)}>Retry</button>}
      </section>
    );
  const install = "https://github.com/apps/" + data.slug + "/installations/new";
  return (
    <div className="repos">
      <div className="heading">
        <div>
          <h1>Repositories</h1>
          <p>Manage GitHub reviews for this workspace.</p>
        </div>
        <div className="repoActions">
          <button
            disabled={busy}
            onClick={() => act(refresh)}
            aria-label="Refresh monitoring"
          >
            <RefreshCw />
          </button>
          {data.installed && (
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                act(async () => {
                  list((await api("github/available")).repos);
                  edit(null);
                })
              }
            >
              <Plus />
              Connect repository
            </button>
          )}
        </div>
      </div>
      <div className="repoSummary">
        {[
          [
            Github,
            "GitHub App",
            data.installed ? "Registered" : "Setup required",
          ],
          [
            ShieldCheck,
            "Test runner",
            data.runner
              ? data.python_only
                ? "Hosted Python"
                : "Project runner"
              : "Offline",
          ],
          [
            GitBranch,
            "Automatic reviews",
            data.model ? "AI available" : "Tests only",
          ],
        ].map(([Icon, title, value]) => (
          <div key={title}>
            <Icon />
            <span>
              {title}
              <strong>{value}</strong>
            </span>
          </div>
        ))}
      </div>
      {!data.installed ? (
        <section className="panel setupPanel">
          <h2>
            <Github />
            Connect GitHub
          </h2>
          <p>
            Register a private GitHub App once, then install it on selected
            repositories. GitHub sends signed events to this workspace. Access
            is limited to the configured owner.
          </p>
          <ol>
            <li>Register the app with GitHub.</li>
            <li>Choose only the repositories you trust.</li>
            <li>
              Set the language, folder and review preferences for each
              repository.
            </li>
          </ol>
          <p className="repoNote">
            <LockKeyhole />
            The app requests write access to contents and pull requests for
            approved commits and verified comments. Both actions start disabled.
          </p>
          {data.registration ? (
            <button
              className="primary"
              disabled={busy}
              onClick={() => act(register)}
            >
              <Github />
              Register GitHub App
            </button>
          ) : (
            <p>
              Deployment setup required. Set the public HTTPS address, owner ID
              and seal key on the server. See GITHUB_APP.md for details.
            </p>
          )}
        </section>
      ) : (
        <section className="panel">
          <div className="repoActions">
            <h2>
              <Github />
              {data.slug}
            </h2>
            <a href={install}>
              Install or update access <ExternalLink />
            </a>
            <a
              href="https://github.com/settings/installations"
              target="_blank"
              rel="noreferrer"
            >
              Manage on GitHub <ExternalLink />
            </a>
          </div>
          <p>
            After installation, choose Connect repository to load the
            repositories GitHub has granted to this app.
          </p>
        </section>
      )}
      {data.backup && (
        <section className="panel">
          <h2>
            <LockKeyhole />
            Keep settings after a restart
          </h2>
          <p>
            Free Render storage resets on restart. After registration and every
            settings change, copy the encrypted configuration to
            EG_GITHUB_BACKUP in Render Environment. Keep EG_APP_SEAL unchanged.
            Review history is temporary.
          </p>
          <button
            disabled={busy}
            onClick={() =>
              act(async () => {
                const result = await api("github/backup", {});
                await navigator.clipboard.writeText(result.backup);
                notify(
                  "Encrypted settings copied. Store privately in Render as EG_GITHUB_BACKUP.",
                );
              })
            }
          >
            <Copy />
            Copy encrypted settings
          </button>
        </section>
      )}
      {repos && (
        <section className="panel">
          <div className="repoActions">
            <h2>Choose a repository</h2>
            <button onClick={() => list(null)}>Close</button>
          </div>
          {!repos.length && (
            <p>
              No repositories found. Install this app for the configured owner
              and grant access to at least one repository.
            </p>
          )}
          {repos.map((r) => (
            <button
              className="repoChoice"
              key={r.repo_id}
              onClick={() => choose(r)}
            >
              <GitBranch />
              {r.repo}
              <small>{r.private ? "Private" : "Public"}</small>
            </button>
          ))}
        </section>
      )}
      {draft && (
        <Editor
          draft={draft}
          change={edit}
          save={save}
          busy={busy}
          config={data}
          close={() => edit(null)}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {data.rules.map(({ settings: s, total, verified, recent }) => (
        <section className="panel" key={s.repo}>
          <div className="repoActions">
            <h2>
              <GitBranch />
              {s.repo}
            </h2>
            <strong className="repoBadge">
              {s.enabled ? "Monitoring" : "Paused"}
            </strong>
          </div>
          <p>
            {languages[s.language]} · {s.directory || "Repository root"} ·{" "}
            {[
              s.pulls && "Pull requests",
              s.pushes && "Pushes",
              s.repair ? "AI repair" : "Tests only",
              s.comments && "Auto-comments",
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <p>
            {total} recent reviews · {verified} verified
          </p>
          {recent.map((j) => (
            <a className="repoJob" key={j.id} href={"#review/" + j.id}>
              <GitPullRequest />
              {j.branch ? j.branch + " · " + j.ref.slice(0, 8) : "PR #" + j.ref}
              <span>{j.status}</span>
            </a>
          ))}
          <div className="repoActions">
            <button
              disabled={busy}
              onClick={() => {
                edit(s);
                list(null);
                window.scrollTo(0, 0);
              }}
            >
              <Settings2 />
              Settings
            </button>
            <button
              disabled={busy}
              onClick={() => save({ ...s, enabled: !s.enabled })}
            >
              {s.enabled ? <Pause /> : <Play />}
              {s.enabled ? "Pause" : "Resume"}
            </button>
            <button disabled={busy} onClick={() => disconnect(s.repo)}>
              Disconnect
            </button>
          </div>
        </section>
      ))}
    </div>
  );
}

export function ApplyFix({ job }) {
  const [result, set] = useState(job.applied || "");
  if (!job.can_apply && !result) return null;
  const { source, revisions } = job.submission;
  if (result) return <p role="status">Commit · {result}</p>;
  return (
    <button
      onClick={async () => {
        if (
          !confirm(
            "Commit this verified patch to " +
              source.repo +
              " PR #" +
              source.ref +
              " at " +
              revisions[1].slice(0, 12) +
              "? This updates the PR branch without merging it.",
          )
        )
          return;
        set("Submitting…");
        try {
          set(
            (
              await api("reviews/" + job.id + "/apply", {
                confirm: true,
                head: revisions[1],
              })
            ).sha,
          );
        } catch (e) {
          set(e.message);
        }
      }}
    >
      <Check />
      Apply fix to PR branch
    </button>
  );
}
