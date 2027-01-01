import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Pencil, Search, Trash2, X } from 'lucide-react';
import { formatFoot, formatPosition, POSITION_FULL_OPTIONS } from '../lib/fifa';
import { api, ApiError, type PlayerGridItem } from '../services/api';
import { PlayerDrawer } from './PlayerDrawer';

interface PlayersViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onOpenGenerator: () => void;
}

type EditableField =
  | 'overallrating'
  | 'potential'
  | 'altura'
  | 'peso'
  | 'acceleration'
  | 'sprintspeed'
  | 'agility'
  | 'balance'
  | 'jumping'
  | 'stamina'
  | 'strength'
  | 'reactions'
  | 'ballcontrol'
  | 'dribbling'
  | 'finishing'
  | 'shotpower'
  | 'longshots'
  | 'shortpassing'
  | 'longpassing'
  | 'vision'
  | 'crossing'
  | 'curve'
  | 'freekickaccuracy'
  | 'headingaccuracy'
  | 'interceptions'
  | 'marking'
  | 'standingtackle'
  | 'slidingtackle'
  | 'gkdiving'
  | 'gkhandling'
  | 'gkkicking'
  | 'gkpositioning'
  | 'gkreflexes';

type ColumnGroupId = 'geral' | 'fisico' | 'ataque' | 'passe' | 'defesa' | 'goleiro' | 'todos';

interface EditableColumnDef {
  field: EditableField;
  apiField: string;
  shortLabel: string;
  title: string;
  min: number;
  max: number;
  emphasize?: boolean;
  isAttribute?: boolean;
}

const BASE_COLS: EditableColumnDef[] = [
  { field: 'overallrating', apiField: 'overallrating', shortLabel: 'OVR', title: 'Overall (1–99)', min: 1, max: 99, emphasize: true },
  { field: 'potential', apiField: 'potential', shortLabel: 'POT', title: 'Potencial (1–99)', min: 1, max: 99 },
];

const BODY_COLS: EditableColumnDef[] = [
  { field: 'altura', apiField: 'height', shortLabel: 'Alt', title: 'Altura em cm (150–210)', min: 150, max: 210 },
  { field: 'peso', apiField: 'weight', shortLabel: 'Peso', title: 'Peso em kg (50–120)', min: 50, max: 120 },
];

const PACE_PHYSICAL_COLS: EditableColumnDef[] = [
  { field: 'acceleration', apiField: 'acceleration', shortLabel: 'ACE', title: 'Aceleração (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'sprintspeed', apiField: 'sprintspeed', shortLabel: 'VEL', title: 'Velocidade / Sprint (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'agility', apiField: 'agility', shortLabel: 'AGI', title: 'Agilidade (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'balance', apiField: 'balance', shortLabel: 'EQU', title: 'Equilíbrio (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'jumping', apiField: 'jumping', shortLabel: 'IMP', title: 'Impulsão (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'stamina', apiField: 'stamina', shortLabel: 'STA', title: 'Stamina / Resistência (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'strength', apiField: 'strength', shortLabel: 'FOR', title: 'Força (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'reactions', apiField: 'reactions', shortLabel: 'REA', title: 'Reação (1–99)', min: 1, max: 99, isAttribute: true },
];

const ATTACK_COLS: EditableColumnDef[] = [
  { field: 'finishing', apiField: 'finishing', shortLabel: 'FIN', title: 'Finalização (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'shotpower', apiField: 'shotpower', shortLabel: 'FCH', title: 'Força do Chute (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'longshots', apiField: 'longshots', shortLabel: 'CLG', title: 'Chute de Longe (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'headingaccuracy', apiField: 'headingaccuracy', shortLabel: 'CAB', title: 'Cabeceio (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'ballcontrol', apiField: 'ballcontrol', shortLabel: 'CTR', title: 'Controle de Bola (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'dribbling', apiField: 'dribbling', shortLabel: 'DRI', title: 'Drible (1–99)', min: 1, max: 99, isAttribute: true },
];

const PASS_COLS: EditableColumnDef[] = [
  { field: 'shortpassing', apiField: 'shortpassing', shortLabel: 'PAS', title: 'Passe Curto (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'longpassing', apiField: 'longpassing', shortLabel: 'PLG', title: 'Passe Longo (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'vision', apiField: 'vision', shortLabel: 'VIS', title: 'Visão de Jogo (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'crossing', apiField: 'crossing', shortLabel: 'CRZ', title: 'Cruzamento (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'curve', apiField: 'curve', shortLabel: 'CRV', title: 'Curva (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'freekickaccuracy', apiField: 'freekickaccuracy', shortLabel: 'FLT', title: 'Cobrança de Falta (1–99)', min: 1, max: 99, isAttribute: true },
];

const DEFENSE_COLS: EditableColumnDef[] = [
  { field: 'interceptions', apiField: 'interceptions', shortLabel: 'INT', title: 'Interceptação (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'marking', apiField: 'marking', shortLabel: 'MRC', title: 'Marcação (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'standingtackle', apiField: 'standingtackle', shortLabel: 'DES', title: 'Desarme em Pé (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'slidingtackle', apiField: 'slidingtackle', shortLabel: 'CAR', title: 'Carrinho (1–99)', min: 1, max: 99, isAttribute: true },
];

const GK_COLS: EditableColumnDef[] = [
  { field: 'gkdiving', apiField: 'gkdiving', shortLabel: 'ELA', title: 'Elasticidade GK (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'gkhandling', apiField: 'gkhandling', shortLabel: 'MAN', title: 'Manuseio GK (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'gkkicking', apiField: 'gkkicking', shortLabel: 'CHK', title: 'Chute GK (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'gkpositioning', apiField: 'gkpositioning', shortLabel: 'POS', title: 'Posicionamento GK (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'gkreflexes', apiField: 'gkreflexes', shortLabel: 'REF', title: 'Reflexos GK (1–99)', min: 1, max: 99, isAttribute: true },
];

const QUICK_ATTR_COLS: EditableColumnDef[] = [
  { field: 'acceleration', apiField: 'acceleration', shortLabel: 'ACE', title: 'Aceleração (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'finishing', apiField: 'finishing', shortLabel: 'FIN', title: 'Finalização (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'shortpassing', apiField: 'shortpassing', shortLabel: 'PAS', title: 'Passe Curto (1–99)', min: 1, max: 99, isAttribute: true },
  { field: 'stamina', apiField: 'stamina', shortLabel: 'STA', title: 'Stamina / Resistência (1–99)', min: 1, max: 99, isAttribute: true },
];

const GROUP_TABS: Array<{ id: ColumnGroupId; label: string; cols: EditableColumnDef[]; showBio?: boolean }> = [
  { id: 'geral', label: 'Geral', cols: [...BASE_COLS, ...QUICK_ATTR_COLS, ...BODY_COLS], showBio: true },
  { id: 'fisico', label: 'Ritmo & Físico', cols: [...BASE_COLS, ...PACE_PHYSICAL_COLS] },
  { id: 'ataque', label: 'Finaliz. & Drible', cols: [...BASE_COLS, ...ATTACK_COLS] },
  { id: 'passe', label: 'Passe', cols: [...BASE_COLS, ...PASS_COLS] },
  { id: 'defesa', label: 'Defesa', cols: [...BASE_COLS, ...DEFENSE_COLS] },
  { id: 'goleiro', label: 'Goleiro', cols: [...BASE_COLS, ...GK_COLS] },
  {
    id: 'todos',
    label: 'Todos',
    cols: [
      ...BASE_COLS,
      ...PACE_PHYSICAL_COLS,
      ...ATTACK_COLS,
      ...PASS_COLS,
      ...DEFENSE_COLS,
      ...GK_COLS,
      ...BODY_COLS,
    ],
  },
];

const PAGE_SIZE = 40;

function getRatingColorClass(value: number, isAttribute = false, emphasize = false): string {
  if (!isAttribute && !emphasize) return 'text-[#222]';
  if (value >= 85) return 'font-semibold text-[#166534]';
  if (value >= 75) return emphasize ? 'font-semibold text-[#1e40af]' : 'text-[#1e40af]';
  if (value < 50) return 'text-[#6b7280]';
  return emphasize ? 'font-semibold text-[#111]' : 'text-[#1a1a1a]';
}

export function PlayersView({ projectId, onNotify, onOpenGenerator }: PlayersViewProps) {
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [positionFilter, setPositionFilter] = useState<string>('');
  const [columnGroup, setColumnGroup] = useState<ColumnGroupId>('geral');
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<PlayerGridItem[]>([]);
  const [total, setTotal] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingCell, setEditingCell] = useState<{
    playerId: number;
    col: EditableColumnDef;
    originalValue: number;
    value: string;
  } | null>(null);

  const [drawerPlayer, setDrawerPlayer] = useState<PlayerGridItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<PlayerGridItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const requestIdRef = useRef(0);
  const skipBlurCommitRef = useRef(false);

  const activeGroup = useMemo(
    () => GROUP_TABS.find((g) => g.id === columnGroup) ?? GROUP_TABS[0],
    [columnGroup],
  );
  const visibleEditableCols = activeGroup.cols;
  const showBioCols = Boolean(activeGroup.showBio);
  // ID + Nome + Pos + (Nac + Time + Pé quando Geral) + colunas editáveis + Ações
  const totalColSpan = 3 + (showBioCols ? 3 : 0) + visibleEditableCols.length + 1;

  const loadPlayers = useCallback(async () => {
    const reqId = ++requestIdRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await api.listPlayers(projectId, {
        page,
        pageSize: PAGE_SIZE,
        search: searchQuery,
        position: positionFilter === '' ? null : Number(positionFilter),
      });
      if (reqId !== requestIdRef.current) return;
      setItems(data.items);
      setTotal(data.total);
      const trimmed = searchQuery.trim();
      if (trimmed && /^\d+$/.test(trimmed)) {
        const exactMatch = data.items.find((row) => String(row.playerid) === trimmed);
        if (exactMatch) setSelectedId(exactMatch.playerid);
      }
    } catch (err) {
      if (reqId !== requestIdRef.current) return;
      setError(err instanceof Error ? err.message : 'Erro ao carregar jogadores.');
    } finally {
      if (reqId === requestIdRef.current) {
        setLoading(false);
      }
    }
  }, [projectId, page, searchQuery, positionFilter]);

  useEffect(() => {
    loadPlayers();
  }, [loadPlayers]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setPage(1);
      setSearchQuery(searchInput);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f' && !drawerPlayer) {
        e.preventDefault();
        searchInputRef.current?.focus();
        searchInputRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerPlayer]);

  const applySearchNow = () => {
    setPage(1);
    setSearchQuery(searchInput);
  };

  const clearAllFilters = () => {
    setSearchInput('');
    setSearchQuery('');
    setPositionFilter('');
    setPage(1);
    searchInputRef.current?.focus();
  };

  const hasActiveFilters = searchInput.trim() !== '' || positionFilter !== '';
  const trimmedInput = searchInput.trim();
  const isNumericSearch = trimmedInput !== '' && /^\d+$/.test(trimmedInput);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const commitInlineEdit = useCallback(
    async (moveNext?: { row: PlayerGridItem; col: EditableColumnDef } | null) => {
      if (!editingCell) return;
      const { playerId, col, originalValue, value } = editingCell;

      const parsed = Number.parseInt(value, 10);
      if (Number.isNaN(parsed)) {
        onNotify('error', `Digite um número inteiro válido para ${col.shortLabel}.`);
        setEditingCell(null);
        return;
      }
      if (parsed < col.min || parsed > col.max) {
        onNotify('error', `${col.shortLabel} deve estar entre ${col.min} e ${col.max}.`);
        setEditingCell(null);
        return;
      }

      if (moveNext) {
        skipBlurCommitRef.current = true;
        const nextVal = moveNext.row[moveNext.col.field];
        setSelectedId(moveNext.row.playerid);
        setEditingCell({
          playerId: moveNext.row.playerid,
          col: moveNext.col,
          originalValue: typeof nextVal === 'number' ? nextVal : 60,
          value: nextVal === undefined ? '' : String(nextVal),
        });
      } else {
        setEditingCell(null);
      }

      if (parsed === originalValue) return;

      try {
        await api.updatePlayer(projectId, playerId, { [col.apiField]: parsed });
        setItems((prev) =>
          prev.map((item) =>
            item.playerid === playerId
              ? { ...item, [col.field]: parsed, is_modified: true }
              : item,
          ),
        );
        onNotify('success', `Jogador ${playerId} atualizado (${col.shortLabel} = ${parsed}).`);
      } catch (err) {
        onNotify('error', err instanceof ApiError ? err.message : 'Falha ao salvar alteração.');
      }
    },
    [editingCell, onNotify, projectId],
  );

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (editingCell && !drawerPlayer) {
        e.preventDefault();
        commitInlineEdit();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [editingCell, drawerPlayer, commitInlineEdit]);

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
      if (selectedId === deleteTarget.playerid) setSelectedId(null);
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao excluir jogador.');
    } finally {
      setDeleting(false);
    }
  };

  const renderInlineNumber = (row: PlayerGridItem, col: EditableColumnDef, colIdx: number) => {
    const rawVal = row[col.field];
    const hasValue = typeof rawVal === 'number';
    const isEditing = editingCell?.playerId === row.playerid && editingCell.col.field === col.field;

    if (isEditing) {
      return (
        <input
          type="number"
          min={col.min}
          max={col.max}
          autoFocus
          value={editingCell.value}
          onChange={(e) => setEditingCell({ ...editingCell, value: e.target.value })}
          onBlur={() => {
            if (skipBlurCommitRef.current) {
              skipBlurCommitRef.current = false;
              return;
            }
            commitInlineEdit();
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              commitInlineEdit();
            } else if (e.key === 'Escape') {
              e.preventDefault();
              e.stopPropagation();
              skipBlurCommitRef.current = true;
              setEditingCell(null);
            } else if (e.key === 'Tab') {
              e.preventDefault();
              const nextIdx = e.shiftKey ? colIdx - 1 : colIdx + 1;
              const nextCol = visibleEditableCols[nextIdx];
              if (nextCol && typeof row[nextCol.field] === 'number') {
                commitInlineEdit({ row, col: nextCol });
              } else {
                commitInlineEdit();
              }
            }
          }}
          className="h-6 w-12 border border-[#0078d7] bg-white px-1 text-right font-mono text-[12px] tabular-nums text-[#000] outline-none"
        />
      );
    }

    return (
      <button
        type="button"
        disabled={!hasValue}
        onClick={(e) => {
          e.stopPropagation();
          if (!hasValue) return;
          skipBlurCommitRef.current = false;
          setSelectedId(row.playerid);
          setEditingCell({
            playerId: row.playerid,
            col,
            originalValue: rawVal,
            value: String(rawVal),
          });
        }}
        title={hasValue ? `Clique para editar ${col.title} (Tab avança)` : 'Reinicie o servidor local para carregar este atributo'}
        className={`w-full px-1.5 py-0.5 text-right font-mono text-[12px] tabular-nums hover:bg-[#cce4f7] disabled:cursor-not-allowed disabled:text-[#aaa] disabled:hover:bg-transparent ${
          hasValue ? getRatingColorClass(rawVal, col.isAttribute, col.emphasize) : ''
        }`}
      >
        {hasValue ? rawVal : '—'}
      </button>
    );
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-white">
      {/* Barra de busca rápida e filtros no topo da grade */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#f5f6f7] px-2.5 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <label
            htmlFor="players-quick-search"
            className="whitespace-nowrap text-[12px] font-medium text-[#222]"
          >
            Busca rápida:
          </label>
          <div className="relative min-w-[220px] max-w-md flex-1">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
            <input
              ref={searchInputRef}
              id="players-quick-search"
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  applySearchNow();
                } else if (e.key === 'Escape' && searchInput) {
                  e.preventDefault();
                  e.stopPropagation();
                  setSearchInput('');
                  setSearchQuery('');
                  setPage(1);
                }
              }}
              placeholder="Nome ou ID do jogador (ex: Messi ou 158023)..."
              aria-label="Buscar jogador por nome ou ID"
              className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white pl-7 pr-16 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
            />
            {searchInput ? (
              <div className="absolute right-1 top-1/2 flex -translate-y-1/2 items-center gap-1">
                {isNumericSearch && (
                  <span className="font-mono text-[10px] font-semibold text-[#005a9e]">
                    ID
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setSearchInput('');
                    setSearchQuery('');
                    setPage(1);
                    searchInputRef.current?.focus();
                  }}
                  title="Limpar busca (Esc)"
                  aria-label="Limpar busca"
                  className="rounded-[2px] p-0.5 text-[#666] hover:bg-[#e5f1fb] hover:text-[#111]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <span
                className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 font-mono text-[10px] text-[#888]"
                aria-hidden="true"
              >
                Ctrl+F
              </span>
            )}
          </div>

          <select
            value={positionFilter}
            onChange={(e) => {
              setPage(1);
              setPositionFilter(e.target.value);
            }}
            aria-label="Filtrar por posição"
            className="h-7 rounded-[2px] border border-[#adadad] bg-white px-2 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
          >
            <option value="">Todas as posições</option>
            {POSITION_FULL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearAllFilters}
              className="h-7 whitespace-nowrap rounded-[2px] border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            >
              Limpar filtros
            </button>
          )}
        </div>

        <span className="whitespace-nowrap text-[11px] text-[#495057]">
          <strong className="font-mono tabular-nums text-[#111]">
            {total.toLocaleString('pt-BR')}
          </strong>{' '}
          {total === 1 ? 'jogador' : 'jogadores'}
          {searchQuery.trim() && (
            <span className="text-[#005a9e]">
              {' '}
              · filtro: &ldquo;{searchQuery.trim()}&rdquo;
            </span>
          )}
        </span>
      </div>

      {/* Abas clássicas de atributos da grade (estilo planilha / Creation Master) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#eceff2] px-2.5 pt-1">
        <div className="flex items-end gap-0.5 overflow-x-auto" role="tablist" aria-label="Grupos de atributos">
          {GROUP_TABS.map((g) => {
            const active = columnGroup === g.id;
            return (
              <button
                key={g.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setEditingCell(null);
                  setColumnGroup(g.id);
                }}
                className={`whitespace-nowrap border border-b-0 px-2.5 py-1 text-[11px] transition-colors ${
                  active
                    ? 'relative -mb-px border-[#adb5bd] bg-white font-semibold text-[#003c74]'
                    : 'border-transparent bg-transparent text-[#333] hover:bg-[#dfe6ee]'
                }`}
              >
                {g.label}
              </button>
            );
          })}
        </div>

        <span className="pb-1 text-[11px] text-[#555]">
          Clique em qualquer valor para editar · Tab avança · duplo clique abre ficha completa
        </span>
      </div>

      {error && (
        <div className="border-b border-[#dc2626] bg-[#fef2f2] px-3 py-2 text-[12px] text-[#991b1b]">
          {error}
        </div>
      )}

      {/* Grade tipo planilha Windows / DB Master */}
      <div className="min-h-0 flex-1 overflow-auto bg-white">
        <table className="w-full border-collapse text-left text-[12px]">
          <thead className="sticky top-0 z-20 bg-[#eceff2]">
            <tr className="text-[11px] font-semibold text-[#222]">
              <th className="sticky left-0 z-30 w-[68px] min-w-[68px] border-b border-r border-[#c8cdd3] bg-[#eceff2] px-2 py-1.5 text-right">
                ID
              </th>
              <th className="sticky left-[68px] z-30 min-w-[190px] border-b border-r border-[#c8cdd3] bg-[#eceff2] px-2.5 py-1.5">
                Nome
              </th>
              <th className="w-12 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">
                Pos
              </th>
              {showBioCols && (
                <>
                  <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nacionalidade</th>
                  <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Time</th>
                </>
              )}
              {visibleEditableCols.map((col) => (
                <th
                  key={col.field}
                  title={col.title}
                  className="w-14 min-w-[52px] border-b border-r border-[#c8cdd3] px-1.5 py-1.5 text-right"
                >
                  {col.shortLabel}
                </th>
              ))}
              {showBioCols && (
                <th className="w-12 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">
                  Pé
                </th>
              )}
              <th className="w-16 border-b border-[#c8cdd3] px-1.5 py-1.5 text-center">Ações</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: 14 }).map((_, idx) => (
                <tr key={idx} className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}>
                  <td colSpan={totalColSpan} className="border-b border-[#e2e6ea] px-2.5 py-1.5">
                    <div className="h-3.5 rounded-[2px] bg-[#e9ecef]" />
                  </td>
                </tr>
              ))
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={totalColSpan} className="px-6 py-14 text-center">
                  <p className="text-[13px] font-semibold text-[#1a1a1a]">
                    Nenhum jogador encontrado
                  </p>
                  <p className="mt-1 text-[12px] text-[#555]">
                    Ajuste o filtro ou gere novos jogadores no menu Ferramentas.
                  </p>
                  <button
                    type="button"
                    onClick={onOpenGenerator}
                    className="mt-3 border border-[#005a9e] bg-[#0078d7] px-3.5 py-1 text-[12px] text-white hover:bg-[#0063b1]"
                  >
                    Gerar jogador
                  </button>
                </td>
              </tr>
            ) : (
              items.map((row, idx) => {
                const isSelected = selectedId === row.playerid;
                const rowBg = isSelected
                  ? 'bg-[#cce4f7]'
                  : idx % 2 === 1
                    ? 'bg-[#f7f9fb]'
                    : 'bg-white';
                return (
                  <tr
                    key={row.playerid}
                    onClick={() => setSelectedId(row.playerid)}
                    onDoubleClick={() => setDrawerPlayer(row)}
                    className={`group h-7 cursor-default ${
                      isSelected ? 'bg-[#cce4f7] text-[#000]' : `${rowBg} hover:bg-[#e5f1fb]`
                    }`}
                  >
                    <td
                      className={`sticky left-0 z-10 w-[68px] min-w-[68px] whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-0.5 text-right font-mono text-[11px] tabular-nums text-[#555] ${
                        isSelected ? 'bg-[#cce4f7]' : `${rowBg} group-hover:bg-[#e5f1fb]`
                      }`}
                    >
                      {row.playerid}
                    </td>
                    <td
                      className={`sticky left-[68px] z-10 max-w-[230px] min-w-[190px] truncate border-b border-r border-[#e2e6ea] px-2.5 py-0.5 font-medium text-[#111] ${
                        isSelected ? 'bg-[#cce4f7]' : `${rowBg} group-hover:bg-[#e5f1fb]`
                      }`}
                    >
                      {row.nome_completo}
                      {(row.is_custom || row.is_modified) && (
                        <span className="ml-1.5 text-[11px] font-normal text-[#b45309]">
                          · {row.is_custom ? 'criado' : 'editado'}
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-0.5 text-center font-mono text-[11px] text-[#222]">
                      {formatPosition(row.posicao)}
                    </td>
                    {showBioCols && (
                      <>
                        <td className="max-w-[130px] truncate border-b border-r border-[#e2e6ea] px-2.5 py-0.5 text-[#333]">
                          {row.nacionalidade}
                        </td>
                        <td className="max-w-[175px] truncate border-b border-r border-[#e2e6ea] px-2.5 py-0.5 text-[#333]">
                          {row.time_principal || 'Sem clube'}
                        </td>
                      </>
                    )}
                    {visibleEditableCols.map((col, colIdx) => (
                      <td key={col.field} className="border-b border-r border-[#e2e6ea] p-0">
                        {renderInlineNumber(row, col, colIdx)}
                      </td>
                    ))}
                    {showBioCols && (
                      <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-0.5 text-center text-[#333]">
                        {formatFoot(row.pe_preferido)}
                      </td>
                    )}
                    <td className="whitespace-nowrap border-b border-[#e2e6ea] px-1 py-0.5 text-center">
                      <div className="inline-flex items-center gap-0.5">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDrawerPlayer(row);
                          }}
                          title="Editar todos os atributos"
                          aria-label={`Editar ${row.nome_completo}`}
                          className="rounded-[2px] p-1 text-[#333] hover:bg-[#b8d8f5]"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDeleteTarget(row);
                          }}
                          title="Excluir jogador"
                          aria-label={`Excluir ${row.nome_completo}`}
                          className="rounded-[2px] p-1 text-[#555] hover:bg-[#fee2e2] hover:text-[#b91c1c]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Paginação inferior compacta */}
      <div className="flex items-center justify-between border-t border-[#c5cbd3] bg-[#f5f6f7] px-2.5 py-1.5 text-[11px] text-[#333]">
        <span>
          Página <strong className="font-mono tabular-nums">{page}</strong> de{' '}
          <strong className="font-mono tabular-nums">{totalPages}</strong>
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1 || loading}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="inline-flex items-center gap-0.5 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Anterior
          </button>
          <button
            type="button"
            disabled={page >= totalPages || loading}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="inline-flex items-center gap-0.5 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:cursor-not-allowed disabled:opacity-45"
          >
            Próxima
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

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

      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar exclusão"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Confirmar exclusão
            </div>
            <div className="p-4 text-[12px] leading-relaxed text-[#222]">
              Excluir <strong>{deleteTarget.nome_completo}</strong> (ID{' '}
              <span className="font-mono tabular-nums">{deleteTarget.playerid}</span>) do projeto
              isolado? Os vínculos com times e nomes órfãos serão limpos automaticamente.
              <div className="mt-4 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={deleting}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmDelete}
                  disabled={deleting}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 text-[12px] text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deleting ? 'Excluindo...' : 'Excluir'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
