import React, {
  cloneElement, isValidElement, useEffect, useId, useLayoutEffect, useRef, useState,
} from 'react';
import { createPortal } from 'react-dom';
import { CircleHelp, X } from 'lucide-react';
import { HeroButton } from '../tpms/common/dashboardKit';
import { ProcessGuide } from '../hrms/common/ProcessGuide';
import { LABEL } from './tpscKit';
import {
  GLOSSARY, GUIDES, HELP, TIPS, WORKED_EXAMPLE, faqFor,
} from './tpscHelpText.js';

/* ─────────────────────────────────────────────────────────────
   TPSC ▸ in-app help components. All words live in tpscHelpText.js.

   <InfoTip id>        the ⓘ next to a field. Opens on mouse hover, keyboard focus or tap;
                       a click pins it open until a click elsewhere, Esc or scrolling. Drawn
                       in a portal so tables with overflow and modals never clip it.
   <Field label tip>   label + ⓘ + one control, with the label tied to the control by id.
                       (A button inside a <label> would steal the label from the input.)
   <PageGuide page>    the page's "How this works" steps (HRMS ProcessGuide, same look).
   <HelpLauncher page> the Help button for the page header and the side panel it opens.
   ───────────────────────────────────────────────────────────── */

const EDGE = 8;        // keep this far from the window edge
const GAP = 6;         // between the ⓘ and its tip
const HOVER_CLOSE_MS = 120;
const Z_TIP = 1100;    // above Modal (1000) and the help panel
const Z_PANEL = 1050;

export const InfoTip = ({ id, label }) => {
  const tip = TIPS[id];
  const btnRef = useRef(null);
  const boxRef = useRef(null);
  const timer = useRef(null);
  const [mode, setMode] = useState(null); // null | 'peek' (hover/focus) | 'pinned' (clicked)
  const tipId = useId();
  const open = mode !== null;

  // Place the tip under the ⓘ, or above it when there is no room below; never off-screen.
  // Written straight to the element, so it is placed before the first paint.
  useLayoutEffect(() => {
    const btn = btnRef.current;
    const box = boxRef.current;
    if (!open || !btn || !box) return;
    const r = btn.getBoundingClientRect();
    const vw = document.documentElement.clientWidth;
    const vh = window.innerHeight;
    const w = box.offsetWidth;
    const h = box.offsetHeight;
    const below = r.bottom + GAP;
    const top = below + h <= vh - EDGE ? below : Math.max(EDGE, r.top - GAP - h);
    const left = Math.min(Math.max(EDGE, r.left + r.width / 2 - w / 2), vw - w - EDGE);
    box.style.top = `${top}px`;
    box.style.left = `${left}px`;
    box.style.visibility = 'visible';
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const close = () => setMode(null);
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    const onDown = (e) => {
      if (btnRef.current?.contains(e.target) || boxRef.current?.contains(e.target)) return;
      close();
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onDown, true);
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onDown, true);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [open]);

  useEffect(() => () => clearTimeout(timer.current), []);

  if (!tip) return null;

  const peek = () => { clearTimeout(timer.current); setMode((m) => m || 'peek'); };
  const leave = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setMode((m) => (m === 'peek' ? null : m)), HOVER_CLOSE_MS);
  };

  return (
    <>
      <button ref={btnRef} type="button"
        aria-label={`What is ${label || 'this'}?`}
        aria-expanded={open}
        aria-describedby={open ? tipId : undefined}
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setMode((m) => (m === 'pinned' ? null : 'pinned')); }}
        onPointerEnter={(e) => { if (e.pointerType === 'mouse') peek(); }}
        onPointerLeave={(e) => { if (e.pointerType === 'mouse') leave(); }}
        onFocus={peek}
        onBlur={() => setMode((m) => (m === 'pinned' ? m : null))}
        className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:text-[var(--accent-indigo)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent-indigo)]">
        <CircleHelp size={13} aria-hidden="true" />
      </button>
      {open && createPortal(
        <div ref={boxRef} id={tipId} role="tooltip"
          onPointerEnter={(e) => { if (e.pointerType === 'mouse') clearTimeout(timer.current); }}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') leave(); }}
          style={{ position: 'fixed', top: 0, left: 0, visibility: 'hidden', zIndex: Z_TIP, width: 'min(18rem, calc(100vw - 16px))' }}
          className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 py-2.5 text-left text-[12px] font-normal normal-case leading-snug tracking-normal whitespace-normal text-[var(--text-main)] shadow-lg">
          <p>{tip.text}</p>
          {tip.example && (
            <p className="mt-1.5 text-[var(--text-muted)]">
              <span className="font-bold text-[var(--text-main)]">Example: </span>{tip.example}
            </p>
          )}
        </div>,
        document.body,
      )}
    </>
  );
};

/** A field label with its ⓘ. Pass htmlFor to tie it to a control; without it, plain text. */
export const FieldLabel = ({ label, tip, htmlFor, className = '' }) => (
  <div className={`flex items-center gap-1 ${className}`}>
    {htmlFor
      ? <label htmlFor={htmlFor} className={LABEL}>{label}</label>
      : <span className={LABEL}>{label}</span>}
    {tip && <InfoTip id={tip} label={label} />}
  </div>
);

/** Label + ⓘ + one control (input or select). The control gets an id unless it has one. */
export const Field = ({ label, tip, className = '', children }) => {
  const autoId = useId();
  const id = (isValidElement(children) && children.props.id) || autoId;
  return (
    <div className={`space-y-1 ${className}`}>
      <FieldLabel label={label} tip={tip} htmlFor={id} />
      {isValidElement(children) ? cloneElement(children, { id }) : children}
    </div>
  );
};

/** The page's "How this works" steps. `current` highlights a step (steps.length = all done). */
export const PageGuide = ({ page, current = null }) => (
  <ProcessGuide guide={GUIDES[page]} current={current} />
);

// ── Help panel ──────────────────────────────────────────────────────────────────────────

const H = ({ children }) => (
  <h3 className="text-[12px] font-black uppercase tracking-wide text-[var(--text-muted)]">{children}</h3>
);

const Section = ({ page, section }) => {
  switch (section.kind) {
    case 'text':
      return (
        <section className="space-y-1.5">
          <H>{section.heading}</H>
          {section.paras.map((p) => <p key={p}>{p}</p>)}
        </section>
      );
    case 'list':
      return (
        <section className="space-y-1.5">
          <H>{section.heading}</H>
          <ul className="list-disc space-y-1 pl-4">{section.items.map((i) => <li key={i}>{i}</li>)}</ul>
        </section>
      );
    case 'steps':
      return (
        <section className="space-y-1.5">
          <H>{section.heading}</H>
          <ol className="list-decimal space-y-1 pl-4">
            {GUIDES[page].steps.map((s) => <li key={s.title}><b>{s.title}.</b> {s.text}</li>)}
          </ol>
        </section>
      );
    case 'example':
      return (
        <section className="space-y-2">
          <H>{WORKED_EXAMPLE.heading}</H>
          <p className="text-[var(--text-muted)]">{WORKED_EXAMPLE.intro}</p>
          <div className="overflow-hidden rounded-lg border border-[var(--border)]">
            {WORKED_EXAMPLE.rows.map((r, i) => (
              <div key={r.label}
                className={`flex items-start gap-3 px-3 py-2 ${i ? 'border-t border-[var(--border)]' : ''} ${i === WORKED_EXAMPLE.rows.length - 1 ? 'bg-[var(--accent-yellow-bg)]' : ''}`}>
                <div className="min-w-0 flex-1">
                  <p className="font-bold">{r.label}</p>
                  <p className="text-[11.5px] text-[var(--text-muted)]">{r.calc}</p>
                </div>
                <span className="text-[14px] font-black tabular-nums">{r.result}</span>
              </div>
            ))}
          </div>
          <p className="text-[11.5px] text-[var(--text-muted)]">{WORKED_EXAMPLE.note}</p>
        </section>
      );
    case 'faq':
      return (
        <section className="space-y-1.5">
          <H>{section.heading}</H>
          <div className="space-y-1.5">
            {faqFor(page).map((f) => (
              <details key={f.q} className="group rounded-lg border border-[var(--border)] px-3 py-2">
                <summary className="cursor-pointer font-bold marker:text-[var(--text-muted)]">{f.q}</summary>
                <p className="mt-1.5 text-[var(--text-main)]">{f.a}</p>
              </details>
            ))}
          </div>
        </section>
      );
    case 'glossary':
      return (
        <section className="space-y-1.5">
          <H>{section.heading}</H>
          <dl className="space-y-1.5">
            {GLOSSARY.map(([term, meaning]) => (
              <div key={term}><dt className="inline font-bold">{term}: </dt><dd className="inline">{meaning}</dd></div>
            ))}
          </dl>
        </section>
      );
    default:
      return null;
  }
};

const FOCUSABLE = 'a[href], button:not([disabled]), summary, input, select, textarea, [tabindex]:not([tabindex="-1"])';

const HelpPanel = ({ page, onClose }) => {
  const help = HELP[page];
  const panelRef = useRef(null);
  const closeRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const titleId = useId();

  useEffect(() => { onCloseRef.current = onClose; });

  // Focus moves into the panel and stays there (Tab wraps); Esc closes; focus returns to the
  // Help button afterwards; the page behind does not scroll.
  useEffect(() => {
    const back = document.activeElement;
    closeRef.current?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') { onCloseRef.current(); return; }
      if (e.key !== 'Tab' || !panelRef.current) return;
      const items = [...panelRef.current.querySelectorAll(FOCUSABLE)];
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = overflow;
      if (back && typeof back.focus === 'function') back.focus();
    };
  }, []);

  if (!help) return null;

  return createPortal(
    <div className="fixed inset-0" style={{ zIndex: Z_PANEL }}>
      <div className="absolute inset-0 bg-black/30" aria-hidden="true" onClick={onClose} />
      <aside ref={panelRef} role="dialog" aria-modal="true" aria-labelledby={titleId}
        className="absolute right-0 top-0 flex h-full w-full max-w-md flex-col border-l border-[var(--border)] bg-[var(--bg-card)] shadow-2xl">
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-4">
          <h2 id={titleId} className="text-[15px] font-black text-[var(--text-main)]">{help.title}</h2>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Close help"
            className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--input-bg)] hover:text-[var(--text-main)]">
            <X size={16} />
          </button>
        </div>
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4 text-[12.5px] leading-relaxed text-[var(--text-main)]">
          {help.sections.map((s) => <Section key={`${s.kind}-${s.heading || ''}`} page={page} section={s} />)}
        </div>
      </aside>
    </div>,
    document.body,
  );
};

/** The page header's Help button and the panel it opens. */
export const HelpLauncher = ({ page }) => {
  const [open, setOpen] = useState(false);
  return (
    <>
      <HeroButton icon={CircleHelp} onClick={() => setOpen(true)}>Help</HeroButton>
      {open && <HelpPanel page={page} onClose={() => setOpen(false)} />}
    </>
  );
};
