import { useCallback, useEffect, useState } from 'react';
import { History, RefreshCw, Search, Undo2, X } from 'lucide-react';
import { api, ApiError, type HistoryResponse, type UndoEntry } from '../services/api';

interface HistoryViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onUndone: (summary: string, count: number, nextUndo: UndoEntry | null) => void;
}

type HistoryTab = 'undo' | 'audit';

const ACTION_LABELS: Record<string, string> = {
  player_update: 'Edição de jogador',
  player_create: 'Criação / Clone',
  player_delete: 'Exclusão de jogador',
  squad_add: 'Entrada no elenco',
  squad_update: 'Camisa / Capitão',
  squad_remove: 'Saída do elenco',
  transfer: 'Transferência',
  club_create: 'Novo clube',
  club_update: 'Edição de clube',
  club_delete: 'Remoção de clube',
  league_create: 'Nova liga',
  league_update: 'Edição de liga',
  league_delete: 'Remoção de liga',
  kit_update: 'Uniforme (Kit)',
  // Auditoria completa
  importacao_inicial: 'Importação inicial',
  edicao_jogador: 'Edição de jogador',
  exclusao_jogador: 'Exclusão de jogador',
  criacao_jogador_manual: 'Jogador manual',
  duplicacao_jogador: 'Clone de jogador',
  vinculo_adicionado: 'Entrada no elenco',
  edicao_elenco: 'Elenco atualizado',
  remocao_vinculo: 'Saída do elenco',
  transferencia_jogador: 'Transferência',
  criacao_clube: 'Novo clube',
  edicao_clube: 'Edição de clube',
  exclusao_clube: 'Remoção de clube',
  criacao_liga: 'Nova liga',
  edicao_liga: 'Edição de liga',
  exclusao_liga: 'Remoção de liga',
  edicao_kit: 'Uniforme (Kit)',
  upload_kit: 'Textura de uniforme',
  upload_logo: 'Logo do clube',
  remocao_logo: 'Logo removido',
  remocao_kit_imagem: 'Textura removida',
  aplicacao_patch: 'Patch aplicado',
  exportacao_patch: 'Cópia exportada',
  desfazer_acao: 'Desfazer (Undo)',
};

function formatDateTime(raw: string): string {
  if (!raw) return '—';
  // SQLite datetime('now') vem em UTC "YYYY-MM-DD HH:MM:SS"
  const normalized = raw.includes('T') ? raw : `${raw.replace(' ', 'T')}Z`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function HistoryView({ projectId, onNotify, onUndone }: HistoryViewProps) {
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
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao carregar histórico.');
    } finally {
      setLoading(false);
    }
  }, [projectId, searchQuery, onNotify]);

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
      onNotify('success', `Desfeito: ${res.summary}`);
      await loadHistory();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao desfazer alteração.');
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
          ? `Desfeito: ${res.summary}`
          : `${res.reverted_count} alterações desfeitas até: ${res.summary}`,
      );
      await loadHistory();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao reverter alterações.');
    } finally {
      setBusy(false);
    }
  };

  const undoItems = data?.undo_items ?? [];
  const auditItems = data?.audit_items ?? [];

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-white">
      {/* Barra superior estilo Creation Master */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#f5f6f7] px-3 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[#1a1f26]">
            <History className="h-4 w-4 text-[#005a9e]" />
            <span>Histórico e Desfazer</span>
          </div>

          <div className="relative min-w-[200px] max-w-sm flex-1">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Filtrar por descrição ou ID..."
              className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white pl-7 pr-6 text-[12px] outline-none focus:border-[#0078d7]"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setSearchQuery('');
                }}
                aria-label="Limpar filtro"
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
            {(data?.undo_count ?? 0) === 1 ? 'passo reversível' : 'passos reversíveis'}
          </span>

          <button
            type="button"
            disabled={busy || loading}
            onClick={loadHistory}
            className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Atualizar
          </button>

          <button
            type="button"
            disabled={busy || !data?.undo_available}
            onClick={handleUndoLast}
            title={
              data?.next_undo
                ? `Desfazer: ${data.next_undo.summary} (Ctrl+Z)`
                : 'Nenhuma alteração disponível para desfazer'
            }
            className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Undo2 className="h-3.5 w-3.5" />
            {busy ? 'Desfazendo...' : 'Desfazer última ação (Ctrl+Z)'}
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
          Alterações reversíveis ({undoItems.length})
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
          Log completo ({auditItems.length})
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
                <th className="w-36 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Data / Hora</th>
                <th className="w-40 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Operação</th>
                <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Descrição</th>
                <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Status</th>
                <th className="w-36 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Ação</th>
              </tr>
            </thead>
            <tbody>
              {undoItems.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-6 py-12 text-center text-[#555]">
                    Nenhuma alteração reversível registrada ainda. Edite um jogador, clube, liga ou
                    faça uma transferência para habilitar o botão <strong>Desfazer</strong>.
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
                      {formatDateTime(item.created_at)}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium">
                      {ACTION_LABELS[item.action] ?? item.action}
                    </td>
                    <td className={`border-b border-r border-[#e2e6ea] px-2.5 py-1 ${item.undone ? 'line-through' : ''}`}>
                      {item.summary}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 text-center text-[11px]">
                      {item.undone ? (
                        <span className="text-[#868e96]">Desfeita</span>
                      ) : item.is_top ? (
                        <span className="font-semibold text-[#005a9e]">Mais recente</span>
                      ) : (
                        <span className="text-[#166534]">Ativa</span>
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
                          {item.is_top ? 'Desfazer' : 'Desfazer até aqui'}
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
                <th className="w-36 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Data / Hora</th>
                <th className="w-44 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Evento</th>
                <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">ID</th>
                <th className="border-b border-[#c8cdd3] px-2.5 py-1.5">Detalhes</th>
              </tr>
            </thead>
            <tbody>
              {auditItems.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-6 py-12 text-center text-[#555]">
                    Nenhum registro de auditoria encontrado.
                  </td>
                </tr>
              ) : (
                auditItems.map((entry, idx) => (
                  <tr key={entry.id} className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[11px] text-[#555]">
                      {formatDateTime(entry.created_at)}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#1a1f26]">
                      {ACTION_LABELS[entry.action] ?? entry.action}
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
        Dica: fora de caixas de texto, pressione <strong className="font-mono">Ctrl+Z</strong> em
        qualquer tela para desfazer a última alteração no projeto.
      </div>
    </div>
  );
}
