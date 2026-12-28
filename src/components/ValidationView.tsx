import { useState } from 'react';
import { AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';
import { api, ApiError, type ValidationReport } from '../services/api';

interface ValidationViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

export function ValidationView({ projectId, onNotify }: ValidationViewProps) {
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [running, setRunning] = useState(false);

  const runValidation = async () => {
    setRunning(true);
    try {
      const res = await api.validateProject(projectId);
      setReport(res);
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
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-white">Validação de Integridade</h2>
          <p className="mt-1 text-sm text-[#929bad]">
            Confere IDs duplicados, limites de atributos, vínculos de elenco e nomes órfãos antes
            de exportar para o jogo.
          </p>
        </div>

        <button
          type="button"
          onClick={runValidation}
          disabled={running}
          className="whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d] disabled:opacity-50"
        >
          {running ? 'Verificando...' : 'Validar agora'}
        </button>
      </div>

      {!report ? (
        <div className="rounded-xl border border-[#232836] bg-[#151820] px-6 py-12 text-center">
          <p className="text-sm font-medium text-white">Nenhuma verificação executada ainda</p>
          <p className="mt-1 text-xs text-[#929bad]">
            Clique em &ldquo;Validar agora&rdquo; para checar a saúde do projeto atual.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <div
            className={`flex items-start gap-3 rounded-xl border p-5 ${
              report.ok
                ? 'border-emerald-900/60 bg-emerald-950/30 text-emerald-100'
                : 'border-red-900/60 bg-red-950/30 text-red-100'
            }`}
          >
            {report.ok ? (
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#16a34a]" />
            ) : (
              <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#dc2626]" />
            )}
            <div>
              <p className="text-sm font-semibold">
                {report.ok
                  ? 'Tudo certo! Nenhum erro crítico encontrado.'
                  : `${report.erros.length} erro(s) crítico(s) encontrado(s).`}
              </p>
              <p className="mt-1 text-xs opacity-80">
                {report.erros.length} erro(s) · {report.avisos.length} aviso(s)
              </p>
            </div>
          </div>

          {report.erros.length > 0 && (
            <div className="rounded-xl border border-[#232836] bg-[#151820] p-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
                <XCircle className="h-4 w-4 text-[#dc2626]" />
                Erros críticos
              </h3>
              <ul className="space-y-2 text-xs text-[#e6e8ec]">
                {report.erros.map((e, i) => (
                  <li key={i} className="border-b border-[#1d222f] pb-2 last:border-b-0 last:pb-0">
                    {e.mensagem}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {report.avisos.length > 0 && (
            <div className="rounded-xl border border-[#232836] bg-[#151820] p-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
                <AlertTriangle className="h-4 w-4 text-[#d97706]" />
                Avisos
              </h3>
              <ul className="space-y-2 text-xs text-[#c5cbd6]">
                {report.avisos.map((a, i) => (
                  <li key={i} className="border-b border-[#1d222f] pb-2 last:border-b-0 last:pb-0">
                    {a.mensagem}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
