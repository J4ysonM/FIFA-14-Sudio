import { useState, type ChangeEvent } from 'react';
import { Upload } from 'lucide-react';
import { CSV_SCHEMA_FIELDS, formatPosition, guessCsvMapping } from '../lib/fifa';
import {
  api,
  ApiError,
  type CsvImportResult,
  type CsvPreviewResult,
} from '../services/api';

interface CsvImportViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onImported: () => void;
}

export function CsvImportView({ projectId, onNotify, onImported }: CsvImportViewProps) {
  const [file, setFile] = useState<File | null>(null);
  const [headers, setHeaders] = useState<string[]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<CsvPreviewResult | null>(null);
  const [result, setResult] = useState<CsvImportResult | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [importing, setImporting] = useState(false);

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    if (!selected) return;
    setFile(selected);
    setPreview(null);
    setResult(null);

    const text = await selected.text();
    const firstLine = text.replace(/^\uFEFF/, '').split(/\r?\n/)[0] || '';
    const delimiter =
      firstLine.split(';').length > firstLine.split(',').length
        ? ';'
        : firstLine.split('\t').length > firstLine.split(',').length
          ? '\t'
          : ',';
    const cols = firstLine
      .split(delimiter)
      .map((c) => c.trim().replace(/^"|"$/g, ''))
      .filter(Boolean);

    setHeaders(cols);
    setMapping(guessCsvMapping(cols));
  };

  const activeMapping = Object.fromEntries(
    Object.entries(mapping).filter(([, v]) => v !== ''),
  );

  const handlePreview = async () => {
    if (!file || Object.keys(activeMapping).length === 0) {
      onNotify('error', 'Escolha um CSV e mapeie pelo menos uma coluna.');
      return;
    }
    setLoadingPreview(true);
    setResult(null);
    try {
      const data = await api.previewCsv(projectId, file, activeMapping);
      setPreview(data);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao pré-visualizar CSV.');
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleImport = async () => {
    if (!file || Object.keys(activeMapping).length === 0) return;
    setImporting(true);
    try {
      const data = await api.importCsv(projectId, file, activeMapping);
      setResult(data);
      onNotify('success', `${data.criados} jogador(es) importado(s) do CSV.`);
      onImported();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao importar CSV.');
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-white">Importar CSV</h2>
        <p className="mt-1 text-sm text-[#929bad]">
          Envie uma planilha (.csv) com jogadores. Você pode testar tudo antes em modo prévia sem
          gravar nada no projeto.
        </p>
      </div>

      {/* Upload */}
      <div className="rounded-xl border border-[#232836] bg-[#151820] p-6">
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-[#343c52] bg-[#0f1115] px-6 py-8 text-center transition-colors hover:border-[#16a34a]">
          <Upload className="h-6 w-6 text-[#929bad]" />
          <span className="mt-2 text-sm font-medium text-white">
            {file ? file.name : 'Clique para escolher um arquivo CSV'}
          </span>
          <span className="mt-1 text-xs text-[#7e879b]">
            Aceita vírgula, ponto-e-vírgula ou tab · UTF-8 ou Latin-1
          </span>
          <input type="file" accept=".csv,text/csv" onChange={handleFileChange} className="sr-only" />
        </label>

        {headers.length > 0 && (
          <div className="mt-6">
            <h3 className="mb-3 text-sm font-semibold text-white">Mapeamento de colunas</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {headers.map((col) => (
                <label key={col} className="block text-xs text-[#929bad]">
                  Coluna: <span className="font-mono text-[#e6e8ec]">{col}</span>
                  <select
                    value={mapping[col] || ''}
                    onChange={(e) => setMapping((prev) => ({ ...prev, [col]: e.target.value }))}
                    className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
                  >
                    {CSV_SCHEMA_FIELDS.map((f) => (
                      <option key={f.value} value={f.value}>
                        {f.label}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-end gap-3">
              <button
                type="button"
                onClick={handlePreview}
                disabled={loadingPreview}
                className="whitespace-nowrap shrink-0 rounded-lg border border-[#2a3040] px-4 py-2 text-sm font-medium text-[#e6e8ec] transition-colors hover:bg-[#1f2431] disabled:opacity-50"
              >
                {loadingPreview ? 'Analisando...' : 'Pré-visualizar (Dry-Run)'}
              </button>
              <button
                type="button"
                onClick={handleImport}
                disabled={importing}
                className="whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d] disabled:opacity-50"
              >
                {importing ? 'Importando...' : 'Confirmar importação'}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Resultado do import real */}
      {result && (
        <div className="rounded-xl border border-[#232836] bg-[#151820] p-5 text-sm">
          <p className="font-semibold text-white">Importação concluída</p>
          <p className="mt-1 text-[#9ea6b8]">
            <span className="font-mono tabular-nums text-white">{result.criados}</span> criado(s) ·{' '}
            <span className="font-mono tabular-nums text-white">{result.ignorados}</span> ignorado(s) ·{' '}
            <span className="font-mono tabular-nums text-white">{result.total_linhas}</span> linha(s)
            lidas
          </p>
        </div>
      )}

      {/* Prévia */}
      {preview && (
        <div className="space-y-4">
          <div className="rounded-xl border border-[#232836] bg-[#151820] p-5">
            <p className="text-sm font-medium text-white">
              Prévia: {preview.total_linhas} linha(s) · {preview.encoding} · delimitador{' '}
              <span className="font-mono">
                {preview.delimitador === '\t' ? 'TAB' : preview.delimitador}
              </span>{' '}
              · {preview.total_erros} erro(s)
            </p>
          </div>

          {preview.erros.length > 0 && (
            <div className="rounded-xl border border-red-900/60 bg-red-950/30 p-5">
              <h3 className="mb-2 text-sm font-semibold text-red-200">
                Erros encontrados (primeiros {preview.erros.length})
              </h3>
              <ul className="space-y-1.5 text-xs text-red-200/90">
                {preview.erros.map((err, i) => (
                  <li key={i}>
                    Linha <span className="font-mono tabular-nums">{err.linha}</span> ·{' '}
                    <span className="font-mono">{err.campo}</span>: {err.mensagem}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {preview.preview.length > 0 && (
            <div className="overflow-hidden rounded-xl border border-[#232836] bg-[#151820]">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-[#232836] bg-[#11141b] text-xs font-medium text-[#929bad]">
                      <th className="px-4 py-2.5">Nome</th>
                      <th className="px-4 py-2.5">País</th>
                      <th className="px-4 py-2.5">Pos</th>
                      <th className="px-4 py-2.5 text-right">OVR</th>
                      <th className="px-4 py-2.5 text-right">POT</th>
                      <th className="px-4 py-2.5 text-right">Alt / Peso</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.preview.map((row, idx) => (
                      <tr key={idx} className="h-10 border-b border-[#1d222f] last:border-b-0">
                        <td className="px-4 py-2 font-medium text-white">
                          {String(row.nome_completo ?? '')}
                        </td>
                        <td className="px-4 py-2 text-xs text-[#9ea6b8]">
                          {String(row.nacionalidade_nome ?? '')}
                        </td>
                        <td className="px-4 py-2 font-mono text-xs text-[#c5cbd6]">
                          {formatPosition(Number(row.preferredposition1 ?? 0))}
                        </td>
                        <td className="px-4 py-2 text-right font-mono text-xs font-semibold tabular-nums text-white">
                          {String(row.overallrating ?? '')}
                        </td>
                        <td className="px-4 py-2 text-right font-mono text-xs tabular-nums text-[#16a34a]">
                          {String(row.potential ?? '')}
                        </td>
                        <td className="px-4 py-2 text-right font-mono text-xs tabular-nums text-[#9ea6b8]">
                          {String(row.height ?? '')} cm · {String(row.weight ?? '')} kg
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
