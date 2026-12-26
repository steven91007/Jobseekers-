import { useEffect, useMemo, useState } from "react";
import type { ApplicationRow } from "../../shared/types";
import { api } from "../api";
import { AtsBar, Badge, layoutTone, verdictTone } from "./ui";

type SortKey = "company" | "country" | "title" | "atsOverall" | "keywords" | "concepts" | "layoutStatus" | "hr" | "hm" | "verdict" | "date";

const COLUMNS: { key: SortKey; label: string; num?: boolean; cls?: string }[] = [
  { key: "company", label: "Company" },
  { key: "country", label: "Country" },
  { key: "title", label: "Role" },
  { key: "atsOverall", label: "ATS" },
  { key: "keywords", label: "Keywords", num: true },
  { key: "concepts", label: "Concepts", num: true },
  { key: "layoutStatus", label: "Layout" },
  { key: "hr", label: "HR", num: true },
  { key: "hm", label: "HM", num: true },
  { key: "verdict", label: "Verdict" },
  { key: "date", label: "Date", cls: "hide-sm" },
];

function sortValue(r: ApplicationRow, k: SortKey): string | number {
  if (k === "concepts") {
    const c = r.concepts;
    const n = c ? c.covered + c.sot + c.gap + c.doNotClaim : 0;
    return c && n ? c.covered / n : -1;
  }
  if (k === "keywords") return r.keywordsTotal ? (r.keywordsFound ?? 0) / r.keywordsTotal : -1;
  const v = r[k as keyof ApplicationRow];
  return typeof v === "number" ? v : String(v ?? "").toLowerCase();
}

export function ApplicationsView() {
  const [rows, setRows] = useState<ApplicationRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "atsOverall", dir: -1 });
  const [country, setCountry] = useState<string>(() => {
    try {
      return localStorage.getItem("apps.country") ?? "";
    } catch {
      return "";
    }
  });
  const pickCountry = (c: string) => {
    setCountry(c);
    try {
      localStorage.setItem("apps.country", c);
    } catch {
      /* storage blocked: the filter just is not remembered */
    }
  };
  const countries = useMemo(() => {
    const n = new Map<string, number>();
    for (const r of rows ?? []) n.set(r.country || "—", (n.get(r.country || "—") ?? 0) + 1);
    return [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }, [rows]);

  useEffect(() => {
    api.applications().then(setRows).catch((e) => setError(String(e.message ?? e)));
  }, []);

  const sorted = useMemo(() => {
    if (!rows) return [];
    const shown = country ? rows.filter((r) => (r.country || "—") === country) : rows;
    return [...shown].sort((a, b) => {
      // Sorting by country keeps the ATS order inside each country.
      const keys: SortKey[] = sort.key === "country" ? ["country", "atsOverall"] : [sort.key];
      for (const [i, k] of keys.entries()) {
        const x = sortValue(a, k);
        const y = sortValue(b, k);
        if (x !== y) return (x < y ? -1 : 1) * (i === 0 ? sort.dir : -1);
      }
      return 0;
    });
  }, [rows, sort, country]);

  const toggle = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: (s.dir * -1) as 1 | -1 } : { key, dir: key === "company" || key === "title" || key === "country" ? 1 : -1 }));

  const open = (jd: string) => (window.location.hash = `#/app/${encodeURIComponent(jd)}`);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Applications</h1>
          <div className="muted">Tailored CVs recorded in the library DB. Pick one to see its library items and JD keyword coverage.</div>
        </div>
        {rows && (
          <div className="muted">
            {country ? `${sorted.length} of ${rows.length}` : rows.length} applications
          </div>
        )}
      </div>
      {rows && countries.length > 1 && (
        <div className="country-filter" role="group" aria-label="Filter by country">
          <button className={country === "" ? "chip active" : "chip"} aria-pressed={country === ""} onClick={() => pickCountry("")}>
            All <span className="muted">{rows.length}</span>
          </button>
          {countries.map(([c, n]) => (
            <button key={c} className={country === c ? "chip active" : "chip"} aria-pressed={country === c} onClick={() => pickCountry(c)}>
              {c} <span className="muted">{n}</span>
            </button>
          ))}
        </div>
      )}
      {error && <div className="error">Could not load applications: {error}</div>}
      <div className="panel table-wrap">
        {!rows && !error ? (
          <div className="loading">Loading…</div>
        ) : (
          <table className="apps">
            <thead>
              <tr>
                {COLUMNS.map((c) => (
                  <th
                    key={c.key}
                    className={[c.num ? "num" : "", c.cls ?? ""].join(" ")}
                    aria-sort={sort.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}
                  >
                    <button onClick={() => toggle(c.key)}>
                      {c.label}
                      <span className="arrow" aria-hidden>
                        {sort.key === c.key ? (sort.dir === 1 ? "▲" : "▼") : "↕"}
                      </span>
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((r) => (
                <tr key={r.jd} onClick={() => open(r.jd)}>
                  <td className="company">
                    <a href={`#/app/${encodeURIComponent(r.jd)}`} onClick={(e) => e.stopPropagation()}>
                      {r.company}
                    </a>
                    {r.company !== r.jd && <div className="sub mono">{r.jd}</div>}
                  </td>
                  <td className="nowrap">{r.country || "—"}</td>
                  <td>
                    <div>{r.title}</div>
                    <div className="sub">{r.headline.split("|").slice(1).join("|").trim() || r.headline}</div>
                  </td>
                  <td>
                    <AtsBar value={r.atsOverall} />
                  </td>
                  <td className="num nowrap">
                    {r.keywordsFound ?? "—"}
                    <span className="muted">/{r.keywordsTotal ?? "—"}</span>
                  </td>
                  <td className="num nowrap">
                    {r.concepts ? (
                      <span
                        title={`${r.concepts.covered} covered · ${r.concepts.sot} SoT-supported · ${r.concepts.gap} gap · ${r.concepts.doNotClaim} do not claim${r.concepts.unresolved ? ` · ${r.concepts.unresolved} unresolved terms` : ""}`}
                      >
                        <span style={{ color: "var(--ok)" }}>{r.concepts.covered}</span>
                        <span className="muted"> / </span>
                        <span style={{ color: "var(--info)" }}>{r.concepts.sot}</span>
                        <span className="muted"> / </span>
                        <span style={{ color: "var(--warn)" }}>{r.concepts.gap + r.concepts.doNotClaim}</span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="nowrap">
                    <Badge tone={layoutTone(r.layoutStatus)}>{r.layoutStatus ?? "—"}</Badge>{" "}
                    <span className="muted">{r.utilisation ?? ""}</span>
                  </td>
                  <td className="num">{r.hr ?? "—"}</td>
                  <td className="num">{r.hm ?? "—"}</td>
                  <td>
                    <Badge tone={verdictTone(r.verdict)}>{r.verdict ?? "—"}</Badge>
                  </td>
                  <td className="hide-sm nowrap muted">{r.date}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
