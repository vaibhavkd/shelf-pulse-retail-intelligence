"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { CatalogEditor, ShelfEstimateView, catalogPayload, makeDraft, validateCatalog } from "./catalog";
import type { Catalog, CatalogDraft, ShelfEstimate } from "./catalog";

const configuredApi = process.env.NEXT_PUBLIC_API_BASE;
const API = configuredApi === "same-origin" ? "" : configuredApi || "http://localhost:8010";
type Role = "admin" | "manager" | "analyst" | "viewer";
type User = { id: string; name: string; email: string };
type Workspace = { id: string; name: string; role: Role; team_id: string | null };
type Team = { id: string; name: string };
type Member = User & { role: Role; team_id: string | null };
type InventoryProjection = { estimated_total: number; visible_count: number; assumed_rows: number; shelf_area_sq_ft: number | null; reasoning: string; per_label: { object_class: string; visible_count: number; estimated_total: number }[] };
type Audit = { run_id: string; created_at: string; store_id: string; shelf_id: string; detector_mode: string; model: string | null; simulated: boolean; total_detections: number; counts_by_class: { object_class: string; count: number }[]; analysis_notes: string; expected_assessments: { item: string; status: string; evidence: string }[]; item_evidence: { item: string; evidence: string }[]; share_of_shelf: Record<string, number>; sample_shelf_estimate?: ShelfEstimate | null; inventory_projection?: InventoryProjection | null };
type Insight = { summary: string; actions: string[]; limitations: string[]; model: string; generated_at: string };
type RecordRow = { result: Audit; insight: Insight | null; user_name: string; team_name: string | null };
type Summary = { totals: { audits: number; contributors: number; estimated_items: number }; teams: { id: string; name: string; audits: number; estimated_items: number }[] };
type Page = "overview" | "audit" | "catalog" | "history" | "teams" | "admin" | "profile";
type CatalogState = { workspaceId: string; catalog: Catalog; draft: CatalogDraft; baseline: CatalogDraft; conflict: boolean };
class RequestError extends Error { constructor(message: string, public status: number) { super(message); } }

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try { res = await fetch(`${API}${path}`, { ...init, headers, credentials: "include" }); }
  catch { throw new Error("Cannot reach the backend. Check that the retail stack is running."); }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new RequestError(typeof body?.detail === "string" ? body.detail : `Request failed (${res.status}).`, res.status);
  }
  return res.json() as Promise<T>;
}
const json = (body: object): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
const patch = (body: object): RequestInit => ({ method: "PATCH", body: JSON.stringify(body) });

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [setup, setSetup] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const activeWorkspace = useRef("");
  activeWorkspace.current = workspaceId;
  const [page, setPage] = useState<Page>("overview");
  const [teams, setTeams] = useState<Team[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [rows, setRows] = useState<RecordRow[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [workspaceInsight, setWorkspaceInsight] = useState<(Insight & { audit_count: number }) | null>(null);
  const [health, setHealth] = useState<{ detector_mode: string; model: string; mlflow_image_logging: boolean; mlflow_content_logging: boolean } | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<RecordRow | null>(null);
  const [mine, setMine] = useState(false);
  const [teamFilter, setTeamFilter] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [teamName, setTeamName] = useState("");
  const [memberName, setMemberName] = useState("");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState("");
  const [memberRole, setMemberRole] = useState<Role>("analyst");
  const [memberTeam, setMemberTeam] = useState("");
  const [existingAccount, setExistingAccount] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [catalogState, setCatalogState] = useState<CatalogState | null>(null);
  const catalogCache = useRef<Record<string, CatalogState>>({});
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState("");
  const [catalogReload, setCatalogReload] = useState(0);
  const [useSample, setUseSample] = useState(true);
  const [store, setStore] = useState("");
  const [shelf, setShelf] = useState("");
  const [expected, setExpected] = useState("");
  const [customStore, setCustomStore] = useState("");
  const [customShelf, setCustomShelf] = useState("");
  const [customExpected, setCustomExpected] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const workspace = workspaces.find((item) => item.id === workspaceId);
  const canManage = workspace?.role === "admin" || workspace?.role === "manager";
  const canAudit = workspace && workspace.role !== "viewer";
  const currentCatalog = catalogState?.workspaceId === workspaceId ? catalogState : null;
  const catalogStores = currentCatalog?.catalog.stores || [];
  const selectedStore = catalogStores.find((item) => item.id === store);
  const selectedShelf = selectedStore?.shelves.find((item) => item.id === shelf);
  function selectSampleShelf(storeId: string, shelfId: string) {
    const item = catalogStores.find((s) => s.id === storeId)?.shelves.find((s) => s.id === shelfId);
    setStore(storeId); setShelf(shelfId); setExpected(item?.expected_items.join(", ") || "");
  }
  function applyCatalogSelection(catalog: Catalog, previousStore = "", previousShelf = "") {
    const nextStore = catalog.stores.find((item) => item.id === previousStore) || catalog.stores[0];
    const nextShelf = nextStore?.shelves.find((item) => item.id === previousShelf) || nextStore?.shelves[0];
    setStore(nextStore?.id || ""); setShelf(nextShelf?.id || ""); setExpected(nextShelf?.expected_items.join(", ") || "");
  }
  function updateCatalogState(next: CatalogState) { catalogCache.current[next.workspaceId] = next; setCatalogState(next); }

  const refreshWorkspaces = useCallback(async (preferred?: string) => {
    const data = await request<Workspace[]>("/api/v1/workspaces");
    setWorkspaces(data);
    setWorkspaceId((old) => preferred || (data.some((w) => w.id === old) ? old : data[0]?.id || ""));
  }, []);
  const refreshWorkspace = useCallback(async () => {
    if (!workspaceId) return;
    const base = `/api/v1/workspaces/${workspaceId}`;
    const query = new URLSearchParams();
    if (mine) query.set("mine", "true");
    if (teamFilter) query.set("team_id", teamFilter);
    const [ts, records, totals, insight] = await Promise.all([
      request<Team[]>(`${base}/teams`), request<RecordRow[]>(`${base}/audits?${query}`), request<Summary>(`${base}/summary`),
      request<(Insight & { audit_count: number }) | null>(`${base}/insights`),
    ]);
    const people = canManage ? await request<Member[]>(`${base}/members`) : [];
    if (activeWorkspace.current !== workspaceId) return;
    setTeams(ts); setRows(records); setSummary(totals); setMembers(people); setWorkspaceInsight(insight);
  }, [workspaceId, mine, teamFilter, canManage]);

  useEffect(() => {
    (async () => {
      try {
        const status = await request<{ setup_required: boolean }>("/api/v1/auth/status");
        setSetup(status.setup_required);
        if (!status.setup_required) {
          try { const me = await request<User>("/api/v1/me"); setUser(me); setName(me.name); await refreshWorkspaces(); }
          catch { /* No active session. */ }
        }
        setHealth(await request<{ detector_mode: string; model: string; mlflow_image_logging: boolean; mlflow_content_logging: boolean }>("/health"));
      } catch (e) { setError((e as Error).message); }
      finally { setReady(true); }
    })();
  }, [refreshWorkspaces]);

  useEffect(() => { if (user && workspaceId) refreshWorkspace().catch((e) => setError(e.message)); }, [user, workspaceId, refreshWorkspace]);

  useEffect(() => {
    if (!user || !workspaceId) return;
    let cancelled = false;
    setCatalogState(null); setCatalogLoading(true); setCatalogError("");
    setStore(""); setShelf(""); setExpected("");
    request<Catalog>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/catalog`).then((catalog) => {
      if (cancelled || activeWorkspace.current !== workspaceId) return;
      const cached = catalogCache.current[workspaceId];
      const dirty = cached && JSON.stringify(cached.draft) !== JSON.stringify(cached.baseline);
      const baseline = dirty ? cached.baseline : makeDraft(catalog);
      const next: CatalogState = { workspaceId, catalog, baseline, draft: dirty ? cached.draft : baseline, conflict: !!dirty && (cached.conflict || cached.draft.version !== catalog.version) };
      updateCatalogState(next); applyCatalogSelection(catalog);
    }).catch((e) => { if (!cancelled && activeWorkspace.current === workspaceId) setCatalogError((e as Error).message); })
      .finally(() => { if (!cancelled && activeWorkspace.current === workspaceId) setCatalogLoading(false); });
    return () => { cancelled = true; };
  }, [user, workspaceId, catalogReload]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (Object.values(catalogCache.current).some((item) => JSON.stringify(item.draft) !== JSON.stringify(item.baseline))) { event.preventDefault(); event.returnValue = ""; }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  async function saveCatalog() {
    if (!currentCatalog || !canManage || validateCatalog(currentCatalog.draft) || busy) return;
    const snapshot = currentCatalog;
    setBusy(true); setError(""); setNotice(""); setCatalogError("");
    try {
      const saved = await request<Catalog>(`/api/v1/workspaces/${encodeURIComponent(snapshot.workspaceId)}/catalog`, { method: "PUT", body: JSON.stringify(catalogPayload(snapshot.draft)) });
      if (activeWorkspace.current !== snapshot.workspaceId) return;
      const baseline = makeDraft(saved);
      updateCatalogState({ workspaceId: snapshot.workspaceId, catalog: saved, draft: baseline, baseline, conflict: false });
      applyCatalogSelection(saved, store, shelf); setNotice("Catalog saved to this workspace.");
    } catch (e) {
      if (activeWorkspace.current !== snapshot.workspaceId) return;
      if (e instanceof RequestError && e.status === 409) {
        updateCatalogState({ ...snapshot, conflict: true });
      } else setCatalogError((e as Error).message);
    } finally { setBusy(false); }
  }
  async function reloadCatalog() {
    if (!currentCatalog || !window.confirm("Discard this workspace's unsaved catalog changes and load the latest version?")) return;
    const id = currentCatalog.workspaceId;
    setBusy(true); setCatalogError("");
    try {
      const catalog = await request<Catalog>(`/api/v1/workspaces/${encodeURIComponent(id)}/catalog`);
      if (activeWorkspace.current !== id) return;
      const baseline = makeDraft(catalog);
      updateCatalogState({ workspaceId: id, catalog, draft: baseline, baseline, conflict: false });
      applyCatalogSelection(catalog, store, shelf);
    } catch (e) { if (activeWorkspace.current === id) setCatalogError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function perform(action: () => Promise<void>, success?: string) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); if (success) setNotice(success); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  function login(e: FormEvent) {
    e.preventDefault();
    void perform(async () => {
      const me = await request<User>(setup ? "/api/v1/auth/bootstrap" : "/api/v1/auth/login", json(setup ? { email, password, name, workspace: workspaceName } : { email, password }));
      setUser(me); setName(me.name); setPassword(""); setSetup(false); await refreshWorkspaces();
    });
  }
  function audit(e: FormEvent) {
    e.preventDefault(); if (!file || !workspace) return;
    void perform(async () => {
      const form = new FormData(); form.set("file", file); form.set("workspace_id", workspace.id); form.set("store_id", useSample ? store : customStore); form.set("shelf_id", useSample ? shelf : customShelf); form.set("expected_classes", useSample ? expected : customExpected); form.set("use_sample_shelf", String(useSample));
      const result = await request<Audit>("/api/v1/retail/audit", { method: "POST", body: form });
      setSelected({ result, insight: null, user_name: user?.name || "", team_name: teams.find((t) => t.id === workspace.team_id)?.name || null });
      await refreshWorkspace(); setPage("history");
    }, "Audit saved to this workspace.");
  }
  function generate(row: RecordRow) {
    if (!workspace) return;
    void perform(async () => {
      const insight = await request<Insight>(`/api/v1/workspaces/${workspace.id}/audits/${row.result.run_id}/recommendations`, { method: "POST" });
      setSelected({ ...row, insight }); await refreshWorkspace();
    }, "Recommendations saved for review.");
  }
  const banner = <>{error && <div className="banner error" role="alert">{error}</div>}{notice && <div className="banner success" role="status">{notice}</div>}</>;

  if (!ready) return <main className="auth-wrap"><p>Loading Shelf Pulse…</p></main>;
  if (!user) return <main className="auth-wrap"><section className="auth-card"><div className="brand-mark">S</div><p className="eyebrow">SHELF PULSE / RETAIL INTELLIGENCE</p><h1>{setup ? "Set up your workspace" : "Welcome back"}</h1><p className="muted">{setup ? "Create the first administrator and workspace. Complete setup before exposing this demo to others." : "Sign in to your retail workspace."}</p>{banner}<form className="stack" onSubmit={login}>{setup && <><label>Your name<input value={name} onChange={(e) => setName(e.target.value)} required /></label><label>Workspace name<input value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} required /></label></>}<label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label><label>Password<input type="password" minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} required /></label><button disabled={busy}>{busy ? "Please wait…" : setup ? "Create workspace" : "Sign in"}</button></form></section></main>;

  const nav: { id: Page; label: string; icon: string }[] = [
    { id: "overview", label: "Overview", icon: "◫" }, { id: "audit", label: "Shelf audit", icon: "⊞" },
    { id: "catalog", label: "Shelf catalog", icon: "▦" },
    { id: "history", label: "Audit history", icon: "◷" }, { id: "teams", label: "Teams", icon: "◎" },
    ...(canManage ? [{ id: "admin" as Page, label: "Administration", icon: "⚙" }] : []), { id: "profile", label: "My profile", icon: "◉" },
  ];
  return <div className="shell">
    <aside className="sidebar"><div className="brand"><div className="brand-mark">S</div><div><strong>Shelf Pulse</strong><small>RETAIL INTELLIGENCE</small></div></div><div className="side-label">WORKSPACE</div><select aria-label="Current workspace" disabled={busy} value={workspaceId} onChange={(e) => { activeWorkspace.current = e.target.value; setWorkspaceId(e.target.value); setRows([]); setTeams([]); setMembers([]); setSummary(null); setWorkspaceInsight(null); setSelected(null); setTeamFilter(""); setPage("overview"); }}>
      {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select><div className="side-label">MENU</div><nav>{nav.map((item) => <button key={item.id} className={`nav-item ${page === item.id ? "active" : ""}`} onClick={() => { setPage(item.id); setError(""); setNotice(""); }}><span>{item.icon}</span>{item.label}</button>)}</nav><div className="sidebar-footer"><div className="avatar">{user.name[0]?.toUpperCase()}</div><div><strong>{user.name}</strong><small>{workspace?.role || "Member"}</small></div><button className="logout" disabled={busy} onClick={() => { if (Object.values(catalogCache.current).some((item) => JSON.stringify(item.draft) !== JSON.stringify(item.baseline)) && !window.confirm("Sign out and discard unsaved catalog changes?")) return; void perform(async () => { await request("/api/v1/auth/logout", { method: "POST" }); activeWorkspace.current = ""; catalogCache.current = {}; setCatalogState(null); setCustomStore(""); setCustomShelf(""); setCustomExpected(""); setUser(null); setWorkspaceId(""); setWorkspaces([]); setRows([]); setTeams([]); setMembers([]); setSummary(null); setWorkspaceInsight(null); setSelected(null); setTeamFilter(""); setPage("overview"); }); }}>Sign out</button></div></aside>
    <main className="content"><header className="topbar"><div><p className="eyebrow">{workspace?.name || "WORKSPACE"} / {page.toUpperCase()}</p><h1>{({ overview: "Your retail overview", audit: "Analyze a shelf", catalog: "Shelf catalog", history: "Audit history", teams: "Team performance", admin: "Workspace administration", profile: "Your profile" } as Record<Page, string>)[page]}</h1></div><div className="top-status"><span className="status-dot" /> {health?.detector_mode === "openai" ? `OpenAI · ${health.model}` : health?.detector_mode === "fake" ? "Simulation mode" : health?.detector_mode || "Checking status"}</div></header>{banner}
    {health?.detector_mode === "fake" && <div className="banner warning">Simulation mode: audit results are fabricated and do not analyze images.</div>}
    {(health?.mlflow_image_logging || health?.mlflow_content_logging) && <div className="banner warning">MLflow retains {health.mlflow_image_logging && health.mlflow_content_logging ? "uploaded shelf images, prompts, and AI outputs" : health.mlflow_image_logging ? "uploaded shelf images" : "prompts and AI outputs"} in its local artifact store. MLflow does not enforce workspace permissions.</div>}
    {page === "overview" && <><div className="welcome"><div><p className="eyebrow light">YOUR WORKSPACE AT A GLANCE</p><h2>Make every shelf<br />a smarter shelf.</h2><p>Bring your team’s shelf observations together in one place.</p>{canAudit && <button className="light-button" onClick={() => setPage("audit")}>＋ &nbsp; New shelf audit</button>}</div><div className="welcome-art">◉<span>◫</span></div></div><div className="metric-grid"><Metric label="TOTAL AUDITS" value={summary?.totals.audits ?? 0} note="Across this workspace"/><Metric label="VISIBLE ITEMS" value={summary?.totals.estimated_items ?? 0} note="Estimated across audits"/><Metric label="CONTRIBUTORS" value={summary?.totals.contributors ?? 0} note="People who ran audits"/><Metric label="TEAMS" value={teams.length} note="In this workspace"/></div><section className="panel"><div className="section-head"><div><p className="eyebrow">LATEST ACTIVITY</p><h2>Recent shelf audits</h2></div><button className="text-button" onClick={() => setPage("history")}>View history →</button></div><AuditTable rows={rows.slice(0, 5)} onSelect={(r) => { setSelected(r); setPage("history"); }} /></section></>}
    {page === "overview" && <section className="panel"><p className="eyebrow">✦ WORKSPACE AI BRIEF</p><h2>Review priorities</h2>{workspaceInsight ? <><p>{workspaceInsight.summary}</p><ul>{workspaceInsight.actions.map((action, i) => <li key={i}>{action}</li>)}</ul><p className="muted">{workspaceInsight.limitations.join(" ")}</p><small>{workspaceInsight.audit_count} recent non-simulated audits · {workspaceInsight.model} · {new Date(workspaceInsight.generated_at).toLocaleString()} · Human review required.</small></> : <p className="muted">Generate a brief from up to 50 recent non-simulated audits. Audit text is sent to OpenAI and may incur charges.</p>}{canAudit && <p><button disabled={busy} onClick={() => void perform(async () => { const result = await request<Insight & { audit_count: number }>(`/api/v1/workspaces/${workspaceId}/insights`, { method: "POST" }); if (activeWorkspace.current === workspaceId) setWorkspaceInsight(result); }, "Workspace brief saved.")}>{busy ? "Generating…" : "✦ Generate workspace brief"}</button></p>}</section>}
    {page === "audit" && <div className="columns"><section className="panel"><p className="eyebrow">NEW ANALYSIS</p><h2>Upload shelf image</h2><p className="muted">Images are sent to OpenAI in AI mode and may incur charges.</p>{canAudit ? <form className="stack" onSubmit={audit}>
      <label>Shelf data source<select value={useSample ? "catalog" : "custom"} onChange={(e) => setUseSample(e.target.value === "catalog")}><option value="catalog">Workspace catalog</option><option value="custom">Enter custom IDs</option></select></label>
      {useSample ? <>{catalogLoading ? <p className="muted">Loading workspace catalog…</p> : catalogError ? <div className="banner error">Could not load the workspace catalog: {catalogError} <button type="button" className="text-button" onClick={() => setCatalogReload((n) => n + 1)}>Retry</button></div> : !catalogStores.length ? <p className="muted">This workspace has no stores yet. A manager can add one in Shelf catalog, or enter custom IDs.</p> : null}<label>Store<select value={store} required disabled={!currentCatalog} onChange={(e) => { const next = catalogStores.find((s) => s.id === e.target.value); selectSampleShelf(e.target.value, next?.shelves[0]?.id || ""); }}><option value="">Select store</option>{catalogStores.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.id}</option>)}</select></label><label>Shelf<select value={shelf} required disabled={!selectedStore} onChange={(e) => selectSampleShelf(store, e.target.value)}><option value="">Select shelf</option>{selectedStore?.shelves.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.id}</option>)}</select></label>{selectedStore && !selectedStore.shelves.length && <p className="muted">This store has no shelves yet. Choose another store or enter custom IDs.</p>}</> : <><label>Store ID<input value={customStore} onChange={(e) => setCustomStore(e.target.value)} required /></label><label>Shelf ID<input value={customShelf} onChange={(e) => setCustomShelf(e.target.value)} required /></label></>}
      {useSample && selectedShelf && <fieldset className="sample-items"><legend>Suggested expected items</legend>{selectedShelf.expected_items.map((item) => { const items = expected.split(",").map((value) => value.trim()).filter(Boolean); const checked = items.some((value) => value.toLowerCase() === item.toLowerCase()); return <label key={item}><input type="checkbox" checked={checked} onChange={(e) => setExpected((e.target.checked ? [...items, item] : items.filter((value) => value.toLowerCase() !== item.toLowerCase())).join(", "))} /> {item}</label>; })}</fieldset>}
      <label>Expected items <span className="muted">(editable, comma-separated)</span><input value={useSample ? expected : customExpected} onChange={(e) => useSample ? setExpected(e.target.value) : setCustomExpected(e.target.value)} placeholder="Water, cola, juice" /></label><label>Shelf image<input type="file" accept="image/jpeg,image/png,image/webp,image/gif" onChange={(e) => setFile(e.target.files?.[0] || null)} required /></label><button disabled={busy || (useSample && (!currentCatalog || !selectedShelf))}>{busy ? "Analyzing image…" : "Analyze shelf →"}</button></form> : <p className="banner warning">Viewers can review audits but cannot create them.</p>}</section><section className="panel"><p className="eyebrow">WORKSPACE CATALOG</p><h2>Shelf capacity</h2>{useSample && selectedShelf?.estimate ? <ShelfEstimateView estimate={selectedShelf.estimate} /> : <p className="muted">Select a catalog shelf to preview dimensions and hypothetical capacity. Custom IDs have no configured dimensions.</p>}</section></div>}
    {page === "catalog" && <>{catalogLoading && <section className="panel"><p className="muted">Loading workspace catalog…</p></section>}{catalogError && <div className="banner error" role="alert">{catalogError} {!currentCatalog && <button type="button" className="text-button" onClick={() => setCatalogReload((n) => n + 1)}>Retry</button>}</div>}{!workspaceId && <section className="panel"><p className="muted">Select a workspace to view its catalog.</p></section>}{currentCatalog && <CatalogEditor draft={currentCatalog.draft} saved={currentCatalog.catalog} baseline={currentCatalog.baseline} canManage={!!canManage} busy={busy} conflict={currentCatalog.conflict} onChange={(draft) => updateCatalogState({ ...currentCatalog, draft })} onSave={() => void saveCatalog()} onReload={() => void reloadCatalog()} />}</>}
    {page === "history" && <><section className="panel"><div className="section-head"><div><p className="eyebrow">WORKSPACE ACTIVITY</p><h2>Saved audits</h2></div><div className="filters"><label><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> My audits</label><select aria-label="Filter by team" value={teamFilter} onChange={(e) => setTeamFilter(e.target.value)}><option value="">All teams</option>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div></div><p className="muted">Showing up to 100 recent records. Workspace members can view all audits in their workspace.</p><AuditTable rows={rows} onSelect={setSelected} /></section>{selected && <section className="panel detail"><div className="section-head"><div><p className="eyebrow">AUDIT DETAILS · {selected.result.simulated ? "SIMULATED" : selected.result.detector_mode.toUpperCase()}</p><h2>{selected.result.store_id} / {selected.result.shelf_id}</h2><p className="muted">{new Date(selected.result.created_at).toLocaleString()} · {selected.user_name} · {selected.team_name || "No team"}</p></div><button className="text-button" onClick={() => setSelected(null)}>Close ✕</button></div><p><strong>Estimated visible items:</strong> {selected.result.total_detections}</p>{selected.result.inventory_projection ? <InventoryProjectionView projection={selected.result.inventory_projection} /> : <p className="muted">Estimated total unavailable: visible items and saved shelf dimensions are required.</p>}<p>{selected.result.analysis_notes}</p><div className="columns"><div><h3>Visible items</h3>{selected.result.counts_by_class.length ? <ul>{selected.result.counts_by_class.map((c) => <li key={c.object_class}>{c.object_class}: {c.count} {selected.result.item_evidence.find((e) => e.item === c.object_class)?.evidence && <span className="muted">— {selected.result.item_evidence.find((e) => e.item === c.object_class)?.evidence}</span>}</li>)}</ul> : <p className="muted">No visible items identified.</p>}</div><div><h3>Expected item assessment</h3>{selected.result.expected_assessments.length ? <ul>{selected.result.expected_assessments.map((a, i) => <li key={i}>{a.item}: {a.status.replace("_", " ")} — {a.evidence}</li>)}</ul> : <p className="muted">No expected items assessed.</p>}</div></div><p className="muted">Counts and labels are estimates. An item not identified is not proof of an out-of-stock SKU.</p><div className="insight"><p className="eyebrow">✦ AI ASSISTANT</p><h3>Suggested next steps</h3>{selected.insight ? <><p>{selected.insight.summary}</p><ul>{selected.insight.actions.map((a, i) => <li key={i}>{a}</li>)}</ul><p className="muted">Limitations: {selected.insight.limitations.join(" ")}</p><small>Generated by {selected.insight.model} · Human review required.</small></> : <p className="muted">Generate suggested review actions based on this saved audit. This sends audit text to OpenAI and may incur charges.</p>}{canAudit && !selected.result.simulated && <button disabled={busy} onClick={() => generate(selected)}>{busy ? "Generating…" : selected.insight ? "Regenerate suggestions" : "✦ Generate suggestions"}</button>}</div></section>}</>}
    {page === "teams" && <><div className="metric-grid"><Metric label="TEAMS" value={teams.length} note="Workspace teams"/><Metric label="CONTRIBUTORS" value={summary?.totals.contributors ?? 0} note="With recorded audits"/><Metric label="AUDITS" value={summary?.totals.audits ?? 0} note="Across all teams"/></div><section className="panel"><div className="section-head"><div><p className="eyebrow">TEAM BREAKDOWN</p><h2>Team activity</h2></div></div><div className="table-wrap"><table><thead><tr><th>TEAM</th><th>AUDITS</th><th>ESTIMATED VISIBLE ITEMS</th></tr></thead><tbody>{summary?.teams.map((t) => <tr key={t.id}><td>{t.name}</td><td>{t.audits}</td><td>{t.estimated_items}</td></tr>)}</tbody></table></div>{!teams.length && <p className="muted">No teams yet. A manager or admin can create one in Administration.</p>}<p className="muted">Totals use the team assigned when each audit was created and may include simulated audits.</p></section></>}
    {page === "admin" && canManage && <><div className="columns"><section className="panel"><p className="eyebrow">WORKSPACES</p><h2>Manage workspaces</h2><form className="stack" onSubmit={(e) => { e.preventDefault(); void perform(async () => { const w = await request<Workspace>("/api/v1/workspaces", json({ name: workspaceName })); setWorkspaceName(""); await refreshWorkspaces(w.id); setSelected(null); setTeamFilter(""); }, "Workspace created."); }}><label>New workspace name<input value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} required /></label><button disabled={busy}>Create workspace</button></form>{workspace?.role === "admin" && <form className="stack spaced" onSubmit={(e) => { e.preventDefault(); void perform(async () => { await request(`/api/v1/workspaces/${workspaceId}`, patch({ name: workspaceName })); setWorkspaceName(""); await refreshWorkspaces(); }, "Workspace renamed."); }}><button className="secondary" disabled={busy || !workspaceName.trim()}>Rename current workspace using name above</button></form>}</section><section className="panel"><p className="eyebrow">TEAM SETUP</p><h2>Create a team</h2><form className="stack" onSubmit={(e) => { e.preventDefault(); void perform(async () => { await request(`/api/v1/workspaces/${workspaceId}/teams`, json({ name: teamName })); setTeamName(""); await refreshWorkspace(); }, "Team created."); }}><label>Team name<input value={teamName} onChange={(e) => setTeamName(e.target.value)} required /></label><button disabled={busy}>Create team</button></form></section></div>{workspace?.role === "admin" && <section className="panel"><p className="eyebrow">USER MANAGEMENT</p><h2>Add a workspace member</h2><p className="muted">Create an account with a temporary password, or add an existing account by email. Share temporary passwords securely.</p><form className="form-grid" onSubmit={(e) => { e.preventDefault(); void perform(async () => { const base = `/api/v1/workspaces/${workspaceId}/members`; const common = { email: memberEmail, role: memberRole, team_id: memberTeam || null }; await request(existingAccount ? `${base}/existing` : base, json(existingAccount ? common : { ...common, name: memberName, password: memberPassword })); setMemberEmail(""); setMemberName(""); setMemberPassword(""); await refreshWorkspace(); }, "Member added."); }}><label className="check"><input type="checkbox" checked={existingAccount} onChange={(e) => setExistingAccount(e.target.checked)} /> Existing account</label>{!existingAccount && <label>Full name<input value={memberName} onChange={(e) => setMemberName(e.target.value)} required /></label>}<label>Email<input type="email" value={memberEmail} onChange={(e) => setMemberEmail(e.target.value)} required /></label>{!existingAccount && <label>Temporary password<input type="password" minLength={10} value={memberPassword} onChange={(e) => setMemberPassword(e.target.value)} required /></label>}<label>Role<select value={memberRole} onChange={(e) => setMemberRole(e.target.value as Role)}>{["admin", "manager", "analyst", "viewer"].map((r) => <option key={r}>{r}</option>)}</select></label><label>Team<select value={memberTeam} onChange={(e) => setMemberTeam(e.target.value)}><option value="">No team</option>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label><button disabled={busy}>Add member</button></form></section>}<section className="panel"><p className="eyebrow">PEOPLE</p><h2>Workspace members</h2><div className="table-wrap"><table><thead><tr><th>NAME</th><th>EMAIL</th><th>ROLE</th><th>TEAM</th><th /></tr></thead><tbody>{members.map((m) => <tr key={m.id}><td>{m.name}{m.id === user.id ? " (you)" : ""}</td><td>{m.email}</td><td>{workspace?.role === "admin" ? <select aria-label={`Role for ${m.name}`} value={m.role} disabled={busy || m.id === user.id} onChange={(e) => { const role = e.target.value; void perform(async () => { await request(`/api/v1/workspaces/${workspaceId}/members/${m.id}`, patch({ role, team_id: m.team_id })); await refreshWorkspace(); }, "Role updated."); }}><option>admin</option><option>manager</option><option>analyst</option><option>viewer</option></select> : m.role}</td><td>{workspace?.role === "admin" ? <select aria-label={`Team for ${m.name}`} value={m.team_id || ""} disabled={busy} onChange={(e) => { const team_id = e.target.value || null; void perform(async () => { await request(`/api/v1/workspaces/${workspaceId}/members/${m.id}`, patch({ role: m.role, team_id })); await refreshWorkspace(); await refreshWorkspaces(); }, "Team updated."); }}><option value="">No team</option>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select> : teams.find((t) => t.id === m.team_id)?.name || "—"}</td><td>{workspace?.role === "admin" && m.id !== user.id && <button className="text-button danger" disabled={busy} onClick={() => { if (window.confirm(`Remove ${m.name} from this workspace?`)) void perform(async () => { await request(`/api/v1/workspaces/${workspaceId}/members/${m.id}`, { method: "DELETE" }); await refreshWorkspace(); }, "Member removed."); }}>Remove</button>}</td></tr>)}</tbody></table></div></section></>}
    {page === "profile" && <div className="columns"><section className="panel"><p className="eyebrow">ACCOUNT DETAILS</p><h2>Profile</h2><p className="muted">{user.email}</p><form className="stack" onSubmit={(e) => { e.preventDefault(); void perform(async () => { const updated = await request<User>("/api/v1/me", patch({ name })); setUser(updated); await refreshWorkspace(); }, "Profile updated."); }}><label>Display name<input value={name} onChange={(e) => setName(e.target.value)} required /></label><button disabled={busy}>Save profile</button></form></section><section className="panel"><p className="eyebrow">SECURITY</p><h2>Change password</h2><form className="stack" onSubmit={(e) => { e.preventDefault(); void perform(async () => { await request("/api/v1/me/password", json({ current_password: currentPassword, new_password: newPassword })); setCurrentPassword(""); setNewPassword(""); }, "Password updated; other sessions signed out."); }}><label>Current password<input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required /></label><label>New password<input type="password" minLength={10} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required /></label><button disabled={busy}>Change password</button></form></section></div>}
    {page === "history" && selected?.result.sample_shelf_estimate && <section className="panel"><ShelfEstimateView estimate={selected.result.sample_shelf_estimate} /></section>}
    </main></div>;
}

function Metric({ label, value, note }: { label: string; value: number; note: string }) { return <article className="metric"><p className="eyebrow">{label}</p><strong>{value.toLocaleString()}</strong><small>{note}</small></article>; }
function AuditTable({ rows, onSelect }: { rows: RecordRow[]; onSelect: (row: RecordRow) => void }) { return <><div className="table-wrap"><table><thead><tr><th>STORE / SHELF</th><th>DATE</th><th>ANALYST</th><th>TEAM</th><th>ITEMS</th><th>MODE</th><th /></tr></thead><tbody>{rows.map((r) => <tr key={r.result.run_id}><td><strong>{r.result.store_id}</strong><br/><span className="muted">{r.result.shelf_id}</span></td><td>{new Date(r.result.created_at).toLocaleDateString()}</td><td>{r.user_name}</td><td>{r.team_name || "—"}</td><td>{r.result.total_detections}</td><td><span className="badge">{r.result.simulated ? "Simulated" : r.result.detector_mode}</span></td><td><button className="text-button" onClick={() => onSelect(r)}>View →</button></td></tr>)}</tbody></table></div>{!rows.length && <p className="empty">No audits found. Start by analyzing a shelf image.</p>}</>; }
function InventoryProjectionView({ projection }: { projection: InventoryProjection }) {
  return <div className="insight"><p className="eyebrow">ASSUMPTION-BASED · NOT COUNTED STOCK</p><h3>Estimated total items: {projection.estimated_total.toLocaleString()}</h3><p>{projection.visible_count} visible × {projection.assumed_rows} assumed rows{projection.shelf_area_sq_ft != null ? ` · ${projection.shelf_area_sq_ft} sq ft shelf surface` : ""}</p><p>{projection.reasoning}</p><h3>Estimated items by visible label</h3><ul>{projection.per_label.map((item) => <li key={item.object_class}>{item.object_class}: {item.estimated_total} estimated ({item.visible_count} visible × {projection.assumed_rows} rows)</li>)}</ul></div>;
}
