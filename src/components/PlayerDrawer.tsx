import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { ATTRIBUTE_GROUPS, POSITION_FULL_OPTIONS } from '../lib/fifa';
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

  const handleSave = async () => {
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
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Erro ao salvar alterações.');
      }
    } finally {
      setSaving(false);
    }
  };

  const changedCount = Object.entries(draft).filter(
    ([k, v]) => k !== 'playerid' && k !== 'is_custom' && k !== 'is_modified' && original[k] !== v,
  ).length;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60"
      role="dialog"
      aria-modal="true"
      aria-label={`Editar ${playerName}`}
    >
      <div className="flex h-full w-full max-w-xl flex-col border-l border-[#232836] bg-[#13161e] text-[#e6e8ec]">
        <div className="flex items-center justify-between border-b border-[#232836] px-6 py-4">
          <div className="min-w-0">
            <h2 className="truncate text-lg font-semibold text-white">{playerName}</h2>
            <p className="mt-0.5 text-xs text-[#929bad]">
              ID <span className="font-mono tabular-nums">{playerId}</span>
              {changedCount > 0 ? ` · ${changedCount} alteração(ões) pendente(s)` : ''}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar editor"
            className="rounded-lg p-2 text-[#929bad] transition-colors hover:bg-[#1f2431] hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          {loading ? (
            <div className="space-y-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="h-10 rounded-lg bg-[#1c202c]" />
              ))}
            </div>
          ) : (
            <div className="space-y-7">
              {error && (
                <div className="rounded-lg border border-red-900/60 bg-red-950/40 px-4 py-3 text-sm text-red-200">
                  {error}
                </div>
              )}

              <section>
                <h3 className="mb-3 text-sm font-semibold text-white">Resumo e Físico</h3>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <label className="block text-xs text-[#929bad]">
                    Overall (1–99)
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={draft.overallrating ?? ''}
                      onChange={(e) => setField('overallrating', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
                    />
                  </label>
                  <label className="block text-xs text-[#929bad]">
                    Potencial (1–99)
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={draft.potential ?? ''}
                      onChange={(e) => setField('potential', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
                    />
                  </label>
                  <label className="block text-xs text-[#929bad]">
                    Posição
                    <select
                      value={draft.preferredposition1 ?? 0}
                      onChange={(e) => setField('preferredposition1', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
                    >
                      {POSITION_FULL_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-xs text-[#929bad]">
                    Altura (cm)
                    <input
                      type="number"
                      min={150}
                      max={210}
                      value={draft.height ?? ''}
                      onChange={(e) => setField('height', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
                    />
                  </label>
                  <label className="block text-xs text-[#929bad]">
                    Peso (kg)
                    <input
                      type="number"
                      min={50}
                      max={120}
                      value={draft.weight ?? ''}
                      onChange={(e) => setField('weight', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
                    />
                  </label>
                  <label className="block text-xs text-[#929bad]">
                    Pé preferido
                    <select
                      value={draft.preferredfoot ?? 1}
                      onChange={(e) => setField('preferredfoot', e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
                    >
                      <option value={1}>Direito</option>
                      <option value={2}>Esquerdo</option>
                    </select>
                  </label>
                </div>
              </section>

              {ATTRIBUTE_GROUPS.map((group) => (
                <section key={group.title} className="border-t border-[#1e2330] pt-5">
                  <h3 className="mb-3 text-sm font-semibold text-white">{group.title}</h3>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {group.fields.map((field) => (
                      <label key={field.key} className="block text-xs text-[#929bad]">
                        {field.label}
                        <input
                          type="number"
                          min={1}
                          max={99}
                          value={draft[field.key] ?? ''}
                          onChange={(e) => setField(field.key, e.target.value)}
                          className={`mt-1.5 w-full rounded-lg border bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a] ${
                            original[field.key] !== draft[field.key]
                              ? 'border-[#d97706]'
                              : 'border-[#2a3040]'
                          }`}
                        />
                      </label>
                    ))}
                  </div>
                </section>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-[#232836] px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            className="whitespace-nowrap shrink-0 rounded-lg border border-[#2a3040] px-4 py-2 text-sm font-medium text-[#c5cbd6] transition-colors hover:bg-[#1e2330] hover:text-white"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={loading || saving}
            className="whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {saving ? 'Salvando...' : 'Salvar alterações'}
          </button>
        </div>
      </div>
    </div>
  );
}
