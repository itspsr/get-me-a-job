"use client";

import { createClient } from "@supabase/supabase-js";
import { useEffect, useRef, useState } from "react";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
const auth = url && key ? createClient(url, key) : null;
const backend = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const stages = ["Parser", "Matcher", "Hunter", "Validator", "Writer", "Apply & Tracker"];
const defaults = { location: "", remote: "any", seniority: "any", min_salary: 0, currency: "INR", fresher: true };

function download(name, data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function Home() {
  const [session, setSession] = useState(null);
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [file, setFile] = useState(null);
  const [filters, setFilters] = useState(defaults);
  const [runId, setRunId] = useState("");
  const [runs, setRuns] = useState([]);
  const [run, setRun] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [busy, setBusy] = useState("");
  const [dailyLimit, setDailyLimit] = useState(5);
  const [activeStage, setStage] = useState({});
  const fileInput = useRef(null);
  const token = session?.access_token;

  useEffect(() => {
    if (!auth) return;
    const { data } = auth.auth.onAuthStateChange((_event, value) => setSession(value));
    return () => data.subscription.unsubscribe();
  }, []);

  async function api(path, init = {}) {
    const response = await fetch(backend + path, {
      ...init, headers: { ...init.headers, Authorization: "Bearer " + token },
    });
    if (response.status === 204) return null;
    const body = await response.json();
    if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "Request failed.");
    return body;
  }

  useEffect(() => {
    if (!token) return;
    let active = true;
    api("/runs").then(items => {
      if (active) {
        setRuns(items);
        setRunId(current => current || items[0]?.id || "");
      }
    }).catch(error => { if (active) setMessage(error.message); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => {
    if (!token || !runId) return;
    let active = true;
    let timer;
    async function load() {
      try {
        const data = await api("/runs/" + runId);
        if (!active) return;
        setRun(data);
        if (["queued", "running"].includes(data.phase)) timer = setTimeout(load, 1400);
      } catch (error) {
        if (active) setMessage(error.message);
      }
    }
    load();
    return () => { active = false; clearTimeout(timer); };
  }, [token, runId]);

  async function perform(name, operation) {
    setBusy(name);
    setMessage("");
    try { await operation(); } catch (error) { setMessage(error.message); }
    finally { setBusy(""); }
  }

  async function upload(event) {
    event.preventDefault();
    if (!file) return setMessage("Choose a PDF or DOCX first.");
    await perform("upload", async () => {
      const body = new FormData();
      body.append("file", file);
      body.append("filters", JSON.stringify(filters));
      const result = await api("/runs", { method: "POST", body });
      setRun(null);
      setDrafts({});
      setStage({});
      setRunId(result.id);
      setRuns(await api("/runs"));
    });
  }

  function updateFilter(name, value) { setFilters(previous => ({ ...previous, [name]: value })); }

  async function prepare(id) {
    await perform(id, async () => {
      setStage({ Writer: "Running" });
      try {
        const draft = await api("/jobs/" + id + "/draft", { method: "POST" });
        setDrafts(previous => ({ ...previous, [id]: draft }));
        setStage({ Writer: "Done" });
        setRun(await api("/runs/" + runId));
      } catch (error) { setStage({ Writer: "Failed" }); throw error; }
    });
  }

  async function status(id, action) {
    await perform(id, async () => {
      setStage(previous => ({ ...previous, "Apply & Tracker": "Running" }));
      try {
        await api("/jobs/" + id + "/status", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, daily_limit: dailyLimit }) });
        setRun(await api("/runs/" + runId));
        setStage(previous => ({ ...previous, "Apply & Tracker": "Done" }));
      } catch (error) { setStage(previous => ({ ...previous, "Apply & Tracker": "Failed" })); throw error; }
    });
  }

  return <main className="mx-auto max-w-6xl px-5 pb-20">
    <header className="top"><a href="/" className="brand"><img src="/mark.svg" alt="" width="32" height="32" /> Get Me a Job</a>
      {session && <button className="secondary" onClick={async () => { await auth.auth.signOut(); setRun(null); setRunId(""); setRuns([]); setDrafts({}); setFile(null); setStage({}); }}>Sign out</button>}
    </header>
    <section className="hero">
      <h1>From resume<br />to <em>ready to apply.</em></h1>
      <p>Find roles that fit your experience, check where to apply and review a draft before you submit.</p>
    </section>
    {message && <p className="notice" role="status">{message}</p>}
    {!session ? <section className="panel"><h2>Sign in to start</h2>
      {auth ? <form onSubmit={event => {
        event.preventDefault();
        perform("signin", async () => {
          const { error } = await auth.auth.signInWithOtp({ email, options: { emailRedirectTo: window.location.origin } });
          if (error) throw error;
          setMessage("Check your email for your sign-in link.");
        });
      }} className="flex flex-wrap items-end gap-3">
        <label>Email<input type="email" value={email} onChange={event => setEmail(event.target.value)} required /></label>
        <button disabled={!!busy}>Send sign-in link</button>
      </form> : <p>Set the public Supabase configuration to enable sign-in.</p>}
    </section> : <>
      <section className="panel"><h2>Start a job search</h2>
        <form onSubmit={upload}>
          <div className="drop" onDragOver={event => event.preventDefault()} onDrop={event => {
            event.preventDefault();
            setFile(event.dataTransfer.files[0] || null);
          }}>
            <button type="button" className="secondary" onClick={() => fileInput.current.click()}>Choose resume</button>
            <input hidden ref={fileInput} type="file" accept=".pdf,.docx" onChange={event => setFile(event.target.files[0] || null)} />
            <span>{file?.name || "or drop a PDF or DOCX · max 5 MB"}</span>
          </div>
          <p className="muted">Your resume text is sent to OpenAI for parsing. Your stored profile and drafts are encrypted.</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <label>Location<input value={filters.location} maxLength={120} placeholder="India, Bengaluru, London…" onChange={event => updateFilter("location", event.target.value)} /></label>
            <label>Work mode<select value={filters.remote} onChange={event => updateFilter("remote", event.target.value)}>
              {["any", "remote", "onsite"].map(option => <option key={option}>{option}</option>)}</select></label>
            <label>Experience<select value={filters.seniority} onChange={event => updateFilter("seniority", event.target.value)}>
              {["any", "internship", "entry", "mid", "senior"].map(option => <option key={option}>{option}</option>)}</select></label>
            <label>Minimum annual salary<input type="number" min="0" max="100000000" value={filters.min_salary} onChange={event => updateFilter("min_salary", Number(event.target.value))} /></label>
            <label>Currency<select value={filters.currency} onChange={event => updateFilter("currency", event.target.value)}>
              {["INR", "USD", "GBP", "EUR", "CAD", "AUD"].map(option => <option key={option}>{option}</option>)}</select></label>
            <label className="check"><input type="checkbox" checked={filters.fresher} onChange={event => updateFilter("fresher", event.target.checked)} /> Fresher-friendly only</label>
          </div>
          <button className="mt-4" disabled={!!busy || ["queued", "running"].includes(run?.phase)}>Find matching jobs</button>
        </form>
      </section>
      <section className="panel">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2>Agent progress</h2>
          <label>Search history<select value={runId} onChange={event => { setRun(null); setStage({}); setDrafts({}); setRunId(event.target.value); }}>
            <option value="">Select a search</option>
            {runs.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()}</option>)}
          </select></label>
        </div>
        <ol className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">{stages.map(stage => <li className="stage" key={stage}><strong>{stage}</strong><span>{activeStage[stage] || run?.progress?.[stage] || "Waiting"}</span></li>)}</ol>
        {run?.phase === "failed" && <p role="status">{run.progress.system || "Search stopped. Check that your file contains readable text, then retry."}</p>}
        {run?.targets?.roles?.length > 0 && <p><strong>Target roles</strong> {run.targets.roles.map(role => role.title).join(" · ")}</p>}
        {run?.profile && <details><summary>Review extracted profile</summary><dl className="profile">
          {Object.entries(run.profile).map(([field, value]) => <div key={field}><dt>{field}</dt><dd>{Array.isArray(value) ? value.join(" · ") || "—" : value || "—"}</dd></div>)}
        </dl></details>}
        {run?.progress?.sources && <details><summary>Job source results</summary><ul>
          {Object.entries(run.progress.sources).map(([source, result]) => <li key={source}>{source} · {result}</li>)}
        </ul><p>{run.progress.rejected || 0} links excluded during validation.</p></details>}
        {run && <button className="secondary mt-3" disabled={!!busy} onClick={() => {
          if (window.confirm("Delete this resume search and all its application records?")) perform("delete", async () => {
            await api("/runs/" + runId, { method: "DELETE" });
            setRun(null); setRunId(""); setDrafts({}); setStage({}); setRuns(await api("/runs"));
          });
        }}>Delete search</button>}
      </section>
      <section className="panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><h2>Applications</h2><p className="muted">Match scores measure title, keyword and seniority overlap.</p></div>
          <label>Daily approval limit (UTC)<input type="number" min="1" max="30" value={dailyLimit} onChange={event => setDailyLimit(Math.max(1, Math.min(30, Number(event.target.value))))} /></label>
        </div>
        {run?.phase === "done" && run.jobs.length === 0 && <p>No verified jobs matched. Try widening your filters or changing the location.</p>}
        <div className="grid gap-3">
          {run?.jobs.map(item => {
            const { id, job, status: state } = item;
            const draft = drafts[id];
            const approved = item.approved_at && new Date(item.approved_at).toISOString().slice(0, 10) === new Date().toISOString().slice(0, 10);
            return <article className="job" key={id}>
              <div className="flex flex-wrap justify-between gap-2"><div><h3>{job.title}</h3><p className="muted">{job.company} · {job.location || "Location unspecified"} · {job.source}</p></div><span className="tag">{job.score}% match</span></div>
              <p>{state}{job.remote ? " · Remote" : ""}{job.salary ? " · " + job.currency + " " + job.salary.toLocaleString() + " minimum annual" : ""}</p>
              {item.follow_up_at && <p className="muted">{new Date(item.follow_up_at) <= new Date() ? "Follow-up due" : "Follow up"} · {new Date(item.follow_up_at).toLocaleDateString()}</p>}
              <div className="flex flex-wrap gap-2">
                <a className="button secondary" href={job.url} target="_blank" rel="noopener noreferrer">Open employer application</a>
                {!draft && <button disabled={!!busy} onClick={() => prepare(id)}>{state === "Found" ? "Prepare draft" : "View draft"}</button>}
                {draft && (state === "Failed" || state === "Ready" && !approved) && <button disabled={!!busy} onClick={() => status(id, "approve")}>Approve application prep</button>}
                {state === "Ready" && approved && <>
                  <button disabled={!!busy} onClick={() => perform(id, async () => download("get-me-a-job-private-handoff.json", await api("/jobs/" + id + "/handoff")))}>Download private handoff</button>
                  <button disabled={!!busy} className="secondary" onClick={() => status(id, "applied")}>Mark submitted</button>
                  <button disabled={!!busy} className="secondary" onClick={() => status(id, "failed")}>Mark failed</button>
                </>}
                {state === "Applied" && <button disabled={!!busy} onClick={() => status(id, "interview")}>Mark interview</button>}
              </div>
              {draft && <details open><summary>Review tailored draft</summary><p className="muted">Verify each claim against your resume before using it.</p>
                <h4>Resume summary</h4><p>{draft.summary}</p><h4>Cover letter</h4><p className="whitespace-pre-line">{draft.cover_letter}</p>
                <h4>Application answers</h4><ul>{draft.answers.map((answer, index) => <li key={index}>{answer}</li>)}</ul>
                <h4>Resume evidence</h4><ul>{draft.evidence.map((evidence, index) => <li key={index}>{evidence}</li>)}</ul>
              </details>}
            </article>;
          })}
        </div>
      </section>
    </>}
  </main>;
}
