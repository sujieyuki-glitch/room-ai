"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { label, strings, type Locale } from "./locale";
import type { Brief, Project, ProjectSummary, RunEvent } from "./types";
import { DesignPanel, Progress, RoomFacts, ShoppingPanel, TasksPanel, type Tab } from "./panels";
import { DesignerActivity } from "./designer-activity";
import { BriefPanel } from "./brief";

type Copy = (typeof strings)[Locale];
const tabs: Tab[] = ["workspace", "design", "shopping", "tasks"];
const file = (path: string) => "/api/files/" + path;
const blank: Brief = { roomType: null, functions: [], description: "", style: [], colors: [], avoid: [],
  keep: [], mustHave: [], budget: null, intensity: "redesign", rental: true };

export function Studio({ id }: { id?: string }) {
  const [locale, setLocale] = useState<Locale>("en");
  const localeRef = useRef<Locale>("en");
  const [project, setProject] = useState<Project | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [tab, setTab] = useState<Tab>("workspace");
  const [drawer, setDrawer] = useState(false);
  const [narrow, setNarrow] = useState(false);
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const media = matchMedia("(max-width: 820px)");
    const resize = () => setNarrow(media.matches);
    resize();
    media.addEventListener("change", resize);
    const saved = localStorage.getItem("room-ai-theme") === "dark";
    setDark(saved);
    document.documentElement.dataset.theme = saved ? "dark" : "light";
    return () => media.removeEventListener("change", resize);
  }, []);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const router = useRouter();
  const t = strings[locale];
  const money = (value: number) => new Intl.NumberFormat(locale, { style: "currency", currency: "CNY" }).format(value);

  useEffect(() => {
    const saved = localStorage.getItem("room-ai-locale");
    const selected = saved === "en" || saved === "zh-CN" ? saved : navigator.language.startsWith("zh") ? "zh-CN" : "en";
    localeRef.current = selected;
    setLocale(selected);
    document.documentElement.lang = selected;
  }, []);

  function switchLocale() {
    const selected = locale === "en" ? "zh-CN" : "en";
    localStorage.setItem("room-ai-locale", selected);
    document.documentElement.lang = selected;
    localeRef.current = selected;
    setLocale(selected);
  }

  const request = useCallback(async <T,>(url: string, method = "GET", data?: object): Promise<T> => {
    const locale = localeRef.current;
    const headers: Record<string, string> = { "x-room-ai-locale": locale };
    const form = data instanceof FormData;
    if (data && !form) headers["Content-Type"] = "application/json";
    const res = await fetch(url, { method, headers, body: data ? form ? data : JSON.stringify(data) : undefined });
    if (!res.ok) {
      const reason = await res.json().catch(() => ({}));
      throw new Error(locale === "zh-CN" && res.status === 404 ? "找不到项目或内容。" : reason.error ?? strings[locale].error);
    }
    return res.status === 204 ? undefined as T : await res.json();
  }, []);

  const endpoint = id ? "/api/projects/" + id : "/api/projects";
  const refresh = useCallback(async () => {
    try {
      if (id) setProject(await request<Project>(endpoint));
      else setProjects(await request<ProjectSummary[]>(endpoint));
      setError("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoaded(true);
    }
  }, [id, endpoint, request]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!id) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const source = new EventSource(endpoint + "/events");
    source.onmessage = ({ data }) => {
      const event = JSON.parse(data) as RunEvent;
      setEvents(previous => previous.some(item => item.seq === event.seq) ? previous : [...previous, event].slice(-250));
      clearTimeout(timer);
      if (event.type === "run_finished" || event.type === "question") void refresh();
      else timer = setTimeout(() => void refresh(), 200);
    };
    return () => { clearTimeout(timer); source.close(); };
  }, [id, endpoint, refresh]);
  useEffect(() => {
    if (!project?.running) return;
    const timer = setInterval(() => void refresh(), 2000);
    return () => clearInterval(timer);
  }, [project?.running, refresh]);
  useEffect(() => {
    if (!drawer) return;
    const handler = (event: KeyboardEvent) => { if (event.key === "Escape") setDrawer(false); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [drawer]);

  async function action(work: () => Promise<void>) {
    setError("");
    setSubmitting(true);
    try { await work(); return true; }
    catch (err) { setError((err as Error).message); return false; }
    finally { setSubmitting(false); }
  }
  async function update(data: object, suffix = "", method = "PATCH") {
    setProject(await request<Project>(endpoint + suffix, method, data));
  }
  async function send(text: string, suffix = "/messages", data: object = { text }) {
    await request(endpoint + suffix, "POST", data);
    await refresh();
  }
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name")?.toString().trim() || t.defaultName;
    await action(async () => {
      const created = await request<{ id: string }>(endpoint, "POST", { name });
      router.push("/projects/" + created.id);
    });
  }
  function deleteProject(target: { id: string; name: string }) {
    if (submitting || !window.confirm(`“${target.name}”\n\n${t.deleteConfirm}`)) return;
    void action(async () => {
      await request("/api/projects/" + target.id, "DELETE");
      if (id) router.push("/");
      else setProjects(current => current.filter(item => item.id !== target.id));
    });
  }
  function upload(photos: FileList | File[] | null, kind: string) {
    if (!photos?.length) return;
    const body = new FormData();
    Array.from(photos).forEach(photo => body.append("photos", photo));
    body.append("kind", kind);
    void action(() => update(body, "/photos", "POST"));
  }
  function saveBrief(brief: Brief, start: boolean) {
    return action(async () => {
      await update({ brief });
      if (start) {
        setDrawer(true);
        await send(locale === "zh-CN" ? "请根据需求开始设计。" : "Please start designing from the brief.");
      }
    });
  }
  function respond(text: string, approve?: boolean) {
    return action(() => project?.pending
      ? send(text, "/answer", { questionId: project.pending.id, answer: text, approve })
      : send(text));
  }

  return <div className={id ? "workspace-frame" : undefined}>
    <header className="masthead">
      <Link href="/" className="brand"><span className="mark" aria-hidden="true">R</span>{t.studio}</Link>
      <div className="top-actions">
        {project && <span aria-live="polite" className="status">{project.running ? t.busy : project.pending ? t.awaiting : project.goal.met ? t.ready : ""}</span>}
        <button aria-label={locale === "zh-CN" ? "切换主题" : "Toggle theme"} aria-pressed={dark}
          onClick={() => { setDark(!dark); const theme = dark ? "light" : "dark";
            document.documentElement.dataset.theme = theme; localStorage.setItem("room-ai-theme", theme); }}>{dark ? "☀" : "◐"}</button>
        <button onClick={switchLocale} aria-label={locale === "en" ? "Switch to Chinese" : "切换到英文"}>{locale === "en" ? "简体中文" : "English"}</button>
      </div>
    </header>
    {error && <div className="error section-heading"><p role="alert" className="error-message">{error}</p>
      <button onClick={() => void refresh()}>{locale === "zh-CN" ? "重试" : "Retry"}</button></div>}
    {!loaded && <p className="shell" aria-busy="true">{t.loading}</p>}
    {id && loaded && !project && <p className="shell"><Link href="/">← {t.projects}</Link></p>}
    {!id && loaded && <main className="shell">
      <section className="home-intro"><div>
        <h1>{locale === "zh-CN" ? "把你的房间，改成能照着实现的设计" : "Your room, redesigned around pieces you can buy"}</h1>
        <p>{locale === "zh-CN" ? "从房间照片出发，探索设计方向，核对预算，按清单完成改造。" :
          "Start with photos, explore design directions, check your budget and work through a practical makeover plan."}</p>
      </div><ul><li>{locale === "zh-CN" ? "分析原有空间与保留物品" : "Understand the space and what stays"}</li>
        <li>{locale === "zh-CN" ? "比较改造前后的效果" : "Compare the original room and the redesign"}</li>
        <li>{locale === "zh-CN" ? "根据商品清单和任务实施改造" : "Shop the list and follow the plan"}</li></ul></section>
      <div className="page-title">
        <h2>{t.projects}</h2>
        <form onSubmit={create} className="inline">
          <input name="name" aria-label={t.name} placeholder={t.defaultName} maxLength={80} />
          <button className="primary" disabled={submitting}>{t.create}</button>
        </form>
      </div>
      {!projects.length && <p className="empty">{t.empty}</p>}
      <div className="project-grid">{projects.map(item => <article className="project-tile" key={item.id}>
      <Link className="tile" href={"/projects/" + item.id}>
        {item.cover ? <img src={file(item.cover)} alt="" /> : <div className="tile-placeholder" aria-hidden="true">▧</div>}
        <div><h2>{item.name}</h2><p>{label(locale, item.phase)}</p>
          {item.total != null && <p>{money(item.total)}{item.budget == null ? "" : " / " + money(item.budget)}</p>}
          {!!item.tasks?.total && <small>{item.tasks.done} / {item.tasks.total} {t.taskProgress}</small>}
          {item.updatedAt && <small className="block">{new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(item.updatedAt))}</small>}
        </div>
      </Link>
      <button type="button" className="tile-delete" disabled={submitting}
        aria-label={t.delete + " " + item.name} title={t.delete}
        onClick={() => deleteProject(item)}>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3" />
        </svg>
      </button>
      </article>)}</div>
    </main>}
    {project && <main className="shell studio-shell">
      <div className="page-title">
        <h1>{project.name}</h1>
        <div className="inline">
          <button onClick={() => {
            const name = window.prompt(t.rename, project.name)?.trim();
            if (name) void action(() => update({ name }));
          }}>{t.rename}</button>
          <button disabled={project.running || submitting} onClick={() => deleteProject(project)}>{t.delete}</button>
          <button className="primary drawer-toggle" onClick={() => setDrawer(true)}>{t.designer}</button>
        </div>
      </div>
      <div className="studio-grid">
        <div className="studio-content">
          <nav role="tablist" aria-label={t.studio}>{tabs.map(value => <button key={value} role="tab" aria-selected={value === tab}
            onClick={() => setTab(value)}>{t[value]}</button>)}</nav>
          <div className="panel" role="tabpanel">
            {tab === "workspace" && <>
              {(["room", "progress"] as const).map(kind => <Section key={kind} title={kind === "room" ? t.photos : t.progressPhotos}>
                <div className="photo-grid">
                  {project.photos.filter(photo => photo.kind === kind).map(photo => <figure key={photo.id}>
                    <img src={file(photo.path)} alt={kind === "room" ? t.photos : t.progressPhotos} />
                    <button onClick={() => void action(() => update({}, "/photos/" + photo.id, "DELETE"))}>{t.remove}</button>
                  </figure>)}
                  <label className="upload" onDragOver={event => event.preventDefault()}
                    onDrop={event => { event.preventDefault(); upload(event.dataTransfer.files, kind); }}>{t.upload}<input type="file" multiple accept="image/*"
                    aria-label={kind === "room" ? t.photos : t.progressPhotos}
                    onChange={event => { upload(event.currentTarget.files, kind); event.currentTarget.value = ""; }} /></label>
                </div>
              </Section>)}
              {project.room && <Section title={t.profile}>
                <p>{project.room.summary}</p>
                <RoomFacts room={project.room} locale={locale} />
                <div className="inline profile-actions">
                  {project.room.confirmed && <span className="status">{locale === "zh-CN" ? "已确认" : "Confirmed"}</span>}
                  <button disabled={project.running || submitting} onClick={() => void action(() => send(locale === "zh-CN" ?
                    "请根据照片重新检查房间分析。" : "Please re-check the room analysis against my photos."))}>
                    {locale === "zh-CN" ? "重新分析" : "Re-check"}</button>
                </div>
                <RoomDetails key={JSON.stringify(project.room)} room={project.room} t={t} locale={locale}
                  save={room => action(() => update({ room }))} />
              </Section>}
              <BriefPanel key={JSON.stringify(project.brief)} brief={project.brief} seed={blank}
                locale={locale} money={money} busy={submitting || project.running}
                startAllowed={project.photos.some(photo => photo.kind === "room")} save={saveBrief} />
              <Progress project={project} locale={locale} go={setTab} />
            </>}
            {tab === "design" && <DesignPanel project={project} locale={locale} money={money}
              busy={submitting || project.running}
              cover={chosenRenderId => void action(() => update({ chosenRenderId }))}
              revise={text => action(() => send(text))}
              choose={(directionId, name) => void (project.pending?.kind === "choice" ? respond(name) :
                action(() => send(locale === "zh-CN" ? '请选择设计方案「' + name + '」（' + directionId + '）。' :
                  'Please use the design direction "' + name + '" (' + directionId + ').')))} />}
            {tab === "shopping" && <ShoppingPanel project={project} locale={locale} money={money} />}
            {tab === "tasks" && <TasksPanel project={project} locale={locale} toggle={(taskId, done) =>
              action(() => update({ done }, "/tasks/" + taskId))} />}
          </div>
        </div>
        {drawer && narrow && <button className="drawer-scrim" aria-label={t.dismiss} onClick={() => setDrawer(false)} />}
        <aside className={drawer ? "designer open" : "designer"} aria-label={t.designer}
          role={narrow && drawer ? "dialog" : undefined} aria-modal={narrow && drawer ? true : undefined}>
          <div className="designer-top"><h2>{t.designer}</h2>
            <button className="drawer-toggle" onClick={() => setDrawer(false)}>{t.dismiss}</button></div>
          <div className="inline designer-actions">
            <label className="mode"><input type="checkbox" role="switch" checked={project.autopilot}
              onChange={event => {
                const autopilot = event.target.checked;
                void action(async () => {
                  await update({ autopilot });
                  if (autopilot && project.pending && !project.running)
                    await send(locale === "zh-CN" ? "请在自动模式下继续。" : "Continue on autopilot.");
                });
              }} />{t.autopilot}</label>
            {project.running && <button onClick={() => void action(async () => { await request(endpoint + "/stop", "POST"); await refresh(); })}>{t.stop}</button>}
          </div>
          <DesignerActivity project={project} events={events} locale={locale} send={respond} busy={submitting} />
        </aside>
      </div>
    </main>}
  </div>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="section"><h2>{title}</h2>{children}</section>;
}

function RoomDetails({ room, t, locale, save }: {
  room: NonNullable<Project["room"]>; t: Copy; locale: Locale; save: (room: object) => Promise<boolean>;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    void save({ confirmed: true, bedSize: values.get("bedSize"),
      answers: room.questions.map(question => ({ questionId: question.id, answer: String(values.get(question.id) || "") })) });
  }
  return <form className="brief" onSubmit={submit}>
    <label>{t.bed}<select name="bedSize" defaultValue={room.bedSize}>
      {["unknown", "twin", "full", "queen", "king"].map(value => <option key={value} value={value}>{label(locale, value)}</option>)}
    </select></label>
    {room.questions.map(question => <label key={question.id}>{question.question}<input name={question.id} defaultValue={question.answer ?? ""} maxLength={300} /></label>)}
    <button className="wide">{t.confirm}</button>
  </form>;
}
