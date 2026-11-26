"use client";

import { useState, type FormEvent } from "react";
import { label, strings, type Locale } from "./locale";
import type { Brief } from "./types";

const functions = ["Sleep", "Relax", "Dine", "Work", "Entertain", "Get ready", "Storage", "Play"];
const styles = ["Cozy", "Warm minimal", "Japandi", "Scandinavian", "Boho", "Modern", "Coastal", "Cottage"];
const musts = ["Blankets", "Rug", "Lamp", "Cushions", "Curtains", "Plants", "Storage", "Wall art", "Sofa", "Dining table", "Towels"];
const split = (text: string) => text.split(/[,，\n]+/).map(value => value.trim()).filter(Boolean);

export function BriefPanel({ brief, seed, locale, busy, startAllowed, money, save }: {
  brief: Brief | null; seed: Brief; locale: Locale; busy: boolean; startAllowed: boolean;
  money: (value: number) => string; save: (brief: Brief, start: boolean) => Promise<boolean>;
}) {
  const t = strings[locale], zh = locale === "zh-CN";
  const [editing, setEditing] = useState(!brief);
  const [notice, setNotice] = useState("");
  const current = brief ?? seed;
  const [style, setStyle] = useState(current.style);
  const [functionsSelected, setFunctions] = useState(current.functions);
  const [mustHave, setMustHave] = useState(current.mustHave);
  const [roomType, setRoomType] = useState(current.roomType);
  const [intensity, setIntensity] = useState(current.intensity);
  const [unlimited, setUnlimited] = useState(brief?.budget === null);

  function edit() {
    setStyle(current.style); setFunctions(current.functions); setMustHave(current.mustHave);
    setRoomType(current.roomType); setIntensity(current.intensity); setUnlimited(brief?.budget === null);
    setNotice(""); setEditing(true);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const read = (key: string) => String(data.get(key) ?? "").trim();
    const description = read("description");
    const amount = Number(read("budget"));
    const budget = unlimited ? null : amount;
    if (!style.length && !description) {
      setNotice(zh ? "请选择风格或描述你想要的感觉。" : "Choose a style or describe the look you want."); return;
    }
    if (budget !== null && (!Number.isFinite(amount) || amount < 50)) {
      setNotice(zh ? "请输入至少 50 元的预算，或选择不限预算。" : "Enter a budget of at least CNY 50 or choose no limit."); return;
    }
    const start = !brief && startAllowed;
    const ok = await save({ roomType, intensity, functions: functionsSelected, style, mustHave, description, budget,
      colors: split(read("colors")), keep: split(read("keep")), avoid: split(read("avoid")), rental: data.has("rental") }, start);
    if (ok) setEditing(false);
  }

  function chips(options: string[], values: string[], set: (values: string[]) => void) {
    return <div className="chips">{[...new Set([...options, ...values])].map(value => <button key={value}
      type="button" aria-pressed={values.includes(value)}
      onClick={() => set(values.includes(value) ? values.filter(item => item !== value) : [...values, value])}>{label(locale, value)}</button>)}</div>;
  }

  if (!editing && brief) return <section className="section">
    <div className="section-heading"><h2>{t.brief}</h2><button disabled={busy} onClick={edit}>{zh ? "编辑需求" : "Edit brief"}</button></div>
    <div className="brief-summary">
      {brief.description && <p>“{brief.description}”</p>}
      <div className="chips">{[brief.roomType ?? "", brief.intensity, ...brief.functions, ...brief.style, ...brief.colors]
        .map((value, index) => <span className="status" key={index}>{label(locale, value)}</span>)}
        <span className="status">{brief.budget === null ? t.noLimit : money(brief.budget)}</span>
        {brief.rental && <span className="status">{zh ? "适合租房" : "Rental-safe"}</span>}</div>
      <dl className="facts">{(["mustHave", "keep", "avoid"] as const).map(key => brief[key].length ?
        <div key={key}><dt>{t[key]}</dt><dd>{brief[key].map(value => label(locale, value)).join(", ")}</dd></div> : null)}</dl>
    </div>
  </section>;

  return <section className="section"><h2>{brief ? t.brief : zh ? "告诉设计师你想要什么" : "Tell Room AI what you want"}</h2>
    <form className="brief expanded" onSubmit={event => void submit(event)}>
      <fieldset className="wide"><legend>{t.roomType}</legend><div className="chips" role="radiogroup" aria-label={t.roomType}>
        {["", "bedroom", "living_room", "dining", "living_dining", "bathroom", "other"].map(value =>
          <button type="button" role="radio" aria-checked={roomType === (value || null)} key={value}
            onClick={() => setRoomType(value || null)}>{label(locale, value)}</button>)}</div></fieldset>
      <fieldset className="wide"><legend>{t.functions}</legend>{chips(functions, functionsSelected, setFunctions)}</fieldset>
      <fieldset className="wide"><legend>{t.intensity}</legend><div className="scope-grid" role="radiogroup" aria-label={t.intensity}>
        {["refresh", "restyle", "redesign"].map(value => <button type="button" role="radio" aria-checked={intensity === value}
          key={value} onClick={() => setIntensity(value)}>{label(locale, value)}</button>)}</div></fieldset>
      <fieldset className="wide"><legend>{t.style}</legend>{chips(styles, style, setStyle)}</fieldset>
      <label className="wide">{t.description}<textarea name="description" defaultValue={current.description} rows={3} /></label>
      <label>{t.budget}<input name="budget" type="number" min="50" step="0.01" defaultValue={current.budget ?? ""}
        disabled={unlimited} placeholder={unlimited ? t.noLimit : "500"} /></label>
      <label className="mode"><input type="checkbox" checked={unlimited} onChange={event => setUnlimited(event.target.checked)} />{t.noLimit}</label>
      <fieldset className="wide"><legend>{t.mustHave}</legend>{chips(musts, mustHave, setMustHave)}</fieldset>
      {(["colors", "keep", "avoid"] as const).map(field => <label key={field}>{t[field]}
        <input name={field} defaultValue={current[field].join(", ")} placeholder={t.comma} /></label>)}
      <label className="mode"><input type="checkbox" name="rental" defaultChecked={current.rental} />{t.rental}</label>
      {notice && <p className="wide warning" role="alert">{notice}</p>}
      <div className="inline wide"><button className="primary" disabled={busy || (!brief && !startAllowed)}>{brief ? t.save : t.start}</button>
        {brief && <button type="button" onClick={() => setEditing(false)}>{zh ? "取消" : "Cancel"}</button>}</div>
    </form>
  </section>;
}
