import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  ChevronLeft,
  ChevronRight,
  Crown,
  Flag,
  ImagePlus,
  LayoutGrid,
  Plus,
  RefreshCw,
  Save,
  Search,
  Shield,
  Shirt,
  Star,
  Trash2,
  UserMinus,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { formatPosition, OBJECTIVE_OPTIONS, TEAM_TRAIT_LABELS } from '../lib/fifa';
import { useReportUnsaved } from '../lib/unsavedChanges';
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
  type PlayerGridItem,
} from '../services/api';
import { KitPreviewSvg } from './KitPreviewSvg';

interface ClubsViewProps {
  projectId: string;
  initialLeagueId?: number | null;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

type DetailTab = 'geral' | 'elenco' | 'kits' | 'formacao' | 'extras';

function renderEaStars(prestige: number) {
  // Mapeia prestígio FIFA (1..20) em 1..5 estrelas amarelas
  const score = Math.max(0.5, Math.min(5, Math.round((prestige / 20) * 10) / 2));
  return (
    <span className="inline-flex items-center gap-0.5" title={`${score} estrela(s)`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Star
          key={n}
          className={`h-3.5 w-3.5 ${
            n <= Math.round(score)
              ? 'fill-[#eab308] text-[#b45309]'
              : 'fill-[#e5e7eb] text-[#9ca3af]'
          }`}
        />
      ))}
    </span>
  );
}

const DEFAULT_TRAITS: Record<string, boolean> = TEAM_TRAIT_LABELS.reduce<Record<string, boolean>>(
  (acc, item) => {
    acc[item.key] = false;
    return acc;
  },
  {},
);

interface PitchSpot {
  playerid: number;
  name: string;
  jersey: number;
  pos: number;
  ovr: number;
  x: number; // % left
  y: number; // % top
}

function buildFormationSpots(squad: ClubDetail['squad']): PitchSpot[] {
  const sorted = [...squad].sort((a, b) => b.overallrating - a.overallrating);
  const pickPos = (p: ClubDetail['squad'][number]) => p.squad_position ?? p.posicao;
  const gks = sorted.filter((p) => pickPos(p) === 0);
  const defs = sorted.filter((p) => pickPos(p) >= 1 && pickPos(p) <= 8);
  const mids = sorted.filter((p) => pickPos(p) >= 9 && pickPos(p) <= 19);
  const fwds = sorted.filter((p) => pickPos(p) >= 20);

  const chosen: Array<{ p: ClubDetail['squad'][number]; x: number; y: number }> = [];
  const used = new Set<number>();

  const placeLine = (candidates: ClubDetail['squad'][number][], count: number, y: number) => {
    const picked: ClubDetail['squad'][number][] = [];
    for (const c of candidates) {
      if (picked.length >= count) break;
      if (!used.has(c.playerid)) {
        picked.push(c);
        used.add(c.playerid);
      }
    }
    if (picked.length === 0) return;
    const step = 100 / (picked.length + 1);
    picked.forEach((p, idx) => {
      chosen.push({ p, x: step * (idx + 1), y });
    });
  };

  placeLine(gks, 1, 88);
  placeLine(defs, 4, 68);
  placeLine(mids, 4, 45);
  placeLine(fwds, 2, 20);

  // Completa até 11 jogadores se faltar alguma posição
  if (chosen.length < 11) {
    const extras = sorted.filter((p) => !used.has(p.playerid)).slice(0, 11 - chosen.length);
    extras.forEach((p, i) => {
      chosen.push({ p, x: 18 + ((i * 19) % 66), y: 56 - Math.floor(i / 4) * 16 });
    });
  }

  return chosen.map(({ p, x, y }) => ({
    playerid: p.playerid,
    name: p.nome_completo,
    jersey: p.jerseynumber,
    pos: pickPos(p),
    ovr: p.overallrating,
    x,
    y,
  }));
}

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

  // Form geral do clube selecionado (estilo CM14)
  const [clubForm, setClubForm] = useState({
    teamname: '',
    display_name: '',
    short_name: '',
    teamnameabbr: '',
    full_name: '',
    homestadium: '',
    stadium_name: '',
    manager_firstname: '',
    manager_lastname: '',
    color1: '#cc0000',
    color2: '#ffffff',
    color3: '#1f2937',
    leagueid: '',
    nationid: '',
    transferbudget: '0',
    domesticprestige: '10',
    internationalprestige: '5',
    objective: 'mid_table',
    highest_expected: 'high_finish',
    probable: 'mid_table',
    rivalteam: '',
    balltype: '0',
    last_year_league: '',
    last_year_pos: '1',
    last_year_champion: false,
    traits: { ...DEFAULT_TRAITS },
  });
  const [clubFormBaseline, setClubFormBaseline] = useState<string | null>(null);
  const [savingClub, setSavingClub] = useState(false);

  // Uniforme selecionado
  const [activeKitType, setActiveKitType] = useState<KitType>('home');
  const [kitDraft, setKitDraft] = useState<ClubKit | null>(null);
  const [gameKitFrame, setGameKitFrame] = useState(0);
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

  // Gestão de elenco (adicionar jogador, camisa, capitão, transferir, liberar)
  const [addSearch, setAddSearch] = useState('');
  const [addResults, setAddResults] = useState<PlayerGridItem[]>([]);
  const [addSearching, setAddSearching] = useState(false);
  const [selectedAddPlayer, setSelectedAddPlayer] = useState<PlayerGridItem | null>(null);
  const [addJersey, setAddJersey] = useState('');
  const [addingMember, setAddingMember] = useState(false);

  const [editingJersey, setEditingJersey] = useState<{
    playerid: number;
    original: number;
    value: string;
  } | null>(null);
  const [busyPlayerId, setBusyPlayerId] = useState<number | null>(null);

  const [transferTarget, setTransferTarget] = useState<ClubDetail['squad'][number] | null>(null);
  const [transferClubSearch, setTransferClubSearch] = useState('');
  const [transferClubs, setTransferClubs] = useState<ClubSummary[]>([]);
  const [transferDestId, setTransferDestId] = useState<string>('');
  const [transferJersey, setTransferJersey] = useState('');
  const [transferring, setTransferring] = useState(false);

  const [releaseTarget, setReleaseTarget] = useState<ClubDetail['squad'][number] | null>(null);
  const [releasing, setReleasing] = useState(false);
  const [failedImgUrls, setFailedImgUrls] = useState<Record<string, true>>({});

  const markImgFailed = useCallback((url: string) => {
    setFailedImgUrls((prev) => (prev[url] ? prev : { ...prev, [url]: true }));
  }, []);

  const searchRef = useRef<HTMLInputElement | null>(null);
  const logoInputRef = useRef<HTMLInputElement | null>(null);
  const kitImageInputRef = useRef<HTMLInputElement | null>(null);
  const adboardInputRef = useRef<HTMLInputElement | null>(null);
  const flagInputRef = useRef<HTMLInputElement | null>(null);
  const skipJerseyBlurRef = useRef(false);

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
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === 'f' &&
        !showCreateModal &&
        !transferTarget &&
        !releaseTarget
      ) {
        e.preventDefault();
        searchRef.current?.focus();
        searchRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showCreateModal, transferTarget, releaseTarget]);

  // Busca rápida de jogadores para adicionar ao elenco
  useEffect(() => {
    if (detailTab !== 'elenco' || !detail) return;
    const term = addSearch.trim();
    if (!term || selectedAddPlayer?.nome_completo === addSearch) {
      setAddResults([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setAddSearching(true);
      try {
        const res = await api.listPlayers(projectId, { page: 1, pageSize: 12, search: term });
        if (!cancelled) {
          const inSquad = new Set(detail.squad.map((p) => p.playerid));
          setAddResults(res.items.filter((p) => !inSquad.has(p.playerid)));
        }
      } catch {
        if (!cancelled) setAddResults([]);
      } finally {
        if (!cancelled) setAddSearching(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [addSearch, detail, detailTab, projectId, selectedAddPlayer]);

  // Busca de clubes de destino para o modal de transferência
  useEffect(() => {
    if (!transferTarget || !detail) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.listClubs(projectId, {
          page: 1,
          pageSize: 40,
          search: transferClubSearch.trim(),
        });
        if (!cancelled) {
          setTransferClubs(res.items.filter((c) => c.teamid !== detail.teamid));
        }
      } catch {
        if (!cancelled) setTransferClubs([]);
      }
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [transferTarget, transferClubSearch, detail, projectId]);

  const loadClubDetail = useCallback(
    async (teamid: number) => {
      setLoadingDetail(true);
      try {
        const d = await api.getClub(projectId, teamid);
        setDetail(d);
        const nextForm = {
          teamname: d.teamname,
          display_name: d.display_name || d.teamname,
          short_name: d.short_name || d.teamname,
          teamnameabbr: d.teamnameabbr,
          full_name: d.full_name || d.teamname,
          homestadium: d.homestadium ? String(d.homestadium) : '',
          stadium_name: d.stadium_name || '',
          manager_firstname: d.manager_firstname || '',
          manager_lastname: d.manager_lastname || '',
          color1: d.color1 || '#cc0000',
          color2: d.color2 || '#ffffff',
          color3: d.color3 || '#1f2937',
          leagueid: d.leagueid ? String(d.leagueid) : '',
          nationid: d.nationid ? String(d.nationid) : '',
          transferbudget: String(d.transferbudget),
          domesticprestige: String(d.domesticprestige),
          internationalprestige: String(d.internationalprestige),
          objective: d.objective || 'mid_table',
          highest_expected: d.highest_expected || 'high_finish',
          probable: d.probable || 'mid_table',
          rivalteam: d.rivalteam ? String(d.rivalteam) : '',
          balltype: String(d.balltype ?? 0),
          last_year_league: d.last_year_league ? String(d.last_year_league) : (d.leagueid ? String(d.leagueid) : ''),
          last_year_pos: String(d.last_year_pos ?? 1),
          last_year_champion: Boolean(d.last_year_champion),
          traits: { ...DEFAULT_TRAITS, ...(d.traits || {}) },
        };
        setClubForm(nextForm);
        setClubFormBaseline(JSON.stringify(nextForm));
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
      setClubFormBaseline(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedTeamId, projectId]);

  useEffect(() => {
    if (!detail) return;
    const kit = detail.kits.find((k) => k.kit_type === activeKitType);
    if (kit) setKitDraft({ ...kit });
  }, [activeKitType, detail]);

  useEffect(() => {
    const frames = kitDraft?.game_frames ?? [];
    if (frames.length === 0) {
      setGameKitFrame(0);
      return;
    }
    let best = frames[0];
    for (const f of frames) {
      if (f.width * f.height > best.width * best.height) {
        best = f;
      }
    }
    setGameKitFrame(best.index);
  }, [kitDraft?.kit_type, kitDraft?.game_image_base_url, kitDraft?.game_frames]);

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
        display_name: clubForm.display_name.trim() || name,
        short_name: clubForm.short_name.trim() || name,
        teamnameabbr: clubForm.teamnameabbr.trim().toUpperCase(),
        full_name: clubForm.full_name.trim() || name,
        homestadium: clubForm.homestadium ? Number(clubForm.homestadium) : null,
        stadium_name: clubForm.stadium_name.trim(),
        manager_firstname: clubForm.manager_firstname.trim(),
        manager_lastname: clubForm.manager_lastname.trim(),
        color1: clubForm.color1,
        color2: clubForm.color2,
        color3: clubForm.color3,
        leagueid: clubForm.leagueid ? Number(clubForm.leagueid) : null,
        nationid: clubForm.nationid ? Number(clubForm.nationid) : null,
        transferbudget: Math.max(0, Number(clubForm.transferbudget) || 0),
        domesticprestige: Math.max(1, Math.min(20, Number(clubForm.domesticprestige) || 1)),
        internationalprestige: Math.max(1, Math.min(20, Number(clubForm.internationalprestige) || 1)),
        objective: clubForm.objective,
        highest_expected: clubForm.highest_expected,
        probable: clubForm.probable,
        rivalteam: clubForm.rivalteam ? Number(clubForm.rivalteam) : null,
        balltype: Math.max(0, Number(clubForm.balltype) || 0),
        last_year_league: clubForm.last_year_league ? Number(clubForm.last_year_league) : null,
        last_year_pos: Math.max(1, Math.min(40, Number(clubForm.last_year_pos) || 1)),
        last_year_champion: clubForm.last_year_champion,
        traits: clubForm.traits,
      });
      setDetail(updated);
      setClubFormBaseline(JSON.stringify(clubForm));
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

  const savedKit = detail && kitDraft
    ? detail.kits.find((k) => k.kit_type === kitDraft.kit_type) ?? null
    : null;
  const isClubDirty = Boolean(detail && clubFormBaseline !== null && JSON.stringify(clubForm) !== clubFormBaseline);
  const isKitDirty = Boolean(
    detail &&
      kitDraft &&
      savedKit &&
      (kitDraft.color1 !== savedKit.color1 ||
        kitDraft.color2 !== savedKit.color2 ||
        kitDraft.color3 !== savedKit.color3 ||
        kitDraft.collar_type !== savedKit.collar_type ||
        kitDraft.pattern !== savedKit.pattern ||
        kitDraft.number_color !== savedKit.number_color ||
        kitDraft.name_color !== savedKit.name_color),
  );
  useReportUnsaved('clubs', isClubDirty || isKitDirty);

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
      setDetail((prev) =>
        prev ? { ...prev, has_logo: true, has_custom_logo: true, logo_url: res.logo_url } : prev,
      );
      setClubs((prev) =>
        prev.map((c) =>
          c.teamid === detail.teamid
            ? { ...c, has_logo: true, has_custom_logo: true, logo_url: res.logo_url }
            : c,
        ),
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
      await Promise.all([loadClubDetail(detail.teamid), loadClubs()]);
      onNotify('success', `Logo customizado de "${detail.teamname}" removido.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover logo.');
    } finally {
      setUploadingImage(false);
    }
  };

  const handleExtraAssetUpload = async (slot: 'adboard' | 'flag', file: File) => {
    if (!detail) return;
    setUploadingImage(true);
    try {
      const res = await api.uploadClubExtraAsset(projectId, detail.teamid, slot, file);
      setDetail((prev) =>
        prev
          ? slot === 'adboard'
            ? { ...prev, has_adboard: true, adboard_url: res.url }
            : { ...prev, has_flag: true, flag_url: res.url }
          : prev,
      );
      onNotify('success', slot === 'adboard' ? 'Placa publicitária atualizada.' : 'Bandeira atualizada.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar imagem.');
    } finally {
      setUploadingImage(false);
      if (slot === 'adboard' && adboardInputRef.current) adboardInputRef.current.value = '';
      if (slot === 'flag' && flagInputRef.current) flagInputRef.current.value = '';
    }
  };

  const handleExtraAssetDelete = async (slot: 'adboard' | 'flag') => {
    if (!detail) return;
    setUploadingImage(true);
    try {
      await api.deleteClubExtraAsset(projectId, detail.teamid, slot);
      setDetail((prev) =>
        prev
          ? slot === 'adboard'
            ? { ...prev, has_adboard: false, adboard_url: null }
            : { ...prev, has_flag: false, flag_url: null }
          : prev,
      );
      onNotify('success', slot === 'adboard' ? 'Placa removida.' : 'Bandeira removida.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover imagem.');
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
      await loadClubDetail(detail.teamid);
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
      setDetailTab('geral');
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

  const handleAddSquadMember = async () => {
    if (!detail || !selectedAddPlayer) {
      onNotify('error', 'Pesquise e selecione um jogador na lista.');
      return;
    }
    const jerseyNum = addJersey.trim() ? Number.parseInt(addJersey.trim(), 10) : undefined;
    if (jerseyNum !== undefined && (Number.isNaN(jerseyNum) || jerseyNum < 1 || jerseyNum > 99)) {
      onNotify('error', 'O número da camisa deve estar entre 1 e 99.');
      return;
    }
    setAddingMember(true);
    try {
      const res = await api.addSquadMember(projectId, detail.teamid, {
        playerid: selectedAddPlayer.playerid,
        ...(jerseyNum !== undefined ? { jerseynumber: jerseyNum } : {}),
      });
      onNotify(
        'success',
        `${selectedAddPlayer.nome_completo} adicionado ao elenco (camisa nº ${res.jerseynumber}).`,
      );
      setSelectedAddPlayer(null);
      setAddSearch('');
      setAddResults([]);
      setAddJersey('');
      await Promise.all([loadClubDetail(detail.teamid), loadClubs()]);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao adicionar jogador.');
    } finally {
      setAddingMember(false);
    }
  };

  const commitJerseyEdit = async () => {
    if (!detail || !editingJersey) return;
    const { playerid, original, value } = editingJersey;
    setEditingJersey(null);
    const parsed = Number.parseInt(value, 10);
    if (Number.isNaN(parsed) || parsed < 1 || parsed > 99) {
      onNotify('error', 'O número da camisa deve estar entre 1 e 99.');
      return;
    }
    if (parsed === original) return;
    setBusyPlayerId(playerid);
    try {
      await api.updateSquadMember(projectId, detail.teamid, playerid, { jerseynumber: parsed });
      onNotify('success', `Camisa alterada para nº ${parsed}.`);
      await loadClubDetail(detail.teamid);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao alterar camisa.');
    } finally {
      setBusyPlayerId(null);
    }
  };

  const handleToggleCaptain = async (member: ClubDetail['squad'][number]) => {
    if (!detail) return;
    const nextCap = !member.is_captain;
    setBusyPlayerId(member.playerid);
    try {
      await api.updateSquadMember(projectId, detail.teamid, member.playerid, {
        is_captain: nextCap,
      });
      onNotify(
        'success',
        nextCap
          ? `${member.nome_completo} agora é o capitão de ${detail.teamname}.`
          : `${member.nome_completo} deixou de ser o capitão.`,
      );
      await loadClubDetail(detail.teamid);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao alterar capitão.');
    } finally {
      setBusyPlayerId(null);
    }
  };

  const confirmTransfer = async () => {
    if (!detail || !transferTarget) return;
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
        from_teamid: detail.teamid,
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
      await Promise.all([loadClubDetail(detail.teamid), loadClubs()]);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao transferir jogador.');
    } finally {
      setTransferring(false);
    }
  };

  const confirmRelease = async () => {
    if (!detail || !releaseTarget) return;
    setReleasing(true);
    try {
      await api.removeSquadMember(projectId, detail.teamid, releaseTarget.playerid);
      onNotify(
        'success',
        `${releaseTarget.nome_completo} liberado de ${detail.teamname} (agora está sem clube).`,
      );
      setReleaseTarget(null);
      await Promise.all([loadClubDetail(detail.teamid), loadClubs()]);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao liberar jogador.');
    } finally {
      setReleasing(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const formationSpots = detail ? buildFormationSpots(detail.squad) : [];

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-[#f0f0f0]">
      {/* Barra seletora verde estilo Creation Master 14 */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#9ab886] bg-[#d8f1c7] px-2.5 py-1.5">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          <select
            value={selectedTeamId ?? ''}
            onChange={(e) => setSelectedTeamId(e.target.value ? Number(e.target.value) : null)}
            aria-label="Selecionar clube"
            className="h-6 min-w-[200px] max-w-[260px] border border-[#7fa06b] bg-white px-1.5 text-[12px] font-medium text-[#111] outline-none focus:border-[#0078d7]"
          >
            {clubs.length === 0 ? (
              <option value="">Nenhum clube</option>
            ) : (
              clubs.map((c) => (
                <option key={c.teamid} value={c.teamid}>
                  {c.teamname} ({c.league_name})
                </option>
              ))
            )}
          </select>

          <button
            type="button"
            onClick={() => {
              loadClubs();
              if (selectedTeamId) loadClubDetail(selectedTeamId);
            }}
            title="Atualizar clubes"
            className="inline-flex h-6 w-6 items-center justify-center border border-[#7fa06b] bg-[#f4f8f1] text-[#2b5b1a] hover:bg-white"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingList ? 'animate-spin' : ''}`} />
          </button>

          <div className="relative min-w-[160px] max-w-[220px]">
            <Search className="pointer-events-none absolute left-1.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#555]" />
            <input
              ref={searchRef}
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Buscar clube (Ctrl+F)..."
              className="h-6 w-full border border-[#7fa06b] bg-white pl-6 pr-5 text-[11px] outline-none focus:border-[#0078d7]"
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
                <X className="h-3 w-3" />
              </button>
            )}
          </div>

          <span className="text-[11px] font-medium text-[#224117]">Liga</span>
          <select
            value={leagueFilter}
            onChange={(e) => {
              setPage(1);
              setLeagueFilter(e.target.value);
            }}
            aria-label="Filtrar clubes por liga"
            className="h-6 max-w-[200px] border border-[#7fa06b] bg-white px-1.5 text-[11px] outline-none focus:border-[#0078d7]"
          >
            <option value="">Todas as ligas</option>
            <option value="0">Sem liga</option>
            {leagues.map((lg) => (
              <option key={lg.leagueid} value={lg.leagueid}>
                {lg.leaguename} ({lg.club_count})
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => {
              setCreateForm((prev) => ({ ...prev, leagueid: leagueFilter }));
              setShowCreateModal(true);
            }}
            className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2 text-[11px] font-medium text-white hover:bg-[#0063b1]"
          >
            <Plus className="h-3 w-3" />
            Novo clube
          </button>

          {detail && (
            <button
              type="button"
              onClick={() => setDeleteTarget(detail)}
              className="inline-flex h-6 items-center gap-1 border border-[#c98888] bg-[#fff5f5] px-2 text-[11px] text-[#991b1b] hover:bg-[#fee2e2]"
            >
              <Trash2 className="h-3 w-3" />
              Excluir
            </button>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="hidden text-[11px] text-[#224117] sm:inline">
            Pág. <strong className="font-mono">{page}</strong>/{totalPages} ({total})
          </span>
          <button
            type="button"
            disabled={page <= 1 || loadingList}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="inline-flex h-6 w-6 items-center justify-center border border-[#7fa06b] bg-[#f4f8f1] hover:bg-white disabled:opacity-45"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={page >= totalPages || loadingList}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="inline-flex h-6 w-6 items-center justify-center border border-[#7fa06b] bg-[#f4f8f1] hover:bg-white disabled:opacity-45"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          {detail && (
            <button
              type="button"
              onClick={detailTab === 'kits' ? handleSaveKit : handleSaveClub}
              disabled={detailTab === 'kits' ? savingKit : savingClub}
              className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2.5 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
            >
              <Save className="h-3 w-3" />
              {detailTab === 'kits'
                ? savingKit
                  ? 'Salvando...'
                  : 'Salvar kit'
                : savingClub
                  ? 'Salvando...'
                  : 'Salvar (Ctrl+S)'}
            </button>
          )}
        </div>
      </div>

      {/* Inputs ocultos de upload */}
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
      <input
        ref={adboardInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleExtraAssetUpload('adboard', f);
        }}
      />
      <input
        ref={flagInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleExtraAssetUpload('flag', f);
        }}
      />

      {!detail ? (
        <div className="flex flex-1 flex-col items-center justify-center bg-[#f0f0f0] p-6 text-center text-[12px] text-[#555]">
          <Shield className="mb-2 h-8 w-8 text-[#9aa5b1]" />
          {loadingDetail || loadingList
            ? 'Carregando clubes...'
            : 'Nenhum clube encontrado. Ajuste o filtro ou clique em "Novo clube".'}
        </div>
      ) : (
        <>
          {/* Abas internas estilo Creation Master 14 */}
          <div className="flex flex-wrap items-end justify-between gap-2 border-b border-[#adb5bd] bg-[#e9edf2] px-2 pt-1">
            <div className="flex items-end gap-0.5 overflow-x-auto">
              {(
                [
                  { id: 'geral', label: 'Geral', icon: Shield },
                  { id: 'elenco', label: `Elenco (${detail.squad.length})`, icon: Users },
                  { id: 'kits', label: 'Uniformes', icon: Shirt },
                  { id: 'formacao', label: 'Formação', icon: LayoutGrid },
                  { id: 'extras', label: 'Placas & Bandeiras', icon: Flag },
                ] as const
              ).map(({ id, label, icon: Icon }) => {
                const active = detailTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setDetailTab(id)}
                    className={`inline-flex items-center gap-1.5 whitespace-nowrap border border-b-0 px-3 py-1 text-[12px] transition-colors duration-150 ${
                      active
                        ? 'relative -mb-px border-[#adb5bd] bg-[#f0f0f0] font-semibold text-[#003c74]'
                        : 'border-transparent text-[#333] hover:bg-[#dfe6ee]'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 text-[#005a9e]" />
                    {label}
                  </button>
                );
              })}
            </div>

            <span className="hidden pb-1 text-[11px] text-[#495057] md:inline">
              <strong className="text-[#111]">{detail.teamname}</strong> · ID{' '}
              <span className="font-mono">{detail.teamid}</span> · {detail.league_name}
            </span>
          </div>

          {/* Conteúdo das abas */}
          <div className="min-h-0 flex-1 overflow-auto bg-[#f0f0f0] p-3 text-[12px]">
            <div key={detailTab} className="subtab-fade">
            {detailTab === 'geral' && (
              <div className="grid max-w-[1160px] grid-cols-1 gap-3 lg:grid-cols-[270px_370px_1fr]">
                {/* Coluna 1: Logos (256 / 128 / 64 / 32) + Nomes */}
                <div className="space-y-3">
                  <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Logos
                    </legend>
                    <div className="flex flex-col items-center gap-2">
                      <div className="flex h-[220px] w-[220px] items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                        {detail.logo_url && !failedImgUrls[detail.logo_url] ? (
                          <img
                            src={detail.logo_url}
                            alt={detail.teamname}
                            onError={() => markImgFailed(detail.logo_url!)}
                            className="h-[206px] w-[206px] object-contain"
                          />
                        ) : (
                          <div className="text-center text-[11px] text-[#666]">
                            <Shield className="mx-auto mb-1 h-12 w-12 text-[#adb5bd]" />
                            Sem escudo customizado
                          </div>
                        )}
                      </div>

                      <div className="flex w-full items-center justify-between gap-1 border border-[#c5cbd3] bg-[#e9edf2] px-1.5 py-1 text-[10px]">
                        <span className="font-mono text-[#495057]">256 x 256</span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            disabled={uploadingImage}
                            onClick={() => logoInputRef.current?.click()}
                            title="Importar escudo (PNG/JPG)"
                            className="inline-flex h-5 items-center gap-1 border border-[#adadad] bg-white px-1.5 text-[#005a9e] hover:bg-[#e5f1fb] disabled:opacity-50"
                          >
                            <ImagePlus className="h-3 w-3" />
                            Trocar
                          </button>
                          <button
                            type="button"
                            disabled={uploadingImage || !(detail.has_custom_logo ?? detail.has_logo)}
                            onClick={handleLogoDelete}
                            title="Remover escudo customizado"
                            className="inline-flex h-5 items-center border border-[#adadad] bg-white px-1 text-[#b91c1c] hover:bg-[#fee2e2] disabled:opacity-40"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>

                      {/* Miniaturas 128 / 64 / 32 estilo CM14 */}
                      <div className="grid w-full grid-cols-3 gap-1.5 pt-1">
                        {([
                          { label: '128×128', cls: 'h-12 w-12' },
                          { label: '64×64', cls: 'h-8 w-8' },
                          { label: '32×32', cls: 'h-5 w-5' },
                        ] as const).map((sz) => (
                          <div key={sz.label} className="flex flex-col items-center gap-0.5">
                            <div className="flex h-14 w-full items-center justify-center border border-[#c5cbd3] bg-white">
                              {detail.logo_url && !failedImgUrls[detail.logo_url] ? (
                                <img
                                  src={detail.logo_url}
                                  alt=""
                                  onError={() => markImgFailed(detail.logo_url!)}
                                  className={`${sz.cls} object-contain`}
                                />
                              ) : (
                                <Shield className={`${sz.cls} text-[#c5cbd3]`} />
                              )}
                            </div>
                            <span className="font-mono text-[9px] text-[#555]">{sz.label}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </fieldset>

                  <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Nomes
                    </legend>
                    <div className="grid grid-cols-[88px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome no Banco</label>
                      <input
                        type="text"
                        value={clubForm.teamname}
                        onChange={(e) => setClubForm({ ...clubForm, teamname: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[88px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome Exibido</label>
                      <input
                        type="text"
                        value={clubForm.display_name}
                        onChange={(e) => setClubForm({ ...clubForm, display_name: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[88px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome Curto</label>
                      <input
                        type="text"
                        value={clubForm.short_name}
                        onChange={(e) => setClubForm({ ...clubForm, short_name: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[88px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Placar (Sigla)</label>
                      <input
                        type="text"
                        maxLength={10}
                        value={clubForm.teamnameabbr}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, teamnameabbr: e.target.value.toUpperCase() })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 text-center font-mono uppercase outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[88px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome Completo</label>
                      <input
                        type="text"
                        value={clubForm.full_name}
                        onChange={(e) => setClubForm({ ...clubForm, full_name: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                  </fieldset>
                </div>

                {/* Coluna 2: Estádio, Técnico, Informações */}
                <div className="space-y-3">
                  <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Estádio
                    </legend>
                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">ID do Estádio</label>
                      <input
                        type="number"
                        min={0}
                        value={clubForm.homestadium}
                        onChange={(e) => setClubForm({ ...clubForm, homestadium: e.target.value })}
                        placeholder="Ex: 1"
                        className="h-6 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome do Estádio</label>
                      <input
                        type="text"
                        value={clubForm.stadium_name}
                        onChange={(e) => setClubForm({ ...clubForm, stadium_name: e.target.value })}
                        placeholder="Ex: Maracanã"
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                  </fieldset>

                  <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Técnico
                    </legend>
                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Primeiro Nome</label>
                      <input
                        type="text"
                        value={clubForm.manager_firstname}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, manager_firstname: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Sobrenome</label>
                      <input
                        type="text"
                        value={clubForm.manager_lastname}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, manager_lastname: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                  </fieldset>

                  <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Informações
                    </legend>
                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <span className="text-[#333]">Cores do Clube</span>
                      <div className="flex items-center gap-2">
                        {(['color1', 'color2', 'color3'] as const).map((cf) => (
                          <input
                            key={cf}
                            type="color"
                            value={clubForm[cf]}
                            onChange={(e) => setClubForm({ ...clubForm, [cf]: e.target.value })}
                            className="h-6 w-8 cursor-pointer border border-[#adadad] bg-white p-0.5"
                          />
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <span className="text-[#333]">Team ID</span>
                      <input
                        type="text"
                        readOnly
                        value={detail.teamid}
                        className="h-6 border border-[#adadad] bg-[#e9ecef] px-1.5 font-mono text-[#333]"
                      />
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">País</label>
                      <select
                        value={clubForm.nationid}
                        onChange={(e) => setClubForm({ ...clubForm, nationid: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        <option value="">Sem país</option>
                        {nations.map((n) => (
                          <option key={n.nationid} value={n.nationid}>
                            {n.nationname}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">Liga</label>
                      <select
                        value={clubForm.leagueid}
                        onChange={(e) => setClubForm({ ...clubForm, leagueid: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        <option value="">Sem liga</option>
                        {leagues.map((lg) => (
                          <option key={lg.leagueid} value={lg.leagueid}>
                            {lg.leaguename}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_60px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nacional (1–20)</label>
                      <input
                        type="number"
                        min={1}
                        max={20}
                        value={clubForm.domesticprestige}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, domesticprestige: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7]"
                      />
                      {renderEaStars(Number(clubForm.domesticprestige) || 1)}
                    </div>

                    <div className="grid grid-cols-[98px_60px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Internac. (1–20)</label>
                      <input
                        type="number"
                        min={1}
                        max={20}
                        value={clubForm.internationalprestige}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, internationalprestige: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7]"
                      />
                      {renderEaStars(Number(clubForm.internationalprestige) || 1)}
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Orçamento (€)</label>
                      <input
                        type="number"
                        min={0}
                        value={clubForm.transferbudget}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, transferbudget: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Objetivo</label>
                      <select
                        value={clubForm.objective}
                        onChange={(e) => setClubForm({ ...clubForm, objective: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        {OBJECTIVE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Máximo Esperado</label>
                      <select
                        value={clubForm.highest_expected}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, highest_expected: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        {OBJECTIVE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Provável</label>
                      <select
                        value={clubForm.probable}
                        onChange={(e) => setClubForm({ ...clubForm, probable: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        {OBJECTIVE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">Time Rival</label>
                      <select
                        value={clubForm.rivalteam}
                        onChange={(e) => setClubForm({ ...clubForm, rivalteam: e.target.value })}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        <option value="">Nenhum</option>
                        {clubs
                          .filter((c) => c.teamid !== detail.teamid)
                          .map((c) => (
                            <option key={c.teamid} value={c.teamid}>
                              {c.teamname}
                            </option>
                          ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-[98px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">Bola (Número)</label>
                      <input
                        type="number"
                        min={0}
                        max={999}
                        value={clubForm.balltype}
                        onChange={(e) => setClubForm({ ...clubForm, balltype: e.target.value })}
                        className="h-6 w-24 border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>
                  </fieldset>
                </div>

                {/* Coluna 3: Última Temporada + Características do Time */}
                <div className="space-y-3">
                  <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Desempenho na Última Temporada
                    </legend>
                    <div className="grid grid-cols-[80px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Liga</label>
                      <select
                        value={clubForm.last_year_league}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, last_year_league: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      >
                        <option value="">Mesma liga</option>
                        {leagues.map((lg) => (
                          <option key={lg.leagueid} value={lg.leagueid}>
                            {lg.leaguename}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="grid grid-cols-[80px_70px] items-center gap-1.5">
                      <label className="text-[#333]">Posição</label>
                      <input
                        type="number"
                        min={1}
                        max={40}
                        value={clubForm.last_year_pos}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, last_year_pos: e.target.value })
                        }
                        className="h-6 border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <label className="inline-flex items-center gap-2 pt-0.5 text-[#222]">
                      <input
                        type="checkbox"
                        checked={clubForm.last_year_champion}
                        onChange={(e) =>
                          setClubForm({ ...clubForm, last_year_champion: e.target.checked })
                        }
                      />
                      Foi Campeão
                    </label>
                  </fieldset>

                  <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                    <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                      Características do Time
                    </legend>
                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {TEAM_TRAIT_LABELS.map((tr) => (
                        <label key={tr.key} className="inline-flex items-center gap-1.5 text-[#222]">
                          <input
                            type="checkbox"
                            checked={Boolean(clubForm.traits[tr.key])}
                            onChange={(e) =>
                              setClubForm({
                                ...clubForm,
                                traits: { ...clubForm.traits, [tr.key]: e.target.checked },
                              })
                            }
                          />
                          {tr.label}
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <div className="flex justify-end pt-1">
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
              </div>
            )}

            {detailTab === 'formacao' && (
              <div className="grid max-w-[1000px] grid-cols-1 gap-3 lg:grid-cols-[1fr_260px]">
                <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5">
                  <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                    Campo Tático (11 titulares por OVR)
                  </legend>
                  <div className="relative h-[460px] w-full overflow-hidden border border-[#166534] bg-[#2e7d32]">
                    {/* Linhas do campo */}
                    <div className="pointer-events-none absolute inset-3 border-2 border-white/75" />
                    <div className="pointer-events-none absolute left-3 right-3 top-1/2 border-t-2 border-white/75" />
                    <div className="pointer-events-none absolute left-1/2 top-1/2 h-24 w-24 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white/75" />
                    <div className="pointer-events-none absolute left-1/2 top-3 h-16 w-48 -translate-x-1/2 border-2 border-t-0 border-white/75" />
                    <div className="pointer-events-none absolute bottom-3 left-1/2 h-16 w-48 -translate-x-1/2 border-2 border-b-0 border-white/75" />

                    {formationSpots.length === 0 ? (
                      <div className="flex h-full items-center justify-center text-[12px] text-white/90">
                        Nenhum jogador no elenco para montar a formação.
                      </div>
                    ) : (
                      formationSpots.map((spot) => (
                        <div
                          key={spot.playerid}
                          style={{ left: `${spot.x}%`, top: `${spot.y}%` }}
                          className="absolute flex -translate-x-1/2 -translate-y-1/2 flex-col items-center text-center"
                        >
                          <div className="flex h-9 w-9 items-center justify-center rounded-full border-2 border-white bg-[#005a9e] font-mono text-[12px] font-bold text-white shadow">
                            {spot.jersey}
                          </div>
                          <div className="mt-0.5 max-w-[100px] truncate bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-white">
                            {spot.name}
                          </div>
                          <div className="bg-white/90 px-1 font-mono text-[9px] font-semibold text-[#111]">
                            {formatPosition(spot.pos)} · {spot.ovr}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </fieldset>

                <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                  <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                    Titulares ({formationSpots.length})
                  </legend>
                  <ul className="divide-y divide-[#d0d7de] bg-white">
                    {formationSpots.map((spot) => (
                      <li
                        key={spot.playerid}
                        className="flex items-center justify-between gap-2 px-2 py-1.5"
                      >
                        <span className="truncate font-medium text-[#111]">
                          <span className="mr-1 font-mono text-[#555]">#{spot.jersey}</span>
                          {spot.name}
                        </span>
                        <span className="shrink-0 font-mono text-[10px] text-[#005a9e]">
                          {formatPosition(spot.pos)} · {spot.ovr}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-[10px] text-[#555]">
                    Para trocar jogadores ou números de camisa, use a aba <strong>Elenco</strong>.
                  </p>
                </fieldset>
              </div>
            )}

            {detailTab === 'extras' && (
              <div className="grid max-w-[920px] grid-cols-1 gap-3 md:grid-cols-2">
                <fieldset className="space-y-3 border border-[#adb5bd] bg-[#f4f5f6] p-3">
                  <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                    Placa Publicitária (Adboard)
                  </legend>
                  <div className="flex h-36 w-full items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                    {detail.adboard_url && !failedImgUrls[detail.adboard_url] ? (
                      <img
                        src={detail.adboard_url}
                        alt="Placa publicitária"
                        onError={() => markImgFailed(detail.adboard_url!)}
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <span className="text-[11px] text-[#666]">Nenhuma placa importada</span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={uploadingImage}
                      onClick={() => adboardInputRef.current?.click()}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <ImagePlus className="h-3.5 w-3.5" />
                      Importar placa...
                    </button>
                    {detail.has_adboard && (
                      <button
                        type="button"
                        disabled={uploadingImage}
                        onClick={() => handleExtraAssetDelete('adboard')}
                        className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-white px-3 text-[11px] text-[#b91c1c] hover:border-[#dc2626] hover:bg-[#fef2f2]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Remover
                      </button>
                    )}
                  </div>
                </fieldset>

                <fieldset className="space-y-3 border border-[#adb5bd] bg-[#f4f5f6] p-3">
                  <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                    Bandeira do Clube (Flag)
                  </legend>
                  <div className="flex h-36 w-full items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                    {detail.flag_url && !failedImgUrls[detail.flag_url] ? (
                      <img
                        src={detail.flag_url}
                        alt="Bandeira do clube"
                        onError={() => markImgFailed(detail.flag_url!)}
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <span className="text-[11px] text-[#666]">Nenhuma bandeira importada</span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={uploadingImage}
                      onClick={() => flagInputRef.current?.click()}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <ImagePlus className="h-3.5 w-3.5" />
                      Importar bandeira...
                    </button>
                    {detail.has_flag && (
                      <button
                        type="button"
                        disabled={uploadingImage}
                        onClick={() => handleExtraAssetDelete('flag')}
                        className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-white px-3 text-[11px] text-[#b91c1c] hover:border-[#dc2626] hover:bg-[#fef2f2]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Remover
                      </button>
                    )}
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

                  <div className="grid grid-cols-1 gap-4 xl:grid-cols-[290px_1fr]">
                    {/* Prévia visual + Textura Real do FIFA 14 (.rx3) */}
                    <div className="space-y-3">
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
                          logoUrl={
                            detail.logo_url && !failedImgUrls[detail.logo_url]
                              ? detail.logo_url
                              : null
                          }
                          onLogoError={() => {
                            if (detail.logo_url) markImgFailed(detail.logo_url);
                          }}
                        />
                        {kitDraft.image_url && !failedImgUrls[kitDraft.image_url] && (
                          <div className="w-full border border-[#c5cbd3] bg-white p-2 text-center">
                            <p className="mb-1 text-[11px] font-medium text-[#333]">
                              Textura customizada salva
                            </p>
                            <img
                              src={kitDraft.image_url}
                              alt={`Textura ${kitDraft.kit_type}`}
                              onError={() => markImgFailed(kitDraft.image_url!)}
                              className="mx-auto max-h-28 object-contain"
                            />
                          </div>
                        )}
                      </fieldset>

                      <fieldset className="space-y-2 border border-[#c5cbd3] bg-[#f8f9fa] p-2.5">
                        <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                          Texturas do FIFA 14 (.rx3)
                        </legend>
                        {kitDraft.has_game_kit && kitDraft.game_image_base_url ? (
                          (() => {
                            const frames = kitDraft.game_frames ?? [];
                            const curIdx = Math.max(
                              0,
                              frames.findIndex((f) => f.index === gameKitFrame),
                            );
                            const activeFrame = frames[curIdx] ?? {
                              index: gameKitFrame,
                              width: 0,
                              height: 0,
                            };
                            return (
                              <>
                                <div className="flex h-48 w-full items-center justify-center overflow-hidden border border-[#adb5bd] bg-[#e9ecef] p-1">
                                  {!failedImgUrls[`${kitDraft.game_image_base_url}&frame=${activeFrame.index}`] ? (
                                    <img
                                      src={`${kitDraft.game_image_base_url}&frame=${activeFrame.index}`}
                                      alt={`Textura real FIFA 14 (${kitDraft.kit_type})`}
                                      onError={() =>
                                        markImgFailed(`${kitDraft.game_image_base_url}&frame=${activeFrame.index}`)
                                      }
                                      className="max-h-44 max-w-full object-contain"
                                    />
                                  ) : (
                                    <span className="text-[11px] text-[#666]">Textura indisponível</span>
                                  )}
                                </div>
                                <div className="flex items-center justify-between gap-1 text-[11px] text-[#333]">
                                  <button
                                    type="button"
                                    disabled={frames.length <= 1 || curIdx <= 0}
                                    onClick={() =>
                                      setGameKitFrame(frames[Math.max(0, curIdx - 1)].index)
                                    }
                                    title="Imagem anterior no .rx3"
                                    className="inline-flex h-6 w-6 items-center justify-center border border-[#adadad] bg-white hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-40"
                                  >
                                    <ChevronLeft className="h-3.5 w-3.5" />
                                  </button>
                                  <span className="truncate font-mono text-[10px]">
                                    Imagem {curIdx + 1}/{Math.max(1, frames.length)}
                                    {activeFrame.width > 0
                                      ? ` (${activeFrame.width}×${activeFrame.height})`
                                      : ''}
                                  </span>
                                  <button
                                    type="button"
                                    disabled={frames.length <= 1 || curIdx >= frames.length - 1}
                                    onClick={() =>
                                      setGameKitFrame(
                                        frames[Math.min(frames.length - 1, curIdx + 1)].index,
                                      )
                                    }
                                    title="Próxima imagem no .rx3"
                                    className="inline-flex h-6 w-6 items-center justify-center border border-[#adadad] bg-white hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-40"
                                  >
                                    <ChevronRight className="h-3.5 w-3.5" />
                                  </button>
                                </div>
                              </>
                            );
                          })()
                        ) : (
                          <div className="flex h-28 items-center justify-center border border-dashed border-[#c5cbd3] bg-white px-3 text-center text-[11px] text-[#666]">
                            Nenhuma textura .rx3 encontrada para este kit na pasta do FIFA 14.
                          </div>
                        )}
                      </fieldset>
                    </div>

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
                <div className="space-y-3">
                  {/* Barra para adicionar jogador ao elenco */}
                  <div className="flex flex-wrap items-end gap-2 border border-[#c5cbd3] bg-[#f5f6f7] p-2.5">
                    <div className="relative min-w-[230px] flex-1">
                      <label className="mb-1 block text-[11px] font-medium text-[#222]">
                        Adicionar jogador ao elenco (nome ou ID)
                      </label>
                      <div className="relative">
                        <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
                        <input
                          type="text"
                          value={addSearch}
                          onChange={(e) => {
                            setAddSearch(e.target.value);
                            setSelectedAddPlayer(null);
                          }}
                          placeholder="Ex: Neymar, Messi ou ID 190871..."
                          className="h-7 w-full border border-[#adadad] bg-white pl-7 pr-6 text-[12px] outline-none focus:border-[#0078d7]"
                        />
                        {addSearch && (
                          <button
                            type="button"
                            onClick={() => {
                              setAddSearch('');
                              setAddResults([]);
                              setSelectedAddPlayer(null);
                            }}
                            aria-label="Limpar busca de jogador"
                            className="absolute right-1 top-1/2 -translate-y-1/2 p-0.5 text-[#666] hover:bg-[#e5f1fb]"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                      {(addSearching || addResults.length > 0) && !selectedAddPlayer && (
                        <div className="absolute left-0 right-0 top-full z-30 mt-0.5 max-h-56 overflow-auto border border-[#7a8694] bg-white shadow-md">
                          {addSearching ? (
                            <div className="px-3 py-2 text-[11px] text-[#555]">Buscando...</div>
                          ) : (
                            addResults.map((pl) => (
                              <button
                                key={pl.playerid}
                                type="button"
                                onClick={() => {
                                  setSelectedAddPlayer(pl);
                                  setAddSearch(pl.nome_completo);
                                  setAddResults([]);
                                }}
                                className="flex w-full items-center justify-between gap-2 border-b border-[#e2e6ea] px-2.5 py-1.5 text-left text-[12px] hover:bg-[#e5f1fb]"
                              >
                                <span className="truncate">
                                  <strong className="font-medium text-[#111]">
                                    {pl.nome_completo}
                                  </strong>{' '}
                                  <span className="font-mono text-[10px] text-[#666]">
                                    #{pl.playerid}
                                  </span>
                                </span>
                                <span className="shrink-0 font-mono text-[11px] text-[#333]">
                                  {formatPosition(pl.posicao)} · OVR {pl.overallrating}
                                  {pl.time_principal ? ` · ${pl.time_principal}` : ' · Sem clube'}
                                </span>
                              </button>
                            ))
                          )}
                        </div>
                      )}
                    </div>

                    <div className="w-20">
                      <label className="mb-1 block text-[11px] font-medium text-[#222]">
                        Camisa
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={99}
                        value={addJersey}
                        onChange={(e) => setAddJersey(e.target.value)}
                        placeholder="Auto"
                        className="h-7 w-full border border-[#adadad] bg-white px-2 text-center font-mono text-[12px] outline-none focus:border-[#0078d7]"
                      />
                    </div>

                    <button
                      type="button"
                      disabled={addingMember || !selectedAddPlayer}
                      onClick={handleAddSquadMember}
                      className="inline-flex h-7 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <UserPlus className="h-3.5 w-3.5" />
                      {addingMember ? 'Adicionando...' : 'Adicionar'}
                    </button>
                  </div>

                  <p className="text-[11px] text-[#555]">
                    Clique no número da camisa para editar · clique no ícone de coroa para definir o
                    capitão · todas as alterações entram no Patcher automaticamente.
                  </p>

                  <div className="border border-[#c5cbd3]">
                    <table className="w-full border-collapse text-left text-[12px]">
                      <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                        <tr>
                          <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Nº</th>
                          <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">ID</th>
                          <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Jogador</th>
                          <th className="w-14 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Pos</th>
                          <th className="w-14 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">OVR</th>
                          <th className="w-32 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Ações</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.squad.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="px-4 py-8 text-center text-[#555]">
                              Nenhum jogador vinculado a este clube. Use a busca acima para adicionar atletas.
                            </td>
                          </tr>
                        ) : (
                          detail.squad.map((p, idx) => {
                            const isEditingNum = editingJersey?.playerid === p.playerid;
                            const isBusy = busyPlayerId === p.playerid;
                            return (
                              <tr
                                key={p.playerid}
                                className={
                                  idx % 2 === 1
                                    ? 'bg-[#f7f9fb] hover:bg-[#e5f1fb]'
                                    : 'bg-white hover:bg-[#e5f1fb]'
                                }
                              >
                                <td className="border-b border-r border-[#e2e6ea] p-0 text-center">
                                  {isEditingNum ? (
                                    <input
                                      type="number"
                                      min={1}
                                      max={99}
                                      autoFocus
                                      value={editingJersey.value}
                                      onChange={(e) =>
                                        setEditingJersey({ ...editingJersey, value: e.target.value })
                                      }
                                      onBlur={() => {
                                        if (skipJerseyBlurRef.current) {
                                          skipJerseyBlurRef.current = false;
                                          return;
                                        }
                                        commitJerseyEdit();
                                      }}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter') {
                                          e.preventDefault();
                                          commitJerseyEdit();
                                        } else if (e.key === 'Escape') {
                                          e.preventDefault();
                                          skipJerseyBlurRef.current = true;
                                          setEditingJersey(null);
                                        }
                                      }}
                                      className="h-6 w-14 border border-[#0078d7] bg-white px-1 text-center font-mono text-[12px] outline-none"
                                    />
                                  ) : (
                                    <button
                                      type="button"
                                      disabled={isBusy}
                                      onClick={() => {
                                        skipJerseyBlurRef.current = false;
                                        setEditingJersey({
                                          playerid: p.playerid,
                                          original: p.jerseynumber,
                                          value: String(p.jerseynumber),
                                        });
                                      }}
                                      title="Clique para trocar o número da camisa"
                                      className="w-full px-2 py-1 text-center font-mono hover:bg-[#cce4f7]"
                                    >
                                      {p.jerseynumber}
                                    </button>
                                  )}
                                </td>
                                <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[11px] text-[#555]">
                                  {p.playerid}
                                </td>
                                <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#111]">
                                  {p.nome_completo}
                                  {p.is_captain && (
                                    <span className="ml-1.5 font-mono text-[10px] font-bold text-[#005a9e]">
                                      (C)
                                    </span>
                                  )}
                                </td>
                                <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono text-[11px]">
                                  {formatPosition(p.posicao)}
                                </td>
                                <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono font-semibold text-[#111]">
                                  {p.overallrating}
                                </td>
                                <td className="whitespace-nowrap border-b border-[#e2e6ea] px-1.5 py-0.5 text-center">
                                  <div className="inline-flex items-center gap-1">
                                    <button
                                      type="button"
                                      disabled={isBusy}
                                      onClick={() => handleToggleCaptain(p)}
                                      title={p.is_captain ? 'Remover braçadeira de capitão' : 'Definir como capitão'}
                                      aria-label={`Capitão ${p.nome_completo}`}
                                      className={`rounded-[2px] p-1 ${
                                        p.is_captain
                                          ? 'bg-[#cce4f7] text-[#005a9e]'
                                          : 'text-[#666] hover:bg-[#cce4f7] hover:text-[#003c74]'
                                      }`}
                                    >
                                      <Crown className="h-3.5 w-3.5" />
                                    </button>
                                    <button
                                      type="button"
                                      disabled={isBusy}
                                      onClick={() => {
                                        setTransferTarget(p);
                                        setTransferClubSearch('');
                                        setTransferDestId('');
                                        setTransferJersey('');
                                      }}
                                      title="Transferir para outro clube"
                                      aria-label={`Transferir ${p.nome_completo}`}
                                      className="rounded-[2px] p-1 text-[#333] hover:bg-[#cce4f7] hover:text-[#003c74]"
                                    >
                                      <ArrowLeftRight className="h-3.5 w-3.5" />
                                    </button>
                                    <button
                                      type="button"
                                      disabled={isBusy}
                                      onClick={() => setReleaseTarget(p)}
                                      title="Liberar jogador (sem clube)"
                                      aria-label={`Liberar ${p.nome_completo}`}
                                      className="rounded-[2px] p-1 text-[#555] hover:bg-[#fee2e2] hover:text-[#b91c1c]"
                                    >
                                      <UserMinus className="h-3.5 w-3.5" />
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
                </div>
              )}
            </div>
          </div>
        </>
      )}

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
      {/* Modal Transferir jogador */}
      {transferTarget && detail && (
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
                  Origem: <strong>{detail.teamname}</strong> · Camisa nº {transferTarget.jerseynumber} · OVR{' '}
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
                  onClick={confirmTransfer}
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

      {/* Modal Liberar jogador do elenco */}
      {releaseTarget && detail && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Liberar jogador"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Liberar jogador do elenco
            </div>
            <div className="p-4 text-[12px] leading-relaxed text-[#222]">
              Desvincular <strong>{releaseTarget.nome_completo}</strong> de{' '}
              <strong>{detail.teamname}</strong>? O jogador continuará no banco de dados como{' '}
              <em>Sem clube</em> e poderá ser contratado por outro time.
              <div className="mt-4 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setReleaseTarget(null)}
                  disabled={releasing}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmRelease}
                  disabled={releasing}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {releasing ? 'Liberando...' : 'Liberar'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
