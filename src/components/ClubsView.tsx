import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  ImagePlus,
  Plus,
  Save,
  Search,
  Shield,
  Shirt,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { formatPosition } from '../lib/fifa';
import {
  api,
  ApiError,
  type ClubDetail,
  type ClubKit,
  type ClubSummary,
  type KitPattern,
  type KitType,
  type LeagueItem,
  type NationItem,
} from '../services/api';
import { KitPreviewSvg } from './KitPreviewSvg';

interface ClubsViewProps {
  projectId: string;
  initialLeagueId?: number | null;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

type DetailTab = 'geral' | 'logo' | 'kits' | 'elenco';

const KIT_LABELS: Array<{ id: KitType; label: string }> = [
  { id: 'home', label: 'Casa (Home)' },
  { id: 'away', label: 'Fora (Away)' },
  { id: 'gk', label: 'Goleiro (GK)' },
  { id: 'third', label: '3º Uniforme' },
];

const PATTERN_OPTIONS: Array<{ value: KitPattern; label: string }> = [
  { value: 'solid', label: 'Lisa' },
  { value: 'stripes_v', label: 'Listras verticais' },
  { value: 'stripes_h', label: 'Listras horizontais' },
  { value: 'sash', label: 'Faixa diagonal' },
  { value: 'halves', label: 'Metades' },
  { value: 'sleeves', label: 'Mangas contrastantes' },
];

const PAGE_SIZE = 30;

export function ClubsView({ projectId, initialLeagueId = null, onNotify }: ClubsViewProps) {
  const [leagues, setLeagues] = useState<LeagueItem[]>([]);
  const [nations, setNations] = useState<NationItem[]>([]);
  const [leagueFilter, setLeagueFilter] = useState<string>(
    initialLeagueId !== null ? String(initialLeagueId) : '',
  );
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);

  const [clubs, setClubs] = useState<ClubSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loadingList, setLoadingList] = useState(true);

  const [selectedTeamId, setSelectedTeamId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ClubDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>('geral');

  // Form geral do clube selecionado
  const [clubForm, setClubForm] = useState({
    teamname: '',
    teamnameabbr: '',
    leagueid: '',
    nationid: '',
    transferbudget: '0',
    domesticprestige: '10',
    internationalprestige: '5',
  });
  const [savingClub, setSavingClub] = useState(false);

  // Uniforme selecionado
  const [activeKitType, setActiveKitType] = useState<KitType>('home');
  const [kitDraft, setKitDraft] = useState<ClubKit | null>(null);
  const [savingKit, setSavingKit] = useState(false);
  const [uploadingImage, setUploadingImage] = useState(false);

  // Criar clube modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createForm, setCreateForm] = useState({
    teamname: '',
    teamnameabbr: '',
    leagueid: initialLeagueId !== null ? String(initialLeagueId) : '',
    nationid: '54',
    transferbudget: '5000000',
    domesticprestige: '12',
    internationalprestige: '6',
    teamid: '',
  });
  const [creating, setCreating] = useState(false);

  // Remover clube modal
  const [deleteTarget, setDeleteTarget] = useState<ClubDetail | null>(null);
  const [deleting, setDeleting] = useState(false);

  const searchRef = useRef<HTMLInputElement | null>(null);
  const logoInputRef = useRef<HTMLInputElement | null>(null);
  const kitImageInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (initialLeagueId !== null) {
      setLeagueFilter(String(initialLeagueId));
      setPage(1);
    }
  }, [initialLeagueId]);

  const loadMeta = useCallback(async () => {
    try {
      const [lgList, natList] = await Promise.all([
        api.listLeagues(projectId),
        api.listNations(projectId),
      ]);
      setLeagues(lgList);
      setNations(natList);
    } catch {
      // silencioso; lista de clubes exibirá erro caso offline
    }
  }, [projectId]);

  useEffect(() => {
    loadMeta();
  }, [loadMeta]);

  const loadClubs = useCallback(async () => {
    setLoadingList(true);
    try {
      const data = await api.listClubs(projectId, {
        page,
        pageSize: PAGE_SIZE,
        search: searchQuery,
        leagueId: leagueFilter === '' ? null : Number(leagueFilter),
      });
      setClubs(data.items);
      setTotal(data.total);
      setSelectedTeamId((prev) => {
        if (prev && data.items.some((c) => c.teamid === prev)) return prev;
        return data.items.length > 0 ? data.items[0].teamid : null;
      });
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao carregar clubes.');
    } finally {
      setLoadingList(false);
    }
  }, [projectId, page, searchQuery, leagueFilter, onNotify]);

  useEffect(() => {
    loadClubs();
  }, [loadClubs]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setPage(1);
      setSearchQuery(searchInput);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f' && !showCreateModal) {
        e.preventDefault();
        searchRef.current?.focus();
        searchRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showCreateModal]);

  const loadClubDetail = useCallback(
    async (teamid: number) => {
      setLoadingDetail(true);
      try {
        const d = await api.getClub(projectId, teamid);
        setDetail(d);
        setClubForm({
          teamname: d.teamname,
          teamnameabbr: d.teamnameabbr,
          leagueid: d.leagueid ? String(d.leagueid) : '',
          nationid: d.nationid ? String(d.nationid) : '',
          transferbudget: String(d.transferbudget),
          domesticprestige: String(d.domesticprestige),
          internationalprestige: String(d.internationalprestige),
        });
        const kit = d.kits.find((k) => k.kit_type === activeKitType) ?? d.kits[0] ?? null;
        setKitDraft(kit ? { ...kit } : null);
      } catch (err) {
        onNotify('error', err instanceof ApiError ? err.message : 'Erro ao abrir clube.');
      } finally {
        setLoadingDetail(false);
      }
    },
    [projectId, activeKitType, onNotify],
  );

  useEffect(() => {
    if (selectedTeamId !== null) {
      loadClubDetail(selectedTeamId);
    } else {
      setDetail(null);
      setKitDraft(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedTeamId, projectId]);

  useEffect(() => {
    if (!detail) return;
    const kit = detail.kits.find((k) => k.kit_type === activeKitType);
    if (kit) setKitDraft({ ...kit });
  }, [activeKitType, detail]);

  const handleSaveClub = useCallback(async () => {
    if (!detail) return;
    const name = clubForm.teamname.trim();
    if (!name) {
      onNotify('error', 'Informe o nome do clube.');
      return;
    }
    setSavingClub(true);
    try {
      const updated = await api.updateClub(projectId, detail.teamid, {
        teamname: name,
        teamnameabbr: clubForm.teamnameabbr.trim().toUpperCase(),
        leagueid: clubForm.leagueid ? Number(clubForm.leagueid) : null,
        nationid: clubForm.nationid ? Number(clubForm.nationid) : null,
        transferbudget: Math.max(0, Number(clubForm.transferbudget) || 0),
        domesticprestige: Math.max(1, Math.min(20, Number(clubForm.domesticprestige) || 1)),
        internationalprestige: Math.max(1, Math.min(20, Number(clubForm.internationalprestige) || 1)),
      });
      setDetail(updated);
      setClubs((prev) =>
        prev.map((c) =>
          c.teamid === updated.teamid
            ? {
                ...c,
                teamname: updated.teamname,
                teamnameabbr: updated.teamnameabbr,
                leagueid: updated.leagueid,
                league_name: updated.league_name,
                nationid: updated.nationid,
                nation_name: updated.nation_name,
                domesticprestige: updated.domesticprestige,
                internationalprestige: updated.internationalprestige,
                transferbudget: updated.transferbudget,
                is_modified: true,
              }
            : c,
        ),
      );
      onNotify('success', `Clube "${updated.teamname}" salvo.`);
      loadMeta();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar clube.');
    } finally {
      setSavingClub(false);
    }
  }, [clubForm, detail, loadMeta, onNotify, projectId]);

  const handleSaveKit = useCallback(async () => {
    if (!detail || !kitDraft) return;
    setSavingKit(true);
    try {
      const saved = await api.updateKit(projectId, detail.teamid, kitDraft.kit_type, {
        color1: kitDraft.color1,
        color2: kitDraft.color2,
        color3: kitDraft.color3,
        collar_type: kitDraft.collar_type,
        pattern: kitDraft.pattern,
        number_color: kitDraft.number_color,
        name_color: kitDraft.name_color,
      });
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              kits: prev.kits.map((k) => (k.kit_type === saved.kit_type ? saved : k)),
            }
          : prev,
      );
      setKitDraft({ ...saved });
      onNotify('success', `Uniforme (${kitDraft.kit_type}) de ${detail.teamname} salvo.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar uniforme.');
    } finally {
      setSavingKit(false);
    }
  }, [detail, kitDraft, onNotify, projectId]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (showCreateModal || !detail) return;
      if (detailTab === 'geral' && !savingClub) {
        e.preventDefault();
        handleSaveClub();
      } else if (detailTab === 'kits' && kitDraft && !savingKit) {
        e.preventDefault();
        handleSaveKit();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [showCreateModal, detail, detailTab, savingClub, savingKit, kitDraft, handleSaveClub, handleSaveKit]);

  const handleLogoUpload = async (file: File) => {
    if (!detail) return;
    setUploadingImage(true);
    try {
      const res = await api.uploadClubLogo(projectId, detail.teamid, file);
      setDetail((prev) => (prev ? { ...prev, has_logo: true, logo_url: res.logo_url } : prev));
      setClubs((prev) =>
        prev.map((c) => (c.teamid === detail.teamid ? { ...c, has_logo: true, logo_url: res.logo_url } : c)),
      );
      onNotify('success', `Logo de "${detail.teamname}" atualizado.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar logo.');
    } finally {
      setUploadingImage(false);
      if (logoInputRef.current) logoInputRef.current.value = '';
    }
  };

  const handleLogoDelete = async () => {
    if (!detail) return;
    setUploadingImage(true);
    try {
      await api.deleteClubLogo(projectId, detail.teamid);
      setDetail((prev) => (prev ? { ...prev, has_logo: false, logo_url: null } : prev));
      setClubs((prev) =>
        prev.map((c) => (c.teamid === detail.teamid ? { ...c, has_logo: false, logo_url: null } : c)),
      );
      onNotify('success', `Logo customizado de "${detail.teamname}" removido.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover logo.');
    } finally {
      setUploadingImage(false);
    }
  };

  const handleKitImageUpload = async (file: File) => {
    if (!detail || !kitDraft) return;
    setUploadingImage(true);
    try {
      const saved = await api.uploadKitImage(projectId, detail.teamid, kitDraft.kit_type, file);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              kits: prev.kits.map((k) => (k.kit_type === saved.kit_type ? saved : k)),
            }
          : prev,
      );
      setKitDraft({ ...saved });
      onNotify('success', `Imagem do uniforme (${saved.kit_type}) atualizada.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar imagem do uniforme.');
    } finally {
      setUploadingImage(false);
      if (kitImageInputRef.current) kitImageInputRef.current.value = '';
    }
  };

  const handleKitImageDelete = async () => {
    if (!detail || !kitDraft) return;
    setUploadingImage(true);
    try {
      await api.deleteKitImage(projectId, detail.teamid, kitDraft.kit_type);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              kits: prev.kits.map((k) =>
                k.kit_type === kitDraft.kit_type ? { ...k, has_image: false, image_url: null } : k,
              ),
            }
          : prev,
      );
      setKitDraft((prev) => (prev ? { ...prev, has_image: false, image_url: null } : prev));
      onNotify('success', 'Textura customizada do uniforme removida.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover imagem do uniforme.');
    } finally {
      setUploadingImage(false);
    }
  };

  const handleCreateClub = async () => {
    const name = createForm.teamname.trim();
    if (!name) {
      onNotify('error', 'Informe o nome do clube.');
      return;
    }
    setCreating(true);
    try {
      const created = await api.createClub(projectId, {
        teamname: name,
        teamnameabbr: createForm.teamnameabbr.trim().toUpperCase(),
        leagueid: createForm.leagueid ? Number(createForm.leagueid) : null,
        nationid: createForm.nationid ? Number(createForm.nationid) : null,
        transferbudget: Math.max(0, Number(createForm.transferbudget) || 0),
        domesticprestige: Math.max(1, Math.min(20, Number(createForm.domesticprestige) || 10)),
        internationalprestige: Math.max(1, Math.min(20, Number(createForm.internationalprestige) || 5)),
        ...(createForm.teamid.trim() ? { teamid: Number(createForm.teamid.trim()) } : {}),
      });
      setShowCreateModal(false);
      setCreateForm({
        teamname: '',
        teamnameabbr: '',
        leagueid: leagueFilter,
        nationid: '54',
        transferbudget: '5000000',
        domesticprestige: '12',
        internationalprestige: '6',
        teamid: '',
      });
      onNotify('success', `Clube "${created.teamname}" adicionado (ID ${created.teamid}).`);
      await loadClubs();
      await loadMeta();
      setSelectedTeamId(created.teamid);
      setDetailTab('logo');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao criar clube.');
    } finally {
      setCreating(false);
    }
  };

  const confirmDeleteClub = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api.deleteClub(projectId, deleteTarget.teamid);
      onNotify(
        'success',
        `Clube "${deleteTarget.teamname}" removido (${res.jogadores_desvinculados} jogador(es) ficaram sem clube).`,
      );
      setDeleteTarget(null);
      setSelectedTeamId(null);
      setDetail(null);
      loadClubs();
      loadMeta();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover clube.');
    } finally {
      setDeleting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 lg:flex-row">
      {/* Painel esquerdo: lista de clubes */}
      <div className="flex min-h-[300px] w-full flex-col border border-[#adb5bd] bg-white lg:w-[360px] lg:shrink-0">
        <div className="space-y-2 border-b border-[#c5cbd3] bg-[#f5f6f7] p-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-semibold text-[#1a1f26]">
              Clubes ({total.toLocaleString('pt-BR')})
            </span>
            <button
              type="button"
              onClick={() => {
                setCreateForm((prev) => ({ ...prev, leagueid: leagueFilter }));
                setShowCreateModal(true);
              }}
              className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2.5 text-[11px] font-medium text-white hover:bg-[#0063b1]"
            >
              <Plus className="h-3 w-3" />
              Novo clube
            </button>
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
            <input
              ref={searchRef}
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Buscar clube ou ID (Ctrl+F)..."
              className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white pl-7 pr-6 text-[12px] outline-none focus:border-[#0078d7]"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setSearchQuery('');
                  setPage(1);
                }}
                aria-label="Limpar busca de clubes"
                className="absolute right-1 top-1/2 -translate-y-1/2 p-0.5 text-[#666] hover:bg-[#e5f1fb]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <select
            value={leagueFilter}
            onChange={(e) => {
              setPage(1);
              setLeagueFilter(e.target.value);
            }}
            aria-label="Filtrar clubes por liga"
            className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
          >
            <option value="">Todas as ligas</option>
            <option value="0">Sem liga</option>
            {leagues.map((lg) => (
              <option key={lg.leagueid} value={lg.leagueid}>
                {lg.leaguename} ({lg.club_count})
              </option>
            ))}
          </select>
        </div>

        <div className="min-h-0 flex-1 overflow-auto bg-white">
          {loadingList ? (
            <div className="space-y-1.5 p-2.5">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="h-9 rounded-[2px] bg-[#eceff2]" />
              ))}
            </div>
          ) : clubs.length === 0 ? (
            <div className="px-4 py-10 text-center text-[12px] text-[#555]">
              Nenhum clube encontrado.
            </div>
          ) : (
            <ul className="divide-y divide-[#e2e6ea]">
              {clubs.map((c) => {
                const selected = c.teamid === selectedTeamId;
                return (
                  <li key={c.teamid}>
                    <button
                      type="button"
                      onClick={() => setSelectedTeamId(c.teamid)}
                      className={`flex w-full items-center gap-2.5 px-2.5 py-1.5 text-left text-[12px] ${
                        selected ? 'bg-[#cce4f7] text-[#000]' : 'hover:bg-[#e5f1fb]'
                      }`}
                    >
                      <div className="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-[2px] border border-[#c8cdd3] bg-white">
                        {c.logo_url ? (
                          <img src={c.logo_url} alt="" className="h-6 w-6 object-contain" />
                        ) : (
                          <span className="font-mono text-[10px] font-semibold text-[#555]">
                            {(c.teamnameabbr || c.teamname).slice(0, 3).toUpperCase()}
                          </span>
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium">
                          {c.teamname}
                          {(c.is_custom || c.is_modified) && (
                            <span className="ml-1 text-[10px] font-normal text-[#b45309]">
                              · {c.is_custom ? 'criado' : 'editado'}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-[#555]">
                          {c.league_name} · ID {c.teamid} · {c.player_count} jog.
                        </div>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-[#c5cbd3] bg-[#f5f6f7] px-2 py-1 text-[11px] text-[#333]">
          <span>
            Pág. <strong className="font-mono">{page}</strong>/{totalPages}
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={page <= 1 || loadingList}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="border border-[#adadad] bg-[#e1e1e1] px-1.5 py-0.5 hover:bg-[#e5f1fb] disabled:opacity-45"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={page >= totalPages || loadingList}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="border border-[#adadad] bg-[#e1e1e1] px-1.5 py-0.5 hover:bg-[#e5f1fb] disabled:opacity-45"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Painel direito: editor do clube selecionado */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col border border-[#adb5bd] bg-white">
        {!detail ? (
          <div className="flex flex-1 flex-col items-center justify-center bg-[#f8f9fa] p-6 text-center text-[12px] text-[#555]">
            <Shield className="mb-2 h-8 w-8 text-[#9aa5b1]" />
            {loadingDetail ? 'Carregando clube...' : 'Selecione um clube à esquerda ou crie um novo.'}
          </div>
        ) : (
          <>
            {/* Cabeçalho do clube */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-2">
              <div className="flex min-w-0 items-center gap-2.5">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                  {detail.logo_url ? (
                    <img src={detail.logo_url} alt={detail.teamname} className="h-8 w-8 object-contain" />
                  ) : (
                    <Shield className="h-5 w-5 text-[#7a8694]" />
                  )}
                </div>
                <div className="min-w-0">
                  <h2 className="truncate text-[13px] font-semibold text-[#1a1f26]">
                    {detail.teamname}
                  </h2>
                  <p className="truncate text-[11px] text-[#495057]">
                    ID <span className="font-mono">{detail.teamid}</span> · {detail.league_name} ·{' '}
                    {detail.squad.length} atleta(s) no elenco
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setDeleteTarget(detail)}
                className="inline-flex h-7 items-center gap-1 border border-[#c5cbd3] bg-white px-2.5 text-[11px] text-[#b91c1c] hover:border-[#dc2626] hover:bg-[#fef2f2]"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Remover clube
              </button>
            </div>

            {/* Abas internas estilo Creation Master */}
            <div className="flex items-end gap-0.5 border-b border-[#c5cbd3] bg-[#eceff2] px-2.5 pt-1">
              {(
                [
                  { id: 'geral', label: 'Geral', icon: Shield },
                  { id: 'logo', label: 'Escudo / Logo', icon: ImagePlus },
                  { id: 'kits', label: 'Uniformes (Kits)', icon: Shirt },
                  { id: 'elenco', label: `Elenco (${detail.squad.length})`, icon: Users },
                ] as const
              ).map(({ id, label, icon: Icon }) => {
                const active = detailTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setDetailTab(id)}
                    className={`inline-flex items-center gap-1.5 whitespace-nowrap border border-b-0 px-3 py-1.5 text-[12px] ${
                      active
                        ? 'relative -mb-px border-[#adb5bd] bg-white font-semibold text-[#003c74]'
                        : 'border-transparent text-[#333] hover:bg-[#dfe6ee]'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {label}
                  </button>
                );
              })}
            </div>

            {/* Conteúdo da aba */}
            <div className="min-h-0 flex-1 overflow-auto p-4 text-[12px]">
              {detailTab === 'geral' && (
                <div className="max-w-2xl space-y-4">
                  <fieldset className="space-y-3 border border-[#c5cbd3] p-3.5">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                      Dados do clube
                    </legend>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div className="sm:col-span-2">
                        <label className="mb-1 block font-medium text-[#222]">Nome do clube</label>
                        <input
                          type="text"
                          value={clubForm.teamname}
                          onChange={(e) => setClubForm({ ...clubForm, teamname: e.target.value })}
                          className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">Sigla</label>
                        <input
                          type="text"
                          maxLength={10}
                          value={clubForm.teamnameabbr}
                          onChange={(e) =>
                            setClubForm({ ...clubForm, teamnameabbr: e.target.value.toUpperCase() })
                          }
                          className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono uppercase outline-none focus:border-[#0078d7]"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">Liga</label>
                        <select
                          value={clubForm.leagueid}
                          onChange={(e) => setClubForm({ ...clubForm, leagueid: e.target.value })}
                          className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                        >
                          <option value="">Sem liga</option>
                          {leagues.map((lg) => (
                            <option key={lg.leagueid} value={lg.leagueid}>
                              {lg.leaguename}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">País</label>
                        <select
                          value={clubForm.nationid}
                          onChange={(e) => setClubForm({ ...clubForm, nationid: e.target.value })}
                          className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                        >
                          <option value="">Sem país</option>
                          {nations.map((n) => (
                            <option key={n.nationid} value={n.nationid}>
                              {n.nationname}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">Orçamento (€)</label>
                        <input
                          type="number"
                          min={0}
                          value={clubForm.transferbudget}
                          onChange={(e) =>
                            setClubForm({ ...clubForm, transferbudget: e.target.value })
                          }
                          className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">
                          Prestígio nacional (1–20)
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={20}
                          value={clubForm.domesticprestige}
                          onChange={(e) =>
                            setClubForm({ ...clubForm, domesticprestige: e.target.value })
                          }
                          className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-medium text-[#222]">
                          Prestígio internacional (1–20)
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={20}
                          value={clubForm.internationalprestige}
                          onChange={(e) =>
                            setClubForm({ ...clubForm, internationalprestige: e.target.value })
                          }
                          className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                        />
                      </div>
                    </div>
                  </fieldset>

                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveClub}
                      disabled={savingClub}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <Save className="h-3.5 w-3.5" />
                      {savingClub ? 'Salvando...' : 'Salvar clube (Ctrl+S)'}
                    </button>
                  </div>
                </div>
              )}

              {detailTab === 'logo' && (
                <div className="max-w-2xl space-y-4">
                  <fieldset className="border border-[#c5cbd3] p-4">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                      Escudo / Logo do clube
                    </legend>
                    <div className="flex flex-wrap items-center gap-6">
                      <div className="flex h-36 w-36 items-center justify-center border border-[#9aa5b1] bg-[#f5f6f7]">
                        {detail.logo_url ? (
                          <img
                            src={detail.logo_url}
                            alt={`Escudo de ${detail.teamname}`}
                            className="h-32 w-32 object-contain"
                          />
                        ) : (
                          <div className="text-center text-[11px] text-[#666]">
                            <Shield className="mx-auto mb-1 h-8 w-8 text-[#9aa5b1]" />
                            Sem logo customizado
                          </div>
                        )}
                      </div>

                      <div className="min-w-[220px] flex-1 space-y-3">
                        <p className="text-[12px] text-[#333]">
                          Envie uma imagem <strong>PNG com fundo transparente</strong> (ou JPG/WEBP,
                          até 5 MB). Recomendado: 256×256 px.
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            ref={logoInputRef}
                            type="file"
                            accept="image/png,image/jpeg,image/webp"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleLogoUpload(f);
                            }}
                          />
                          <button
                            type="button"
                            disabled={uploadingImage}
                            onClick={() => logoInputRef.current?.click()}
                            className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                          >
                            <ImagePlus className="h-3.5 w-3.5" />
                            {uploadingImage ? 'Enviando...' : 'Escolher imagem...'}
                          </button>
                          {detail.has_logo && (
                            <button
                              type="button"
                              disabled={uploadingImage}
                              onClick={handleLogoDelete}
                              className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-3 text-[12px] text-[#111] hover:border-[#dc2626] hover:bg-[#fef2f2] hover:text-[#b91c1c]"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              Remover logo
                            </button>
                          )}
                        </div>
                        <p className="text-[11px] text-[#555]">
                          A imagem fica salva dentro deste projeto isolado (pasta de assets do
                          projeto), preservando o FIFA 14 original intacto.
                        </p>
                      </div>
                    </div>
                  </fieldset>
                </div>
              )}

              {detailTab === 'kits' && kitDraft && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-1">
                    {KIT_LABELS.map((kt) => (
                      <button
                        key={kt.id}
                        type="button"
                        onClick={() => setActiveKitType(kt.id)}
                        className={`border px-3 py-1 text-[12px] ${
                          activeKitType === kt.id
                            ? 'border-[#0078d7] bg-[#dcebfa] font-semibold text-[#003c74]'
                            : 'border-[#c5cbd3] bg-[#f5f6f7] text-[#333] hover:bg-[#e5f1fb]'
                        }`}
                      >
                        {kt.label}
                      </button>
                    ))}
                  </div>

                  <div className="grid grid-cols-1 gap-4 xl:grid-cols-[260px_1fr]">
                    {/* Prévia visual */}
                    <fieldset className="flex flex-col items-center justify-between gap-3 border border-[#c5cbd3] bg-[#f8f9fa] p-3">
                      <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                        Prévia ao vivo
                      </legend>
                      <KitPreviewSvg
                        color1={kitDraft.color1}
                        color2={kitDraft.color2}
                        color3={kitDraft.color3}
                        numberColor={kitDraft.number_color}
                        pattern={kitDraft.pattern}
                        collarType={kitDraft.collar_type}
                        logoUrl={detail.logo_url}
                      />
                      {kitDraft.image_url && (
                        <div className="w-full border border-[#c5cbd3] bg-white p-2 text-center">
                          <p className="mb-1 text-[11px] font-medium text-[#333]">
                            Textura customizada salva
                          </p>
                          <img
                            src={kitDraft.image_url}
                            alt={`Textura ${kitDraft.kit_type}`}
                            className="mx-auto max-h-28 object-contain"
                          />
                        </div>
                      )}
                    </fieldset>

                    {/* Controles de cores, estampa e imagem */}
                    <div className="space-y-4">
                      <fieldset className="space-y-3 border border-[#c5cbd3] p-3.5">
                        <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                          Cores e estilo do uniforme
                        </legend>
                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                          {(
                            [
                              ['color1', 'Cor principal'],
                              ['color2', 'Secundária'],
                              ['color3', 'Calção/Barra'],
                              ['number_color', 'Número'],
                              ['name_color', 'Nome costas'],
                            ] as const
                          ).map(([field, label]) => (
                            <label key={field} className="block">
                              <span className="mb-1 block text-[11px] font-medium text-[#222]">
                                {label}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <input
                                  type="color"
                                  value={kitDraft[field]}
                                  onChange={(e) =>
                                    setKitDraft({ ...kitDraft, [field]: e.target.value })
                                  }
                                  className="h-7 w-9 cursor-pointer border border-[#adadad] bg-white p-0.5"
                                />
                                <span className="font-mono text-[10px] uppercase text-[#555]">
                                  {kitDraft[field]}
                                </span>
                              </div>
                            </label>
                          ))}
                        </div>

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                          <div>
                            <label className="mb-1 block font-medium text-[#222]">
                              Estampa / Desenho
                            </label>
                            <select
                              value={kitDraft.pattern}
                              onChange={(e) =>
                                setKitDraft({
                                  ...kitDraft,
                                  pattern: e.target.value as KitPattern,
                                })
                              }
                              className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                            >
                              {PATTERN_OPTIONS.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="mb-1 block font-medium text-[#222]">
                              Modelo de gola (0–10)
                            </label>
                            <input
                              type="number"
                              min={0}
                              max={10}
                              value={kitDraft.collar_type}
                              onChange={(e) =>
                                setKitDraft({
                                  ...kitDraft,
                                  collar_type: Math.max(0, Math.min(10, Number(e.target.value) || 0)),
                                })
                              }
                              className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                            />
                          </div>
                        </div>

                        <div className="flex justify-end pt-1">
                          <button
                            type="button"
                            onClick={handleSaveKit}
                            disabled={savingKit}
                            className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                          >
                            <Save className="h-3.5 w-3.5" />
                            {savingKit ? 'Salvando...' : 'Salvar uniforme (Ctrl+S)'}
                          </button>
                        </div>
                      </fieldset>

                      <fieldset className="space-y-2 border border-[#c5cbd3] p-3.5">
                        <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                          Textura / Imagem do uniforme (opcional)
                        </legend>
                        <p className="text-[11px] text-[#555]">
                          Importe a imagem PNG/JPG/WEBP da camisa (ex.: template de mod para FIFA
                          14, até 5 MB). Fica vinculada a este projeto isolado.
                        </p>
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <input
                            ref={kitImageInputRef}
                            type="file"
                            accept="image/png,image/jpeg,image/webp"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleKitImageUpload(f);
                            }}
                          />
                          <button
                            type="button"
                            disabled={uploadingImage}
                            onClick={() => kitImageInputRef.current?.click()}
                            className="inline-flex h-7 items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-3 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                          >
                            <ImagePlus className="h-3.5 w-3.5" />
                            {uploadingImage ? 'Enviando...' : 'Importar textura...'}
                          </button>
                          {kitDraft.has_image && (
                            <button
                              type="button"
                              disabled={uploadingImage}
                              onClick={handleKitImageDelete}
                              className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-white px-3 text-[12px] text-[#b91c1c] hover:border-[#dc2626] hover:bg-[#fef2f2]"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              Remover textura
                            </button>
                          )}
                        </div>
                      </fieldset>
                    </div>
                  </div>
                </div>
              )}

              {detailTab === 'elenco' && (
                <div className="border border-[#c5cbd3]">
                  <table className="w-full border-collapse text-left text-[12px]">
                    <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                      <tr>
                        <th className="w-12 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Nº</th>
                        <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">ID</th>
                        <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Jogador</th>
                        <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Pos</th>
                        <th className="w-16 border-b border-[#c8cdd3] px-2 py-1.5 text-right">OVR</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.squad.length === 0 ? (
                        <tr>
                          <td colSpan={5} className="px-4 py-8 text-center text-[#555]">
                            Nenhum jogador vinculado a este clube.
                          </td>
                        </tr>
                      ) : (
                        detail.squad.map((p, idx) => (
                          <tr
                            key={p.playerid}
                            className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}
                          >
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono">
                              {p.jerseynumber}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[11px] text-[#555]">
                              {p.playerid}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#111]">
                              {p.nome_completo}
                              {p.is_captain && (
                                <span className="ml-1.5 font-mono text-[10px] font-semibold text-[#005a9e]">
                                  (C)
                                </span>
                              )}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono text-[11px]">
                              {formatPosition(p.posicao)}
                            </td>
                            <td className="border-b border-[#e2e6ea] px-2 py-1 text-right font-mono font-semibold text-[#111]">
                              {p.overallrating}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>

      {/* Modal Adicionar Clube */}
      {showCreateModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Adicionar clube"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>Novo Clube</span>
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <div className="grid grid-cols-3 gap-2">
                <div className="col-span-2">
                  <label className="mb-1 block font-medium text-[#222]">Nome do clube</label>
                  <input
                    type="text"
                    autoFocus
                    value={createForm.teamname}
                    onChange={(e) => setCreateForm({ ...createForm, teamname: e.target.value })}
                    placeholder="Ex: Fortaleza EC"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Sigla</label>
                  <input
                    type="text"
                    maxLength={10}
                    value={createForm.teamnameabbr}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, teamnameabbr: e.target.value.toUpperCase() })
                    }
                    placeholder="FOR"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono uppercase outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Liga</label>
                  <select
                    value={createForm.leagueid}
                    onChange={(e) => setCreateForm({ ...createForm, leagueid: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Sem liga</option>
                    {leagues.map((lg) => (
                      <option key={lg.leagueid} value={lg.leagueid}>
                        {lg.leaguename}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">País</label>
                  <select
                    value={createForm.nationid}
                    onChange={(e) => setCreateForm({ ...createForm, nationid: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Sem país</option>
                    {nations.map((n) => (
                      <option key={n.nationid} value={n.nationid}>
                        {n.nationname}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Orçamento</label>
                  <input
                    type="number"
                    min={0}
                    value={createForm.transferbudget}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, transferbudget: e.target.value })
                    }
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Prest. nac.</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={createForm.domesticprestige}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, domesticprestige: e.target.value })
                    }
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">ID (opc.)</label>
                  <input
                    type="number"
                    min={1}
                    value={createForm.teamid}
                    onChange={(e) => setCreateForm({ ...createForm, teamid: e.target.value })}
                    placeholder="Auto"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-[#d0d5db] pt-3">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  disabled={creating}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={handleCreateClub}
                  disabled={creating}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {creating ? 'Criando...' : 'Criar clube'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Confirmar remoção do clube */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar remoção do clube"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Remover clube
            </div>
            <div className="p-4 text-[12px] leading-relaxed text-[#222]">
              Remover <strong>{deleteTarget.teamname}</strong> (ID{' '}
              <span className="font-mono">{deleteTarget.teamid}</span>)? Os{' '}
              <strong>{deleteTarget.squad.length}</strong> jogador(es) vinculados continuarão no
              banco como <em>Sem clube</em>, e logos/kits customizados deste clube serão removidos.
              <div className="mt-4 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={deleting}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmDeleteClub}
                  disabled={deleting}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deleting ? 'Removendo...' : 'Remover'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
