"use client";
import { useEffect, useId, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import Icon from "./Icon";
import type { Bbox, Geometry } from "@/lib/types";

export type Place = { id: string; name: string; label: string; kind: string; country: string | null; lat: number; lon: number; bbox: Bbox; population: number | null; source: string; geometry?: Geometry };

/** Worldwide place search: names in many languages, countries, or coordinates such as "18.65, 73.77". */
export default function PlaceSearch({ onPick, label = "Search any place on Earth", placeholder = "City, village, country or 18.65, 73.77", hideLabel = false }: { onPick: (p: Place) => void; label?: string; placeholder?: string; hideLabel?: boolean }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<Place[] | null>(null);
  const [active, setActive] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const picked = useRef("");
  const id = useId();
  useEffect(() => {
    const text = q.trim();
    if (text.length < 2 || text === picked.current) return;
    let alive = true;
    const t = setTimeout(() => {
      api<{ items: Place[] }>(`/api/places/search?q=${encodeURIComponent(text)}`)
        .then((r) => alive && (setItems(r.items), setActive(0), setError(null)))
        .catch((e: ApiError) => alive && setError(e.message));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);
  const pick = async (p: Place) => {
    picked.current = p.label;
    setQ(p.label);
    setItems(null);
    if (p.kind === "country" && !p.geometry) {
      try {
        p = { ...p, ...(await api<Place>(`/api/places/${p.id}`)) };
      } catch (e) {
        setError((e as ApiError).message);
      }
    }
    onPick(p);
  };
  return (
    <div className="relative">
      <label htmlFor={id} className={hideLabel ? "sr-only" : "label"}>{label}</label>
      {hideLabel && <Icon name="search" className="pointer-events-none absolute left-3 top-3 text-muted" />}
      <input
        id={id} className={`input ${hideLabel ? "!h-[42px] !rounded-[10px] !border-0 !pl-10" : "mt-1"}`} type="search" value={q} placeholder={placeholder} autoComplete="off" role="combobox" aria-expanded={!!items?.length} aria-controls={`${id}-list`}
        onChange={(e) => { setQ(e.target.value); if (e.target.value.trim().length < 2) setItems(null); }}
        onKeyDown={(e) => {
          if (!items?.length) return;
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); pick(items[active]); }
          if (e.key === "Escape") setItems(null);
        }}
      />
      {items && (
        <ul id={`${id}-list`} role="listbox" className="absolute z-30 mt-1 max-h-72 w-full overflow-auto opens rounded-[10px] bg-white py-1 shadow-open">
          {items.length === 0 && <li className="caption px-3 py-2">No place found. Try another spelling, or enter coordinates.</li>}
          {items.map((p, i) => (
            <li key={p.id} role="option" aria-selected={i === active} onMouseDown={(e) => { e.preventDefault(); pick(p); }} className={`cursor-pointer px-3.5 py-2 text-[14.5px] ${i === active ? "bg-accent-wash" : ""}`}>
              {p.label} <span className="caption">{p.kind.replace(/_/g, " ")}</span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="mt-1 text-[13px] text-bad">{error}</p>}
    </div>
  );
}
