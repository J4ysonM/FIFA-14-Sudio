import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2,
  ClipboardList,
  Plus,
  RefreshCw,
  Save,
  Search,
  UserCheck,
} from 'lucide-react';
import { useReportUnsaved } from '../lib/unsavedChanges';
import {
  api,
  ApiError,
  type FormationItem,
  type FormationPosition,
  type ManagerItem,
  type StadiumItem,
  type WorldSummary,
} from '../services/api';

interface WorldViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onChanged?: () => void;
}

type SubTab = 'formations' | 'stadiums' | 'managers';

const POSITION_OPTIONS: Array<{ code: number; abbr: string; label: string }> = [
  { code: 0, abbr: 'GOL', label: '0 · Goleiro (GOL)' },
  { code: 3, abbr: 'LD', label: '3 · Lateral Direito (LD)' },
  { code: 5, abbr: 'ZAG', label: '5 · Zagueiro (ZAG)' },
  { code: 7, abbr: 'LE', label: '7 · Lateral Esquerdo (LE)' },
  { code: 10, abbr: 'VOL', label: '10 · Volante (VOL)' },
  { code: 12, abbr: 'MD', label: '12 · Meia Direita (MD)' },
  { code: 14, abbr: 'MC', label: '14 · Meia Central (MC)' },
  { code: 16, abbr: 'ME', label: '16 · Meia Esquerda (ME)' },
  { code: 18, abbr: 'MEI', label: '18 · Meia Atacante (MEI)' },
  { code: 21, abbr: 'SA', label: '21 · Segundo Atacante (SA)' },
  { code: 23, abbr: 'PD', label: '23 · Ponta Direita (PD)' },
  { code: 25, abbr: 'ATA', label: '25 · Atacante (ATA)' },
  { code: 27, abbr: 'PE', label: '27 · Ponta Esquerda (PE)' },
];

const TACTIC_SLIDERS: Array<{
  key: keyof Pick<
    FormationItem,
    | 'buildupspeed'
    | 'builduppassing'
    | 'chancecreationpassing'
    | 'chancecreationcrossing'
    | 'chancecreationshooting'
    | 'defencepressure'
    | 'defenceaggression'
    | 'defenceteamwidth'
    | 'defencedefenderline'
  >;
  group: string;
  label: string;
}> = [
  { key: 'buildupspeed', group: 'Construção', label: 'Velocidade' },
  { key: 'builduppassing', group: 'Construção', label: 'Passe' },
  { key: 'chancecreationpassing', group: 'Criação', label: 'Passe' },
  { key: 'chancecreationcrossing', group: 'Criação', label: 'Cruzamento' },
  { key: 'chancecreationshooting', group: 'Criação', label: 'Finalização' },
  { key: 'defencepressure', group: 'Defesa', label: 'Pressão' },
  { key: 'defenceaggression', group: 'Defesa', label: 'Agressividade' },
  { key: 'defenceteamwidth', group: 'Defesa', label: 'Largura' },
  { key: 'defencedefenderline', group: 'Defesa', label: 'Linha defensiva' },
];

const DEFAULT_442: FormationPosition[] = [
  { slot: 0, position: 0, x: 0.06, y: 0.5 },
  { slot: 1, position: 3, x: 0.24, y: 0.16 },
  { slot: 2, position: 5, x: 0.22, y: 0.39 },
  { slot: 3, position: 5, x: 0.22, y: 0.61 },
  { slot: 4, position: 7, x: 0.24, y: 0.84 },
  { slot: 5, position: 16, x: 0.5, y: 0.16 },
  { slot: 6, position: 14, x: 0.48, y: 0.39 },
  { slot: 7, position: 14, x: 0.48, y: 0.61 },
  { slot: 8, position: 12, x: 0.5, y: 0.84 },
  { slot: 9, position: 25, x: 0.78, y: 0.37 },
  { slot: 10, position: 25, x: 0.78, y: 0.63 },
];

function posAbbr(code: number): string {
  const found = POSITION_OPTIONS.find((p) => p.code === code);
  return found ? found.abbr : String(code);
}

export function WorldView({ projectId, onNotify, onChanged }: WorldViewProps) {
  const [subTab, setSubTab] = useState<SubTab>('formations');
  const [summary, setSummary] = useState<WorldSummary | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState('');

  const [formations, setFormations] = useState<FormationItem[]>([]);
  const [selectedFormationId, setSelectedFormationId] = useState<number | null>(null);
  const [fmDraft, setFmDraft] = useState<FormationItem | null>(null);
  const [selectedSlot, setSelectedSlot] = useState<number>(0);
  const [draggingSlot, setDraggingSlot] = useState<number | null>(null);
  const pitchRef = useRef<SVGSVGElement | null>(null);

  const [stadiums, setStadiums] = useState<StadiumItem[]>([]);
  const [selectedStadiumId, setSelectedStadiumId] = useState<number | null>(null);
  const [stDraft, setStDraft] = useState<StadiumItem | null>(null);
  const [assignTeamId, setAssignTeamId] = useState<string>('');

  const [managers, setManagers] = useState<ManagerItem[]>([]);
  const [selectedManagerId, setSelectedManagerId] = useState<number | null>(null);
  const [mgDraft, setMgDraft] = useState<ManagerItem | null>(null);

  const isWorldDirty = useMemo(() => {
    if (fmDraft) {
      const origFm = formations.find((f) => f.formationid === fmDraft.formationid);
      if (!origFm || JSON.stringify(fmDraft) !== JSON.stringify(origFm)) return true;
    }
    if (stDraft) {
      const origSt = stadiums.find((s) => s.stadiumid === stDraft.stadiumid);
      if (!origSt || JSON.stringify(stDraft) !== JSON.stringify(origSt)) return true;
    }
    if (mgDraft) {
      const origMg = managers.find((m) => m.managerid === mgDraft.managerid);
      if (!origMg || JSON.stringify(mgDraft) !== JSON.stringify(origMg)) return true;
    }
    return false;
  }, [fmDraft, formations, stDraft, stadiums, mgDraft, managers]);

  useReportUnsaved('world', isWorldDirty);

  const loadAll = useCallback(
    async (syncFirst = false) => {
      try {
        if (syncFirst) {
          setSyncing(true);
          const syncRes = await api.syncWorldFromGame(projectId, false);
          if (syncRes.avisos && syncRes.avisos.length > 0) {
            onNotify('error', `Avisos ao sincronizar: ${syncRes.avisos[0]}`);
          }
        }
        const [sum, fms, sts, mgs] = await Promise.all([
          api.getWorldSummary(projectId),
          api.listFormations(projectId, search),
          api.listStadiums(projectId, search),
          api.listManagers(projectId, search),
        ]);
        setSummary(sum);
        setFormations(fms);
        setStadiums(sts);
        setManagers(mgs);

        if (fms.length > 0 && selectedFormationId === null) {
          setSelectedFormationId(fms[0].formationid);
          setFmDraft(fms[0]);
        }
        if (sts.length > 0 && selectedStadiumId === null) {
          setSelectedStadiumId(sts[0].stadiumid);
          setStDraft(sts[0]);
        }
        if (mgs.length > 0 && selectedManagerId === null) {
          setSelectedManagerId(mgs[0].managerid);
          setMgDraft(mgs[0]);
        }
      } catch (err) {
        onNotify(
          'error',
          err instanceof ApiError ? err.message : 'Erro ao carregar formações, estádios e treinadores.',
        );
      } finally {
        setSyncing(false);
      }
    },
    [projectId, search, selectedFormationId, selectedStadiumId, selectedManagerId, onNotify],
  );

  useEffect(() => {
    void loadAll(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const handleForceSync = async () => {
    setSyncing(true);
    try {
      const res = await api.syncWorldFromGame(projectId, true);
      onNotify(
        res.ok ? 'success' : 'error',
        res.ok
          ? `Sincronizado: ${res.formations} formação(ões), ${res.stadiums} estádio(s), ${res.managers} treinador(es).`
          : 'Não foi possível ler o banco original neste computador.',
      );
      await loadAll(false);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao sincronizar do jogo.');
    } finally {
      setSyncing(false);
    }
  };

  // Drag no campo SVG
  const handlePitchPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (draggingSlot === null || !fmDraft || !pitchRef.current) return;
    const rect = pitchRef.current.getBoundingClientRect();
    const x = Math.max(0.03, Math.min(0.97, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0.04, Math.min(0.96, (e.clientY - rect.top) / rect.height));
    setFmDraft((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        positions: prev.positions.map((p) =>
          p.slot === draggingSlot ? { ...p, x: Number(x.toFixed(3)), y: Number(y.toFixed(3)) } : p,
        ),
      };
    });
  };

  const handleSaveFormation = async () => {
    if (!fmDraft) return;
    if (!fmDraft.formationname.trim()) {
      onNotify('error', 'Informe o nome da formação.');
      return;
    }
    setSaving(true);
    try {
      const saved =
        fmDraft.formationid === 0
          ? await api.createFormation(projectId, {
              ...fmDraft,
              formationid: undefined,
            })
          : await api.updateFormation(projectId, fmDraft.formationid, fmDraft);
      setSelectedFormationId(saved.formationid);
      setFmDraft(saved);
      onNotify('success', `Formação "${saved.formationname}" salva no projeto.`);
      onChanged?.();
      await loadAll(false);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar formação.');
    } finally {
      setSaving(false);
    }
  };

  const handleNewFormation = () => {
    setSelectedFormationId(0);
    setFmDraft({
      formationid: 0,
      formationname: 'Nova 4-4-2',
      teamid: null,
      teamname: '',
      positions: DEFAULT_442.map((p) => ({ ...p })),
      buildupspeed: 50,
      builduppassing: 50,
      chancecreationpassing: 50,
      chancecreationcrossing: 50,
      chancecreationshooting: 50,
      defencepressure: 50,
      defenceaggression: 50,
      defenceteamwidth: 50,
      defencedefenderline: 50,
      is_custom: true,
      is_modified: true,
    });
    setSelectedSlot(0);
  };

  const handleSaveStadium = async () => {
    if (!stDraft) return;
    if (!stDraft.name.trim()) {
      onNotify('error', 'Informe o nome do estádio.');
      return;
    }
    setSaving(true);
    try {
      const saved =
        stDraft.stadiumid === 0
          ? await api.createStadium(projectId, { ...stDraft, stadiumid: undefined })
          : await api.updateStadium(projectId, stDraft.stadiumid, stDraft);
      setSelectedStadiumId(saved.stadiumid);
      setStDraft(saved);
      onNotify('success', `Estádio "${saved.name}" salvo no projeto.`);
      onChanged?.();
      await loadAll(false);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar estádio.');
    } finally {
      setSaving(false);
    }
  };

  const handleNewStadium = () => {
    setSelectedStadiumId(0);
    setStDraft({
      stadiumid: 0,
      name: 'Novo Estádio',
      capacity: 45000,
      nationid: summary?.nations[0]?.nationid ?? null,
      nationname: '',
      yearbuilt: 2013,
      total_clubes: 0,
      is_custom: true,
      is_modified: true,
    });
  };

  const handleAssignStadium = async () => {
    if (!stDraft || stDraft.stadiumid === 0 || !assignTeamId) return;
    setSaving(true);
    try {
      const res = await api.assignStadiumToClub(projectId, stDraft.stadiumid, Number(assignTeamId));
      onNotify('success', `Estádio atribuído ao clube "${res.teamname}".`);
      onChanged?.();
      await loadAll(false);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao atribuir estádio.');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveManager = async () => {
    if (!mgDraft) return;
    if (!mgDraft.firstname.trim() && !mgDraft.surname.trim() && !mgDraft.commonname.trim()) {
      onNotify('error', 'Informe nome, sobrenome ou apelido do treinador.');
      return;
    }
    setSaving(true);
    try {
      const saved =
        mgDraft.managerid === 0
          ? await api.createManager(projectId, { ...mgDraft, managerid: undefined })
          : await api.updateManager(projectId, mgDraft.managerid, mgDraft);
      setSelectedManagerId(saved.managerid);
      setMgDraft(saved);
      onNotify('success', 'Treinador salvo no projeto.');
      onChanged?.();
      await loadAll(false);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar treinador.');
    } finally {
      setSaving(false);
    }
  };

  const saveActionsRef = useRef({
    handleSaveFormation,
    handleSaveStadium,
    handleSaveManager,
  });
  saveActionsRef.current = {
    handleSaveFormation,
    handleSaveStadium,
    handleSaveManager,
  };

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (saving || !isWorldDirty) return;
      if (subTab === 'formations' && fmDraft) {
        e.preventDefault();
        void saveActionsRef.current.handleSaveFormation();
      } else if (subTab === 'stadiums' && stDraft) {
        e.preventDefault();
        void saveActionsRef.current.handleSaveStadium();
      } else if (subTab === 'managers' && mgDraft) {
        e.preventDefault();
        void saveActionsRef.current.handleSaveManager();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [saving, isWorldDirty, subTab, fmDraft, stDraft, mgDraft]);

  const handleNewManager = () => {
    setSelectedManagerId(0);
    setMgDraft({
      managerid: 0,
      firstname: 'Novo',
      surname: 'Treinador',
      commonname: '',
      nationality: summary?.nations[0]?.nationid ?? null,
      nationname: '',
      teamid: null,
      teamname: '',
      headassetid: 0,
      suitcode: 0,
      skintypecode: 1,
      is_custom: true,
      is_modified: true,
    });
  };

  const activeSlot = fmDraft?.positions.find((p) => p.slot === selectedSlot) ?? null;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-3">
      <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
        {/* Cabeçalho */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSubTab('formations')}
              className={`inline-flex items-center gap-1.5 border px-3 py-1 text-[12px] transition-colors duration-150 ${
                subTab === 'formations'
                  ? 'border-[#005a9e] bg-[#0078d7] font-medium text-white'
                  : 'border-[#adadad] bg-[#e1e1e1] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]'
              }`}
            >
              <ClipboardList className="h-3.5 w-3.5" />
              Formações & Táticas ({summary?.formations ?? formations.length})
            </button>
            <button
              type="button"
              onClick={() => setSubTab('stadiums')}
              className={`inline-flex items-center gap-1.5 border px-3 py-1 text-[12px] transition-colors duration-150 ${
                subTab === 'stadiums'
                  ? 'border-[#005a9e] bg-[#0078d7] font-medium text-white'
                  : 'border-[#adadad] bg-[#e1e1e1] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]'
              }`}
            >
              <Building2 className="h-3.5 w-3.5" />
              Estádios ({summary?.stadiums ?? stadiums.length})
            </button>
            <button
              type="button"
              onClick={() => setSubTab('managers')}
              className={`inline-flex items-center gap-1.5 border px-3 py-1 text-[12px] transition-colors duration-150 ${
                subTab === 'managers'
                  ? 'border-[#005a9e] bg-[#0078d7] font-medium text-white'
                  : 'border-[#adadad] bg-[#e1e1e1] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]'
              }`}
            >
              <UserCheck className="h-3.5 w-3.5" />
              Treinadores ({summary?.managers ?? managers.length})
            </button>
          </div>
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void loadAll(false);
                }}
                placeholder="Filtrar..."
                className="h-7 w-44 border border-[#adadad] bg-white pl-7 pr-2 text-[12px] focus:border-[#0078d7] focus:outline-none"
              />
            </div>
            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleForceSync()}
              className="inline-flex h-7 items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              Recarregar do jogo
            </button>
          </div>
        </div>

        {/* Conteúdo */}
        <div className="bg-white p-4 text-[12px]">
          <div key={subTab} className="subtab-fade">
          {subTab === 'formations' && (
            <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
              {/* Lista de formações */}
              <div className="space-y-2">
                <button
                  type="button"
                  onClick={handleNewFormation}
                  className="inline-flex w-full items-center justify-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d]"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Nova formação
                </button>
                <div className="max-h-[460px] overflow-auto border border-[#c5cbd3]">
                  {formations.length === 0 ? (
                    <div className="p-3 text-center text-[11px] text-[#555]">
                      Nenhuma formação carregada. Clique em <strong>Nova formação</strong> ou{' '}
                      <strong>Recarregar do jogo</strong>.
                    </div>
                  ) : (
                    formations.map((fm) => (
                      <button
                        key={fm.formationid}
                        type="button"
                        onClick={() => {
                          setSelectedFormationId(fm.formationid);
                          setFmDraft(fm);
                        }}
                        className={`block w-full border-b border-[#e2e6ea] px-2.5 py-1.5 text-left text-[12px] ${
                          selectedFormationId === fm.formationid
                            ? 'bg-[#0078d7] text-white'
                            : 'bg-white text-[#111] hover:bg-[#e5f1fb]'
                        }`}
                      >
                        <div className="font-medium">
                          {fm.formationname}
                          {fm.is_modified && (
                            <span className="ml-1 text-[10px] opacity-80">●</span>
                          )}
                        </div>
                        <div className={`text-[10px] ${selectedFormationId === fm.formationid ? 'text-white/80' : 'text-[#666]'}`}>
                          ID {fm.formationid}
                          {fm.teamname ? ` · ${fm.teamname}` : ''}
                        </div>
                      </button>
                    ))
                  )}
                </div>
              </div>

              {/* Editor de formação */}
              {!fmDraft ? (
                <div className="flex items-center justify-center border border-[#d0d5db] bg-[#f8f9fa] p-8 text-[#555]">
                  Selecione uma formação à esquerda ou clique em <strong>Nova formação</strong>.
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-end justify-between gap-2 border border-[#c5cbd3] bg-[#f8f9fa] p-3">
                    <div className="flex flex-wrap items-end gap-3">
                      <label className="space-y-0.5 text-[11px] font-medium text-[#333]">
                        Nome
                        <input
                          type="text"
                          value={fmDraft.formationname}
                          onChange={(e) => setFmDraft({ ...fmDraft, formationname: e.target.value })}
                          className="block h-7 w-52 border border-[#adadad] bg-white px-2 text-[12px]"
                        />
                      </label>
                      <label className="space-y-0.5 text-[11px] font-medium text-[#333]">
                        Clube vinculado
                        <select
                          value={fmDraft.teamid ?? ''}
                          onChange={(e) =>
                            setFmDraft({
                              ...fmDraft,
                              teamid: e.target.value ? Number(e.target.value) : null,
                            })
                          }
                          className="block h-7 w-52 border border-[#adadad] bg-white px-2 text-[12px]"
                        >
                          <option value="">Genérica (sem clube)</option>
                          {(summary?.teams ?? []).map((t) => (
                            <option key={t.teamid} value={t.teamid}>
                              {t.teamname} ({t.teamid})
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSaveFormation()}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <Save className="h-3.5 w-3.5" />
                      {saving ? 'Salvando...' : 'Salvar formação'}
                    </button>
                  </div>

                  <div className="grid gap-3 md:grid-cols-[1fr_270px]">
                    {/* Campo interativo */}
                    <div className="space-y-2 border border-[#c5cbd3] bg-[#f8f9fa] p-2.5">
                      <div className="flex items-center justify-between text-[11px] text-[#495057]">
                        <span>Arraste os jogadores no campo para ajustar o posicionamento:</span>
                        <span className="font-mono">Slot #{selectedSlot + 1}</span>
                      </div>
                      <svg
                        ref={pitchRef}
                        viewBox="0 0 100 66"
                        className="w-full cursor-crosshair select-none border border-[#14532d] bg-[#1e7a3d]"
                        onPointerMove={handlePitchPointerMove}
                        onPointerUp={() => setDraggingSlot(null)}
                        onPointerLeave={() => setDraggingSlot(null)}
                      >
                        {/* Linhas do campo */}
                        <rect x="1.5" y="1.5" width="97" height="63" fill="none" stroke="#dcfce7" strokeWidth="0.4" />
                        <line x1="50" y1="1.5" x2="50" y2="64.5" stroke="#dcfce7" strokeWidth="0.4" />
                        <circle cx="50" cy="33" r="8" fill="none" stroke="#dcfce7" strokeWidth="0.4" />
                        <rect x="1.5" y="17" width="14" height="32" fill="none" stroke="#dcfce7" strokeWidth="0.4" />
                        <rect x="84.5" y="17" width="14" height="32" fill="none" stroke="#dcfce7" strokeWidth="0.4" />
                        {/* Jogadores */}
                        {fmDraft.positions.map((p) => {
                          const active = p.slot === selectedSlot;
                          return (
                            <g
                              key={p.slot}
                              transform={`translate(${p.x * 100}, ${p.y * 66})`}
                              style={{ cursor: 'grab' }}
                              onPointerDown={(e) => {
                                e.stopPropagation();
                                setSelectedSlot(p.slot);
                                setDraggingSlot(p.slot);
                              }}
                            >
                              <circle
                                r={active ? 4.2 : 3.5}
                                fill={p.position === 0 ? '#eab308' : active ? '#0078d7' : '#ffffff'}
                                stroke={active ? '#fde047' : '#0f172a'}
                                strokeWidth={active ? 0.8 : 0.4}
                              />
                              <text
                                y={1.1}
                                textAnchor="middle"
                                fontSize="2.2"
                                fontWeight="bold"
                                fill={active && p.position !== 0 ? '#ffffff' : '#0f172a'}
                              >
                                {posAbbr(p.position)}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                      {activeSlot && (
                        <div className="flex flex-wrap items-center gap-3 border border-[#d0d5db] bg-white px-2.5 py-1.5 text-[11px]">
                          <label className="flex items-center gap-1.5">
                            <strong>Posição:</strong>
                            <select
                              value={activeSlot.position}
                              onChange={(e) =>
                                setFmDraft({
                                  ...fmDraft,
                                  positions: fmDraft.positions.map((p) =>
                                    p.slot === activeSlot.slot
                                      ? { ...p, position: Number(e.target.value) }
                                      : p,
                                  ),
                                })
                              }
                              className="h-6 border border-[#adadad] bg-white px-1.5 text-[11px]"
                            >
                              {POSITION_OPTIONS.map((opt) => (
                                <option key={opt.code} value={opt.code}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <span className="font-mono text-[#495057]">
                            X: {activeSlot.x.toFixed(2)} · Y: {activeSlot.y.toFixed(2)}
                          </span>
                        </div>
                      )}
                    </div>

                    {/* Sliders de táticas */}
                    <div className="space-y-2 border border-[#c5cbd3] bg-[#f8f9fa] p-2.5">
                      <div className="border-b border-[#d0d5db] pb-1 text-[11px] font-semibold text-[#1a1f26]">
                        Táticas personalizadas (1–100)
                      </div>
                      {TACTIC_SLIDERS.map((sl) => (
                        <label key={sl.key} className="block space-y-0.5 text-[11px]">
                          <div className="flex justify-between">
                            <span className="text-[#333]">
                              <span className="text-[#666]">{sl.group}:</span> {sl.label}
                            </span>
                            <span className="font-mono font-semibold">{fmDraft[sl.key]}</span>
                          </div>
                          <input
                            type="range"
                            min={1}
                            max={100}
                            value={fmDraft[sl.key]}
                            onChange={(e) =>
                              setFmDraft({ ...fmDraft, [sl.key]: Number(e.target.value) })
                            }
                            className="w-full accent-[#0078d7]"
                          />
                        </label>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {subTab === 'stadiums' && (
            <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
              <div className="space-y-2">
                <button
                  type="button"
                  onClick={handleNewStadium}
                  className="inline-flex w-full items-center justify-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d]"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Novo estádio
                </button>
                <div className="max-h-[420px] overflow-auto border border-[#c5cbd3]">
                  {stadiums.length === 0 ? (
                    <div className="p-3 text-center text-[11px] text-[#555]">
                      Nenhum estádio carregado. Clique em <strong>Novo estádio</strong> ou{' '}
                      <strong>Recarregar do jogo</strong>.
                    </div>
                  ) : (
                    stadiums.map((st) => (
                      <button
                        key={st.stadiumid}
                        type="button"
                        onClick={() => {
                          setSelectedStadiumId(st.stadiumid);
                          setStDraft(st);
                        }}
                        className={`block w-full border-b border-[#e2e6ea] px-2.5 py-1.5 text-left ${
                          selectedStadiumId === st.stadiumid
                            ? 'bg-[#0078d7] text-white'
                            : 'bg-white text-[#111] hover:bg-[#e5f1fb]'
                        }`}
                      >
                        <div className="font-medium">
                          {st.name}
                          {st.is_modified && <span className="ml-1 text-[10px]">●</span>}
                        </div>
                        <div className={`text-[10px] ${selectedStadiumId === st.stadiumid ? 'text-white/80' : 'text-[#666]'}`}>
                          ID {st.stadiumid} · {st.capacity.toLocaleString('pt-BR')} lug. · {st.total_clubes} clube(s)
                        </div>
                      </button>
                    ))
                  )}
                </div>
              </div>

              {!stDraft ? (
                <div className="flex items-center justify-center border border-[#d0d5db] bg-[#f8f9fa] p-8 text-[#555]">
                  Selecione um estádio à esquerda ou crie um novo.
                </div>
              ) : (
                <div className="space-y-4 border border-[#c5cbd3] bg-[#f8f9fa] p-4">
                  <div className="flex items-center justify-between border-b border-[#d0d5db] pb-2">
                    <h3 className="text-[13px] font-semibold">
                      {stDraft.stadiumid === 0 ? 'Novo estádio' : `${stDraft.name} (ID ${stDraft.stadiumid})`}
                    </h3>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSaveStadium()}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <Save className="h-3.5 w-3.5" />
                      {saving ? 'Salvando...' : 'Salvar estádio'}
                    </button>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Nome do estádio
                      <input
                        type="text"
                        value={stDraft.name}
                        onChange={(e) => setStDraft({ ...stDraft, name: e.target.value })}
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Capacidade
                      <input
                        type="number"
                        min={0}
                        max={200000}
                        value={stDraft.capacity}
                        onChange={(e) =>
                          setStDraft({ ...stDraft, capacity: Number(e.target.value) || 0 })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Ano de inauguração
                      <input
                        type="number"
                        min={1850}
                        max={2050}
                        value={stDraft.yearbuilt}
                        onChange={(e) =>
                          setStDraft({ ...stDraft, yearbuilt: Number(e.target.value) || 2013 })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      País
                      <select
                        value={stDraft.nationid ?? ''}
                        onChange={(e) =>
                          setStDraft({
                            ...stDraft,
                            nationid: e.target.value ? Number(e.target.value) : null,
                          })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      >
                        <option value="">Não informado</option>
                        {(summary?.nations ?? []).map((n) => (
                          <option key={n.nationid} value={n.nationid}>
                            {n.nationname}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>

                  {stDraft.stadiumid > 0 && (
                    <fieldset className="border border-[#c5cbd3] bg-white p-3">
                      <legend className="px-1 text-[11px] font-semibold">
                        Atribuir como estádio mandante de um clube
                      </legend>
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={assignTeamId}
                          onChange={(e) => setAssignTeamId(e.target.value)}
                          className="h-7 min-w-[220px] flex-1 border border-[#adadad] bg-white px-2 text-[12px]"
                        >
                          <option value="">Selecione um clube...</option>
                          {(summary?.teams ?? []).map((t) => (
                            <option key={t.teamid} value={t.teamid}>
                              {t.teamname} (atual: {t.homestadium ?? '—'})
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          disabled={saving || !assignTeamId}
                          onClick={() => void handleAssignStadium()}
                          className="h-7 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-45"
                        >
                          Atribuir ao clube
                        </button>
                      </div>
                    </fieldset>
                  )}
                </div>
              )}
            </div>
          )}

          {subTab === 'managers' && (
            <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
              <div className="space-y-2">
                <button
                  type="button"
                  onClick={handleNewManager}
                  className="inline-flex w-full items-center justify-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d]"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Novo treinador
                </button>
                <div className="max-h-[420px] overflow-auto border border-[#c5cbd3]">
                  {managers.length === 0 ? (
                    <div className="p-3 text-center text-[11px] text-[#555]">
                      Nenhum treinador carregado. Clique em <strong>Novo treinador</strong> ou{' '}
                      <strong>Recarregar do jogo</strong>.
                    </div>
                  ) : (
                    managers.map((mg) => {
                      const label =
                        mg.commonname || `${mg.firstname} ${mg.surname}`.trim() || `ID ${mg.managerid}`;
                      return (
                        <button
                          key={mg.managerid}
                          type="button"
                          onClick={() => {
                            setSelectedManagerId(mg.managerid);
                            setMgDraft(mg);
                          }}
                          className={`block w-full border-b border-[#e2e6ea] px-2.5 py-1.5 text-left ${
                            selectedManagerId === mg.managerid
                              ? 'bg-[#0078d7] text-white'
                              : 'bg-white text-[#111] hover:bg-[#e5f1fb]'
                          }`}
                        >
                          <div className="font-medium">
                            {label}
                            {mg.is_modified && <span className="ml-1 text-[10px]">●</span>}
                          </div>
                          <div className={`text-[10px] ${selectedManagerId === mg.managerid ? 'text-white/80' : 'text-[#666]'}`}>
                            ID {mg.managerid}
                            {mg.teamname ? ` · ${mg.teamname}` : ''}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>

              {!mgDraft ? (
                <div className="flex items-center justify-center border border-[#d0d5db] bg-[#f8f9fa] p-8 text-[#555]">
                  Selecione um treinador à esquerda ou crie um novo.
                </div>
              ) : (
                <div className="space-y-4 border border-[#c5cbd3] bg-[#f8f9fa] p-4">
                  <div className="flex items-center justify-between border-b border-[#d0d5db] pb-2">
                    <h3 className="text-[13px] font-semibold">
                      {mgDraft.managerid === 0
                        ? 'Novo treinador'
                        : `${mgDraft.commonname || `${mgDraft.firstname} ${mgDraft.surname}`.trim()} (ID ${mgDraft.managerid})`}
                    </h3>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSaveManager()}
                      className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      <Save className="h-3.5 w-3.5" />
                      {saving ? 'Salvando...' : 'Salvar treinador'}
                    </button>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Primeiro nome
                      <input
                        type="text"
                        value={mgDraft.firstname}
                        onChange={(e) => setMgDraft({ ...mgDraft, firstname: e.target.value })}
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Sobrenome
                      <input
                        type="text"
                        value={mgDraft.surname}
                        onChange={(e) => setMgDraft({ ...mgDraft, surname: e.target.value })}
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Apelido / Nome comum
                      <input
                        type="text"
                        value={mgDraft.commonname}
                        onChange={(e) => setMgDraft({ ...mgDraft, commonname: e.target.value })}
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Nacionalidade
                      <select
                        value={mgDraft.nationality ?? ''}
                        onChange={(e) =>
                          setMgDraft({
                            ...mgDraft,
                            nationality: e.target.value ? Number(e.target.value) : null,
                          })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      >
                        <option value="">Não informada</option>
                        {(summary?.nations ?? []).map((n) => (
                          <option key={n.nationid} value={n.nationid}>
                            {n.nationname}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Clube
                      <select
                        value={mgDraft.teamid ?? ''}
                        onChange={(e) =>
                          setMgDraft({
                            ...mgDraft,
                            teamid: e.target.value ? Number(e.target.value) : null,
                          })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      >
                        <option value="">Sem clube</option>
                        {(summary?.teams ?? []).map((t) => (
                          <option key={t.teamid} value={t.teamid}>
                            {t.teamname} ({t.teamid})
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      ID do rosto (headassetid)
                      <input
                        type="number"
                        min={0}
                        value={mgDraft.headassetid}
                        onChange={(e) =>
                          setMgDraft({ ...mgDraft, headassetid: Number(e.target.value) || 0 })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Código do traje (suitcode)
                      <input
                        type="number"
                        min={0}
                        max={50}
                        value={mgDraft.suitcode}
                        onChange={(e) =>
                          setMgDraft({ ...mgDraft, suitcode: Number(e.target.value) || 0 })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                    <label className="space-y-0.5 text-[11px] font-medium">
                      Tom de pele (1–10)
                      <input
                        type="number"
                        min={1}
                        max={10}
                        value={mgDraft.skintypecode}
                        onChange={(e) =>
                          setMgDraft({ ...mgDraft, skintypecode: Number(e.target.value) || 1 })
                        }
                        className="block h-7 w-full border border-[#adadad] bg-white px-2 text-[12px]"
                      />
                    </label>
                  </div>
                </div>
              )}
            </div>
          )}
          </div>
        </div>
      </div>
    </div>
  );
}
