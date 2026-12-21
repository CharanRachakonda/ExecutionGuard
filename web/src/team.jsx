import React, { useState } from "react";
import {
  Swords,
  ShieldCheck,
  FlaskConical,
  Wrench,
  Box,
  Network,
  ChevronRight,
  ChevronDown,
  Activity,
  Clock3,
  Send,
  Check,
  LoaderCircle,
} from "lucide-react";
import "./team.css";

const roster = {
  red: ["Red team", Swords],
  blue: ["Blue team", ShieldCheck],
  tests: ["Test designer", FlaskConical],
  sandbox: ["Sandbox", Box],
  repair: ["Repair agent", Wrench],
  verifier: ["Verifier", Check],
  orchestrator: ["Orchestrator", Network],
};
function Member({ role, detail, active }) {
  const [label, Icon] = roster[role];
  return (
    <div className={"member " + role + (active ? " current" : "")}>
      <span>
        <Icon />
      </span>
      <div>
        {label}
        <small title={detail}>{detail}</small>
      </div>
    </div>
  );
}
export function Team({ config, data, change, go }) {
  const [open, expand] = useState(false);
  return (
    <section className="team">
      <div className="row">
        <h2>
          <Network />
          Review team
        </h2>
        <div className="actions">
          {config.demo && (
            <button className="watch" onClick={() => go("review/demo")}>
              <Clock3 />
              Recorded review
            </button>
          )}
          <button
            className="watch"
            aria-expanded={open}
            onClick={() => expand(!open)}
          >
            {data.rounds} rounds · {data.repair_limit} repairs
            <ChevronDown />
          </button>
        </div>
      </div>
      <div className="pipeline">
        {["red", "blue", "tests", "sandbox", "repair", "verifier"].map(
          (k, i) => (
            <React.Fragment key={k}>
              {i > 0 && <ChevronRight />}
              <Member
                role={k}
                detail={
                  config.roles[k] ||
                  (k === "sandbox"
                    ? "Isolated Python"
                    : k === "verifier"
                      ? "Replay checks"
                      : "Setup required")
                }
              />
            </React.Fragment>
          ),
        )}
      </div>
      {!config.model && (
        <p>
          Connect Groq, Google Gemini or OpenAI to run a live review. You can
          explore the recorded review without a key.
        </p>
      )}
      {open && (
        <div className="settings">
          <label>
            Debate rounds
            <select
              value={data.rounds}
              onChange={(e) => change("rounds", +e.target.value)}
            >
              {[2, 3, 4].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label>
            Model repair attempts
            <select
              value={data.repair_limit}
              onChange={(e) => change("repair_limit", +e.target.value)}
            >
              {[1, 2, 3, 4, 5].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <p>
            Red proposes, Blue challenges, and Red answers. Repeated refutations
            or a withdrawal stop a claim. Execution decides the rest.
          </p>
        </div>
      )}
    </section>
  );
}

export function Timeline({ job }) {
  const [filter, set] = useState("all");
  const events = job.report?.events || job.events || [];
  const claims = job.report?.claims || [];
  const running = job.status === "running";
  const active = events.at(-1);
  const ids = Array.from(new Set(events.map((e) => e.claim).filter(Boolean)));
  const selected = events.filter(
    (e) => e.kind !== "thinking" && (filter === "all" || e.claim === filter),
  );
  if (!events.length && !running) return null;
  return (
    <section className="panel audit">
      <div className="row">
        <h2>
          <Activity />
          {running ? "Live review" : "Agent transcript"}
        </h2>
        <span className="time">
          {job.report?.usage?.length
            ? job.report.usage.length + " model calls · "
            : ""}
          {((job.report?.ms || active?.elapsed_ms || 0) / 1000).toFixed(1)} s
          recorded
        </span>
      </div>
      {running && (
        <div className="running" role="status">
          <LoaderCircle className="spin" />
          {active
            ? roster[active.role][0] +
              " · " +
              (active.kind === "thinking"
                ? "generating a response"
                : active.kind)
            : "Queued"}{" "}
          {active?.claim} {active?.round ? " · Round " + active.round : ""}
        </div>
      )}
      {ids.length > 0 && (
        <div className="tabs">
          {["all", ...ids].map((k) => {
            let c = claims.find((c) => c.id === k);
            return (
              <button
                key={k}
                aria-pressed={filter === k}
                onClick={() => set(k)}
              >
                {k === "all" ? "All events" : k}
                {c && " · " + c.state}
              </button>
            );
          })}
        </div>
      )}
      {claims.length > 0 && (
        <div className="claimgrid">
          {claims
            .filter((c) => filter === "all" || c.id === filter)
            .map((c) => (
              <div key={c.id}>
                <strong>
                  {c.id} · T{c.index + 1} · {c.state}
                </strong>
                <code>{JSON.stringify(job.report.checks[c.index].args)}</code>
                <p>{c.reason}</p>
              </div>
            ))}
        </div>
      )}
      <div className="conversation">
        {(running ? [...selected].reverse() : selected).map((e, i) => (
          <div className="message" key={i}>
            <Member
              role={e.role}
              detail={
                [e.claim, e.round ? "Round " + e.round : ""]
                  .filter(Boolean)
                  .join(" · ") || e.kind
              }
            />
            <div>{e.text}</div>
            <time>{(e.elapsed_ms / 1000).toFixed(1)}s</time>
          </div>
        ))}
      </div>
    </section>
  );
}

export function Delivery({ job, send }) {
  const [text, set] = useState(job.delivery || "");
  if (!job.publishable) return null;
  const s = job.submission.source;
  return (
    <div className="delivery">
      {text || (
        <button
          onClick={async () => {
            if (
              !confirm(
                "Post the verified diff and evidence to " +
                  s.provider +
                  "/" +
                  s.repo +
                  " #" +
                  s.ref +
                  "?",
              )
            )
              return;
            set("Sending…");
            try {
              set("Posted comment " + (await send()).comment);
            } catch (e) {
              set(e.message);
            }
          }}
        >
          <Send />
          Publish verified feedback
        </button>
      )}
    </div>
  );
}
