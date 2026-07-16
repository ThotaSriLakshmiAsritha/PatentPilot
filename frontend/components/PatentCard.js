'use client';

import { useState } from 'react';
import { Building, Calendar, Scale, ExternalLink, Save } from 'lucide-react';
import { updatePatentReview } from '@/lib/api';

function toPercentValue(score) {
  if (score === null || score === undefined) return 0;
  const value = Number(score);
  if (Number.isNaN(value)) return 0;
  const normalized = value <= 1 ? value * 100 : value;
  return Math.max(0, Math.min(normalized, 100));
}

function formatPercent(score) {
  return `${toPercentValue(score).toFixed(1).replace(/\.0$/, '')}%`;
}

export default function PatentCard({ patent, analysisId, onReviewSaved }) {
  const [expanded, setExpanded] = useState(false);
  const [notes, setNotes] = useState(patent.analyst_notes || '');
  const [savingReview, setSavingReview] = useState(false);
  const [reviewError, setReviewError] = useState('');

  const {
    patent_id,
    title,
    patent_url,
    assignee,
    pub_date,
    abstract,
    abstract_source,
    abstract_summary,
    risk_score,
    patent_score,
    similarity_score,
  } = patent;

  const riskValue = toPercentValue(risk_score ?? patent_score ?? similarity_score);
  const riskDisplay = formatPercent(riskValue);
  const summaryText = abstract_summary || patent.abstract || 'Abstract not available.';

  const handleSaveReview = async () => {
    if (!analysisId || !patent_id) return;
    setSavingReview(true);
    setReviewError('');
    try {
      const updated = await updatePatentReview(analysisId, patent_id, {
        reviewed: true,
        analyst_notes: notes.trim() || null,
      });
      if (onReviewSaved) onReviewSaved(updated);
    } catch (err) {
      setReviewError(err.message || 'Failed to save review notes.');
    } finally {
      setSavingReview(false);
    }
  };

  const formatDate = (value) => {
    if (!value) return null;
    if (value.length === 8) {
      return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
    }
    return value;
  };

  return (
    <div className="glass-card p-5 rounded-3xl flex flex-col gap-4 text-left transition-all duration-300 relative group overflow-hidden">
      <div className="flex flex-col gap-2">
        <div className="flex items-start justify-between gap-3">
          <div className="flex flex-col gap-1 min-w-0">
            {patent_url ? (
              <a
                href={patent_url}
                target="_blank"
                rel="noreferrer"
                className="font-bold text-sm text-text-charcoal dark:text-text-offwhite hover:text-primary-green-light dark:hover:text-primary-green-dark transition-colors duration-250 cursor-pointer font-heading leading-tight break-words"
              >
                {title || 'Title not available'}
              </a>
            ) : (
              <h3 className="font-bold text-sm text-text-charcoal dark:text-text-offwhite font-heading leading-tight break-words">
                {title || 'Title not available'}
              </h3>
            )}
            <div className="flex items-center gap-2 text-[10px] font-mono text-primary-green-light dark:text-primary-green-dark break-all">
              {patent_id || 'Unknown ID'}
              {patent_url && <ExternalLink className="w-3 h-3 opacity-60 shrink-0" />}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[10px] text-sage-gray-light dark:text-sage-gray-dark border-t border-b border-sage-gray-light/10 dark:border-sage-gray-dark/10 py-2.5">
          {pub_date && (
            <span className="flex items-center gap-1.5 font-medium">
              <Calendar className="w-3.5 h-3.5" />
              {formatDate(pub_date)}
            </span>
          )}
          {assignee && (
            <span className="flex items-center gap-1.5 font-medium break-words">
              <Building className="w-3.5 h-3.5 shrink-0" />
              {assignee}
            </span>
          )}
          <span className="flex items-center gap-1.5 font-medium">
            <Scale className="w-3.5 h-3.5" />
            {patent_id || 'Unknown ID'}
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-2 py-1">
        <div className="flex items-center justify-between text-xs font-bold">
          <span className="text-sage-gray-light dark:text-sage-gray-dark">RDR Risk Score</span>
          <span className="text-text-charcoal dark:text-text-offwhite font-mono">{riskDisplay}</span>
        </div>
        <div className="w-full h-1.5 bg-slate-500/10 dark:bg-slate-500/20 rounded-full overflow-hidden">
          <div
            className="h-full bg-gradient-to-r from-primary-green-light to-glow-green dark:from-primary-green-dark dark:to-glow-green rounded-full shadow-[0_0_8px_rgba(0,237,100,0.3)] transition-all duration-300"
            style={{ width: `${riskValue}%` }}
          />
        </div>
      </div>

      <div className="bg-slate-500/5 dark:bg-slate-500/5 p-4 rounded-2xl flex flex-col gap-2 text-xs leading-relaxed">
        <span className="text-[10px] font-bold uppercase tracking-wider text-sage-gray-light dark:text-sage-gray-dark">
          Abstract Summary
        </span>
        <p className="text-text-charcoal dark:text-text-offwhite font-medium">
          {summaryText}
        </p>
      </div>

      <div className="flex flex-col gap-2 text-left">
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          className="self-start text-xs font-semibold text-primary-green-light dark:text-primary-green-dark hover:underline cursor-pointer py-1"
        >
          {expanded ? '▲ Show less' : '▼ Show more'}
        </button>

        {expanded && (
          <div className="flex flex-col gap-2 text-xs text-sage-gray-light dark:text-sage-gray-dark bg-slate-500/5 dark:bg-slate-500/5 p-4 rounded-2xl border border-sage-gray-light/10 dark:border-sage-gray-dark/10">
            <h4 className="font-bold text-text-charcoal dark:text-text-offwhite font-heading text-xs uppercase tracking-wider">
              Full Abstract
            </h4>
            {abstract_source && (
              <span className="text-[10px] font-bold uppercase tracking-wider text-sage-gray-light dark:text-sage-gray-dark">
                Source: {abstract_source}
              </span>
            )}
            <p className="leading-relaxed text-text-charcoal dark:text-text-offwhite">
              {abstract || 'Abstract not available.'}
            </p>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-2 text-left">
        <h4 className="font-bold text-text-charcoal dark:text-text-offwhite font-heading text-xs uppercase tracking-wider">
          Analyst Notes
        </h4>
        <textarea
          className="w-full text-xs p-3 rounded-xl border border-sage-gray-light/15 dark:border-sage-gray-dark/15 bg-slate-500/5 text-text-charcoal dark:text-text-offwhite outline-none"
          rows={4}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Add analyst notes..."
        />
        {reviewError && (
          <p className="text-[10px] font-semibold text-rose-500">{reviewError}</p>
        )}
        <button
          type="button"
          className="btn-ghost self-start text-xs px-3 py-1.5 flex items-center gap-1.5"
          onClick={handleSaveReview}
          disabled={savingReview || !analysisId}
        >
          <Save className="w-3.5 h-3.5" />
          {savingReview ? 'Saving...' : 'Save Review'}
        </button>
      </div>
    </div>
  );
}
