import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bug,
  CheckCircle2,
  ClipboardPaste,
  FileSearch,
  FileWarning,
  Info,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  Wrench,
  XCircle,
} from 'lucide-react';
import {
  api,
  ApiError,
  type CrashAnalysisResult,
  type CrashAutoFixResult,
  type CrashCategory,
  type CrashDiagnostic,
  type CrashSeverity,
  type DetectedCrashLog,
} from '../services/api';

interface CrashLogAnalyzerProps {
  projectId: string;
  compact?: boolean;
  autoScanKey?: number;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onFixed?: () => void;
}

const ORIGIN_LABELS: Record<DetectedCrashLog['origem'], string> = {
  documents: 'Documentos/FIFA 14',
  game: 'Pasta do jogo',
  studio: 'Studio',
};

const CATEGORY_FILTERS: Array<{ id: 'todos' | CrashCategory; label: string }> = [
  { id: 'todos', label: 'Todos' },
  { id: '1_julho', label: '1 de Julho' },
  { id: 'ids', label: 'IDs / Banco' },
  { id: 'ligas', label: 'Ligas' },
  { id: 'elencos', label: 'Elencos' },
  { id: 'graficos', label: 'Gráficos' },
  { id: 'sistema', label: 'Sistema' },
  { id: 'log', label: 'Log' },
];

const SEVERITY_META: Record<
  CrashSeverity,
  { label: string; badgeClass: string; borderClass: string }
> = {
  critico: {
    label: 'CRÍTICO',
    badgeClass: 'border-[#dc2626] bg-[#fee2e2] text-[#991b1b]',
    borderClass: 'border-l-[#dc2626]',
  },
  alto: {
    label: 'ALTO',
    badgeClass: 'border-[#ea580c] bg-[#ffedd5] text-[#9a3412]',
    borderClass: 'border-l-[#ea580c]',
  },
  aviso: {
    label: 'AVISO',
    badgeClass: 'border-[#d97706] bg-[#fef3c7] text-[#92400e]',
    borderClass: 'border-l-[#d97706]',
  },
  info: {
    label: 'INFO',
    badgeClass: 'border-[#0078d7] bg-[#e5f1fb] text-[#005a9e]',
    borderClass: 'border-l-[#0078d7]',
  },
};

const RISK_META: Record<
  CrashAnalysisResult['resumo']['risco_geral'],
  { label: string; boxClass: string; icon: 'ok' | 'warn' | 'bad' }
> = {
  baixo: {
    label: 'Baixo',
    boxClass: 'border-[#16a34a] bg-[#f0fdf4] text-[#166534]',
    icon: 'ok',
  },
  medio: {
    label: 'Médio',
    boxClass: 'border-[#d97706] bg-[#fffbeb] text-[#92400e]',
    icon: 'warn',
  },
  alto: {
    label: 'Alto',
    boxClass: 'border-[#ea580c] bg-[#fff7ed] text-[#9a3412]',
    icon: 'bad',
  },
  critico: {
    label: 'Crítico',
    boxClass: 'border-[#dc2626] bg-[#fef2f2] text-[#991b1b]',
    icon: 'bad',
  },
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(iso: string): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').slice(0, 19);
}

function categoryLabel(cat: CrashCategory): string {
  const found = CATEGORY_FILTERS.find((f) => f.id === cat);
  return found ? found.label : cat;
}

export function CrashLogAnalyzer({
  projectId,
  compact = false,
  autoScanKey = 0,
  onNotify,
  onFixed,
}: CrashLogAnalyzerProps) {
  const [result, setResult] = useState<CrashAnalysisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [fixingCode, setFixingCode] = useState<string | null>(null);
  const [confirmFixAll, setConfirmFixAll] = useState(false);
  const [lastFix, setLastFix] = useState<CrashAutoFixResult | null>(null);
  const [activeLogPath, setActiveLogPath] = useState<string | null>(null);
  const [showPaste, setShowPaste] = useState(false);
  const [pastedText, setPastedText] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'todos' | CrashCategory>('todos');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const runScan = useCallback(
    async (silent = false) => {
      setLoading(true);
      setActiveLogPath(null);
      try {
        const res = await api.scanCrashLogs(projectId);
        setResult(res);
        setCategoryFilter('todos');
        if (!silent) {
          const risco = RISK_META[res.resumo.risco_geral].label;
          onNotify(
            res.resumo.criticos > 0 ? 'error' : 'success',
            `Diagnóstico concluído — Risco Modo Carreira: ${risco} (${res.resumo.total_diagnosticos} item(ns)).`,
          );
        }
      } catch (err) {
        if (!silent) {
          onNotify(
            'error',
            err instanceof ApiError ? err.message : 'Erro ao escanear logs e Modo Carreira.',
          );
        }
      } finally {
        setLoading(false);
      }
    },
    [projectId, onNotify],
  );

  useEffect(() => {
    void runScan(true);
  }, [runScan]);

  useEffect(() => {
    if (autoScanKey > 0) {
      void runScan(true);
    }
  }, [autoScanKey, runScan]);

  const handleAnalyzeDetected = async (log: DetectedCrashLog) => {
    setAnalyzing(true);
    setActiveLogPath(log.caminho);
    try {
      const res = await api.analyzeCrashLog(projectId, { caminho_log: log.caminho });
      setResult(res);
      setCategoryFilter('todos');
      onNotify(
        res.resumo.criticos > 0 ? 'error' : 'success',
        `Log "${log.nome}" analisado (${res.resumo.total_diagnosticos} diagnóstico(s)).`,
      );
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao analisar log.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleAnalyzePaste = async () => {
    const trimmed = pastedText.trim();
    if (!trimmed) {
      onNotify('error', 'Cole o texto do log ou erro antes de analisar.');
      return;
    }
    setAnalyzing(true);
    setActiveLogPath(null);
    try {
      const res = await api.analyzeCrashLog(projectId, { texto: trimmed });
      setResult(res);
      setCategoryFilter('todos');
      onNotify(
        res.resumo.criticos > 0 ? 'error' : 'success',
        `Texto analisado (${res.resumo.total_diagnosticos} diagnóstico(s)).`,
      );
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao analisar texto colado.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setAnalyzing(true);
    setActiveLogPath(null);
    try {
      const res = await api.uploadCrashLog(projectId, file);
      setResult(res);
      setCategoryFilter('todos');
      onNotify(
        res.resumo.criticos > 0 ? 'error' : 'success',
        `Arquivo "${file.name}" analisado (${res.resumo.total_diagnosticos} diagnóstico(s)).`,
      );
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar arquivo de log.');
    } finally {
      setAnalyzing(false);
    }
  };

  const filteredDiagnostics = useMemo(() => {
    if (!result) return [];
    if (categoryFilter === 'todos') return result.diagnosticos;
    return result.diagnosticos.filter((d) => d.categoria === categoryFilter);
  }, [result, categoryFilter]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = { todos: result?.diagnosticos.length ?? 0 };
    for (const d of result?.diagnosticos ?? []) {
      counts[d.categoria] = (counts[d.categoria] ?? 0) + 1;
    }
    return counts;
  }, [result]);

  const handleAutoFix = async (codigos?: string[]) => {
    setConfirmFixAll(false);
    setFixing(true);
    setFixingCode(codigos && codigos.length === 1 ? codigos[0] : 'all');
    try {
      const res = await api.autoFixCrashIssues(projectId, codigos);
      setResult(res.analise);
      setLastFix(res);
      setCategoryFilter('todos');
      if (res.total_alteracoes > 0) {
        onNotify(
          'success',
          `${res.total_alteracoes} alteração(ões) aplicada(s). Você pode reverter em Desfazer / Histórico.`,
        );
        onFixed?.();
      } else {
        onNotify('success', 'Nenhuma alteração automática pendente encontrada.');
      }
    } catch (err) {
      onNotify(
        'error',
        err instanceof ApiError ? err.message : 'Erro ao aplicar correções automáticas.',
      );
    } finally {
      setFixing(false);
      setFixingCode(null);
    }
  };

  const fixableDiagnostics = useMemo<CrashDiagnostic[]>(
    () => (result?.diagnosticos ?? []).filter((d) => Boolean(d.corrigivel)),
    [result],
  );

  const riskMeta = result ? RISK_META[result.resumo.risco_geral] : null;
  const busy = loading || analyzing || fixing;

  return (
    <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
        <div className="flex items-center gap-2">
          <Bug className="h-4 w-4 text-[#005a9e]" />
          <h3 className="text-[13px] font-semibold text-[#1a1f26]">
            Analisador de Logs de Crash & Modo Carreira
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {fixableDiagnostics.length > 0 && (
            <button
              type="button"
              onClick={() => setConfirmFixAll(true)}
              disabled={busy}
              className="inline-flex items-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d] disabled:opacity-50"
            >
              <Wrench className="h-3.5 w-3.5" />
              {fixing && fixingCode === 'all'
                ? 'Corrigindo...'
                : `Corrigir automaticamente (${fixableDiagnostics.length})`}
            </button>
          )}
          <button
            type="button"
            onClick={() => void runScan(false)}
            disabled={busy}
            className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            {loading ? 'Escaneando...' : 'Escanear logs e Modo Carreira'}
          </button>
        </div>
      </div>

      <div className={`${compact ? 'space-y-3 p-3' : 'space-y-4 p-4'} bg-white`}>
        {/* Resultado da última correção automática */}
        {lastFix && lastFix.total_alteracoes > 0 && (
          <div className="border border-[#16a34a] bg-[#f0fdf4] px-3 py-2 text-[12px] text-[#166534]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                Correção automática concluída ({lastFix.total_alteracoes} alteração(ões))
              </strong>
              <button
                type="button"
                onClick={() => setLastFix(null)}
                className="border border-[#86efac] bg-white px-2 py-0.5 text-[11px] text-[#166534] hover:bg-[#dcfce7]"
              >
                Fechar aviso
              </button>
            </div>
            <ul className="mt-1 space-y-0.5 text-[11px]">
              {lastFix.resumo_acoes.map((item, idx) => (
                <li key={idx}>• {item}</li>
              ))}
            </ul>
            <p className="mt-1 text-[11px] text-[#14532d]">
              As correções já foram gravadas no projeto e podem ser revertidas em{' '}
              <strong>Desfazer / Histórico</strong>. Aplique o patch novamente para enviá-las ao FIFA 14.
            </p>
          </div>
        )}

        {/* Barra de risco */}
        {result && riskMeta ? (
          <div
            className={`flex flex-wrap items-center justify-between gap-3 border px-3 py-2 text-[12px] ${riskMeta.boxClass}`}
          >
            <div className="flex items-center gap-2">
              {riskMeta.icon === 'ok' ? (
                <ShieldCheck className="h-4 w-4 shrink-0" />
              ) : riskMeta.icon === 'warn' ? (
                <AlertTriangle className="h-4 w-4 shrink-0" />
              ) : (
                <ShieldAlert className="h-4 w-4 shrink-0" />
              )}
              <span>
                <strong>Risco Modo Carreira: {riskMeta.label}</strong>
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[11px] font-medium">
              <span>Críticos/Altos: {result.resumo.criticos}</span>
              <span>Avisos: {result.resumo.avisos}</span>
              <span>Corrigíveis: {fixableDiagnostics.length}</span>
              <span>Checagens OK: {result.resumo.checagens_ok}</span>
              <span>Logs encontrados: {result.resumo.arquivos_log_encontrados}</span>
              <span>Squads em cache: {result.resumo.squads_em_cache}</span>
            </div>
          </div>
        ) : (
          <div className="border border-[#d0d5db] bg-[#f8f9fa] px-3 py-4 text-center text-[12px] text-[#495057]">
            {loading
              ? 'Verificando riscos do Modo Carreira e procurando logs de crash...'
              : 'Clique em Escanear logs e Modo Carreira para iniciar o diagnóstico.'}
          </div>
        )}

        {/* Entrada de logs */}
        <div className="flex flex-wrap items-center gap-2 border border-[#d0d5db] bg-[#f8f9fa] px-3 py-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".dmp,.log,.txt"
            onChange={handleFileChange}
            className="hidden"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Enviar log (.dmp/.txt/.log)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setShowPaste((v) => !v)}
            className="inline-flex items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <ClipboardPaste className="h-3.5 w-3.5" />
            {showPaste ? 'Ocultar campo de texto' : 'Colar texto do erro'}
          </button>
          {result?.log_analisado && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void runScan(true)}
              className="ml-auto border border-[#adadad] bg-white px-2.5 py-1 text-[11px] text-[#333] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            >
              Limpar log analisado
            </button>
          )}
          <span className="w-full text-[11px] text-[#5c6470]">
            Suporta arquivos <code>FIFACrashDump*.dmp</code>, logs <code>.log/.txt</code> ou texto
            copiado de erro (ex.: <code>0xC0000005</code>, travamento em 1 de julho, IDs inválidos).
          </span>
        </div>

        {/* Área para colar texto */}
        {showPaste && (
          <div className="space-y-2 border border-[#c5cbd3] bg-[#f8f9fa] p-3">
            <label className="block text-[11px] font-semibold text-[#333]">
              Cole abaixo o conteúdo do log, stack trace ou mensagem de erro do FIFA 14:
            </label>
            <textarea
              value={pastedText}
              onChange={(e) => setPastedText(e.target.value)}
              rows={5}
              placeholder="Ex.: Exception 0xC0000005 reading location... playerid=999999 teamid=241 data/sceneassets/kit/kit_241_0_0.rx3"
              className="w-full border border-[#adadad] bg-white p-2 font-mono text-[11px] text-[#111] focus:border-[#0078d7] focus:outline-none"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPastedText('')}
                className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
              >
                Limpar
              </button>
              <button
                type="button"
                disabled={busy || !pastedText.trim()}
                onClick={() => void handleAnalyzePaste()}
                className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                <FileSearch className="h-3.5 w-3.5" />
                {analyzing ? 'Analisando...' : 'Analisar texto'}
              </button>
            </div>
          </div>
        )}

        {/* Resumo do log analisado */}
        {result?.log_analisado && (
          <div className="border border-[#0078d7]/60 bg-[#f0f7ff] px-3 py-2 text-[12px] text-[#1a1f26]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">
                Log analisado: <code className="font-mono">{result.log_analisado.nome}</code>
              </span>
              <span className="font-mono text-[11px] text-[#334155]">
                {formatBytes(result.log_analisado.tamanho_bytes)} ·{' '}
                {result.log_analisado.linhas_lidas} linha(s)
              </span>
            </div>
            {(result.log_analisado.codigos_erro.length > 0 ||
              result.log_analisado.modulos.length > 0) && (
              <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-[#334155]">
                {result.log_analisado.codigos_erro.length > 0 && (
                  <span>
                    <strong>Códigos:</strong>{' '}
                    <code className="font-mono">
                      {result.log_analisado.codigos_erro.join(', ')}
                    </code>
                  </span>
                )}
                {result.log_analisado.modulos.length > 0 && (
                  <span>
                    <strong>Módulos/Arquivos:</strong>{' '}
                    <code className="font-mono">{result.log_analisado.modulos.join(', ')}</code>
                  </span>
                )}
              </div>
            )}
          </div>
        )}

        {/* Logs detectados automaticamente */}
        {result && result.logs_detectados.length > 0 && (
          <fieldset className="border border-[#c5cbd3] px-3 pb-3 pt-1.5">
            <legend className="flex items-center gap-1 px-1 text-[12px] font-semibold text-[#1a1f26]">
              <FileWarning className="h-3.5 w-3.5 text-[#5c6470]" />
              Logs detectados no computador ({result.logs_detectados.length})
            </legend>
            <div className="max-h-44 overflow-auto border border-[#d0d5db]">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead className="sticky top-0 bg-[#eceff2] font-semibold text-[#222]">
                  <tr>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1">Arquivo</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1">Origem</th>
                    <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1 text-right">
                      Tamanho
                    </th>
                    <th className="w-36 border-b border-r border-[#c8cdd3] px-2 py-1">Modificado</th>
                    <th className="w-20 border-b border-[#c8cdd3] px-2 py-1 text-center">Ação</th>
                  </tr>
                </thead>
                <tbody>
                  {result.logs_detectados.map((log, idx) => (
                    <tr
                      key={log.caminho}
                      className={
                        activeLogPath === log.caminho
                          ? 'bg-[#e5f1fb]'
                          : idx % 2 === 1
                            ? 'bg-[#f7f9fb]'
                            : 'bg-white'
                      }
                    >
                      <td
                        className="max-w-[260px] truncate border-b border-r border-[#e2e6ea] px-2 py-1 font-mono text-[#111]"
                        title={log.caminho}
                      >
                        {log.nome}
                      </td>
                      <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 text-[#333]">
                        {ORIGIN_LABELS[log.origem]}
                      </td>
                      <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[#333]">
                        {formatBytes(log.tamanho_bytes)}
                      </td>
                      <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2 py-1 font-mono text-[#333]">
                        {formatDate(log.modificado_em)}
                      </td>
                      <td className="border-b border-[#e2e6ea] px-2 py-1 text-center">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleAnalyzeDetected(log)}
                          className="border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                        >
                          Analisar
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </fieldset>
        )}

        {/* Filtros por categoria */}
        {result && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-1 border-b border-[#d0d5db] pb-2">
              {CATEGORY_FILTERS.map((cat) => {
                const count = categoryCounts[cat.id] ?? 0;
                const active = categoryFilter === cat.id;
                return (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setCategoryFilter(cat.id)}
                    className={`border px-2.5 py-0.5 text-[11px] ${
                      active
                        ? 'border-[#005a9e] bg-[#0078d7] font-medium text-white'
                        : 'border-[#c5cbd3] bg-[#f5f6f7] text-[#222] hover:border-[#0078d7] hover:bg-[#e5f1fb]'
                    }`}
                  >
                    {cat.label} ({count})
                  </button>
                );
              })}
            </div>

            {/* Lista de diagnósticos */}
            {filteredDiagnostics.length === 0 ? (
              <div className="flex items-center gap-2 border border-[#16a34a]/50 bg-[#f0fdf4] px-3 py-3 text-[12px] text-[#166534]">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>
                  {result.diagnosticos.length === 0
                    ? 'Nenhum problema conhecido de crash ou Modo Carreira encontrado neste escaneamento.'
                    : 'Nenhum diagnóstico encontrado para esta categoria.'}
                </span>
              </div>
            ) : (
              <div className="space-y-2">
                {filteredDiagnostics.map((diag, idx) => {
                  const sev = SEVERITY_META[diag.severidade];
                  return (
                    <div
                      key={`${diag.codigo}-${idx}`}
                      className={`border border-[#c5cbd3] border-l-4 bg-[#fafbfc] p-3 text-[12px] ${sev.borderClass}`}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`border px-1.5 py-0.5 text-[10px] font-bold tracking-wide ${sev.badgeClass}`}
                        >
                          {sev.label}
                        </span>
                        <span className="border border-[#c5cbd3] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#495057]">
                          {categoryLabel(diag.categoria)}
                        </span>
                        <strong className="text-[#1a1f26]">{diag.titulo}</strong>
                        <span className="ml-auto font-mono text-[10px] text-[#6c757d]">
                          {diag.codigo}
                        </span>
                      </div>

                      <p className="mt-1.5 text-[#222]">{diag.detalhe}</p>

                      {diag.evidencias.length > 0 && (
                        <ul className="mt-1.5 space-y-0.5 border border-[#e2e6ea] bg-white px-2.5 py-1.5 font-mono text-[11px] text-[#333]">
                          {diag.evidencias.map((ev, i) => (
                            <li key={i} className="break-all">
                              • {ev}
                            </li>
                          ))}
                        </ul>
                      )}

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#e2e6ea] pt-1.5 text-[11px] text-[#1a1f26]">
                        <div className="flex items-start gap-1.5">
                          {diag.severidade === 'info' ? (
                            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#0078d7]" />
                          ) : (
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#16a34a]" />
                          )}
                          <span>
                            <strong>Como corrigir:</strong> {diag.solucao}
                          </span>
                        </div>
                        {diag.corrigivel && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleAutoFix([diag.codigo])}
                            title={diag.acao_correcao || 'Aplicar correção automática'}
                            className="inline-flex shrink-0 items-center gap-1 border border-[#15803d] bg-[#f0fdf4] px-2.5 py-0.5 text-[11px] font-medium text-[#166534] hover:bg-[#dcfce7] disabled:opacity-50"
                          >
                            <Wrench className="h-3 w-3" />
                            {fixing && fixingCode === diag.codigo ? 'Corrigindo...' : 'Corrigir'}
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* IDs citados no log cruzados com o banco */}
        {result && result.ids_citados_no_log.length > 0 && (
          <fieldset className="border border-[#c5cbd3] px-3 pb-3 pt-1.5">
            <legend className="px-1 text-[12px] font-semibold text-[#1a1f26]">
              IDs citados no log vs. banco do projeto ({result.ids_citados_no_log.length})
            </legend>
            <div className="max-h-48 overflow-auto border border-[#d0d5db]">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead className="sticky top-0 bg-[#eceff2] font-semibold text-[#222]">
                  <tr>
                    <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1">Tipo</th>
                    <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1 text-right">
                      ID
                    </th>
                    <th className="w-28 border-b border-r border-[#c8cdd3] px-2 py-1 text-center">
                      Status
                    </th>
                    <th className="border-b border-[#c8cdd3] px-2 py-1">Detalhe</th>
                  </tr>
                </thead>
                <tbody>
                  {result.ids_citados_no_log.map((item, idx) => (
                    <tr
                      key={`${item.tipo}-${item.id}-${idx}`}
                      className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}
                    >
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 font-mono text-[#333]">
                        {item.tipo}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[#111]">
                        {item.id}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center">
                        {item.encontrado_no_projeto ? (
                          <span className="inline-flex items-center gap-1 border border-[#16a34a] bg-[#f0fdf4] px-1.5 py-0.5 text-[10px] font-semibold text-[#166534]">
                            <CheckCircle2 className="h-3 w-3" />
                            Encontrado
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 border border-[#dc2626] bg-[#fef2f2] px-1.5 py-0.5 text-[10px] font-semibold text-[#991b1b]">
                            <XCircle className="h-3 w-3" />
                            Ausente
                          </span>
                        )}
                      </td>
                      <td className="border-b border-[#e2e6ea] px-2 py-1 text-[#222]">
                        {item.detalhe}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </fieldset>
        )}
      </div>

      {/* Modal de confirmação para correção automática */}
      {confirmFixAll && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar correção automática"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Confirmar correção automática do Modo Carreira
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p>
                Serão aplicadas <strong>{fixableDiagnostics.length} correção(ões) segura(s)</strong>{' '}
                no banco do projeto:
              </p>
              <ul className="space-y-1 border border-[#d0d5db] bg-white px-3 py-2 text-[11px]">
                {fixableDiagnostics.map((d) => (
                  <li key={d.codigo}>
                    • <strong>{d.acao_correcao || d.titulo}</strong>
                  </li>
                ))}
              </ul>
              <p className="text-[11px] text-[#495057]">
                Todas as alterações são salvas no histórico e podem ser revertidas com{' '}
                <strong>Desfazer (Ctrl+Z)</strong>. Depois, reaplique o patch na aba Patch para
                enviar as correções ao FIFA 14.
              </p>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setConfirmFixAll(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={fixing}
                  onClick={() => void handleAutoFix()}
                  className="inline-flex items-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-4 py-1 font-medium text-white hover:bg-[#15803d] disabled:opacity-50"
                >
                  <Wrench className="h-3.5 w-3.5" />
                  Corrigir agora
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
