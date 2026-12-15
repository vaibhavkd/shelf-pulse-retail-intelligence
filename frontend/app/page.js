"use client";

import { useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function request(path, options) {
  const response = await fetch(`${API}${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Request failed. Check your input.");
  }
  return response.status === 204 ? null : response.json();
}

const json = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export default function Home() {
  const [stores, setStores] = useState([]);
  const [shelves, setShelves] = useState([]);
  const [audits, setAudits] = useState([]);
  const [storeId, setStoreId] = useState("");
  const [shelfId, setShelfId] = useState("");
  const [storeName, setStoreName] = useState("");
  const [location, setLocation] = useState("");
  const [shelfName, setShelfName] = useState("");
  const [image, setImage] = useState(null);
  const [dailyDemand, setDailyDemand] = useState(1);
  const [days, setDays] = useState(7);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadStores() {
    const data = await request("/stores");
    setStores(data);
    setStoreId((current) => data.some((store) => String(store.id) === current) ? current : "");
  }

  useEffect(() => {
    let active = true;
    request("/stores").then((data) => {
      if (active) setStores(data);
    }).catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    if (!storeId) return;
    request(`/shelves?store_id=${storeId}`).then((data) => {
      if (active) setShelves(data);
    }).catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [storeId]);

  useEffect(() => {
    let active = true;
    if (!shelfId) return;
    request(`/audits?shelf_id=${shelfId}`).then((data) => {
      if (active) setAudits(data);
    }).catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [shelfId]);

  async function run(action) {
    setError("");
    setBusy(true);
    try { await action(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  function chooseStore(id) {
    setStoreId(id);
    setShelfId("");
    setShelves([]);
    setAudits([]);
    setImage(null);
  }

  function chooseShelf(id) {
    setShelfId(id);
    setAudits([]);
    setImage(null);
  }

  const latest = audits[0];
  const total = latest?.counts.reduce((sum, item) => sum + item.count, 0) ?? 0;
  const projected = Math.max(0, total - Math.max(0, Number(dailyDemand) || 0) * Math.max(0, Number(days) || 0));

  return (
    <main>
      <header className="topbar">
        <div className="brand"><span className="brand-icon">▦</span> shelf<span>pulse</span></div>
        <span className="top-label">RETAIL INTELLIGENCE</span>
      </header>
      <div className="container">
        <div className="heading">
          <div><p className="eyebrow">YOUR RETAIL WORKSPACE</p><h1>See what&apos;s on your shelves.</h1><p>Turn shelf images into a clearer view of your store.</p></div>
          <span className="badge"><span className="dot" /> Shelf intelligence</span>
        </div>
        {error && <div className="error" role="alert">{error}</div>}
        <div className="workspace">
          <aside className="card catalog">
            <div className="section-title"><div><p className="eyebrow">01 / CATALOG</p><h2>Your stores</h2></div><span className="count">{stores.length}</span></div>
            <p className="muted">Select a store to explore its shelves.</p>
            <div className="list">
              {stores.length === 0 && <p className="empty">No stores yet. Add your first store below.</p>}
              {stores.map((store) => <button key={store.id} className={`list-item ${storeId === String(store.id) ? "selected" : ""}`} onClick={() => chooseStore(String(store.id))}><span className="list-icon">⌂</span><span><strong>{store.name}</strong><small>{store.location}</small></span><span className="arrow">›</span></button>)}
            </div>
            <form className="form" onSubmit={(event) => { event.preventDefault(); run(async () => { const store = await request("/stores", json({ name: storeName, location })); setStoreName(""); setLocation(""); await loadStores(); chooseStore(String(store.id)); }); }}>
              <h3>Add a store</h3>
              <label>Store name<input required maxLength={120} value={storeName} onChange={(e) => setStoreName(e.target.value)} placeholder="e.g. Market Street" /></label>
              <label>Location<input required maxLength={120} value={location} onChange={(e) => setLocation(e.target.value)} placeholder="e.g. San Francisco, CA" /></label>
              <button className="secondary" disabled={busy}>+ Add store</button>
            </form>
            {storeId && <button className="danger" disabled={busy} onClick={() => { if (window.confirm("Delete this store and all its shelves and audits?")) run(async () => { await request(`/stores/${storeId}`, { method: "DELETE" }); chooseStore(""); await loadStores(); }); }}>Delete selected store</button>}
          </aside>
          <div className="content">
            <section className="card">
              <div className="section-title"><div><p className="eyebrow">02 / SHELVES</p><h2>Shelf catalog</h2></div><span className="section-icon">▤</span></div>
              {!storeId ? <div className="placeholder"><span>▤</span><h3>Select a store to get started</h3><p>Your shelves and audits will appear here.</p></div> : <>
                <p className="muted">Choose a shelf or add one to your catalog.</p>
                <div className="shelf-list">{shelves.map((shelf) => <button key={shelf.id} className={`shelf-chip ${shelfId === String(shelf.id) ? "active" : ""}`} onClick={() => chooseShelf(String(shelf.id))}>▤ &nbsp; {shelf.name}</button>)}</div>
                {shelves.length === 0 && <p className="empty">No shelves in this store yet.</p>}
                <form className="inline-form" onSubmit={(event) => { event.preventDefault(); run(async () => { const shelf = await request("/shelves", json({ store_id: Number(storeId), name: shelfName })); setShelfName(""); setShelves(await request(`/shelves?store_id=${storeId}`)); chooseShelf(String(shelf.id)); }); }}>
                  <label className="sr-only" htmlFor="shelf-name">Shelf name</label><input id="shelf-name" required maxLength={120} placeholder="New shelf name" value={shelfName} onChange={(e) => setShelfName(e.target.value)} /><button className="secondary" disabled={busy}>+ Add shelf</button>
                </form>
                {shelfId && <button className="danger" disabled={busy} onClick={() => { if (window.confirm("Delete this shelf and its audits?")) run(async () => { await request(`/shelves/${shelfId}`, { method: "DELETE" }); chooseShelf(""); setShelves(await request(`/shelves?store_id=${storeId}`)); }); }}>Delete selected shelf</button>}
              </>}
            </section>
            <section className="card">
              <div className="section-title"><div><p className="eyebrow">03 / SHELF AUDIT</p><h2>Review visible products</h2></div><span className="section-icon">✧</span></div>
              <p className="muted">Upload a shelf photo to count visible products with AI. Counts are estimates and should be reviewed.</p>
              <form className="upload" onSubmit={(event) => { event.preventDefault(); if (!image) return; run(async () => {
                if (image.size > 5_000_000) throw new Error("Image must be under 5 MB.");
                const data = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = () => reject(new Error("Could not read the image.")); reader.readAsDataURL(image); });
                await request("/audits", json({ shelf_id: Number(shelfId), image: data }));
                setAudits(await request(`/audits?shelf_id=${shelfId}`));
                setImage(null);
                event.target.reset();
              }); }}>
                <label className="file-label">Shelf photo <span>JPEG, PNG or WebP · max 5 MB</span><input type="file" accept="image/jpeg,image/png,image/webp" required disabled={!shelfId || busy} onChange={(e) => setImage(e.target.files[0] || null)} /></label>
                <button className="primary" disabled={!shelfId || !image || busy}>{busy ? "Working..." : "✧  Analyze shelf"}</button>
              </form>
              {!shelfId && <p className="hint">Select a shelf before starting an audit.</p>}
              {latest && <div className="results"><div className="result-header"><div><h3>Latest visible count</h3><p className="muted">{new Date(latest.created_at).toLocaleString()}</p></div><div className="total">{total}<small>visible units</small></div></div>
                {latest.counts.length ? <table><thead><tr><th>PRODUCT</th><th>VISIBLE UNITS</th></tr></thead><tbody>{latest.counts.map((item, index) => <tr key={`${item.product}-${index}`}><td>{item.product}</td><td>{item.count}</td></tr>)}</tbody></table> : <p className="empty">No products were identified in this image.</p>}
                <p className="hint">Visible units only; hidden stock is not included. Verify before acting.</p>
              </div>}
            </section>
            <section className="card projection">
              <div className="section-title"><div><p className="eyebrow">04 / WHAT-IF PLANNING</p><h2>Hypothetical stock projection</h2></div><span className="section-icon">↗</span></div>
              <p className="muted">Explore a simple scenario using the latest visible count. This is not a forecast or actual inventory.</p>
              {latest ? <><div className="projection-inputs"><label>Assumed units sold per day<input type="number" min="0" step="1" value={dailyDemand} onChange={(e) => setDailyDemand(e.target.value)} /></label><label>Days ahead<input type="number" min="0" step="1" value={days} onChange={(e) => setDays(e.target.value)} /></label></div><div className="projection-result"><span>Hypothetical remaining visible units <small>Starting count {total} − assumed daily sales × days, minimum 0</small></span><strong>{projected}</strong></div></> : <p className="empty">Run an audit to explore a hypothetical scenario.</p>}
            </section>
          </div>
        </div>
        <footer>Shelf Pulse <span>·</span> A clearer view, one shelf at a time.</footer>
      </div>
    </main>
  );
}
