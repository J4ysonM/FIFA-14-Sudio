import { useCallback, useEffect, useState, type ChangeEvent } from 'react';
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

  const handleImport = useCallback(async () => {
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
  }, [file, activeMapping, projectId, onNotify, onImported]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (file && Object.keys(activeMapping).length > 0 && !importing) {
        e.preventDefault();
        handleImport();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [file, activeMapping, importing, handleImport]);

  return (
    <div className="mx-auto w-full max-w-5xl border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2 text-[13px] font-semibold text-[#1a1f26]">
        Importador de Jogadores via CSV
      </div>

      <div className="space-y-4 bg-white p-4">
        <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">Arquivo CSV</legend>
          <label className="mt-1 flex cursor-pointer items-center justify-center gap-3 border border-dashed border-[#8a96a3] bg-[#f8f9fa] px-4 py-5 text-[12px] text-[#222] hover:border-[#0078d7] hover:bg-[#e5f1fb]">
            <Upload className="h-5 w-5 text-[#495057]" />
            <span>
              {file ? (
                <strong>{file.name}</strong>
              ) : (
                'Clique para selecionar um arquivo .csv (UTF-8 ou Latin-1)'
              )}
            </span>
            <input type="file" accept=".csv,text/csv" onChange={handleFileChange} className="sr-only" />
          </label>
        </fieldset>

        {headers.length > 0 && (
          <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
            <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
              Mapeamento de Colunas
            </legend>
            <div className="mt-1 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {headers.map((col) => (
                <label key={col} className="block text-[11px] text-[#333]">
                  Coluna: <span className="font-mono font-semibold">{col}</span>
                  <select
                    value={mapping[col] || ''}
                    onChange={(e) => setMapping((prev) => ({ ...prev, [col]: e.target.value }))}
                    className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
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

            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={handlePreview}
                disabled={loadingPreview}
                className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
              >
                {loadingPreview ? 'Analisando...' : 'Pré-visualizar (Dry-Run)'}
              </button>
              <button
                type="button"
                onClick={handleImport}
                disabled={importing}
                className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                {importing ? 'Importando...' : 'Confirmar importação'}
              </button>
            </div>
          </fieldset>
        )}

        {result && (
          <div className="border border-[#16a34a] bg-[#f0fdf4] px-3 py-2 text-[12px] text-[#166534]">
            <strong>Importação concluída:</strong> {result.criados} criado(s) · {result.ignorados}{' '}
            ignorado(s) · {result.total_linhas} linha(s) lidas.
          </div>
        )}

        {preview && (
          <div className="space-y-3">
            <div className="border border-[#c5cbd3] bg-[#f5f6f7] px-3 py-2 text-[12px] text-[#222]">
              Prévia: <strong>{preview.total_linhas}</strong> linha(s) · {preview.encoding} ·
              delimitador{' '}
              <span className="font-mono">
                {preview.delimitador === '\t' ? 'TAB' : preview.delimitador}
              </span>{' '}
              · <strong>{preview.total_erros}</strong> erro(s)
            </div>

            {preview.erros.length > 0 && (
              <div className="border border-[#dc2626] bg-[#fef2f2] p-3 text-[12px] text-[#991b1b]">
                <p className="mb-1.5 font-semibold">
                  Erros encontrados (primeiros {preview.erros.length}):
                </p>
                <ul className="space-y-1">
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
              <div className="overflow-x-auto border border-[#adb5bd]">
                <table className="w-full border-collapse text-left text-[12px]">
                  <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                    <tr>
                      <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nome</th>
                      <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">País</th>
                      <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Pos</th>
                      <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">OVR</th>
                      <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">POT</th>
                      <th className="border-b border-[#c8cdd3] px-2.5 py-1.5 text-right">Alt / Peso</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.preview.map((row, idx) => (
                      <tr key={idx} className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}>
                        <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium">
                          {String(row.nome_completo ?? '')}
                        </td>
                        <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1">
                          {String(row.nacionalidade_nome ?? '')}
                        </td>
                        <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono text-[11px]">
                          {formatPosition(Number(row.preferredposition1 ?? 0))}
                        </td>
                        <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono font-semibold tabular-nums">
                          {String(row.overallrating ?? '')}
                        </td>
                        <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono tabular-nums text-[#005a9e]">
                          {String(row.potential ?? '')}
                        </td>
                        <td className="border-b border-[#e2e6ea] px-2.5 py-1 text-right font-mono text-[11px] tabular-nums">
                          {String(row.height ?? '')} cm · {String(row.weight ?? '')} kg
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
