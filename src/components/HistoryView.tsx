import { useCallback, useEffect, useState } from 'react';
import { History, RefreshCw, Search, Undo2, X } from 'lucide-react';
import { useI18n, type TranslationKey } from '../lib/i18n';
import { api, ApiError, type HistoryResponse, type UndoEntry } from '../services/api';

interface HistoryViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onUndone: (summary: string, count: number, nextUndo: UndoEntry | null) => void;
}

type HistoryTab = 'undo' | 'audit';

const ACTION_LABEL_KEYS: Record<string, TranslationKey> = {
  player_update: 'history.act.player_update',
  player_create: 'history.act.player_create',
  player_delete: 'history.act.player_delete',
  squad_add: 'history.act.squad_add',
  squad_update: 'history.act.squad_update',
  squad_remove: 'history.act.squad_remove',
  transfer: 'history.act.transfer',
  club_create: 'history.act.club_create',
  club_update: 'history.act.club_update',
  club_delete: 'history.act.club_delete',
  league_create: 'history.act.league_create',
  league_update: 'history.act.league_update',
  league_delete: 'history.act.league_delete',
  kit_update: 'history.act.kit_update',
  importacao_inicial: 'history.act.importacao_inicial',
  edicao_jogador: 'history.act.edicao_jogador',
  exclusao_jogador: 'history.act.exclusao_jogador',
  criacao_jogador_manual: 'history.act.criacao_jogador_manual',
  duplicacao_jogador: 'history.act.duplicacao_jogador',
  vinculo_adicionado: 'history.act.vinculo_adicionado',
  edicao_elenco: 'history.act.edicao_elenco',
  remocao_vinculo: 'history.act.remocao_vinculo',
  transferencia_jogador: 'history.act.transferencia_jogador',
  criacao_clube: 'history.act.criacao_clube',
  edicao_clube: 'history.act.edicao_clube',
  exclusao_clube: 'history.act.exclusao_clube',
  criacao_liga: 'history.act.criacao_liga',
  edicao_liga: 'history.act.edicao_liga',
  exclusao_liga: 'history.act.exclusao_liga',
  edicao_kit: 'history.act.edicao_kit',
  upload_kit: 'history.act.upload_kit',
  upload_logo: 'history.act.upload_logo',
  remocao_logo: 'history.act.remocao_logo',
  remocao_kit_imagem: 'history.act.remocao_kit_imagem',
  aplicacao_patch: 'history.act.aplicacao_patch',
  exportacao_patch: 'history.act.exportacao_patch',
  desfazer_acao: 'history.act.desfazer_acao',
};

function formatDateTime(raw: string, locale: string): string {
  if (!raw) return '—';
  // SQLite datetime('now') vem em UTC "YYYY-MM-DD HH:MM:SS"
  const normalized = raw.includes('T') ? raw : `${raw.replace(' ', 'T')}Z`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString(locale, {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function HistoryView({ projectId, onNotify, onUndone }: HistoryViewProps) {
  const { locale, t } = useI18n();
  const [activeTab, setActiveTab] = useState<HistoryTab>('undo');
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getHistory(projectId, { limit: 150, search: searchQuery });
      setData(res);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('history.msgLoadErr'));
    } finally {
      setLoading(false);
    }
  }, [projectId, searchQuery, onNotify, t]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(searchInput), 180);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const handleUndoLast = async () => {
    setBusy(true);
    try {
      const res = await api.undoLast(projectId);
      onUndone(res.summary, res.undo_count, res.next_undo);
      onNotify('success', t('status.undone', { summary: res.summary }));
      await loadHistory();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('history.msgUndoErr'));
    } finally {
      setBusy(false);
    }
  };

  const handleUndoTo = async (entry: UndoEntry) => {
    setBusy(true);
    try {
      const res = await api.undoTo(projectId, entry.id);
      onUndone(res.summary, res.undo_count, res.next_undo);
      onNotify(
        'success',
        res.reverted_count === 1
          ? t('status.undone', { summary: res.summary })
          : t('history.msgUndoMulti', { count: res.reverted_count, summary: res.summary }),
      );
      await loadHistory();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('history.msgUndoToErr'));
    } finally {
      setBusy(false);
    }
  };

  const undoItems = data?.undo_items ?? [];
  const auditItems = data?.audit_items ?? [];
  const getActionLabel = (action: string) =>
    ACTION_LABEL_KEYS[action] ? t(ACTION_LABEL_KEYS[action]) : action;

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-white">
      {/* Barra superior estilo Creation Master */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#f5f6f7] px-3 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[#1a1f26]">
            <History className="h-4 w-4 text-[#005a9e]" />
            <span>{t('history.title')}</span>
          </div>

          <div className="relative min-w-[200px] max-w-sm flex-1">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t('history.searchPlaceholder')}
              className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white pl-7 pr-6 text-[12px] outline-none focus:border-[#0078d7]"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setSearchQuery('');
                }}
                aria-label={t('history.clearFilter')}
                className="absolute right-1 top-1/2 -translate-y-1/2 p-0.5 text-[#666] hover:bg-[#e5f1fb]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="whitespace-nowrap text-[11px] text-[#495057]">
            <strong className="font-mono">{data?.undo_count ?? 0}</strong>{' '}
            {(data?.undo_count ?? 0) === 1 ? t('history.stepsOne') : t('history.stepsMany')}
          </span>

          <button
            type="button"
            disabled={busy || loading}
            onClick={loadHistory}
            className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {t('history.refresh')}
          </button>

          <button
            type="button"
            disabled={busy || !data?.undo_available}
            onClick={handleUndoLast}
            title={
              data?.next_undo
                ? t('tab.undoTitle', { summary: data.next_undo.summary })
                : t('tab.undoEmptyTitle')
            }
            className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Undo2 className="h-3.5 w-3.5" />
            {busy ? t('history.undoBusy') : t('history.undoLast')}
          </button>
        </div>
      </div>

      {/* Abas */}
      <div className="flex items-end gap-0.5 border-b border-[#c5cbd3] bg-[#eceff2] px-2.5 pt-1">
        <button
          type="button"
          onClick={() => setActiveTab('undo')}
          className={`whitespace-nowrap border border-b-0 px-3 py-1.5 text-[12px] transition-colors duration-150 ${
            activeTab === 'undo'
              ? 'relative -mb-px border-[#adb5bd] bg-white font-semibold text-[#003c74]'
              : 'border-transparent text-[#333] hover:bg-[#dfe6ee]'
          }`}
        >
          {t('history.tabUndo', { count: undoItems.length })}
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('audit')}
          className={`whitespace-nowrap border border-b-0 px-3 py-1.5 text-[12px] transition-colors duration-150 ${
            activeTab === 'audit'
              ? 'relative -mb-px border-[#adb5bd] bg-white font-semibold text-[#003c74]'
              : 'border-transparent text-[#333] hover:bg-[#dfe6ee]'
          }`}
        >
          {t('history.tabAudit', { count: auditItems.length })}
        </button>
      </div>

      {/* Tabela */}
      <div className="min-h-0 flex-1 overflow-auto bg-white">
        {loading ? (
          <div className="space-y-1.5 p-3">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="h-7 rounded-[2px] bg-[#eceff2]" />
            ))}
          </div>
        ) : (
          <div key={activeTab} className="subtab-fade">
          {activeTab === 'undo' ? (
          <table className="w-full border-collapse text-left text-[12px]">
            <thead className="sticky top-0 z-10 bg-[#eceff2] text-[11px] font-semibold text-[#222]">
              <tr>
                <th className="w-36 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('history.colDate')}</th>
                <th className="w-40 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('history.colOp')}</th>
                <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('history.colDesc')}</th>
                <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">{t('history.colStatus')}</th>
                <th className="w-36 border-b border-[#c8cdd3] px-2 py-1.5 text-center">{t('history.colAction')}</th>
              </tr>
            </thead>
            <tbody>
              {undoItems.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-6 py-12 text-center text-[#555]">
                    {t('history.emptyUndo')}
                  </td>
                </tr>
              ) : (
                undoItems.map((item, idx) => (
                  <tr
                    key={item.id}
                    className={
                      item.undone
                        ? 'bg-[#f8f9fa] text-[#868e96]'
                        : idx % 2 === 1
                          ? 'bg-[#f7f9fb] hover:bg-[#e5f1fb]'
                          : 'bg-white hover:bg-[#e5f1fb]'
                    }
                  >
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[11px]">
                      {formatDateTime(item.created_at, locale)}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium">
                      {getActionLabel(item.action)}
                    </td>
                    <td className={`border-b border-r border-[#e2e6ea] px-2.5 py-1 ${item.undone ? 'line-through' : ''}`}>
                      {item.summary}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 text-center text-[11px]">
                      {item.undone ? (
                        <span className="text-[#868e96]">{t('history.statusDone')}</span>
                      ) : item.is_top ? (
                        <span className="font-semibold text-[#005a9e]">{t('history.statusNewest')}</span>
                      ) : (
                        <span className="text-[#166534]">{t('history.statusActive')}</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap border-b border-[#e2e6ea] px-2 py-0.5 text-center">
                      {item.undone ? (
                        <span className="text-[11px] text-[#adb5bd]">—</span>
                      ) : (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => (item.is_top ? handleUndoLast() : handleUndoTo(item))}
                          className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                        >
                          <Undo2 className="h-3 w-3" />
                          {item.is_top ? t('history.btnUndoSingle') : t('history.btnUndoTo')}
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        ) : (
          <table className="w-full border-collapse text-left text-[12px]">
            <thead className="sticky top-0 z-10 bg-[#eceff2] text-[11px] font-semibold text-[#222]">
              <tr>
                <th className="w-36 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('history.colDate')}</th>
                <th className="w-44 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('history.colEvent')}</th>
                <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">{t('history.colId')}</th>
                <th className="border-b border-[#c8cdd3] px-2.5 py-1.5">{t('history.colDetails')}</th>
              </tr>
            </thead>
            <tbody>
              {auditItems.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-6 py-12 text-center text-[#555]">
                    {t('history.emptyAudit')}
                  </td>
                </tr>
              ) : (
                auditItems.map((entry, idx) => (
                  <tr key={entry.id} className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[11px] text-[#555]">
                      {formatDateTime(entry.created_at, locale)}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#1a1f26]">
                      {getActionLabel(entry.action)}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[11px] text-[#555]">
                      {entry.entity_id ?? '—'}
                    </td>
                    <td className="border-b border-[#e2e6ea] px-2.5 py-1 text-[#333]">
                      {entry.message}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          )}
          </div>
        )}
      </div>

      <div className="border-t border-[#c5cbd3] bg-[#f5f6f7] px-3 py-1.5 text-[11px] text-[#495057]">
        {t('history.tip')}
      </div>
    </div>
  );
}
