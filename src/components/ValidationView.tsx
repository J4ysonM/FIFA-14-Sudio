import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';
import { api, ApiError, type ValidationReport } from '../services/api';
import { CrashLogAnalyzer } from './CrashLogAnalyzer';

interface ValidationViewProps {
  projectId: string;
  autoRunKey?: number;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

export function ValidationView({ projectId, autoRunKey = 0, onNotify }: ValidationViewProps) {
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [running, setRunning] = useState(false);
  const [scanKey, setScanKey] = useState(0);

  const runValidation = useCallback(async () => {
    setRunning(true);
    try {
      const res = await api.validateProject(projectId);
      setReport(res);
      setScanKey((k) => k + 1);
      onNotify(
        res.ok ? 'success' : 'error',
        res.ok
          ? 'Validação concluída sem erros críticos.'
          : `${res.erros.length} erro(s) encontrado(s).`,
      );
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao validar projeto.');
    } finally {
      setRunning(false);
    }
  }, [projectId, onNotify]);

  useEffect(() => {
    if (autoRunKey > 0) {
      runValidation();
    }
  }, [autoRunKey, runValidation]);

  return (
    <div className="mx-auto w-full max-w-4xl space-y-3">
      <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
        <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
          <h2 className="text-[13px] font-semibold text-[#1a1f26]">Validação de Integridade</h2>
          <button
            type="button"
            onClick={runValidation}
            disabled={running}
            className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
          >
            {running ? 'Verificando...' : 'Validar agora'}
          </button>
        </div>

        <div className="space-y-4 bg-white p-4">
          {!report ? (
            <div className="border border-[#d0d5db] bg-[#f8f9fa] px-4 py-8 text-center text-[12px] text-[#495057]">
              Clique em <strong>Validar agora</strong> para checar IDs duplicados, limites de atributos,
              referências de elenco e nomes órfãos.
            </div>
          ) : (
            <>
              <div
                className={`flex items-center gap-2.5 border px-3.5 py-2.5 text-[12px] ${
                  report.ok
                    ? 'border-[#16a34a] bg-[#f0fdf4] text-[#166534]'
                    : 'border-[#dc2626] bg-[#fef2f2] text-[#991b1b]'
                }`}
              >
                {report.ok ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-[#16a34a]" />
                ) : (
                  <XCircle className="h-4 w-4 shrink-0 text-[#dc2626]" />
                )}
                <span>
                  <strong>
                    {report.ok
                      ? 'Nenhum erro crítico encontrado.'
                      : `${report.erros.length} erro(s) crítico(s) encontrado(s).`}
                  </strong>{' '}
                  · {report.avisos.length} aviso(s)
                </span>
              </div>

              {report.erros.length > 0 && (
                <fieldset className="border border-[#dc2626]/60 px-3.5 pb-3 pt-2">
                  <legend className="px-1 text-[12px] font-semibold text-[#991b1b]">
                    Erros críticos
                  </legend>
                  <ul className="space-y-1.5 text-[12px] text-[#1a1a1a]">
                    {report.erros.map((e, i) => (
                      <li key={i} className="border-b border-[#eceff2] pb-1.5 last:border-b-0 last:pb-0">
                        {e.mensagem}
                      </li>
                    ))}
                  </ul>
                </fieldset>
              )}

              {report.avisos.length > 0 && (
                <fieldset className="border border-[#d97706]/60 px-3.5 pb-3 pt-2">
                  <legend className="flex items-center gap-1 px-1 text-[12px] font-semibold text-[#92400e]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Avisos
                  </legend>
                  <ul className="space-y-1.5 text-[12px] text-[#333]">
                    {report.avisos.map((a, i) => (
                      <li key={i} className="border-b border-[#eceff2] pb-1.5 last:border-b-0 last:pb-0">
                        {a.mensagem}
                      </li>
                    ))}
                  </ul>
                </fieldset>
              )}
            </>
          )}
        </div>
      </div>

      <CrashLogAnalyzer
        projectId={projectId}
        autoScanKey={autoRunKey + scanKey}
        onNotify={onNotify}
        onFixed={() => {
          void api
            .validateProject(projectId)
            .then((res) => setReport(res))
            .catch(() => {});
        }}
      />
    </div>
  );
}
