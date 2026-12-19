import React from 'react';
import { ArrowRight, Search, X } from 'lucide-react';
import { Section } from '../../features/tpms/common/dashboardKit';
import { Pill } from './NtUi';
import { MODULE_ICON, inputCls } from './ntConfig';

/* ─────────────────────────────────────────────────────────────
   Notification Templates ▸ search — the box and the results list.

   The matching itself (matchesQuery / searchTriggers) lives in ntConfig.js with the other pure
   helpers. It runs in the browser over data the page has already loaded, so search adds no
   request and cannot change anything — it only finds and opens.
   ───────────────────────────────────────────────────────────── */

/** The search box. `onChange('')` clears; Escape clears too. */
export const SearchBox = ({ value, onChange, placeholder, className = '' }) => (
  <div className={`relative ${className}`}>
    <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)] pointer-events-none" />
    <input type="search" value={value} placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      onKeyDown={(e) => { if (e.key === 'Escape') onChange(''); }}
      aria-label={placeholder}
      className={`${inputCls} pl-9 pr-9`} />
    {value && (
      <button type="button" onClick={() => onChange('')} aria-label="Clear search"
        className="absolute right-2 top-1/2 -translate-y-1/2 w-6 h-6 rounded-md flex items-center justify-center text-[var(--text-muted)] hover:bg-[var(--input-bg)]">
        <X size={13} />
      </button>
    )}
  </div>
);

/** The results list. `stateFor` is only used for modules managed on this page (not external). */
export const SearchResults = ({ results, query, channel, stateFor, subjectFor, onOpen, onClear }) => (
  <Section icon={Search}
    title={`Search results for “${query.trim()}”`}
    subtitle={results.length
      ? `${results.length} ${channel === 'whatsapp' ? 'WhatsApp message' : 'email'}${results.length === 1 ? '' : 's'} found`
      : 'Nothing found'}
    action={(
      <button type="button" onClick={onClear}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border)] text-[12px] font-bold text-[var(--text-main)] hover:bg-[var(--input-bg)] transition-colors">
        <X size={13} /> Clear search
      </button>
    )}>
    {results.length === 0 ? (
      <div className="px-5 py-12 text-center space-y-1">
        <p className="text-[13px] font-bold">No {channel === 'whatsapp' ? 'WhatsApp message' : 'email'} matches “{query.trim()}”.</p>
        <p className="text-[12px] text-[var(--text-muted)]">
          Try another word — the event name (e.g. “escalation”), what triggers it (e.g. “overdue”), the module, or part of the subject.
        </p>
      </div>
    ) : results.map(({ module, trigger }) => {
      const Icon = MODULE_ICON[module.key];
      const state = !module.external && stateFor ? stateFor(module, trigger, channel) : null;
      const subject = subjectFor?.(module, trigger);
      return (
        <button key={`${module.key}-${trigger.slug}`} type="button" onClick={() => onOpen(module, trigger)}
          className="w-full text-left flex items-center gap-3 px-5 py-3.5 border-t border-[var(--border)] hover:bg-[var(--table-hover)] transition-colors group">
          <span className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 bg-[var(--accent-indigo-bg)] text-[var(--accent-indigo)]">
            {Icon ? <Icon size={15} /> : <Search size={15} />}
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2">
              <span className="text-[13.5px] font-extrabold">{trigger.label}</span>
              <Pill label={module.label} tone="indigo" />
              {trigger.group && <Pill label={trigger.group} tone="muted" />}
              {state && <Pill label={state.label} tone={state.tone} title={state.hint} />}
            </span>
            <span className="block text-[12px] text-[var(--text-muted)] mt-1 leading-relaxed">
              <span className="font-bold text-[var(--text-main)]">Sends when: </span>{trigger.description}
            </span>
            {subject && (
              <span className="block text-[11.5px] text-[var(--text-muted)] mt-0.5 truncate font-mono" title={subject}>
                {channel === 'whatsapp' ? 'Meta template' : 'Subject'}: {subject}
              </span>
            )}
          </span>
          <ArrowRight size={15} className="shrink-0 text-[var(--text-muted)] group-hover:text-[var(--accent-indigo)] transition-colors" />
        </button>
      );
    })}
  </Section>
);
