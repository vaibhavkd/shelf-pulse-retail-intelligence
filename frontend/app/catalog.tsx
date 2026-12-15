"use client";

export type CatalogLevel = { name: string; width_in: number; depth_in: number; footprint_sq_in: number };
export type EstimateLevel = { name: string; width_in?: number; depth_in?: number; footprint_sq_in?: number; area_sq_ft: number; estimated_capacity: number; reasoning: string };
export type ShelfEstimate = { source: string; levels: EstimateLevel[]; total_area_sq_ft: number; estimated_capacity: number; reasoning: string };
export type CatalogShelf = { id: string; name: string; expected_items: string[]; levels: CatalogLevel[]; estimate: ShelfEstimate };
export type CatalogStore = { id: string; name: string; shelves: CatalogShelf[] };
export type Catalog = { version: number; stores: CatalogStore[] };

type DraftLevel = { name: string; width_in: string; depth_in: string; footprint_sq_in: string };
type DraftShelf = { id: string; name: string; expectedText: string; levels: DraftLevel[] };
type DraftStore = { id: string; name: string; shelves: DraftShelf[] };
export type CatalogDraft = { version: number; stores: DraftStore[] };

export function makeDraft(catalog: Catalog): CatalogDraft {
  return { version: catalog.version, stores: catalog.stores.map((store) => ({ id: store.id, name: store.name, shelves: store.shelves.map((shelf) => ({
    id: shelf.id, name: shelf.name, expectedText: shelf.expected_items.join("\n"), levels: shelf.levels.map((level) => ({ name: level.name, width_in: String(level.width_in), depth_in: String(level.depth_in), footprint_sq_in: String(level.footprint_sq_in) })),
  })) })) };
}

export function catalogPayload(draft: CatalogDraft) {
  return { version: draft.version, stores: draft.stores.map((store) => ({ id: store.id.trim(), name: store.name.trim(), shelves: store.shelves.map((shelf) => ({
    id: shelf.id.trim(), name: shelf.name.trim(), expected_items: shelf.expectedText.split("\n").map((item) => item.trim()).filter(Boolean), levels: shelf.levels.map((level) => ({ name: level.name.trim(), width_in: Number(level.width_in), depth_in: Number(level.depth_in), footprint_sq_in: Number(level.footprint_sq_in) })),
  })) })) };
}

export function validateCatalog(draft: CatalogDraft): string | null {
  const duplicate = (values: string[]) => new Set(values.map((value) => value.trim().toLowerCase())).size !== values.length;
  if (duplicate(draft.stores.map((store) => store.id))) return "Store IDs must be unique.";
  for (const store of draft.stores) {
    if (!store.id.trim() || !store.name.trim()) return "Every store needs an ID and a name.";
    if (duplicate(store.shelves.map((shelf) => shelf.id))) return `Shelf IDs must be unique within ${store.name}.`;
    for (const shelf of store.shelves) {
      if (!shelf.id.trim() || !shelf.name.trim()) return `Every shelf in ${store.name} needs an ID and a name.`;
      const items = shelf.expectedText.split("\n").map((item) => item.trim()).filter(Boolean);
      if (duplicate(items)) return `Expected products in ${shelf.name} must be unique.`;
      if (items.some((item) => item.includes(","))) return `Expected products in ${shelf.name} cannot contain commas, which separate products in audits.`;
      if (!shelf.levels.length) return `${shelf.name} needs at least one level.`;
      if (duplicate(shelf.levels.map((level) => level.name))) return `Level names in ${shelf.name} must be unique.`;
      for (const level of shelf.levels) {
        if (!level.name.trim()) return `Every level in ${shelf.name} needs a name.`;
        if ([level.width_in, level.depth_in, level.footprint_sq_in].some((value) => !value.trim() || !Number.isFinite(Number(value)) || Number(value) < 0.001 || Number(value) > 10000)) return `Dimensions and footprint in ${shelf.name} must be between 0.001 and 10,000.`;
      }
    }
  }
  return null;
}

const newId = (prefix: string) => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`}`;
const newLevel = (): DraftLevel => ({ name: "Level 1", width_in: "", depth_in: "", footprint_sq_in: "" });

const average = (levels: DraftLevel[], field: "width_in" | "depth_in" | "footprint_sq_in") => {
  if (!levels.length || levels.some((level) => !level[field].trim() || !Number.isFinite(Number(level[field])))) return "";
  const first = levels[0][field];
  return levels.every((level) => level[field] === first) ? first : String(Number((levels.reduce((sum, level) => sum + Number(level[field]), 0) / levels.length).toFixed(6)));
};

function uniformLevels(shelf: DraftShelf, field: "width_in" | "depth_in" | "footprint_sq_in" | "count", value: string): DraftLevel[] {
  const count = field === "count" ? Number(value) : shelf.levels.length;
  if (!Number.isInteger(count) || count < 1 || count > 50) return shelf.levels;
  const dimensions = { width_in: average(shelf.levels, "width_in"), depth_in: average(shelf.levels, "depth_in"), footprint_sq_in: average(shelf.levels, "footprint_sq_in") };
  if (field !== "count") dimensions[field] = value;
  return Array.from({ length: count }, (_, index) => ({ name: `Level ${index + 1}`, ...dimensions }));
}

export function CatalogEditor({ draft, saved, baseline, canManage, busy, onChange, onSave, onReload, conflict }: {
  draft: CatalogDraft; saved: Catalog; baseline: CatalogDraft; canManage: boolean; busy: boolean;
  onChange: (draft: CatalogDraft) => void; onSave: () => void; onReload: () => void; conflict: boolean;
}) {
  const dirty = JSON.stringify(draft) !== JSON.stringify(baseline);
  const validation = validateCatalog(draft);
  const updateStore = (index: number, store: DraftStore) => onChange({ ...draft, stores: draft.stores.map((item, i) => i === index ? store : item) });
  const remove = (description: string, action: () => void) => { if (window.confirm(`Remove ${description}? This change takes effect when you save.`)) action(); };
  return <div className="catalog-page">
    <div className="catalog-hero"><div><p className="eyebrow light">WORKSPACE CONFIGURATION</p><h2>A better picture of every shelf.</h2><p>Organize your stores, expected products, and shelf dimensions in one shared catalog.</p></div><div className="catalog-hero-stat"><strong>{draft.stores.length}</strong><span>STORES</span><strong>{draft.stores.reduce((count, store) => count + store.shelves.length, 0)}</strong><span>SHELVES</span></div></div>
    <section className="panel catalog-toolbar"><div><p className="eyebrow">CATALOG · VERSION {saved.version}</p><h2>Stores &amp; shelves {dirty && <span className="catalog-unsaved">Unsaved changes</span>}</h2><p className="muted">{canManage ? "Changes are saved together and shared with your workspace." : "Read-only access · Ask an admin or manager to make changes."}</p></div><div className="catalog-actions">{canManage && <><button type="button" className="secondary" disabled={busy} onClick={() => onChange({ ...draft, stores: [...draft.stores, { id: newId("store"), name: "", shelves: [] }] })}>＋ Add store</button><button type="button" disabled={busy || !dirty || !!validation || conflict} onClick={onSave}>{busy ? "Saving…" : "Save catalog"}</button></>}</div></section>
    {conflict && <div className="banner warning" role="alert">This catalog changed since you started editing. Your draft is still here. Copy any changes you need, then reload the latest version before saving. <button type="button" className="text-button" disabled={busy} onClick={onReload}>Reload latest catalog →</button></div>}
    {canManage && dirty && validation && <div className="banner warning" role="status">Before saving: {validation}</div>}
    {!draft.stores.length && <section className="panel catalog-empty"><div className="catalog-empty-icon">▦</div><h2>No stores yet</h2><p className="muted">{canManage ? "Add a store to start building your workspace catalog." : "A manager or admin can add stores to this catalog."}</p></section>}
    {draft.stores.map((store, storeIndex) => <section className="panel catalog-store" key={storeIndex}>
      <div className="catalog-store-head"><div className="catalog-store-icon">▦</div><div><p className="eyebrow">STORE {String(storeIndex + 1).padStart(2, "0")}</p><h2>{store.name || "New store"}</h2><small>{store.shelves.length} {store.shelves.length === 1 ? "shelf" : "shelves"}</small></div>{canManage && <button type="button" className="text-button danger catalog-remove" disabled={busy} onClick={() => remove(`store “${store.name || store.id}” and its shelves`, () => onChange({ ...draft, stores: draft.stores.filter((_, i) => i !== storeIndex) }))}>Remove store</button>}</div>
      <fieldset className="catalog-fields" disabled={!canManage || busy}><div className="catalog-identity"><label>Store name<input value={store.name} maxLength={200} onChange={(e) => updateStore(storeIndex, { ...store, name: e.target.value })} placeholder="e.g. Downtown Market" /></label><label>Store ID<input value={store.id} maxLength={200} onChange={(e) => updateStore(storeIndex, { ...store, id: e.target.value })} /></label></div>
        <p className="catalog-id-note">IDs identify audit records. Changing an existing ID does not rename past audits.</p>
        {store.shelves.map((shelf, shelfIndex) => {
          const updateShelf = (next: DraftShelf) => updateStore(storeIndex, { ...store, shelves: store.shelves.map((item, i) => i === shelfIndex ? next : item) });
          const matchingShelf = saved.stores.find((item) => item.id === store.id)?.shelves.find((item) => item.id === shelf.id);
          const preview = shelf.levels.reduce((sum, level) => { const width = Number(level.width_in), depth = Number(level.depth_in), footprint = Number(level.footprint_sq_in); return width > 0 && depth > 0 && footprint > 0 && [width, depth, footprint].every(Number.isFinite) ? { area: sum.area + width * depth / 144, capacity: sum.capacity + Math.floor(width * depth * 0.8 / footprint) } : sum; }, { area: 0, capacity: 0 });
          return <div className="catalog-shelf" key={shelfIndex}><div className="section-head"><div><p className="eyebrow">SHELF {String(shelfIndex + 1).padStart(2, "0")}</p><h3>{shelf.name || "New shelf"}</h3></div>{canManage && <button type="button" className="text-button danger" onClick={() => remove(`shelf “${shelf.name || shelf.id}”`, () => updateStore(storeIndex, { ...store, shelves: store.shelves.filter((_, i) => i !== shelfIndex) }))}>Remove shelf</button>}</div>
            <div className="catalog-identity"><label>Shelf name<input value={shelf.name} maxLength={200} onChange={(e) => updateShelf({ ...shelf, name: e.target.value })} placeholder="e.g. Beverages · A1" /></label><label>Shelf ID<input value={shelf.id} maxLength={200} onChange={(e) => updateShelf({ ...shelf, id: e.target.value })} /></label></div>
            <label className="catalog-products">Expected products <span className="muted">One product per line; optional. Do not use commas.</span><textarea rows={3} value={shelf.expectedText} onChange={(e) => updateShelf({ ...shelf, expectedText: e.target.value })} placeholder={'Water bottle\nCola\nJuice'} /></label>
            <div className="catalog-level-heading"><div><h3>Average level dimensions</h3><p className="muted">One average size is used for every level. Editing these fields replaces individual level dimensions when saved; existing audits are unchanged.</p></div></div>
            <div className="catalog-level"><label>Number of levels<input type="number" min="1" max="50" step="1" value={shelf.levels.length} onChange={(e) => updateShelf({ ...shelf, levels: uniformLevels(shelf, "count", e.target.value) })} /></label>{([ ["width_in", "Average width (in)"], ["depth_in", "Average depth (in)"], ["footprint_sq_in", "Avg. item footprint (sq in)"] ] as const).map(([field, label]) => <label key={field}>{label}<input type="number" min="0.001" max="10000" step="any" value={average(shelf.levels, field)} onChange={(e) => updateShelf({ ...shelf, levels: uniformLevels(shelf, field, e.target.value) })} /></label>)}</div>
            <div className="catalog-calculation"><div><span>ILLUSTRATIVE PREVIEW</span><strong>{preview.area.toFixed(2)} sq ft</strong><small>total surface area</small></div><div><span>HYPOTHETICAL CAPACITY</span><strong>{preview.capacity.toLocaleString()} items</strong><small>assuming 80% usable area</small></div><p>Per level: area = width × depth ÷ 144; capacity = floor(width × depth × 0.8 ÷ footprint). This is not actual or hidden inventory; packing, height and product mix matter. The saved server estimate is authoritative.</p></div>
            {matchingShelf?.estimate && <details className="catalog-estimate"><summary>View saved server estimate · {matchingShelf.estimate.estimated_capacity} items</summary><ShelfEstimateView estimate={matchingShelf.estimate} /></details>}
          </div>;
        })}
        {!store.shelves.length && <p className="catalog-no-shelves muted">No shelves in this store yet.</p>}{canManage && <button type="button" className="catalog-add-shelf" onClick={() => updateStore(storeIndex, { ...store, shelves: [...store.shelves, { id: newId("shelf"), name: "", expectedText: "", levels: [newLevel()] }] })}>＋ Add shelf to this store</button>}
      </fieldset>
    </section>)}
  </div>;
}

export function ShelfEstimateView({ estimate }: { estimate: ShelfEstimate }) {
  return <div className="insight"><p className="eyebrow">HYPOTHETICAL CAPACITY · NOT OBSERVED INVENTORY</p><h3>Hypothetical full-shelf capacity: {estimate.estimated_capacity} items</h3><p><strong>Total shelf surface:</strong> {estimate.total_area_sq_ft} sq ft across {estimate.levels.length} levels</p><div className="table-wrap"><table><thead><tr><th>LEVEL</th><th>DIMENSIONS</th><th>SQ FT</th><th>CAPACITY</th></tr></thead><tbody>{estimate.levels.map((level, index) => <tr key={index}><td>{level.name}</td><td>{level.width_in != null && level.depth_in != null ? `${level.width_in} × ${level.depth_in} in` : "—"}</td><td>{level.area_sq_ft}</td><td>{level.estimated_capacity}</td></tr>)}</tbody></table></div><p>{estimate.reasoning}</p><ul>{estimate.levels.map((level, index) => <li key={index}><strong>{level.name}:</strong> {level.reasoning}</li>)}</ul><small>Source: {estimate.source}. These assumptions do not establish actual stock, hidden items, or per-label counts. Image-based visible counts appear separately in the audit.</small></div>;
}