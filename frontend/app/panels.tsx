"use client";

import { useState, type FormEvent } from "react";
import { label, strings, type Locale } from "./locale";
import type { Project, RunEvent } from "./types";

export const imagePath = (path: string) => "/api/files/" + path;
export type Tab = "workspace" | "design" | "shopping" | "tasks";
type Money = (value: number) => string;
const phrase = (locale: Locale, english: string, chinese: string) => locale === "zh-CN" ? chinese : english;

const checkpoints: Record<string, [string, Tab]> = {
  "Room analyzed": ["房间已分析", "workspace"], "Room details confirmed": ["房间信息已确认", "workspace"],
  Brief: ["设计需求", "workspace"], "Design direction chosen": ["设计方向已选", "design"],
  "Inspiration render": ["灵感图", "design"], "Design passed review": ["设计已通过评审", "design"],
  "Shoppable render": ["商品效果图", "design"], "Shopping list": ["购物清单", "shopping"],
  "Within budget": ["符合预算", "shopping"], "Implementation checklist": ["执行清单", "tasks"],
};

export function Progress({ project, locale, go }: { project: Project; locale: Locale; go: (tab: Tab) => void }) {
  return <section className="section">
    <h2>{phrase(locale, "Makeover progress", "改造进度")}</h2>
    {project.stale.length > 0 && <p className="warning">{strings[locale].outdated}</p>}
    <ul className="progress-grid">{project.goal.checks?.map(check => <li key={check.name}>
      <button type="button" onClick={() => go(checkpoints[check.name]?.[1] ?? "workspace")}>
        <span className={check.ok ? "status" : "muted"} aria-hidden="true">{check.ok ? "✓" : "○"}</span>
        <span><strong>{phrase(locale, check.name, checkpoints[check.name]?.[0] ?? check.name)}</strong>
          {check.optional && <small> · {phrase(locale, "Optional", "可选")}</small>}
          <small className="block">{check.detail}</small></span>
      </button>
    </li>)}</ul>
  </section>;
}

export function RoomFacts({ room, locale }: { room: NonNullable<Project["room"]>; locale: Locale }) {
  const dimensions = room.dimensions;
  const meters = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
  const facts = [
    [phrase(locale, "Looks like", "空间用途"), [label(locale, room.roomType), ...(room.functions ?? []).map(fn => label(locale, fn))].join(" · ")],
    [phrase(locale, "Size", "尺寸"), dimensions?.widthCm && dimensions.lengthCm
      ? meters.format(dimensions.widthCm / 100) + " × " + meters.format(dimensions.lengthCm / 100) + " m" : "—"],
    [phrase(locale, "Light", "采光"), room.lighting ? [label(locale, room.lighting.colorTemp), room.lighting.natural, room.lighting.artificial].filter(Boolean).join(" · ") : "—"],
    [phrase(locale, "Confidence", "识别置信度"), room.confidence != null ? Math.round(room.confidence * 100) + "%" : "—"],
  ];
  const factLists = [
    [phrase(locale, "Architecture", "建筑特征"), room.architecture],
    [phrase(locale, "Opportunities", "改造机会"), room.opportunities],
    [phrase(locale, "Constraints", "现场限制"), room.constraints],
  ] as const;
  return <>
    <dl className="facts">{facts.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
    <div className="fact-lists">
      {!!(room.furniture?.length || room.personalItems?.length) && <div><h3>{phrase(locale, "Furniture and personal items", "家具与个人物品")}</h3>
        <ul>{room.furniture?.map(item => <li key={item.name}>{[item.name, item.color, item.material].filter(Boolean).join(" · ")}
          {item.keep != null && <small className="status">{item.keep ? phrase(locale, "Keep", "保留") : phrase(locale, "Replaceable", "可替换")}</small>}</li>)}
          {room.personalItems?.map(item => <li key={item}>{item} <small className="status">{phrase(locale, "Personal · keep", "个人物品 · 保留")}</small></li>)}</ul></div>}
      {factLists.map(([title, items]) => items?.length ? <div key={title}><h3>{title}</h3><ul>{items.map((item, index) => <li key={index}>{item}</li>)}</ul></div> : null)}
    </div>
  </>;
}

export function DesignPanel({ project, locale, money, cover, revise, choose, busy }: {
  project: Project; locale: Locale; money: Money; cover: (render: string | null) => void;
  revise: (text: string) => Promise<boolean>; choose: (id: string, name: string) => void; busy: boolean;
}) {
  const t = strings[locale];
  const [kind, setKind] = useState<"inspiration" | "shoppable">("inspiration");
  const [selected, setSelected] = useState<string>();
  const [position, setPosition] = useState(100);
  const [revision, setRevision] = useState("");
  const renders = project.renders.filter(render => render.kind === kind);
  const render = renders.find(item => item.id === selected) ?? renders.at(-1);
  const photo = project.photos.find(item => item.id === render?.photoId);
  const direction = project.directions.find(item => item.id === render?.directionId);
  const critique = render?.critique;
  async function send(text: string) {
    if (text.trim() && await revise(text.trim())) setRevision("");
  }
  return <>
    <section className="section">
      <div className="section-heading"><div><h2>{phrase(locale, "Your redesigned room", "改造效果")}</h2>
        {render && <p className="muted">{direction?.name} {render.revisionNote ? " · " + render.revisionNote : ""}</p>}</div>
        {render && <button aria-pressed={project.chosenRenderId === render.id} onClick={() => cover(project.chosenRenderId === render.id ? null : render.id)}>
          {project.chosenRenderId === render.id ? "♥ " + t.clearCover : "♡ " + t.cover}</button>}</div>
      <div className="chips" role="radiogroup" aria-label={phrase(locale, "Render type", "效果图类型")}>
        {(["inspiration", "shoppable"] as const).map(value => <button key={value} type="button" role="radio" aria-checked={value === kind}
          onClick={() => { setKind(value); setSelected(undefined); setPosition(100); }}>{value === "inspiration" ? t.inspire : t.shoppable}</button>)}</div>
      {!render && <p className="empty">{project.running ? t.busy : kind === "shoppable" ? phrase(locale, "No product render yet.", "暂无商品效果图。") : t.noDesign}</p>}
      {render && <>
        <div className="render-hero">
          <figure>
            <div className="comparison">
              <img src={imagePath(render.path)} alt={t.after} />
              {photo && <img className="comparison-original" src={imagePath(photo.path)} alt={t.before} aria-hidden={position === 100}
                style={{ clipPath: "inset(0 " + position + "% 0 0)" }} />}
              {photo && position > 0 && position < 100 && <span className="comparison-line" style={{ left: (100 - position) + "%" }} />}
            </div>
            {photo && <label className="comparison-controls"><span>{t.before}</span>
              <input type="range" aria-label={phrase(locale, "Compare before and after", "比较改造前后")}
                value={position} min={0} max={100} onChange={event => setPosition(Number(event.target.value))} />
              <span>{t.after}</span></label>}
            {project.stale.includes(kind === "inspiration" ? "inspiration" : "render") && <p className="warning">{t.outdated}</p>}
          </figure>
          <div className="render-side">
            <h3>{phrase(locale, "Designer review", "设计师评审")}</h3>
            {critique ? <>
              <p className={critique.pass ? "status" : "warning"}>{critique.pass ? t.reviewPassed : t.reviewFailed}</p>
              <dl className="facts score">{[
                [phrase(locale, "Room", "房间结构"), critique.structure],
                [kind === "inspiration" ? t.design : phrase(locale, "Products", "商品还原"), kind === "inspiration" ? critique.designQuality : critique.productFidelity],
                [t.brief, critique.briefFit],
              ].map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value ?? "—"}</dd></div>)}</dl>
              {!!critique.issues.length && <details><summary>{phrase(locale, "Review notes", "评审问题")}</summary><ul>
                {critique.issues.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}
            </> : <p className="muted">{phrase(locale, "Review pending", "等待评审")}</p>}
            <h3>{phrase(locale, "Revise this design", "修改设计")}</h3>
            <div className="chips">{(locale === "zh-CN" ? ["让灯光更暖", "增加织物层次", "换一块地毯"] : ["Warmer lighting", "More layers", "Try another rug"]).map(preset =>
              <button key={preset} disabled={busy} onClick={() => void send(preset)}>{preset}</button>)}</div>
            <form className="inline" onSubmit={(event: FormEvent) => { event.preventDefault(); void send(revision); }}>
              <input aria-label={phrase(locale, "Revision request", "修改要求")} value={revision}
                maxLength={4000} onChange={event => setRevision(event.target.value)} />
              <button disabled={busy || !revision.trim()}>{t.send}</button>
            </form>
          </div>
        </div>
        <h3>{t.versions}</h3>
        <div className="version-strip">{renders.map((item, index) => <button key={item.id} aria-pressed={item.id === render.id}
          onClick={() => { setSelected(item.id); setPosition(100); }}>
          <img src={imagePath(item.path)} alt="" loading="lazy" /><span>{item.revisionNote ? phrase(locale, "Revision", "修订") : kind === "inspiration" ? t.inspire : t.shoppable}
          {" · v" + (index + 1)} {item.id === project.chosenRenderId ? "♥" : ""}</span></button>)}</div>
      </>}
    </section>
    <section className="section"><h2>{phrase(locale, "Design directions", "设计方向")}</h2>
      {!project.directions.length && <p className="empty">{t.noDesign}</p>}
      <div className="directions">{project.directions.map(item => {
        const active = item.id === project.selectedDirectionId;
        return <article key={item.id} className={active ? "selected-direction" : ""}>
          <div className="section-heading"><h3>{item.name}</h3>{active && <span className="status">{t.chosen}</span>}</div>
          <p>{item.summary}</p>
          <div className="palette">{item.palette.map((swatch, index) => <span key={index} title={swatch.name} style={{ backgroundColor: swatch.hex }} />)}</div>
          {item.focalPoint && <p><strong>{phrase(locale, "Focal point", "视觉焦点")}</strong> · {item.focalPoint}</p>}
          <details><summary>{phrase(locale, "Concept details", "方案细节")}</summary>
            {[item.layout, item.rationale, item.lighting, item.walls, item.styling, item.materials?.join(" · ")].filter(Boolean)
              .map((text, index) => <p key={index}>{text}</p>)}
            <ul>{item.pieces?.map((piece, index) => <li key={index}>{piece}</li>)}</ul>
          </details>
          <ul>{item.moves?.map((move, index) => <li key={index}>{move.title} · <small>{move.rationale}</small></li>)}</ul>
          {!!item.evidence?.length && <details><summary>{t.sources}</summary><ul>{item.evidence.map(evidence =>
            <li key={evidence.id}><strong>{evidence.title}</strong> · {evidence.source}<p>{evidence.content}</p></li>)}</ul></details>}
          <div className="section-heading"><small>{item.estimatedCost ? "≈ " + money(item.estimatedCost) : ""}</small>
            {!active && <button className={project.pending?.kind === "choice" ? "primary" : ""} disabled={busy}
              onClick={() => choose(item.id, item.name)}>{phrase(locale, "Use this direction", "使用这个方案")}</button>}</div>
        </article>;
      })}</div>
    </section>
  </>;
}

export function ShoppingPanel({ project, locale, money }: { project: Project; locale: Locale; money: Money }) {
  const t = strings[locale], list = project.shoppingList;
  if (!list) return <section className="section"><h2>{t.shopping}</h2><p className="empty">{project.running ? t.busy : t.noShopping}</p></section>;
  const remaining = list.budget == null ? null : list.budget - list.total;
  return <>
    <section className="section"><h2>{t.budget}</h2>
      {project.stale.includes("shopping") && <p className="warning">{t.outdated}</p>}
      <div className="budget-card">
        <div className="section-heading"><p><strong>{money(list.total)}</strong> {list.budget == null ? t.price : "/ " + money(list.budget)}</p>
          <span className={remaining != null && remaining < 0 ? "warning" : "status"}>{remaining == null ? t.noLimit :
            money(Math.abs(remaining)) + " " + (remaining < 0 ? phrase(locale, "over", "超支") : phrase(locale, "left", "剩余"))}</span></div>
        {list.budget != null && <meter min={0} max={list.budget} value={Math.min(list.total, list.budget)} aria-label={phrase(locale, "Budget used", "预算使用情况")} />}
        <ul className="breakdown">{list.breakdown?.map(row => <li key={row.category}><span>{label(locale, row.category)}</span>
          <progress max={list.total || 1} value={row.amount} aria-label={label(locale, row.category)} /><span>{money(row.amount)}</span></li>)}</ul>
      </div>
      {!!list.warnings.length && <ul className="warning">{list.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
    </section>
    <section className="section"><h2>{list.lines.length} {phrase(locale, "items", "项商品")}</h2>
      <div className="products">{list.lines.map(line => <article key={line.productId}>
        {line.product.image && line.product.image !== "/mock-product.svg"
          ? <img src={line.product.image} alt="" loading="lazy" referrerPolicy="no-referrer" />
          : <span className="product-placeholder" aria-hidden="true" />}
        <div><h3>{line.product.name}</h3><p>{[label(locale, line.product.category ?? ""), line.product.type, line.product.size].filter(Boolean).join(" · ")}</p>
          <p>{line.placement} {line.why}</p><div className="inline">
            {line.impact && <span className="status">{label(locale, line.impact)}</span>}
            {line.product.fit && <span className="status" title={line.product.fit.reason}>{phrase(locale, "Fit", "匹配度")} {line.product.fit.score}/10</span>}
            {line.product.url && <a href={line.product.url} target="_blank" rel="noreferrer" aria-label={line.product.name + " at " + line.product.retailer}>{line.product.retailer} ↗</a>}
          </div></div>
        <strong>{money(line.lineTotal)}{line.qty > 1 && <small className="block">{line.qty} × {money(line.lineTotal / line.qty)}</small>}</strong>
      </article>)}</div>
    </section>
  </>;
}

export function TasksPanel({ project, locale, toggle }: { project: Project; locale: Locale; toggle: (id: string, done: boolean) => Promise<boolean> }) {
  const t = strings[locale];
  const [optimistic, setOptimistic] = useState<Record<string, boolean>>({});
  const done = (task: Project["tasks"][number]) => optimistic[task.id] ?? task.done;
  const completed = project.tasks.filter(done).length;
  async function change(id: string, value: boolean) {
    setOptimistic(previous => ({ ...previous, [id]: value }));
    try { await toggle(id, value); } finally {
      setOptimistic(previous => Object.fromEntries(Object.entries(previous).filter(([key]) => key !== id)));
    }
  }
  return <section className="section"><h2>{t.tasks}</h2>
    {!project.tasks.length ? <p className="empty">{t.noTasks}</p> : <>
      {project.stale.includes("tasks") && <p className="warning">{t.outdated}</p>}
      <p>{completed} / {project.tasks.length} {t.taskProgress}</p>
      <progress max={project.tasks.length} value={completed} aria-label={t.taskProgress} />
      {["prep", "purchase", "setup", "style"].map(phase => {
        const list = project.tasks.filter(task => task.phase === phase);
        return list.length ? <div key={phase} className="task-group"><h3>{label(locale, phase)} · {list.filter(done).length}/{list.length}</h3>
          {list.map(task => {
            const prerequisites = (task.dependsOn ?? []).map(id => project.tasks.find(item => item.id === id)).filter(item => item && !done(item));
            const line = project.shoppingList?.lines.find(item => item.productId === task.productId);
            return <div className="task" key={task.id}>
              <input id={task.id} type="checkbox" checked={done(task)} disabled={task.id in optimistic}
                onChange={event => void change(task.id, event.target.checked)} />
              <div><label htmlFor={task.id} className={done(task) ? "task-done" : ""}>{task.title}</label>
                {task.detail && task.detail !== line?.product.url && <small>{task.detail}</small>}
                {task.minutes != null && <small>{task.minutes} {phrase(locale, "min", "分钟")}</small>}
                {!!prerequisites.length && !done(task) && <small>{phrase(locale, "After", "前置任务")} · {prerequisites.map(item => item?.title).join(", ")}</small>}
                {line?.product.url && <a href={line.product.url} target="_blank" rel="noreferrer">{phrase(locale, "Open product", "查看商品")} ↗</a>}
              </div>
            </div>;
          })}</div> : null;
      })}
    </>}
  </section>;
}

export function groupSteps(events: RunEvent[]) {
  type Step = { seq: number; tool: string; ok: boolean | null; summary: string; durationMs?: number | null; notes: string[] };
  const groups = new Map<string, Step[]>();
  for (const event of events) {
    const steps = groups.get(event.runId) ?? [];
    groups.set(event.runId, steps);
    const open = [...steps].reverse().find(step => step.tool === event.tool && step.ok === null);
    if (event.type === "tool_call" && event.tool) steps.push({ seq: event.seq, tool: event.tool, ok: null, summary: "", notes: [] });
    if (event.type === "tool_result" && event.tool) {
      if (open) Object.assign(open, { ok: event.ok, summary: event.summary, durationMs: event.durationMs });
      else steps.push({ seq: event.seq, tool: event.tool, ok: event.ok, summary: event.summary, notes: [] });
    }
    if ((event.type === "retry" || event.type === "validator") && open) open.notes.push(event.summary);
    if (event.type === "error") steps.push({ seq: event.seq, tool: "error", ok: false, summary: event.summary, notes: [] });
  }
  return groups;
}
