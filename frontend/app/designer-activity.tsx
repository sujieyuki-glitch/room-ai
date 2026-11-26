"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { label, strings, type Locale } from "./locale";
import { groupSteps } from "./panels";
import type { Project, RunEvent } from "./types";

export function DesignerActivity({ project, events, locale, send, busy }: {
  project: Project; events: RunEvent[]; locale: Locale; busy: boolean;
  send: (text: string, approve?: boolean) => Promise<boolean>;
}) {
  const t = strings[locale];
  const zh = locale === "zh-CN";
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const grouped = useMemo(() => groupSteps(events), [events]);
  const last = new Map(project.messages.filter(item => item.role === "assistant" && item.runId).map(item => [item.runId, item.id]));
  const run = project.runs?.at(-1);
  const pending = project.pending;
  const active = run && project.running ? grouped.get(run.id) ?? [] : [];
  useEffect(() => { const element = scroller.current; if (element) element.scrollTop = element.scrollHeight; },
    [project.messages.length, active.length, pending?.id, run?.status]);

  async function submit(value: string, approve?: boolean) {
    if (!value.trim() || sending) return;
    setSending(true);
    try { if (await send(value.trim(), approve)) setText(""); }
    finally { setSending(false); }
  }

  function rows(steps: NonNullable<ReturnType<typeof groupSteps> extends Map<string, infer T> ? T : never>) {
    return <ul className="step-list">{steps.map(step => <li key={step.seq}>
      <strong>{step.ok == null ? "…" : step.ok ? "✓" : "!"} {step.tool === "error" ? zh ? "运行问题" : "Problem" : label(locale, step.tool)}</strong>
      {step.durationMs != null && <small> · {(step.durationMs / 1000).toFixed(1)} s</small>}
      {step.summary && step.summary !== step.tool && <small className="block">{step.summary}</small>}
      {step.notes.map((note, index) => <small key={index} className="block">↻ {note}</small>)}
    </li>)}</ul>;
  }

  return <>
    <div className="messages" ref={scroller} aria-live="polite">
      {project.messages.length === 0 && !project.running && <p className="empty">{zh ? "上传房间照片并填写需求，或直接发消息告诉我你想怎么改造。" : "Upload room photos and fill in a brief, or tell me what you want to change."}</p>}
      {project.messages.map(message => {
        const steps = message.runId && last.get(message.runId) === message.id ? grouped.get(message.runId) : null;
        return <div className={message.role === "user" ? "message-row user" : "message-row"} key={message.id}>
          {steps?.length ? <details className="activity"><summary>{steps.length} {zh ? "步操作" : "steps"}</summary>{rows(steps)}</details> : null}
          <p className={message.role === "user" ? "bubble user" : "bubble"}>{message.text}</p>
        </div>;
      })}
      {project.running && <div className="pending"><strong>{t.busy}</strong>
        {active.length ? rows(active.slice(-8)) : <p>{zh ? "正在读取项目…" : "Reading your project…"}</p>}</div>}
      {pending && !project.running && <div className="pending">
        <strong>{pending.kind === "approval" ? zh ? "需要你的批准" : "Needs your approval" :
          pending.kind === "choice" ? zh ? "请选择" : "Your call" : zh ? "需要确认" : "Quick question"}</strong>
        {pending.kind === "approval" ? [true, false].map(value => <button key={String(value)} disabled={busy || sending}
          onClick={() => void submit(value ? t.approve : t.decline, value)}>{value ? t.approve : t.decline}</button>) :
          pending.options.map(option => <button key={option} disabled={busy || sending}
            onClick={() => void submit(option)}>{option}</button>)}
      </div>}
      {(run?.status === "failed" || run?.status === "stopped") && !project.running && <div className="warning">
        <p>{zh ? "上一轮未完成。" : "The last run did not finish."}</p>
        <button disabled={busy || sending} onClick={() => void submit(zh ? "请从上次停止的位置继续。" : "Please continue where you left off.")}>
          {zh ? "继续执行" : "Continue"}</button></div>}
    </div>
    {!project.running && <form className="inline composer" onSubmit={(event: FormEvent) => { event.preventDefault(); void submit(text); }}>
      <textarea rows={1} value={text} maxLength={pending ? 2000 : 4000} aria-label={t.message}
        placeholder={pending ? zh ? "输入你的回答" : "Type your answer" : t.message}
        onChange={event => setText(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void submit(text); }
        }} />
      <button className="primary" disabled={busy || sending || !text.trim()}>{t.send}</button>
    </form>}
  </>;
}
