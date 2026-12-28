import { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Pencil, Search, Trash2 } from 'lucide-react';
import { formatFoot, formatPosition, POSITION_FULL_OPTIONS } from '../lib/fifa';
import { api, ApiError, type PlayerGridItem } from '../services/api';
import { PlayerDrawer } from './PlayerDrawer';

interface PlayersViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onOpenGenerator: () => void;
}

const PAGE_SIZE = 30;

export function PlayersView({ projectId, onNotify, onOpenGenerator }: PlayersViewProps) {
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [positionFilter, setPositionFilter] = useState<string>('');
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<PlayerGridItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Edição rápida em linha (célula clicada)
  const [editingCell, setEditingCell] = useState<{
    playerId: number;
    field: 'overallrating' | 'potential' | 'altura' | 'peso';
    apiField: 'overallrating' | 'potential' | 'height' | 'weight';
    value: string;
  } | null>(null);

  // Editor completo lateral
  const [drawerPlayer, setDrawerPlayer] = useState<PlayerGridItem | null>(null);

  // Modal de confirmação de exclusão
  const [deleteTarget, setDeleteTarget] = useState<PlayerGridItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadPlayers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listPlayers(projectId, {
        page,
        pageSize: PAGE_SIZE,
        search: searchQuery,
        position: positionFilter === '' ? null : Number(positionFilter),
      });
      setItems(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao carregar jogadores.');
    } finally {
      setLoading(false);
    }
  }, [projectId, page, searchQuery, positionFilter]);

  useEffect(() => {
    loadPlayers();
  }, [loadPlayers]);

  // Debounce leve para busca fluida
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setPage(1);
      setSearchQuery(searchInput);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const commitInlineEdit = async () => {
    if (!editingCell) return;
    const parsed = Number.parseInt(editingCell.value, 10);
    if (Number.isNaN(parsed)) {
      onNotify('error', 'Digite um número inteiro válido.');
      setEditingCell(null);
      return;
    }

    const { playerId, apiField } = editingCell;
    setEditingCell(null);

    try {
      await api.updatePlayer(projectId, playerId, { [apiField]: parsed });
      onNotify('success', 'Alteração salva no projeto isolado.');
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Falha ao salvar alteração.');
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.deletePlayer(projectId, deleteTarget.playerid);
      onNotify(
        'success',
        `${deleteTarget.nome_completo} excluído com limpeza automática dos vínculos.`,
      );
      setDeleteTarget(null);
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao excluir jogador.');
    } finally {
      setDeleting(false);
    }
  };

  const renderInlineNumber = (
    row: PlayerGridItem,
    field: 'overallrating' | 'potential' | 'altura' | 'peso',
    apiField: 'overallrating' | 'potential' | 'height' | 'weight',
    min: number,
    max: number,
    emphasize = false,
  ) => {
    const isEditing = editingCell?.playerId === row.playerid && editingCell.field === field;
    if (isEditing) {
      return (
        <input
          type="number"
          min={min}
          max={max}
          autoFocus
          value={editingCell.value}
          onChange={(e) => setEditingCell({ ...editingCell, value: e.target.value })}
          onBlur={commitInlineEdit}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitInlineEdit();
            if (e.key === 'Escape') setEditingCell(null);
          }}
          className="w-16 rounded border border-[#16a34a] bg-[#0f1115] px-2 py-1 text-right font-mono text-xs tabular-nums text-white outline-none"
        />
      );
    }

    return (
      <button
        type="button"
        onClick={() =>
          setEditingCell({
            playerId: row.playerid,
            field,
            apiField,
            value: String(row[field]),
          })
        }
        title="Clique para editar rapidamente"
        className={`rounded px-2 py-1 font-mono text-xs tabular-nums transition-colors hover:bg-[#232938] ${
          emphasize ? 'font-semibold text-white' : 'text-[#c5cbd6]'
        }`}
      >
        {row[field]}
      </button>
    );
  };

  return (
    <div className="flex flex-col gap-5">
      {/* Barra de busca e filtro */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:items-center">
          <div className="relative flex-1 max-w-md">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#737c8f]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Buscar por nome, time, país ou ID..."
              className="w-full rounded-lg border border-[#232836] bg-[#151820] py-2 pl-9 pr-3 text-sm text-white placeholder-[#737c8f] outline-none transition-colors focus:border-[#16a34a]"
            />
          </div>

          <select
            value={positionFilter}
            onChange={(e) => {
              setPage(1);
              setPositionFilter(e.target.value);
            }}
            aria-label="Filtrar por posição"
            className="rounded-lg border border-[#232836] bg-[#151820] px-3 py-2 text-sm text-[#e6e8ec] outline-none focus:border-[#16a34a]"
          >
            <option value="">Todas as posições</option>
            {POSITION_FULL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <p className="whitespace-nowrap shrink-0 text-xs text-[#929bad]">
          <span className="font-mono tabular-nums text-[#e6e8ec]">
            {total.toLocaleString('pt-BR')}
          </span>{' '}
          jogador(es) · clique em Overall, Potencial, Altura ou Peso para editar
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-900/60 bg-red-950/40 px-4 py-3 text-sm text-red-200">
          {error}
        </div>
      )}

      {/* Grade de jogadores */}
      <div className="overflow-hidden rounded-xl border border-[#232836] bg-[#151820]">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#232836] bg-[#11141b] text-xs font-medium text-[#929bad]">
                <th className="px-4 py-3 font-medium">ID</th>
                <th className="px-4 py-3 font-medium">Jogador</th>
                <th className="px-4 py-3 font-medium">Pos</th>
                <th className="px-4 py-3 font-medium">País</th>
                <th className="px-4 py-3 font-medium">Time</th>
                <th className="px-3 py-3 text-right font-medium">OVR</th>
                <th className="px-3 py-3 text-right font-medium">POT</th>
                <th className="px-3 py-3 text-right font-medium">Alt</th>
                <th className="px-3 py-3 text-right font-medium">Peso</th>
                <th className="px-3 py-3 text-center font-medium">Pé</th>
                <th className="px-4 py-3 text-right font-medium">Ações</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                Array.from({ length: 10 }).map((_, idx) => (
                  <tr key={idx} className="border-b border-[#1c202c]">
                    <td colSpan={11} className="px-4 py-3">
                      <div className="h-5 rounded bg-[#1d222f]" />
                    </td>
                  </tr>
                ))
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={11} className="px-6 py-14 text-center">
                    <p className="text-sm font-medium text-white">Nenhum jogador encontrado</p>
                    <p className="mt-1 text-xs text-[#929bad]">
                      Tente limpar a busca ou criar um jogador novo.
                    </p>
                    <button
                      type="button"
                      onClick={onOpenGenerator}
                      className="mt-4 whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#15803d]"
                    >
                      Gerar jogador
                    </button>
                  </td>
                </tr>
              ) : (
                items.map((row) => (
                  <tr
                    key={row.playerid}
                    className="h-11 border-b border-[#1d222f] transition-colors last:border-b-0 hover:bg-[#1a1f2a]"
                  >
                    <td className="whitespace-nowrap px-4 py-2 font-mono text-xs tabular-nums text-[#7e879b]">
                      {row.playerid}
                    </td>
                    <td className="max-w-[240px] truncate px-4 py-2 font-medium text-white">
                      {row.nome_completo}
                      {(row.is_custom || row.is_modified) && (
                        <span className="ml-2 text-xs font-normal text-[#d97706]">
                          · {row.is_custom ? 'criado' : 'editado'}
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-2 font-mono text-xs text-[#c5cbd6]">
                      {formatPosition(row.posicao)}
                    </td>
                    <td className="max-w-[140px] truncate px-4 py-2 text-xs text-[#9ea6b8]">
                      {row.nacionalidade}
                    </td>
                    <td className="max-w-[180px] truncate px-4 py-2 text-xs text-[#9ea6b8]">
                      {row.time_principal || 'Sem clube'}
                    </td>
                    <td className="px-2 py-1 text-right">
                      {renderInlineNumber(row, 'overallrating', 'overallrating', 1, 99, true)}
                    </td>
                    <td className="px-2 py-1 text-right">
                      {renderInlineNumber(row, 'potential', 'potential', 1, 99)}
                    </td>
                    <td className="px-2 py-1 text-right">
                      {renderInlineNumber(row, 'altura', 'height', 150, 210)}
                    </td>
                    <td className="px-2 py-1 text-right">
                      {renderInlineNumber(row, 'peso', 'weight', 50, 120)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-center text-xs text-[#9ea6b8]">
                      {formatFoot(row.pe_preferido)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-2 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => setDrawerPlayer(row)}
                          aria-label={`Editar ${row.nome_completo}`}
                          className="rounded-md p-1.5 text-[#929bad] transition-colors hover:bg-[#252b3b] hover:text-white"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(row)}
                          aria-label={`Excluir ${row.nome_completo}`}
                          className="rounded-md p-1.5 text-[#929bad] transition-colors hover:bg-red-950/60 hover:text-red-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Paginação */}
        <div className="flex items-center justify-between border-t border-[#232836] bg-[#11141b] px-4 py-3 text-xs text-[#929bad]">
          <span>
            Página <span className="font-mono tabular-nums text-white">{page}</span> de{' '}
            <span className="font-mono tabular-nums text-white">{totalPages}</span>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-md border border-[#2a3040] px-3 py-1.5 font-medium text-[#e6e8ec] transition-colors hover:bg-[#1e2330] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Anterior
            </button>
            <button
              type="button"
              disabled={page >= totalPages || loading}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-md border border-[#2a3040] px-3 py-1.5 font-medium text-[#e6e8ec] transition-colors hover:bg-[#1e2330] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Próxima
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Editor lateral completo */}
      {drawerPlayer && (
        <PlayerDrawer
          projectId={projectId}
          playerId={drawerPlayer.playerid}
          playerName={drawerPlayer.nome_completo}
          onClose={() => setDrawerPlayer(null)}
          onSaved={(msg) => {
            onNotify('success', msg);
            loadPlayers();
          }}
        />
      )}

      {/* Confirmação explícita de exclusão */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar exclusão"
        >
          <div className="w-full max-w-md rounded-xl border border-[#2a3040] bg-[#151820] p-6">
            <h3 className="text-lg font-semibold text-white">Excluir jogador?</h3>
            <p className="mt-2 text-sm leading-relaxed text-[#9ea6b8]">
              Você vai remover <strong className="text-white">{deleteTarget.nome_completo}</strong>{' '}
              (ID <span className="font-mono tabular-nums">{deleteTarget.playerid}</span>) do projeto
              isolado. Os vínculos com times e nomes órfãos serão limpos automaticamente.
            </p>
            <div className="mt-6 flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
                className="whitespace-nowrap shrink-0 rounded-lg border border-[#2a3040] px-4 py-2 text-sm font-medium text-[#c5cbd6] transition-colors hover:bg-[#1f2431]"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={confirmDelete}
                disabled={deleting}
                className="whitespace-nowrap shrink-0 rounded-lg bg-[#dc2626] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#b91c1c] disabled:opacity-50"
              >
                {deleting ? 'Excluindo...' : 'Excluir jogador'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
