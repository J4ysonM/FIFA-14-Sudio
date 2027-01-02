import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  ImagePlus,
  List,
  Minus,
  Plus,
  RefreshCw,
  Save,
  Search,
  Shield,
  Trash2,
  Trophy,
  X,
} from 'lucide-react';
import { useReportUnsaved } from '../lib/unsavedChanges';
import {
  api,
  ApiError,
  type ClubSummary,
  type LeagueItem,
  type NationItem,
} from '../services/api';

interface LeaguesViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onOpenLeagueClubs: (leagueId: number) => void;
}

type ViewMode = 'cm14' | 'table';

interface LeagueDraft {
  leaguename: string;
  display_name: string;
  long_name: string;
  leagueabbr: string;
  level: string;
  nationid: string;
  use_default_3d_logo: boolean;
  obj_win_promo: string;
  obj_champions: string;
  obj_europa: string;
  obj_medium: string;
  obj_relegation: string;
}

export function LeaguesView({ projectId, onNotify, onOpenLeagueClubs }: LeaguesViewProps) {
  const [leagues, setLeagues] = useState<LeagueItem[]>([]);
  const [nations, setNations] = useState<NationItem[]>([]);
  const [searchInput, setSearchInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>('cm14');

  const [selectedLeagueId, setSelectedLeagueId] = useState<number | null>(null);
  const [draft, setDraft] = useState<LeagueDraft | null>(null);
  const [saving, setSaving] = useState(false);

  const [leagueClubs, setLeagueClubs] = useState<ClubSummary[]>([]);
  const [showClubLogos, setShowClubLogos] = useState(true);
  const [loadingClubs, setLoadingClubs] = useState(false);
  const [failedImgUrls, setFailedImgUrls] = useState<Record<string, true>>({});

  const markImgFailed = useCallback((url: string) => {
    setFailedImgUrls((prev) => (prev[url] ? prev : { ...prev, [url]: true }));
  }, []);

  const [swapTargetId, setSwapTargetId] = useState<string>('');
  const [swapping, setSwapping] = useState(false);
  const [tuning, setTuning] = useState(false);
  const [uploadingSlot, setUploadingSlot] = useState<'main' | 'banner' | null>(null);

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createForm, setCreateForm] = useState({
    leagueid: '',
    leaguename: '',
    leagueabbr: '',
    nationid: '',
    level: '1',
  });
  const [creating, setCreating] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<LeagueItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const mainLogoInputRef = useRef<HTMLInputElement | null>(null);
  const bannerLogoInputRef = useRef<HTMLInputElement | null>(null);

  const loadData = useCallback(
    async (keepId?: number | null) => {
      setLoading(true);
      setError(null);
      try {
        const [lgList, natList] = await Promise.all([
          api.listLeagues(projectId, ''),
          nations.length > 0 ? Promise.resolve(nations) : api.listNations(projectId),
        ]);
        setLeagues(lgList);
        if (nations.length === 0) setNations(natList);
        const preferredId = keepId ?? selectedLeagueId;
        if (preferredId && lgList.some((l) => l.leagueid === preferredId)) {
          setSelectedLeagueId(preferredId);
        } else if (lgList.length > 0) {
          setSelectedLeagueId(lgList[0].leagueid);
        } else {
          setSelectedLeagueId(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Erro ao carregar ligas.');
      } finally {
        setLoading(false);
      }
    },
    [projectId, nations, selectedLeagueId],
  );

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const filteredLeagues = useMemo(() => {
    const q = searchInput.trim().toLowerCase();
    if (!q) return leagues;
    return leagues.filter(
      (l) =>
        l.leaguename.toLowerCase().includes(q) ||
        l.leagueabbr.toLowerCase().includes(q) ||
        String(l.leagueid).includes(q),
    );
  }, [leagues, searchInput]);

  const selectedLeague = useMemo(
    () => leagues.find((l) => l.leagueid === selectedLeagueId) ?? null,
    [leagues, selectedLeagueId],
  );

  const isDirty = useMemo(() => {
    if (!selectedLeague || !draft) return false;
    return (
      draft.leaguename !== selectedLeague.leaguename ||
      draft.display_name !== (selectedLeague.display_name || selectedLeague.leaguename) ||
      draft.long_name !== (selectedLeague.long_name || selectedLeague.leaguename) ||
      draft.leagueabbr !== (selectedLeague.leagueabbr || '') ||
      draft.level !== String(selectedLeague.level || 1) ||
      draft.nationid !== (selectedLeague.nationid ? String(selectedLeague.nationid) : '') ||
      draft.use_default_3d_logo !== Boolean(selectedLeague.use_default_3d_logo) ||
      draft.obj_win_promo !== String(selectedLeague.obj_win_promo ?? 2) ||
      draft.obj_champions !== String(selectedLeague.obj_champions ?? 5) ||
      draft.obj_europa !== String(selectedLeague.obj_europa ?? 9) ||
      draft.obj_medium !== String(selectedLeague.obj_medium ?? 13) ||
      draft.obj_relegation !== String(selectedLeague.obj_relegation ?? 15)
    );
  }, [selectedLeague, draft]);

  useReportUnsaved('leagues', isDirty);

  useEffect(() => {
    if (!selectedLeague) {
      setDraft(null);
      setLeagueClubs([]);
      return;
    }
    setDraft({
      leaguename: selectedLeague.leaguename,
      display_name: selectedLeague.display_name || selectedLeague.leaguename,
      long_name: selectedLeague.long_name || selectedLeague.leaguename,
      leagueabbr: selectedLeague.leagueabbr || '',
      level: String(selectedLeague.level || 1),
      nationid: selectedLeague.nationid ? String(selectedLeague.nationid) : '',
      use_default_3d_logo: Boolean(selectedLeague.use_default_3d_logo),
      obj_win_promo: String(selectedLeague.obj_win_promo ?? 2),
      obj_champions: String(selectedLeague.obj_champions ?? 5),
      obj_europa: String(selectedLeague.obj_europa ?? 9),
      obj_medium: String(selectedLeague.obj_medium ?? 13),
      obj_relegation: String(selectedLeague.obj_relegation ?? 15),
    });

    let active = true;
    setLoadingClubs(true);
    api
      .listClubs(projectId, { leagueId: selectedLeague.leagueid, page: 1, pageSize: 100 })
      .then((res) => {
        if (active) setLeagueClubs(res.items);
      })
      .catch(() => {
        if (active) setLeagueClubs([]);
      })
      .finally(() => {
        if (active) setLoadingClubs(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, selectedLeague]);

  const handleSave = useCallback(async () => {
    if (!selectedLeague || !draft) return;
    if (!draft.leaguename.trim()) {
      onNotify('error', 'Informe o nome da liga.');
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateLeague(projectId, selectedLeague.leagueid, {
        leaguename: draft.leaguename.trim(),
        display_name: draft.display_name.trim() || draft.leaguename.trim(),
        long_name: draft.long_name.trim() || draft.leaguename.trim(),
        leagueabbr: draft.leagueabbr.trim().toUpperCase(),
        level: Number(draft.level) || 1,
        nationid: draft.nationid ? Number(draft.nationid) : null,
        use_default_3d_logo: draft.use_default_3d_logo,
        obj_win_promo: Number(draft.obj_win_promo) || 2,
        obj_champions: Number(draft.obj_champions) || 5,
        obj_europa: Number(draft.obj_europa) || 9,
        obj_medium: Number(draft.obj_medium) || 13,
        obj_relegation: Number(draft.obj_relegation) || 15,
      });
      setLeagues((prev) => prev.map((l) => (l.leagueid === updated.leagueid ? updated : l)));
      onNotify('success', `Liga "${updated.leaguename}" salva com sucesso.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar liga.');
    } finally {
      setSaving(false);
    }
  }, [draft, onNotify, projectId, selectedLeague]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (selectedLeague && draft && !saving && !showCreateModal) {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [selectedLeague, draft, saving, showCreateModal, handleSave]);

  const handleUploadLogo = async (slot: 'main' | 'banner', file: File) => {
    if (!selectedLeague) return;
    setUploadingSlot(slot);
    try {
      const res = await api.uploadLeagueLogo(projectId, selectedLeague.leagueid, slot, file);
      setLeagues((prev) =>
        prev.map((l) =>
          l.leagueid === selectedLeague.leagueid
            ? slot === 'main'
              ? { ...l, has_logo_main: true, has_custom_logo_main: true, logo_main_url: res.logo_url }
              : { ...l, has_logo_banner: true, has_custom_logo_banner: true, logo_banner_url: res.logo_url }
            : l,
        ),
      );
      onNotify('success', `Logo (${slot === 'main' ? '256×256' : '256×64'}) da liga atualizado.`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar logo da liga.');
    } finally {
      setUploadingSlot(null);
    }
  };

  const handleDeleteLogo = async (slot: 'main' | 'banner') => {
    if (!selectedLeague) return;
    try {
      await api.deleteLeagueLogo(projectId, selectedLeague.leagueid, slot);
      await loadData(selectedLeague.leagueid);
      onNotify('success', 'Logo customizado da liga removido.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover logo.');
    }
  };

  const handleSwapIds = async () => {
    if (!selectedLeague || !swapTargetId) {
      onNotify('error', 'Escolha a outra liga para trocar os IDs.');
      return;
    }
    const targetId = Number(swapTargetId);
    setSwapping(true);
    try {
      await api.swapLeagueIds(projectId, selectedLeague.leagueid, targetId);
      setSwapTargetId('');
      onNotify('success', `IDs trocados com sucesso entre ${selectedLeague.leagueid} e ${targetId}.`);
      await loadData(targetId);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao trocar IDs de liga.');
    } finally {
      setSwapping(false);
    }
  };

  const handleTuneOverall = async (delta: 1 | -1) => {
    if (!selectedLeague) return;
    setTuning(true);
    try {
      const res = await api.tuneLeagueOverall(projectId, selectedLeague.leagueid, delta);
      onNotify(
        'success',
        `Overall da liga "${selectedLeague.leaguename}" ajustado em ${delta > 0 ? '+1' : '-1'} (${res.updated} jogador(es)).`,
      );
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao ajustar Overall da liga.');
    } finally {
      setTuning(false);
    }
  };

  const handleCreateLeague = async () => {
    const name = createForm.leaguename.trim();
    if (!name) {
      onNotify('error', 'Informe o nome da nova liga.');
      return;
    }
    setCreating(true);
    try {
      const created = await api.createLeague(projectId, {
        ...(createForm.leagueid.trim() ? { leagueid: Number(createForm.leagueid.trim()) } : {}),
        leaguename: name,
        leagueabbr: createForm.leagueabbr.trim().toUpperCase(),
        nationid: createForm.nationid ? Number(createForm.nationid) : null,
        level: Number(createForm.level) || 1,
      });
      setShowCreateModal(false);
      setCreateForm({ leagueid: '', leaguename: '', leagueabbr: '', nationid: '', level: '1' });
      onNotify('success', `Liga "${created.leaguename}" criada (ID ${created.leagueid}).`);
      await loadData(created.leagueid);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao criar liga.');
    } finally {
      setCreating(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api.deleteLeague(projectId, deleteTarget.leagueid);
      onNotify(
        'success',
        `Liga "${deleteTarget.leaguename}" removida (${res.clubes_desvinculados} clube(s) desvinculado(s)).`,
      );
      setDeleteTarget(null);
      await loadData(null);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover liga.');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-[#f0f0f0]">
      {/* Barra superior verde estilo Creation Master 14 */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[#9ab887] bg-[#d8f1c7] px-2 py-1.5">
        <select
          aria-label="Selecionar liga"
          value={selectedLeagueId ?? ''}
          onChange={(e) => {
            const val = Number(e.target.value);
            if (!Number.isNaN(val)) {
              setSelectedLeagueId(val);
              setViewMode('cm14');
            }
          }}
          className="h-7 min-w-[220px] max-w-[300px] border border-[#7c9470] bg-white px-2 text-[12px] font-medium text-[#111] outline-none focus:border-[#0078d7]"
        >
          {leagues.length === 0 ? (
            <option value="">(Nenhuma liga)</option>
          ) : (
            leagues.map((lg) => (
              <option key={lg.leagueid} value={lg.leagueid}>
                {lg.leaguename} ({lg.club_count})
              </option>
            ))
          )}
        </select>

        <button
          type="button"
          onClick={() => loadData(selectedLeagueId)}
          title="Recarregar ligas"
          className="inline-flex h-7 w-7 items-center justify-center border border-[#9ab887] bg-[#f4fbf0] text-[#2c5220] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>

        <div className="relative min-w-[160px] max-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#5c6f52]" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Filtrar liga..."
            className="h-7 w-full border border-[#9ab887] bg-white pl-7 pr-6 text-[12px] text-[#111] outline-none focus:border-[#0078d7]"
          />
          {searchInput && (
            <button
              type="button"
              onClick={() => setSearchInput('')}
              aria-label="Limpar filtro"
              className="absolute right-1 top-1/2 -translate-y-1/2 p-0.5 text-[#555]"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>

        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowCreateModal(true)}
            className="inline-flex h-7 items-center gap-1 border border-[#7c9470] bg-[#f4fbf0] px-2.5 text-[11px] font-medium text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
          >
            <Plus className="h-3.5 w-3.5 text-[#15803d]" />
            Nova liga
          </button>
          <button
            type="button"
            disabled={!selectedLeague}
            onClick={() => selectedLeague && setDeleteTarget(selectedLeague)}
            className="inline-flex h-7 items-center gap-1 border border-[#7c9470] bg-[#f4fbf0] px-2.5 text-[11px] text-[#991b1b] hover:border-[#dc2626] hover:bg-[#fef2f2] disabled:opacity-45"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Excluir
          </button>
          <button
            type="button"
            disabled={!selectedLeague || !draft || saving}
            onClick={handleSave}
            className="inline-flex h-7 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-3 text-[11px] font-semibold text-white hover:bg-[#0063b1] disabled:opacity-45"
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? 'Salvando...' : 'Salvar'}
          </button>
          <button
            type="button"
            onClick={() => setViewMode((m) => (m === 'cm14' ? 'table' : 'cm14'))}
            className={`inline-flex h-7 items-center gap-1 border px-2.5 text-[11px] transition-colors duration-150 ${
              viewMode === 'table'
                ? 'border-[#0078d7] bg-[#cce4f7] font-semibold text-[#003c74]'
                : 'border-[#7c9470] bg-[#f4fbf0] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]'
            }`}
          >
            {viewMode === 'table' ? <Trophy className="h-3.5 w-3.5" /> : <List className="h-3.5 w-3.5" />}
            {viewMode === 'table' ? 'Editor CM14' : 'Lista'}
          </button>
        </div>
      </div>

      {error && (
        <div className="border-b border-[#dc2626] bg-[#fef2f2] px-3 py-2 text-[12px] text-[#991b1b]">
          {error}
        </div>
      )}

      {/* Modo Lista em Tabela */}
      <div key={viewMode} className="subtab-fade flex min-h-0 flex-1 flex-col">
      {viewMode === 'table' ? (
        <div className="flex-1 overflow-auto bg-white">
          <table className="w-full border-collapse text-left text-[12px]">
            <thead className="sticky top-0 bg-[#eceff2] text-[11px] font-semibold text-[#222]">
              <tr>
                <th className="w-16 border-b border-r border-[#c8cdd3] px-2.5 py-1.5 text-right">ID</th>
                <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nome da Liga</th>
                <th className="w-20 border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Sigla</th>
                <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">País</th>
                <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Nível</th>
                <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Clubes</th>
                <th className="w-40 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Ações</th>
              </tr>
            </thead>
            <tbody>
              {filteredLeagues.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-[#555]">
                    {loading ? 'Carregando ligas...' : 'Nenhuma liga encontrada para esse filtro.'}
                  </td>
                </tr>
              ) : (
                filteredLeagues.map((lg, idx) => (
                  <tr
                    key={lg.leagueid}
                    onClick={() => {
                      setSelectedLeagueId(lg.leagueid);
                      setViewMode('cm14');
                    }}
                    className={`cursor-pointer ${
                      lg.leagueid === selectedLeagueId
                        ? 'bg-[#cce4f7]'
                        : idx % 2 === 1
                          ? 'bg-[#f7f9fb] hover:bg-[#e5f1fb]'
                          : 'bg-white hover:bg-[#e5f1fb]'
                    }`}
                  >
                    <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-right font-mono tabular-nums text-[11px]">
                      {lg.leagueid}
                    </td>
                    <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#111]">
                      {lg.leaguename}
                    </td>
                    <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[11px]">
                      {lg.leagueabbr || '—'}
                    </td>
                    <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-[#333]">
                      {lg.nation_name}
                    </td>
                    <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono">
                      {lg.level}
                    </td>
                    <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono">
                      {lg.club_count}
                    </td>
                    <td
                      className="border-b border-[#e2e6ea] px-2 py-1 text-center"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        type="button"
                        onClick={() => onOpenLeagueClubs(lg.leagueid)}
                        className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[11px] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                      >
                        <Shield className="h-3 w-3" />
                        Ver clubes
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : !selectedLeague || !draft ? (
        <div className="flex flex-1 items-center justify-center bg-[#f0f0f0] p-6 text-[13px] text-[#555]">
          {loading
            ? 'Carregando ligas do projeto...'
            : 'Nenhuma liga encontrada neste projeto. Clique em "Nova liga" para adicionar.'}
        </div>
      ) : (
        /* Layout Creation Master 14 fiel à imagem de referência */
        <div className="flex-1 overflow-auto p-2.5">
          <div className="grid grid-cols-1 gap-2.5 lg:grid-cols-[270px_270px_270px_1fr]">
            {/* Coluna 1: Times da liga + Objetivos */}
            <div className="space-y-2.5">
              <div className="border border-[#9aa5b1] bg-white">
                <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-[#f4f5f6] px-2 py-1">
                  <span className="text-[11px] font-semibold text-[#111]">
                    Times ({leagueClubs.length})
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowClubLogos((v) => !v)}
                    className={`border px-2 py-0.5 text-[11px] ${
                      showClubLogos
                        ? 'border-[#0078d7] bg-[#e5f1fb] text-[#003c74]'
                        : 'border-[#adadad] bg-[#e1e1e1] text-[#222]'
                    }`}
                  >
                    {showClubLogos ? 'Ocultar logos' : 'Mostrar logos'}
                  </button>
                </div>
                <div className="max-h-[340px] min-h-[200px] overflow-y-auto p-2">
                  {loadingClubs ? (
                    <div className="py-10 text-center text-[11px] text-[#666]">Carregando times...</div>
                  ) : leagueClubs.length === 0 ? (
                    <div className="py-10 text-center text-[11px] text-[#666]">
                      Nenhum clube vinculado a esta liga.
                    </div>
                  ) : showClubLogos ? (
                    <div className="grid grid-cols-3 gap-2">
                      {leagueClubs.map((c) => (
                        <button
                          key={c.teamid}
                          type="button"
                          onClick={() => onOpenLeagueClubs(selectedLeague.leagueid)}
                          title={`Abrir ${c.teamname} (ID ${c.teamid})`}
                          className="flex flex-col items-center gap-1 rounded-[2px] border border-transparent p-1 text-center hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                        >
                          {c.has_logo && c.logo_url && !failedImgUrls[c.logo_url] ? (
                            <img
                              src={c.logo_url}
                              alt={c.teamname}
                              onError={() => markImgFailed(c.logo_url!)}
                              className="h-10 w-10 object-contain"
                            />
                          ) : (
                            <div className="flex h-10 w-10 items-center justify-center border border-[#d0d5db] bg-[#f5f6f7]">
                              <Shield className="h-5 w-5 text-[#6b7280]" />
                            </div>
                          )}
                          <span className="line-clamp-2 text-[10px] leading-tight text-[#111]">
                            {c.teamname}
                          </span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <ul className="space-y-0.5 text-[11px]">
                      {leagueClubs.map((c) => (
                        <li key={c.teamid}>
                          <button
                            type="button"
                            onClick={() => onOpenLeagueClubs(selectedLeague.leagueid)}
                            className="flex w-full items-center justify-between px-1.5 py-0.5 text-left hover:bg-[#e5f1fb]"
                          >
                            <span className="truncate">{c.teamname}</span>
                            <span className="ml-2 font-mono text-[10px] text-[#666]">
                              {c.teamid}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] px-2.5 pb-2.5 pt-1.5">
                <legend className="px-1 text-[11px] font-semibold text-[#222]">
                  Posição necessária para objetivos
                </legend>
                <div className="mt-1 space-y-1.5 text-[11px]">
                  {[
                    { key: 'obj_win_promo', label: 'Título / Acesso direto' },
                    { key: 'obj_champions', label: 'Champions / Playoff' },
                    { key: 'obj_europa', label: 'Liga Europa / Class. alta' },
                    { key: 'obj_medium', label: 'Classificação média' },
                    { key: 'obj_relegation', label: 'Evitar rebaixamento' },
                  ].map((item) => (
                    <div key={item.key} className="flex items-center justify-between gap-2">
                      <span className="text-[#222]">{item.label}</span>
                      <input
                        type="number"
                        min={1}
                        max={40}
                        value={draft[item.key as keyof LeagueDraft] as string}
                        onChange={(e) => setDraft({ ...draft, [item.key]: e.target.value })}
                        className="h-6 w-14 border border-[#adadad] bg-white px-1.5 text-right font-mono text-[11px] outline-none focus:border-[#0078d7]"
                      />
                    </div>
                  ))}
                </div>
              </fieldset>
            </div>

            {/* Coluna 2: Nomes e outras informações */}
            <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] px-3 pb-3 pt-1.5">
              <legend className="px-1 text-[11px] font-semibold text-[#222]">
                Nomes e outras informações
              </legend>
              <div className="mt-1 space-y-2 text-[11px]">
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">Nome no Banco</span>
                  <input
                    type="text"
                    value={draft.leaguename}
                    onChange={(e) => setDraft({ ...draft, leaguename: e.target.value })}
                    className="h-6 border border-[#adadad] bg-white px-1.5 text-[11px] outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">Nome</span>
                  <input
                    type="text"
                    value={draft.display_name}
                    onChange={(e) => setDraft({ ...draft, display_name: e.target.value })}
                    className="h-6 border border-[#adadad] bg-white px-1.5 text-[11px] outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">Nome Longo</span>
                  <input
                    type="text"
                    value={draft.long_name}
                    onChange={(e) => setDraft({ ...draft, long_name: e.target.value })}
                    className="h-6 border border-[#adadad] bg-white px-1.5 text-[11px] outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">Sigla</span>
                  <input
                    type="text"
                    maxLength={10}
                    value={draft.leagueabbr}
                    onChange={(e) => setDraft({ ...draft, leagueabbr: e.target.value.toUpperCase() })}
                    className="h-6 w-24 border border-[#adadad] bg-white px-1.5 font-mono text-[11px] uppercase outline-none focus:border-[#0078d7]"
                  />
                </label>
                <div className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">League ID</span>
                  <input
                    type="text"
                    readOnly
                    value={selectedLeague.leagueid}
                    className="h-6 w-24 border border-[#c5cbd3] bg-[#e9ecef] px-1.5 font-mono text-[11px] text-[#495057]"
                  />
                </div>
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#222]">Nível (Divisão)</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={draft.level}
                    onChange={(e) => setDraft({ ...draft, level: e.target.value })}
                    className="h-6 w-16 border border-[#adadad] bg-white px-1.5 font-mono text-[11px] outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <span className="text-[#005a9e] underline">País</span>
                  <select
                    value={draft.nationid}
                    onChange={(e) => setDraft({ ...draft, nationid: e.target.value })}
                    className="h-6 border border-[#adadad] bg-white px-1 text-[11px] outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Internacional</option>
                    {nations.map((n) => (
                      <option key={n.nationid} value={n.nationid}>
                        {n.nationname}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="flex items-center gap-2 pt-2 text-[11px] text-[#222]">
                  <input
                    type="checkbox"
                    checked={draft.use_default_3d_logo}
                    onChange={(e) => setDraft({ ...draft, use_default_3d_logo: e.target.checked })}
                  />
                  Usar logo 3D padrão EA Sports
                </label>

                <div className="pt-2">
                  <div className="flex h-36 items-center justify-center border border-[#adb5bd] bg-[#e9ecef]">
                    {selectedLeague.has_logo_main &&
                    selectedLeague.logo_main_url &&
                    !failedImgUrls[selectedLeague.logo_main_url] ? (
                      <img
                        src={selectedLeague.logo_main_url}
                        alt={selectedLeague.leaguename}
                        onError={() => markImgFailed(selectedLeague.logo_main_url!)}
                        className="max-h-32 max-w-full object-contain"
                      />
                    ) : (
                      <div className="text-center text-[#6b7280]">
                        <Trophy className="mx-auto mb-1 h-10 w-10 stroke-[1.2]" />
                        <span className="text-[10px]">Sem logo 256×256</span>
                      </div>
                    )}
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-[#555]">
                    <span className="font-mono">256 × 256</span>
                    <button
                      type="button"
                      onClick={() => mainLogoInputRef.current?.click()}
                      className="border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                    >
                      Enviar PNG
                    </button>
                  </div>
                </div>
              </div>
            </fieldset>

            {/* Coluna 3: Logos (256x256 + 256x64) */}
            <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] px-3 pb-3 pt-1.5">
              <legend className="px-1 text-[11px] font-semibold text-[#222]">Logos</legend>
              <div className="mt-1 space-y-3">
                <div>
                  <div className="flex h-52 items-center justify-center border border-[#adb5bd] bg-[#e9ecef]">
                    {selectedLeague.has_logo_main &&
                    selectedLeague.logo_main_url &&
                    !failedImgUrls[selectedLeague.logo_main_url] ? (
                      <img
                        src={selectedLeague.logo_main_url}
                        alt={`Logo ${selectedLeague.leaguename}`}
                        onError={() => markImgFailed(selectedLeague.logo_main_url!)}
                        className="max-h-48 max-w-full object-contain"
                      />
                    ) : (
                      <div className="text-center text-[#6b7280]">
                        <Trophy className="mx-auto mb-1 h-14 w-14 stroke-[1.2]" />
                        <span className="text-[11px]">Logo principal</span>
                      </div>
                    )}
                  </div>
                  <input
                    ref={mainLogoInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.target.value = '';
                      if (f) handleUploadLogo('main', f);
                    }}
                  />
                  <div className="mt-1 flex items-center gap-1">
                    <button
                      type="button"
                      disabled={uploadingSlot !== null}
                      onClick={() => mainLogoInputRef.current?.click()}
                      className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                    >
                      <ImagePlus className="h-3 w-3" />
                      Enviar
                    </button>
                    <button
                      type="button"
                      disabled={!(selectedLeague.has_custom_logo_main ?? selectedLeague.has_logo_main)}
                      onClick={() => handleDeleteLogo('main')}
                      title="Remover logo customizado"
                      className="inline-flex h-6 items-center border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#991b1b] hover:border-[#dc2626] hover:bg-[#fef2f2] disabled:opacity-40"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                    <span className="ml-auto font-mono text-[10px] text-[#555]">256 × 256</span>
                  </div>
                </div>

                <div>
                  <div className="flex h-20 items-center justify-center border border-[#adb5bd] bg-[#e9ecef] px-2">
                    {selectedLeague.has_logo_banner &&
                    selectedLeague.logo_banner_url &&
                    !failedImgUrls[selectedLeague.logo_banner_url] ? (
                      <img
                        src={selectedLeague.logo_banner_url}
                        alt={`Banner ${selectedLeague.leaguename}`}
                        onError={() => markImgFailed(selectedLeague.logo_banner_url!)}
                        className="max-h-16 max-w-full object-contain"
                      />
                    ) : (
                      <span className="text-[11px] text-[#6b7280]">Logo horizontal 256 × 64</span>
                    )}
                  </div>
                  <input
                    ref={bannerLogoInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.target.value = '';
                      if (f) handleUploadLogo('banner', f);
                    }}
                  />
                  <div className="mt-1 flex items-center gap-1">
                    <button
                      type="button"
                      disabled={uploadingSlot !== null}
                      onClick={() => bannerLogoInputRef.current?.click()}
                      className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                    >
                      <ImagePlus className="h-3 w-3" />
                      Enviar
                    </button>
                    <button
                      type="button"
                      disabled={!(selectedLeague.has_custom_logo_banner ?? selectedLeague.has_logo_banner)}
                      onClick={() => handleDeleteLogo('banner')}
                      title="Remover banner customizado"
                      className="inline-flex h-6 items-center border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#991b1b] hover:border-[#dc2626] hover:bg-[#fef2f2] disabled:opacity-40"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                    <span className="ml-auto font-mono text-[10px] text-[#555]">256 × 64</span>
                  </div>
                </div>
              </div>
            </fieldset>

            {/* Coluna 4: Trocar IDs + Ajuste de Overall */}
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2 self-start">
              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] px-3 pb-3 pt-1.5">
                <legend className="px-1 text-[11px] font-semibold text-[#222]">
                  Trocar IDs de Liga
                </legend>
                <div className="mt-2 flex flex-col items-center gap-2">
                  <input
                    type="text"
                    readOnly
                    value={`${selectedLeague.leaguename} (${selectedLeague.leagueid})`}
                    className="h-6 w-full border border-[#c5cbd3] bg-[#e9ecef] px-2 text-center text-[11px] text-[#495057]"
                  />
                  <button
                    type="button"
                    disabled={!swapTargetId || swapping}
                    onClick={handleSwapIds}
                    title="Trocar os IDs das duas ligas selecionadas"
                    className="inline-flex h-12 w-12 items-center justify-center border border-[#9aa5b1] bg-[#e1e1e1] text-[#005a9e] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-45"
                  >
                    <ArrowLeftRight className="h-6 w-6" />
                  </button>
                  <select
                    value={swapTargetId}
                    onChange={(e) => setSwapTargetId(e.target.value)}
                    className="h-6 w-full border border-[#adadad] bg-white px-1 text-[11px] outline-none focus:border-[#0078d7]"
                  >
                    <option value="">Selecionar liga...</option>
                    {leagues
                      .filter((l) => l.leagueid !== selectedLeague.leagueid)
                      .map((l) => (
                        <option key={l.leagueid} value={l.leagueid}>
                          {l.leaguename} ({l.leagueid})
                        </option>
                      ))}
                  </select>
                </div>
              </fieldset>

              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] px-3 pb-3 pt-1.5">
                <legend className="px-1 text-[11px] font-semibold text-[#222]">
                  Ajuste de Overall dos Jogadores
                </legend>
                <div className="mt-4 flex items-center justify-center gap-4">
                  <button
                    type="button"
                    disabled={tuning || leagueClubs.length === 0}
                    onClick={() => handleTuneOverall(1)}
                    title="Aumentar em +1 o Overall de todos os jogadores desta liga"
                    className="inline-flex h-12 w-12 items-center justify-center border border-[#005a9e] bg-[#e5f1fb] text-[#005a9e] hover:bg-[#cce4f7] disabled:opacity-45"
                  >
                    <Plus className="h-7 w-7 stroke-[2.5]" />
                  </button>
                  <button
                    type="button"
                    disabled={tuning || leagueClubs.length === 0}
                    onClick={() => handleTuneOverall(-1)}
                    title="Diminuir em -1 o Overall de todos os jogadores desta liga"
                    className="inline-flex h-12 w-12 items-center justify-center border border-[#005a9e] bg-[#e5f1fb] text-[#005a9e] hover:bg-[#cce4f7] disabled:opacity-45"
                  >
                    <Minus className="h-7 w-7 stroke-[2.5]" />
                  </button>
                </div>
                <p className="mt-3 text-center text-[10px] text-[#555]">
                  Altera todos os atletas dos {leagueClubs.length} clube(s) desta liga.
                </p>
              </fieldset>
            </div>
          </div>
        </div>
      )}
      </div>

      {/* Modal Nova Liga */}
      {showCreateModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Criar nova liga"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold">
              <span>Nova Liga</span>
              <button type="button" onClick={() => setShowCreateModal(false)} className="px-1.5 hover:bg-[#e81123] hover:text-white">
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <label className="block">
                Nome da Liga
                <input
                  type="text"
                  value={createForm.leaguename}
                  onChange={(e) => setCreateForm({ ...createForm, leaguename: e.target.value })}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                />
              </label>
              <div className="grid grid-cols-3 gap-2">
                <label className="block">
                  Sigla
                  <input
                    type="text"
                    maxLength={10}
                    value={createForm.leagueabbr}
                    onChange={(e) => setCreateForm({ ...createForm, leagueabbr: e.target.value.toUpperCase() })}
                    className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono uppercase outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="block">
                  Nível
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={createForm.level}
                    onChange={(e) => setCreateForm({ ...createForm, level: e.target.value })}
                    className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </label>
                <label className="block">
                  ID (opcional)
                  <input
                    type="number"
                    value={createForm.leagueid}
                    onChange={(e) => setCreateForm({ ...createForm, leagueid: e.target.value })}
                    placeholder="Auto"
                    className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </label>
              </div>
              <label className="block">
                País
                <select
                  value={createForm.nationid}
                  onChange={(e) => setCreateForm({ ...createForm, nationid: e.target.value })}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                >
                  <option value="">Internacional</option>
                  {nations.map((n) => (
                    <option key={n.nationid} value={n.nationid}>
                      {n.nationname}
                    </option>
                  ))}
                </select>
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={creating}
                  onClick={handleCreateLeague}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {creating ? 'Criando...' : 'Criar liga'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal Excluir Liga */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar exclusão da liga"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold">
              Excluir liga
            </div>
            <div className="space-y-2 p-4 text-[12px]">
              <p>
                Remover a liga <strong>{deleteTarget.leaguename}</strong> (ID {deleteTarget.leagueid})?
              </p>
              <p className="text-[#495057]">
                Os <strong>{deleteTarget.club_count} clube(s)</strong> vinculados ficarão sem liga
                (nenhum clube ou jogador será apagado).
              </p>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  disabled={deleting}
                  onClick={() => setDeleteTarget(null)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={confirmDelete}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 font-medium text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deleting ? 'Removendo...' : 'Excluir'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
