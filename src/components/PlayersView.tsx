import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  ChevronLeft,
  ChevronRight,
  Copy,
  Images,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Table2,
  Trash2,
  UserSquare2,
  X,
} from 'lucide-react';
import { formatFoot, formatPosition, POSITION_FULL_OPTIONS } from '../lib/fifa';
import {
  api,
  ApiError,
  type ClubSummary,
  type NationItem,
  type PlayerGridItem,
} from '../services/api';
import { MinifaceBatchModal } from './MinifaceBatchModal';
import { PlayerCm14Editor } from './PlayerCm14Editor';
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

  const [viewMode, setViewMode] = useState<'cm14' | 'grid'>('cm14');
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

  // Criação manual de jogador
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [nations, setNations] = useState<NationItem[]>([]);
  const [createClubSearch, setCreateClubSearch] = useState('');
  const [createClubs, setCreateClubs] = useState<ClubSummary[]>([]);
  const [creatingPlayer, setCreatingPlayer] = useState(false);
  const [createForm, setCreateForm] = useState({
    firstname: '',
    lastname: '',
    commonname: '',
    nationality: '54',
    idade: '21',
    preferredposition1: '25',
    overallrating: '72',
    potential: '82',
    height: '180',
    weight: '75',
    preferredfoot: '1',
    teamid: '',
    jerseynumber: '',
  });

  // Duplicar jogador
  const [duplicateTarget, setDuplicateTarget] = useState<PlayerGridItem | null>(null);
  const [duplicateName, setDuplicateName] = useState('');
  const [duplicateKeepClub, setDuplicateKeepClub] = useState(true);
  const [duplicating, setDuplicating] = useState(false);

  // Transferência rápida
  const [transferTarget, setTransferTarget] = useState<PlayerGridItem | null>(null);
  const [transferClubSearch, setTransferClubSearch] = useState('');
  const [transferClubs, setTransferClubs] = useState<ClubSummary[]>([]);
  const [transferDestId, setTransferDestId] = useState('');
  const [transferJersey, setTransferJersey] = useState('');
  const [transferring, setTransferring] = useState(false);

  const [showMinifaceBatch, setShowMinifaceBatch] = useState(false);
  const [faceBatchKey, setFaceBatchKey] = useState(0);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const requestIdRef = useRef(0);
  const skipBlurCommitRef = useRef(false);

  const anyModalOpen = Boolean(
    drawerPlayer ||
      deleteTarget ||
      showCreateModal ||
      duplicateTarget ||
      transferTarget ||
      showMinifaceBatch,
  );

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
      } else {
        setSelectedId((prev) => {
          if (prev && data.items.some((row) => row.playerid === prev)) return prev;
          return data.items.length > 0 ? data.items[0].playerid : prev;
        });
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
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f' && !anyModalOpen) {
        e.preventDefault();
        searchInputRef.current?.focus();
        searchInputRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [anyModalOpen]);

  // Carrega nações para o editor CM14 e modal de criação manual
  useEffect(() => {
    if ((!showCreateModal && viewMode !== 'cm14') || nations.length > 0) return;
    let cancelled = false;
    api
      .listNations(projectId)
      .then((list) => {
        if (!cancelled) setNations(list);
      })
      .catch(() => {
        if (!cancelled) setNations([]);
      });
    return () => {
      cancelled = true;
    };
  }, [showCreateModal, viewMode, nations.length, projectId]);

  // Busca clubes no modal de criação manual
  useEffect(() => {
    if (!showCreateModal) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.listClubs(projectId, {
          page: 1,
          pageSize: 40,
          search: createClubSearch.trim(),
        });
        if (!cancelled) setCreateClubs(res.items);
      } catch {
        if (!cancelled) setCreateClubs([]);
      }
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [showCreateModal, createClubSearch, projectId]);

  // Busca clubes no modal de transferência rápida
  useEffect(() => {
    if (!transferTarget) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.listClubs(projectId, {
          page: 1,
          pageSize: 40,
          search: transferClubSearch.trim(),
        });
        if (!cancelled) {
          const originId = transferTarget.teamid_principal ?? null;
          setTransferClubs(res.items.filter((c) => c.teamid !== originId));
        }
      } catch {
        if (!cancelled) setTransferClubs([]);
      }
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [transferTarget, transferClubSearch, projectId]);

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
      if (editingCell && !anyModalOpen) {
        e.preventDefault();
        commitInlineEdit();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [editingCell, anyModalOpen, commitInlineEdit]);

  const handleCreateManualPlayer = async () => {
    if (!createForm.firstname.trim() && !createForm.lastname.trim() && !createForm.commonname.trim()) {
      onNotify('error', 'Informe pelo menos nome, sobrenome ou apelido.');
      return;
    }
    const ovr = Number.parseInt(createForm.overallrating, 10);
    const pot = Number.parseInt(createForm.potential, 10);
    if (Number.isNaN(ovr) || ovr < 1 || ovr > 99 || Number.isNaN(pot) || pot < 1 || pot > 99) {
      onNotify('error', 'OVR e POT devem estar entre 1 e 99.');
      return;
    }
    const jerseyNum = createForm.jerseynumber.trim()
      ? Number.parseInt(createForm.jerseynumber.trim(), 10)
      : undefined;
    if (jerseyNum !== undefined && (Number.isNaN(jerseyNum) || jerseyNum < 1 || jerseyNum > 99)) {
      onNotify('error', 'O número da camisa deve estar entre 1 e 99.');
      return;
    }

    setCreatingPlayer(true);
    try {
      const created = await api.createManualPlayer(projectId, {
        firstname: createForm.firstname.trim(),
        lastname: createForm.lastname.trim(),
        commonname: createForm.commonname.trim() || undefined,
        nationality: Number.parseInt(createForm.nationality, 10) || 54,
        idade: Number.parseInt(createForm.idade, 10) || 21,
        preferredposition1: Number.parseInt(createForm.preferredposition1, 10) || 25,
        overallrating: ovr,
        potential: pot,
        height: Number.parseInt(createForm.height, 10) || 180,
        weight: Number.parseInt(createForm.weight, 10) || 75,
        preferredfoot: Number.parseInt(createForm.preferredfoot, 10) || 1,
        teamid: createForm.teamid ? Number.parseInt(createForm.teamid, 10) : null,
        ...(jerseyNum !== undefined ? { jerseynumber: jerseyNum } : {}),
      });
      onNotify(
        'success',
        `Jogador "${created.nome_completo}" criado (ID ${created.playerid}, OVR ${created.overallrating}).`,
      );
      setShowCreateModal(false);
      setCreateClubSearch('');
      setCreateForm({
        firstname: '',
        lastname: '',
        commonname: '',
        nationality: '54',
        idade: '21',
        preferredposition1: '25',
        overallrating: '72',
        potential: '82',
        height: '180',
        weight: '75',
        preferredfoot: '1',
        teamid: '',
        jerseynumber: '',
      });
      setSelectedId(created.playerid);
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao criar jogador.');
    } finally {
      setCreatingPlayer(false);
    }
  };

  const confirmDuplicate = async () => {
    if (!duplicateTarget) return;
    setDuplicating(true);
    try {
      const cloned = await api.duplicatePlayer(projectId, duplicateTarget.playerid, {
        nome: duplicateName.trim() || undefined,
        copiar_clube: duplicateKeepClub,
      });
      onNotify(
        'success',
        `Clone "${cloned.nome_completo}" criado com sucesso (ID ${cloned.playerid}).`,
      );
      setDuplicateTarget(null);
      setDuplicateName('');
      setSelectedId(cloned.playerid);
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao duplicar jogador.');
    } finally {
      setDuplicating(false);
    }
  };

  const confirmQuickTransfer = async () => {
    if (!transferTarget) return;
    const destId = Number.parseInt(transferDestId, 10);
    if (Number.isNaN(destId) || destId <= 0) {
      onNotify('error', 'Selecione o clube de destino.');
      return;
    }
    const jerseyNum = transferJersey.trim()
      ? Number.parseInt(transferJersey.trim(), 10)
      : undefined;
    if (jerseyNum !== undefined && (Number.isNaN(jerseyNum) || jerseyNum < 1 || jerseyNum > 99)) {
      onNotify('error', 'O número da camisa deve estar entre 1 e 99.');
      return;
    }
    setTransferring(true);
    try {
      const res = await api.transferPlayer(projectId, {
        playerid: transferTarget.playerid,
        from_teamid: transferTarget.teamid_principal ?? null,
        to_teamid: destId,
        ...(jerseyNum !== undefined ? { jerseynumber: jerseyNum } : {}),
      });
      const destName = transferClubs.find((c) => c.teamid === destId)?.teamname ?? `ID ${destId}`;
      onNotify(
        'success',
        `${transferTarget.nome_completo} transferido para ${destName}${
          res.jerseynumber ? ` (camisa nº ${res.jerseynumber})` : ''
        }.`,
      );
      setTransferTarget(null);
      setTransferClubSearch('');
      setTransferDestId('');
      setTransferJersey('');
      loadPlayers();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao transferir jogador.');
    } finally {
      setTransferring(false);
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

  const selectedPlayerRow = useMemo(
    () => items.find((r) => r.playerid === selectedId) ?? null,
    [items, selectedId],
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-[#f0f0f0]">
      {/* Barra seletora verde estilo Creation Master 14 */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#9ab886] bg-[#d8f1c7] px-2.5 py-1.5">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          <select
            value={selectedId ?? ''}
            onChange={(e) => setSelectedId(e.target.value ? Number(e.target.value) : null)}
            aria-label="Selecionar jogador"
            className="h-6 min-w-[200px] max-w-[260px] border border-[#7fa06b] bg-white px-1.5 text-[12px] font-medium text-[#111] outline-none focus:border-[#0078d7]"
          >
            {items.length === 0 ? (
              <option value="">Nenhum jogador</option>
            ) : (
              items.map((p) => (
                <option key={p.playerid} value={p.playerid}>
                  {p.nome_completo} ({formatPosition(p.posicao)} · {p.overallrating})
                </option>
              ))
            )}
          </select>

          <button
            type="button"
            onClick={loadPlayers}
            title="Atualizar lista"
            className="inline-flex h-6 w-6 items-center justify-center border border-[#7fa06b] bg-[#f4f8f1] text-[#2b5b1a] hover:bg-white"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>

          <div className="relative min-w-[190px] max-w-[260px] flex-1">
            <Search className="pointer-events-none absolute left-1.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#555]" />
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
              placeholder="Buscar nome ou ID (Ctrl+F)..."
              aria-label="Buscar jogador por nome ou ID"
              className="h-6 w-full border border-[#7fa06b] bg-white pl-6 pr-12 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
            />
            {searchInput ? (
              <div className="absolute right-1 top-1/2 flex -translate-y-1/2 items-center gap-0.5">
                {isNumericSearch && (
                  <span className="font-mono text-[10px] font-semibold text-[#005a9e]">ID</span>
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
                  className="p-0.5 text-[#666] hover:bg-[#e5f1fb] hover:text-[#111]"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            ) : null}
          </div>

          <span className="text-[11px] font-medium text-[#224117]">Filtro</span>
          <select
            value={positionFilter}
            onChange={(e) => {
              setPage(1);
              setPositionFilter(e.target.value);
            }}
            aria-label="Filtrar por posição"
            className="h-6 border border-[#7fa06b] bg-white px-1.5 text-[11px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
          >
            <option value="">Todas posições</option>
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
              className="h-6 whitespace-nowrap border border-[#7fa06b] bg-[#f4f8f1] px-2 text-[11px] text-[#111] hover:bg-white"
            >
              Limpar
            </button>
          )}

          {/* Ações rápidas sobre o jogador selecionado */}
          <button
            type="button"
            onClick={() => setShowCreateModal(true)}
            title="Criar novo jogador"
            className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2 text-[11px] font-medium text-white hover:bg-[#0063b1]"
          >
            <Plus className="h-3 w-3" />
            Novo
          </button>
          <button
            type="button"
            onClick={() => setShowMinifaceBatch(true)}
            title="Importar minifaces em lote (ZIP ou pasta)"
            className="inline-flex h-6 items-center gap-1 border border-[#7fa06b] bg-[#f4f8f1] px-2 text-[11px] text-[#111] hover:bg-white"
          >
            <Images className="h-3 w-3 text-[#005a9e]" />
            Minifaces (Lote)
          </button>
          {selectedPlayerRow && (
            <>
              <button
                type="button"
                onClick={() => {
                  setDuplicateTarget(selectedPlayerRow);
                  setDuplicateName(`${selectedPlayerRow.nome_completo} II`);
                  setDuplicateKeepClub(true);
                }}
                title="Duplicar jogador selecionado"
                className="inline-flex h-6 items-center gap-1 border border-[#7fa06b] bg-[#f4f8f1] px-2 text-[11px] text-[#111] hover:bg-white"
              >
                <Copy className="h-3 w-3" />
                Duplicar
              </button>
              <button
                type="button"
                onClick={() => {
                  setTransferTarget(selectedPlayerRow);
                  setTransferClubSearch('');
                  setTransferDestId('');
                  setTransferJersey('');
                }}
                title="Transferir jogador selecionado"
                className="inline-flex h-6 items-center gap-1 border border-[#7fa06b] bg-[#f4f8f1] px-2 text-[11px] text-[#111] hover:bg-white"
              >
                <ArrowLeftRight className="h-3 w-3" />
                Transferir
              </button>
              <button
                type="button"
                onClick={() => setDeleteTarget(selectedPlayerRow)}
                title="Excluir jogador selecionado"
                className="inline-flex h-6 items-center gap-1 border border-[#c98888] bg-[#fff5f5] px-2 text-[11px] text-[#991b1b] hover:bg-[#fee2e2]"
              >
                <Trash2 className="h-3 w-3" />
                Excluir
              </button>
            </>
          )}
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden whitespace-nowrap text-[11px] text-[#224117] sm:inline">
            <strong className="font-mono">{total.toLocaleString('pt-BR')}</strong> jog.
          </span>
          <div className="inline-flex overflow-hidden border border-[#7fa06b] bg-white">
            <button
              type="button"
              onClick={() => setViewMode('cm14')}
              className={`inline-flex h-6 items-center gap-1 px-2 text-[11px] transition-colors duration-150 ${
                viewMode === 'cm14'
                  ? 'bg-[#0078d7] font-semibold text-white'
                  : 'text-[#222] hover:bg-[#e5f1fb]'
              }`}
            >
              <UserSquare2 className="h-3 w-3" />
              Ficha CM14
            </button>
            <button
              type="button"
              onClick={() => setViewMode('grid')}
              className={`inline-flex h-6 items-center gap-1 border-l border-[#7fa06b] px-2 text-[11px] transition-colors duration-150 ${
                viewMode === 'grid'
                  ? 'bg-[#0078d7] font-semibold text-white'
                  : 'text-[#222] hover:bg-[#e5f1fb]'
              }`}
            >
              <Table2 className="h-3 w-3" />
              Grade rápida
            </button>
          </div>
        </div>
      </div>

      <div key={viewMode} className="subtab-fade flex min-h-0 flex-1 flex-col">
      {viewMode === 'cm14' ? (
        selectedId !== null ? (
          <PlayerCm14Editor
            key={`${selectedId}-${faceBatchKey}`}
            projectId={projectId}
            playerId={selectedId}
            nations={nations}
            onNotify={onNotify}
            onSaved={(msg) => {
              onNotify('success', msg);
              loadPlayers();
            }}
            onRequestTransfer={(pl) => {
              const displayName =
                pl.commonname || `${pl.firstname} ${pl.lastname}`.trim() || `ID ${pl.playerid}`;
              setTransferTarget({
                playerid: pl.playerid,
                nome_completo: displayName,
                overallrating: pl.overallrating,
                potential: pl.potential,
                posicao: pl.preferredposition1,
                nacionalidade: pl.nation_name || '',
                time_principal: pl.team?.teamname ?? null,
                teamid_principal: pl.team?.teamid ?? null,
                times: pl.team?.teamname ?? null,
                altura: pl.height,
                peso: pl.weight,
                pe_preferido: pl.preferredfoot,
                is_custom: Boolean(pl.is_custom),
                is_modified: Boolean(pl.is_modified),
              });
              setTransferClubSearch('');
              setTransferDestId('');
              setTransferJersey('');
            }}
          />
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center bg-[#f0f0f0] p-6 text-center text-[12px] text-[#555]">
            <p className="font-medium text-[#222]">
              {loading ? 'Carregando jogadores...' : 'Nenhum jogador encontrado.'}
            </p>
            {!loading && (
              <button
                type="button"
                onClick={onOpenGenerator}
                className="mt-3 border border-[#005a9e] bg-[#0078d7] px-3.5 py-1 text-[12px] text-white hover:bg-[#0063b1]"
              >
                Gerar jogador
              </button>
            )}
          </div>
        )
      ) : (
        <>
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
              <th className="w-28 border-b border-[#c8cdd3] px-1.5 py-1.5 text-center">Ações</th>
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
                            setTransferTarget(row);
                            setTransferClubSearch('');
                            setTransferDestId('');
                            setTransferJersey('');
                          }}
                          title="Transferir para outro clube"
                          aria-label={`Transferir ${row.nome_completo}`}
                          className="rounded-[2px] p-1 text-[#333] hover:bg-[#b8d8f5]"
                        >
                          <ArrowLeftRight className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDuplicateTarget(row);
                            setDuplicateName(`${row.nome_completo} II`);
                            setDuplicateKeepClub(true);
                          }}
                          title="Duplicar / clonar jogador"
                          aria-label={`Duplicar ${row.nome_completo}`}
                          className="rounded-[2px] p-1 text-[#333] hover:bg-[#b8d8f5]"
                        >
                          <Copy className="h-3.5 w-3.5" />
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
        </>
      )}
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
      {/* Modal Criar jogador manualmente */}
      {showCreateModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Novo jogador"
        >
          <div className="w-full max-w-lg border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>Novo jogador (criação manual)</span>
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Nome</label>
                  <input
                    type="text"
                    autoFocus
                    value={createForm.firstname}
                    onChange={(e) => setCreateForm({ ...createForm, firstname: e.target.value })}
                    placeholder="Ex: Lucas"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Sobrenome</label>
                  <input
                    type="text"
                    value={createForm.lastname}
                    onChange={(e) => setCreateForm({ ...createForm, lastname: e.target.value })}
                    placeholder="Ex: Silva"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Apelido (opc.)</label>
                  <input
                    type="text"
                    value={createForm.commonname}
                    onChange={(e) => setCreateForm({ ...createForm, commonname: e.target.value })}
                    placeholder="Ex: Luquinhas"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Nacionalidade</label>
                  <select
                    value={createForm.nationality}
                    onChange={(e) => setCreateForm({ ...createForm, nationality: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    {nations.length === 0 ? (
                      <option value="54">Brasil (54)</option>
                    ) : (
                      nations.map((n) => (
                        <option key={n.nationid} value={n.nationid}>
                          {n.nationname}
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Posição</label>
                  <select
                    value={createForm.preferredposition1}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, preferredposition1: e.target.value })
                    }
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    {POSITION_FULL_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Pé preferido</label>
                  <select
                    value={createForm.preferredfoot}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, preferredfoot: e.target.value })
                    }
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    <option value="1">Direito</option>
                    <option value="2">Esquerdo</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-5 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Idade</label>
                  <input
                    type="number"
                    min={15}
                    max={42}
                    value={createForm.idade}
                    onChange={(e) => setCreateForm({ ...createForm, idade: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">OVR</label>
                  <input
                    type="number"
                    min={1}
                    max={99}
                    value={createForm.overallrating}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, overallrating: e.target.value })
                    }
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">POT</label>
                  <input
                    type="number"
                    min={1}
                    max={99}
                    value={createForm.potential}
                    onChange={(e) => setCreateForm({ ...createForm, potential: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Alt (cm)</label>
                  <input
                    type="number"
                    min={150}
                    max={210}
                    value={createForm.height}
                    onChange={(e) => setCreateForm({ ...createForm, height: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Peso (kg)</label>
                  <input
                    type="number"
                    min={50}
                    max={120}
                    value={createForm.weight}
                    onChange={(e) => setCreateForm({ ...createForm, weight: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>

              <fieldset className="space-y-2 border border-[#c5cbd3] p-2.5">
                <legend className="px-1 text-[11px] font-semibold text-[#333]">
                  Clube inicial (opcional)
                </legend>
                <input
                  type="text"
                  value={createClubSearch}
                  onChange={(e) => setCreateClubSearch(e.target.value)}
                  placeholder="Filtrar clube por nome ou ID..."
                  className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                />
                <div className="grid grid-cols-[1fr_84px] gap-2">
                  <select
                    value={createForm.teamid}
                    onChange={(e) => setCreateForm({ ...createForm, teamid: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Sem clube (agente livre)</option>
                    {createClubs.map((c) => (
                      <option key={c.teamid} value={c.teamid}>
                        {c.teamname} ({c.league_name})
                      </option>
                    ))}
                  </select>
                  <input
                    type="number"
                    min={1}
                    max={99}
                    disabled={!createForm.teamid}
                    value={createForm.jerseynumber}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, jerseynumber: e.target.value })
                    }
                    placeholder="Camisa"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7] disabled:bg-[#eceff2]"
                  />
                </div>
              </fieldset>

              <div className="flex justify-end gap-2 border-t border-[#d0d5db] pt-3">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  disabled={creatingPlayer}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={handleCreateManualPlayer}
                  disabled={creatingPlayer}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {creatingPlayer ? 'Criando...' : 'Criar jogador'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal Duplicar / clonar jogador */}
      {duplicateTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Duplicar jogador"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>Duplicar jogador</span>
              <button
                type="button"
                onClick={() => setDuplicateTarget(null)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <p className="text-[#333]">
                Cria uma cópia completa de <strong>{duplicateTarget.nome_completo}</strong> (ID{' '}
                <span className="font-mono">{duplicateTarget.playerid}</span>) com todos os
                atributos e um novo ID seguro.
              </p>
              <div>
                <label className="mb-1 block font-medium text-[#222]">
                  Nome / apelido do clone
                </label>
                <input
                  type="text"
                  autoFocus
                  value={duplicateName}
                  onChange={(e) => setDuplicateName(e.target.value)}
                  placeholder={`${duplicateTarget.nome_completo} II`}
                  className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                />
              </div>
              <label className="flex items-center gap-2 text-[#222]">
                <input
                  type="checkbox"
                  checked={duplicateKeepClub}
                  onChange={(e) => setDuplicateKeepClub(e.target.checked)}
                />
                Manter no mesmo clube atual ({duplicateTarget.time_principal || 'Sem clube'})
              </label>
              <div className="flex justify-end gap-2 border-t border-[#d0d5db] pt-3">
                <button
                  type="button"
                  onClick={() => setDuplicateTarget(null)}
                  disabled={duplicating}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmDuplicate}
                  disabled={duplicating}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {duplicating ? 'Duplicando...' : 'Duplicar'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal Transferência rápida */}
      {transferTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Transferir jogador"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>Transferir jogador</span>
              <button
                type="button"
                onClick={() => setTransferTarget(null)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <div className="border border-[#c5cbd3] bg-white px-2.5 py-2">
                <div className="font-semibold text-[#111]">{transferTarget.nome_completo}</div>
                <div className="text-[11px] text-[#555]">
                  Clube atual: <strong>{transferTarget.time_principal || 'Sem clube'}</strong> · OVR{' '}
                  {transferTarget.overallrating}
                </div>
              </div>
              <div>
                <label className="mb-1 block font-medium text-[#222]">Buscar clube de destino</label>
                <input
                  type="text"
                  autoFocus
                  value={transferClubSearch}
                  onChange={(e) => setTransferClubSearch(e.target.value)}
                  placeholder="Digite o nome ou ID do clube..."
                  className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                />
              </div>
              <div className="grid grid-cols-[1fr_92px] gap-2">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Clube de destino</label>
                  <select
                    value={transferDestId}
                    onChange={(e) => setTransferDestId(e.target.value)}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Selecione um clube...</option>
                    {transferClubs.map((c) => (
                      <option key={c.teamid} value={c.teamid}>
                        {c.teamname} ({c.league_name})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Camisa (opc.)</label>
                  <input
                    type="number"
                    min={1}
                    max={99}
                    value={transferJersey}
                    onChange={(e) => setTransferJersey(e.target.value)}
                    placeholder="Auto"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 border-t border-[#d0d5db] pt-3">
                <button
                  type="button"
                  onClick={() => setTransferTarget(null)}
                  disabled={transferring}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmQuickTransfer}
                  disabled={transferring || !transferDestId}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {transferring ? 'Transferindo...' : 'Confirmar transferência'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {showMinifaceBatch && (
        <MinifaceBatchModal
          projectId={projectId}
          onClose={() => setShowMinifaceBatch(false)}
          onNotify={onNotify}
          onImported={() => {
            setFaceBatchKey((k) => k + 1);
            loadPlayers();
          }}
        />
      )}
    </div>
  );
}
