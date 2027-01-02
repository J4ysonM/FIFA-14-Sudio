import { useCallback, useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { ATTRIBUTE_GROUPS, POSITION_FULL_OPTIONS } from '../lib/fifa';
import { useReportUnsaved } from '../lib/unsavedChanges';
import { api, ApiError } from '../services/api';

interface PlayerDrawerProps {
  projectId: string;
  playerId: number;
  playerName: string;
  onClose: () => void;
  onSaved: (message: string) => void;
}

export function PlayerDrawer({
  projectId,
  playerId,
  playerName,
  onClose,
  onSaved,
}: PlayerDrawerProps) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [original, setOriginal] = useState<Record<string, number>>({});
  const [draft, setDraft] = useState<Record<string, number>>({});

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getPlayer(projectId, playerId)
      .then((data) => {
        if (!active) return;
        const numeric: Record<string, number> = {};
        for (const [k, v] of Object.entries(data)) {
          if (typeof v === 'number') numeric[k] = v;
        }
        setOriginal(numeric);
        setDraft(numeric);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Erro ao carregar jogador.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, playerId]);

  const setField = (key: string, value: string) => {
    const parsed = Number.parseInt(value, 10);
    setDraft((prev) => ({ ...prev, [key]: Number.isNaN(parsed) ? 0 : parsed }));
  };

  const handleSave = useCallback(async () => {
    const patch: Record<string, number> = {};
    for (const [k, v] of Object.entries(draft)) {
      if (k === 'playerid' || k === 'is_custom' || k === 'is_modified') continue;
      if (original[k] !== v) patch[k] = v;
    }

    if (Object.keys(patch).length === 0) {
      onClose();
      return;
    }

    setSaving(true);
    setError(null);
    try {
      await api.updatePlayer(projectId, playerId, patch);
      onSaved(`Jogador ${playerName} atualizado com sucesso.`);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao salvar alterações.');
    } finally {
      setSaving(false);
    }
  }, [draft, original, playerId, playerName, projectId, onClose, onSaved]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (!loading && !saving) {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [loading, saving, handleSave]);

  const changedCount = Object.entries(draft).filter(
    ([k, v]) => k !== 'playerid' && k !== 'is_custom' && k !== 'is_modified' && original[k] !== v,
  ).length;

  useReportUnsaved('player-drawer', !loading && changedCount > 0);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/25"
      role="dialog"
      aria-modal="true"
      aria-label={`Editar ${playerName}`}
    >
      <div className="flex h-full w-full max-w-xl flex-col border-l border-[#7a8694] bg-[#f0f0f0] text-[#1a1a1a] shadow-xl">
        <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-4 py-2.5">
          <div className="min-w-0">
            <h2 className="truncate text-[14px] font-semibold text-[#111]">{playerName}</h2>
            <p className="text-[11px] text-[#555]">
              ID <span className="font-mono tabular-nums">{playerId}</span>
              {changedCount > 0 ? ` · ${changedCount} campo(s) alterado(s)` : ''}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar editor"
            className="p-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {loading ? (
            <div className="space-y-3 bg-white p-4 border border-[#c5cbd3]">
              {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="h-7 bg-[#eceff2]" />
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              {error && (
                <div className="border border-[#dc2626] bg-[#fef2f2] px-3 py-2 text-[12px] text-[#991b1b]">
                  {error}
                </div>
              )}

              <fieldset className="border border-[#b9c2cc] bg-white px-3.5 pb-3.5 pt-2">
                <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
                  Dados Gerais e Físicos
                </legend>
                <div className="mt-1 grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <label className="block text-[11px] text-[#333]">
                    Overall (1–99)
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={draft.overallrating ?? ''}
                      onChange={(e) => setField('overallrating', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                    />
                  </label>
                  <label className="block text-[11px] text-[#333]">
                    Potencial (1–99)
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={draft.potential ?? ''}
                      onChange={(e) => setField('potential', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                    />
                  </label>
                  <label className="block text-[11px] text-[#333]">
                    Posição
                    <select
                      value={draft.preferredposition1 ?? 0}
                      onChange={(e) => setField('preferredposition1', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-1.5 text-[12px] outline-none focus:border-[#0078d7]"
                    >
                      {POSITION_FULL_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-[11px] text-[#333]">
                    Altura (cm)
                    <input
                      type="number"
                      min={150}
                      max={210}
                      value={draft.height ?? ''}
                      onChange={(e) => setField('height', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                    />
                  </label>
                  <label className="block text-[11px] text-[#333]">
                    Peso (kg)
                    <input
                      type="number"
                      min={50}
                      max={120}
                      value={draft.weight ?? ''}
                      onChange={(e) => setField('weight', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                    />
                  </label>
                  <label className="block text-[11px] text-[#333]">
                    Pé preferido
                    <select
                      value={draft.preferredfoot ?? 1}
                      onChange={(e) => setField('preferredfoot', e.target.value)}
                      className="mt-1 h-7 w-full border border-[#adadad] bg-white px-1.5 text-[12px] outline-none focus:border-[#0078d7]"
                    >
                      <option value={1}>Direito</option>
                      <option value={2}>Esquerdo</option>
                    </select>
                  </label>
                </div>
              </fieldset>

              {ATTRIBUTE_GROUPS.map((group) => (
                <fieldset key={group.title} className="border border-[#b9c2cc] bg-white px-3.5 pb-3.5 pt-2">
                  <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
                    {group.title}
                  </legend>
                  <div className="mt-1 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                    {group.fields.map((field) => (
                      <label key={field.key} className="block text-[11px] text-[#333]">
                        {field.label}
                        <input
                          type="number"
                          min={1}
                          max={99}
                          value={draft[field.key] ?? ''}
                          onChange={(e) => setField(field.key, e.target.value)}
                          className={`mt-1 h-7 w-full border px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7] ${
                            original[field.key] !== draft[field.key]
                              ? 'border-[#d97706] bg-[#fffbeb]'
                              : 'border-[#adadad] bg-white'
                          }`}
                        />
                      </label>
                    ))}
                  </div>
                </fieldset>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-[#c5cbd3] bg-[#f0f0f0] px-4 py-2.5">
          <button
            type="button"
            onClick={onClose}
            className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={loading || saving}
            className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
          >
            {saving ? 'Salvando...' : 'Salvar'}
          </button>
        </div>
      </div>
    </div>
  );
}
