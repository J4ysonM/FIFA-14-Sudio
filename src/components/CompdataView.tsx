import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CalendarRange,
  CheckCircle2,
  Code2,
  FileText,
  HardDriveUpload,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Table2,
  Upload,
} from 'lucide-react';
import { useReportUnsaved } from '../lib/unsavedChanges';
import {
  api,
  ApiError,
  type CompdataBackupEntry,
  type CompdataFileDetail,
  type CompdataFileSummary,
  type CompdataValidationResult,
} from '../services/api';

interface CompdataViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onChanged?: () => void;
}

export function CompdataView({ projectId, onNotify, onChanged }: CompdataViewProps) {
  const [files, setFiles] = useState<CompdataFileSummary[]>([]);
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [detail, setDetail] = useState<CompdataFileDetail | null>(null);
  const [draft, setDraft] = useState('');
  const [viewMode, setViewMode] = useState<'table' | 'raw'>('table');
  const [search, setSearch] = useState('');

  const [validation, setValidation] = useState<CompdataValidationResult | null>(null);
  const [backups, setBackups] = useState<CompdataBackupEntry[]>([]);

  const [shiftDelta, setShiftDelta] = useState('7');
  const [shiftCompId, setShiftCompId] = useState('');

  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [confirmApply, setConfirmApply] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const uploadRef = useRef<HTMLInputElement | null>(null);

  const loadFile = useCallback(async (fname: string) => {
    try {
      const d = await api.getCompdataFile(projectId, fname);
      setDetail(d);
      setDraft(d.content);
      setViewMode(d.parsed.tipo === 'raw' ? 'raw' : 'table');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao carregar arquivo compdata.');
    }
  }, [projectId]);

  const loadOverview = useCallback(
    async (preferFile?: string | null) => {
      setLoading(true);
      setError(null);
      try {
        const [list, val, bks] = await Promise.all([
          api.listCompdataFiles(projectId),
          api.validateCompdata(projectId),
          api.listCompdataBackups(projectId),
        ]);
        setFiles(list);
        setValidation(val);
        setBackups(bks);
        const nextName =
          preferFile && list.some((f) => f.filename === preferFile)
            ? preferFile
            : list.some((f) => f.filename === selectedName)
              ? selectedName
              : list[0]?.filename ?? null;
        setSelectedName(nextName);
        if (nextName) {
          await loadFile(nextName);
        } else {
          setDetail(null);
          setDraft('');
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Erro ao carregar dados compdata.');
      } finally {
        setLoading(false);
      }
    },
    [projectId, selectedName, loadFile],
  );

  useEffect(() => {
    void loadOverview();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const handleSync = async (force = false) => {
    setSyncing(true);
    setError(null);
    try {
      const res = await api.syncCompdataFromGame(projectId, force);
      onNotify(res.ok ? 'success' : 'error', res.mensagem);
      await loadOverview(selectedName);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Falha ao ler compdata do jogo.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setSyncing(false);
    }
  };

  const handleSave = async () => {
    if (!detail) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.saveCompdataFile(projectId, detail.filename, draft);
      setDetail(updated);
      setDraft(updated.content);
      onNotify('success', `Arquivo '${updated.filename}' salvo no projeto.`);
      const [list, val] = await Promise.all([
        api.listCompdataFiles(projectId),
        api.validateCompdata(projectId),
      ]);
      setFiles(list);
      setValidation(val);
      onChanged?.();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao salvar arquivo compdata.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setSaving(false);
    }
  };

  const handleUpload = async (file: File) => {
    setError(null);
    try {
      const uploaded = await api.uploadCompdataFile(projectId, file);
      onNotify('success', `Arquivo '${uploaded.filename}' importado no projeto.`);
      await loadOverview(uploaded.filename);
      onChanged?.();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao importar arquivo compdata.';
      setError(msg);
      onNotify('error', msg);
    }
  };

  const handleShiftSchedule = async () => {
    const delta = Number(shiftDelta);
    if (!Number.isFinite(delta) || delta === 0 || Math.abs(delta) > 180) {
      setError('Informe um deslocamento entre -180 e +180 dias.');
      return;
    }
    const cid = shiftCompId.trim() ? Number(shiftCompId.trim()) : null;
    if (cid !== null && !Number.isFinite(cid)) {
      setError('ID da competição inválido.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const res = await api.shiftCompdataSchedule(projectId, {
        day_delta: Math.trunc(delta),
        compobjid: cid !== null ? Math.trunc(cid) : null,
      });
      setDetail(res);
      setDraft(res.content);
      onNotify(
        'success',
        `Calendário ajustado: ${res.rodadas_alteradas ?? 0} rodada(s) deslocada(s) em ${delta > 0 ? '+' : ''}${Math.trunc(delta)} dia(s).`,
      );
      const [list, val] = await Promise.all([
        api.listCompdataFiles(projectId),
        api.validateCompdata(projectId),
      ]);
      setFiles(list);
      setValidation(val);
      onChanged?.();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao deslocar datas do calendário.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setSaving(false);
    }
  };

  const handleApply = async () => {
    setConfirmApply(false);
    setApplying(true);
    setError(null);
    try {
      const res = await api.applyCompdata(projectId);
      onNotify('success', res.mensagem);
      onChanged?.();
      await loadOverview(selectedName);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao gravar compdata no jogo.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setApplying(false);
    }
  };

  const handleRestore = async (backupId: string) => {
    setRestoringId(backupId);
    setError(null);
    try {
      const res = await api.restoreCompdataBackup(projectId, backupId);
      onNotify(
        'success',
        `Backup compdata restaurado (${res.restaurados} restaurado(s), ${res.removidos} removido(s)).`,
      );
      await loadOverview(selectedName);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao restaurar backup compdata.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setRestoringId(null);
    }
  };

  const modifiedCount = files.filter((f) => f.is_modified).length;
  const isDirty = detail !== null && draft !== detail.content;
  useReportUnsaved('compdata', isDirty);

  const handleSaveRef = useRef(handleSave);
  handleSaveRef.current = handleSave;

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (isDirty && !saving) {
        e.preventDefault();
        void handleSaveRef.current();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [isDirty, saving]);

  const term = search.trim().toLowerCase();
  const parsedItems = (detail?.parsed.itens ?? []).filter((item) => {
    if (!term) return true;
    return Object.values(item).some((v) => String(v ?? '').toLowerCase().includes(term));
  });

  const renderStructuredTable = () => {
    if (!detail) return null;
    const t = detail.parsed.tipo;
    if (t === 'raw') {
      return (
        <div className="p-4 text-[12px] text-[#555]">
          Este arquivo usa formato livre. Use o modo <strong>Texto</strong> para editar.
        </div>
      );
    }

    return (
      <div className="max-h-[420px] overflow-auto border border-[#c5cbd3]">
        <table className="w-full border-collapse text-[11px]">
          <thead className="sticky top-0 bg-[#e9edf2] text-left text-[#222]">
            {t === 'compobj' && (
              <tr>
                <th className="border-b border-[#c5cbd3] px-2 py-1">ID</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Nível</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Sigla</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Nome</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Pai (parentid)</th>
              </tr>
            )}
            {t === 'settings' && (
              <tr>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Competição</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Chave</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Descrição</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Valor</th>
              </tr>
            )}
            {t === 'schedule' && (
              <tr>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Competição</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Dia (0–365)</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Rodada</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Mín. times</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Máx. times</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Hora</th>
              </tr>
            )}
            {t === 'advancement' && (
              <tr>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Origem (compobj)</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Posição origem</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Destino (compobj)</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Posição destino</th>
              </tr>
            )}
            {t === 'initteams' && (
              <tr>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Competição</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Slot</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Team ID</th>
                <th className="border-b border-[#c5cbd3] px-2 py-1">Clube no projeto</th>
              </tr>
            )}
          </thead>
          <tbody>
            {parsedItems.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#666]">
                  Nenhum registro encontrado para este filtro.
                </td>
              </tr>
            ) : (
              parsedItems.map((it, idx) => (
                <tr key={idx} className="border-b border-[#e5e7eb] odd:bg-white even:bg-[#f9fafb]">
                  {t === 'compobj' && (
                    <>
                      <td className="px-2 py-1 font-mono">{String(it.id ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.level ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.shortname ?? '')}</td>
                      <td className="px-2 py-1 text-[#111]">{String(it.name ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.parentid ?? '')}</td>
                    </>
                  )}
                  {t === 'settings' && (
                    <>
                      <td className="px-2 py-1 font-mono">{String(it.compobjid ?? '')}</td>
                      <td className="px-2 py-1 font-mono text-[#005a9e]">{String(it.key ?? '')}</td>
                      <td className="px-2 py-1 text-[#555]">{String(it.label || '—')}</td>
                      <td className="px-2 py-1 font-mono font-semibold text-[#111]">
                        {String(it.value ?? '')}
                      </td>
                    </>
                  )}
                  {t === 'schedule' && (
                    <>
                      <td className="px-2 py-1 font-mono">{String(it.compobjid ?? '')}</td>
                      <td className="px-2 py-1 font-mono font-semibold text-[#111]">
                        {String(it.day ?? '')}
                      </td>
                      <td className="px-2 py-1 font-mono">{String(it.round ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.min_teams ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.max_teams ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.time ?? '')}</td>
                    </>
                  )}
                  {t === 'advancement' && (
                    <>
                      <td className="px-2 py-1 font-mono">{String(it.source_comp ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.source_slot ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.dest_comp ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.dest_slot ?? '')}</td>
                    </>
                  )}
                  {t === 'initteams' && (
                    <>
                      <td className="px-2 py-1 font-mono">{String(it.compobjid ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.slot ?? '')}</td>
                      <td className="px-2 py-1 font-mono">{String(it.teamid ?? '')}</td>
                      <td className="px-2 py-1">
                        {it.valido ? (
                          <span className="text-[#166534]">{String(it.teamname)}</span>
                        ) : (
                          <span className="border border-[#fca5a5] bg-[#fee2e2] px-1.5 py-0.5 text-[10px] font-medium text-[#991b1b]">
                            Clube não encontrado
                          </span>
                        )}
                      </td>
                    </>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    );
  };

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto p-3">
      {/* Barra superior */}
      <div className="flex flex-wrap items-center justify-between gap-2 border border-[#7a8694] bg-[#e9edf2] px-3 py-2">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1a1f26]">
          <CalendarRange className="h-4 w-4 text-[#005a9e]" />
          Torneios &amp; Calendário (compdata)
          {modifiedCount > 0 && (
            <span className="border border-[#fcd34d] bg-[#fef3c7] px-1.5 py-0.5 text-[10px] font-medium text-[#92400e]">
              {modifiedCount} pendente(s)
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <input
            ref={uploadRef}
            type="file"
            accept=".txt,text/plain"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void handleUpload(f);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            onClick={() => uploadRef.current?.click()}
            className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-1 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
          >
            <Upload className="h-3.5 w-3.5" />
            Importar .txt
          </button>
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSync(false)}
            className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-1 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Lendo...' : 'Ler do jogo'}
          </button>
          <button
            type="button"
            disabled={applying || modifiedCount === 0}
            onClick={() => setConfirmApply(true)}
            className="inline-flex items-center gap-1 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[11px] font-medium text-white hover:bg-[#15803d] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <HardDriveUpload className="h-3.5 w-3.5" />
            {applying ? 'Gravando...' : `Gravar no jogo (${modifiedCount})`}
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 border border-[#d69e9e] bg-[#fdf2f2] px-3 py-2 text-[12px] text-[#991b1b]">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Área principal */}
      <div className="grid min-h-[420px] grid-cols-1 gap-3 lg:grid-cols-[240px_1fr]">
        {/* Lista de arquivos compdata */}
        <div className="flex flex-col border border-[#7a8694] bg-[#f5f6f7]">
          <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-2.5 py-1.5 text-[11px] font-semibold text-[#1a1f26]">
            Arquivos compdata ({files.length})
          </div>
          <div className="flex-1 overflow-y-auto bg-white">
            {loading ? (
              <div className="p-3 text-[11px] text-[#666]">Carregando...</div>
            ) : files.length === 0 ? (
              <div className="space-y-2 p-3 text-[11px] text-[#555]">
                <p>Nenhum arquivo compdata carregado ainda.</p>
                <p>
                  Clique em <strong>Ler do jogo</strong> para extrair dos arquivos soltos ou `.big`,
                  ou use <strong>Importar .txt</strong> (ex.: <code>schedule.txt</code>,{' '}
                  <code>settings.txt</code>, <code>initteams.txt</code>).
                </p>
              </div>
            ) : (
              files.map((f) => {
                const active = f.filename === selectedName;
                return (
                  <button
                    key={f.filename}
                    type="button"
                    onClick={() => {
                      setSelectedName(f.filename);
                      void loadFile(f.filename);
                    }}
                    className={`flex w-full items-center justify-between border-b border-[#e5e7eb] px-2.5 py-1.5 text-left text-[11px] ${
                      active
                        ? 'bg-[#dcebfa] font-semibold text-[#003c74]'
                        : 'text-[#222] hover:bg-[#f0f4f8]'
                    }`}
                  >
                    <span className="inline-flex min-w-0 items-center gap-1.5">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[#005a9e]" />
                      <span className="truncate font-mono">{f.filename}</span>
                    </span>
                    <span className="ml-1.5 flex shrink-0 items-center gap-1">
                      {f.is_modified && (
                        <span className="h-2 w-2 rounded-full bg-[#d97706]" title="Modificado" />
                      )}
                      <span className="text-[10px] text-[#666]">{f.source_origin}</span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Editor */}
        <div className="flex flex-col border border-[#7a8694] bg-[#f5f6f7]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-1.5">
            <div className="flex items-center gap-2 text-[12px] font-semibold text-[#1a1f26]">
              <span>{detail ? detail.filename : 'Selecione um arquivo'}</span>
              {detail && (
                <span className="font-mono text-[10px] font-normal text-[#555]">
                  ({detail.parsed.total} linha(s) válidas)
                </span>
              )}
              {isDirty && (
                <span className="border border-[#fcd34d] bg-[#fef3c7] px-1.5 py-0.5 text-[10px] font-medium text-[#92400e]">
                  Não salvo
                </span>
              )}
            </div>

            {detail && (
              <div className="flex flex-wrap items-center gap-1.5">
                <div className="inline-flex border border-[#adadad] bg-white">
                  <button
                    type="button"
                    disabled={detail.parsed.tipo === 'raw'}
                    onClick={() => setViewMode('table')}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 text-[11px] transition-colors duration-150 disabled:opacity-40 ${
                      viewMode === 'table'
                        ? 'bg-[#0078d7] font-medium text-white'
                        : 'text-[#222] hover:bg-[#e5f1fb]'
                    }`}
                  >
                    <Table2 className="h-3 w-3" />
                    Tabela
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('raw')}
                    className={`inline-flex items-center gap-1 border-l border-[#adadad] px-2 py-0.5 text-[11px] transition-colors duration-150 ${
                      viewMode === 'raw'
                        ? 'bg-[#0078d7] font-medium text-white'
                        : 'text-[#222] hover:bg-[#e5f1fb]'
                    }`}
                  >
                    <Code2 className="h-3 w-3" />
                    Texto
                  </button>
                </div>

                <button
                  type="button"
                  disabled={saving || !isDirty}
                  onClick={() => void handleSave()}
                  className="inline-flex items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2.5 py-0.5 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Save className="h-3 w-3" />
                  {saving ? 'Salvando...' : 'Salvar'}
                </button>
              </div>
            )}
          </div>

          <div className="flex-1 space-y-2.5 bg-white p-3">
            {!detail ? (
              <div className="flex h-full min-h-[240px] items-center justify-center text-[12px] text-[#666]">
                Carregue ou importe um arquivo compdata para visualizar e ajustar.
              </div>
            ) : (
              <>
                {/* Atalho de deslocamento de datas para schedule.txt */}
                {detail.filename === 'schedule.txt' && (
                  <div className="flex flex-wrap items-center gap-2 border border-[#93c5fd] bg-[#eff6ff] px-3 py-2 text-[11px] text-[#1e3a8a]">
                    <span className="font-semibold">Deslocar calendário:</span>
                    <label className="inline-flex items-center gap-1">
                      Dias (±):
                      <input
                        type="number"
                        min={-180}
                        max={180}
                        value={shiftDelta}
                        onChange={(e) => setShiftDelta(e.target.value)}
                        className="h-6 w-16 border border-[#93c5fd] bg-white px-1.5 text-center font-mono text-[#111]"
                      />
                    </label>
                    <label className="inline-flex items-center gap-1">
                      Competição (opcional):
                      <input
                        type="text"
                        placeholder="Todas"
                        value={shiftCompId}
                        onChange={(e) => setShiftCompId(e.target.value)}
                        className="h-6 w-24 border border-[#93c5fd] bg-white px-1.5 font-mono text-[#111]"
                      />
                    </label>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleShiftSchedule()}
                      className="border border-[#005a9e] bg-[#0078d7] px-2.5 py-0.5 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                    >
                      Aplicar deslocamento
                    </button>
                  </div>
                )}

                <div key={viewMode === 'table' && detail.parsed.tipo !== 'raw' ? 'table' : 'raw'} className="subtab-fade">
                {viewMode === 'table' && detail.parsed.tipo !== 'raw' ? (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <input
                        type="text"
                        placeholder="Filtrar registros..."
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        className="h-6 w-64 border border-[#adadad] bg-white px-2 text-[11px] outline-none focus:border-[#0078d7]"
                      />
                      <span className="text-[10px] text-[#666]">
                        Para alterar valores linha a linha, mude para o modo <strong>Texto</strong>.
                      </span>
                    </div>
                    {renderStructuredTable()}
                  </div>
                ) : (
                  <textarea
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    spellCheck={false}
                    className="h-[400px] w-full resize-y border border-[#adadad] bg-[#fcfcfd] p-2.5 font-mono text-[11px] leading-relaxed text-[#111] outline-none focus:border-[#0078d7]"
                  />
                )}
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Validador de consistência + Backups */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="border border-[#7a8694] bg-[#f5f6f7]">
          <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-1.5 text-[12px] font-semibold text-[#1a1f26]">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-[#005a9e]" />
              Validação de Consistência (compdata ↔ banco)
            </span>
            {validation?.carregado && (
              <span className="text-[10px] font-normal text-[#444]">
                {validation.resumo.erros} erro(s) · {validation.resumo.avisos} aviso(s)
              </span>
            )}
          </div>
          <div className="max-h-48 overflow-y-auto bg-white p-2.5 text-[11px]">
            {!validation?.carregado ? (
              <div className="text-[#666]">Carregue arquivos compdata para validar.</div>
            ) : validation.diagnosticos.length === 0 ? (
              <div className="flex items-center gap-1.5 text-[#166534]">
                <CheckCircle2 className="h-4 w-4" />
                Nenhuma inconsistência encontrada entre compdata, clubes e ligas.
              </div>
            ) : (
              <div className="space-y-1.5">
                {validation.diagnosticos.map((d, i) => (
                  <div
                    key={i}
                    className={`border px-2 py-1 ${
                      d.severidade === 'erro'
                        ? 'border-[#fca5a5] bg-[#fef2f2] text-[#991b1b]'
                        : 'border-[#fcd34d] bg-[#fffbeb] text-[#92400e]'
                    }`}
                  >
                    <strong className="font-mono">[{d.arquivo}]</strong> {d.mensagem}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="border border-[#7a8694] bg-[#f5f6f7]">
          <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-1.5 text-[12px] font-semibold text-[#1a1f26]">
            Backups compdata (Restauração rápida)
          </div>
          <div className="max-h-48 space-y-1 overflow-y-auto bg-white p-2.5 text-[11px]">
            {backups.length === 0 ? (
              <div className="text-[#666]">Nenhum backup compdata criado ainda.</div>
            ) : (
              backups.slice(0, 8).map((b) => (
                <div
                  key={b.backup_id}
                  className="flex flex-wrap items-center justify-between gap-2 border border-[#d8dde3] bg-[#f8f9fa] px-2.5 py-1"
                >
                  <div className="font-mono text-[10px] text-[#333]">
                    {b.backup_id} · {b.total_arquivos} arq. · {b.target_subdir}
                  </div>
                  <button
                    type="button"
                    disabled={Boolean(restoringId) || applying}
                    onClick={() => void handleRestore(b.backup_id)}
                    className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[10px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" />
                    {restoringId === b.backup_id ? 'Restaurando...' : 'Restaurar'}
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Confirmação */}
      {confirmApply && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar gravação de compdata"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f5f6f7] shadow-xl">
            <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-2 text-[12px] font-semibold text-[#1a1f26]">
              Confirmar gravação de compdata
            </div>
            <div className="space-y-2.5 bg-white p-4 text-[12px] text-[#222]">
              <p>
                Um backup verificado por SHA-256 será criado automaticamente antes de gravar{' '}
                <strong>{modifiedCount} arquivo(s) compdata</strong> no FIFA 14.
              </p>
              <p className="text-[11px] text-[#555]">
                Dica: depois de gravar, abra a aba <strong>Patch</strong> e clique em{' '}
                <strong>Regenerar .bh agora</strong> se o jogo continuar lendo o arquivo antigo de
                dentro do <code>.big</code>.
              </p>
              <div className="flex justify-end gap-2 border-t border-[#e5e7eb] pt-2.5">
                <button
                  type="button"
                  onClick={() => setConfirmApply(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:bg-[#d5d5d5]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={() => void handleApply()}
                  className="border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d]"
                >
                  Criar backup e gravar
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
