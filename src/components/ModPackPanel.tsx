import { useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Package,
  Upload,
} from 'lucide-react';
import { api, ApiError, type ModpackResult } from '../services/api';

interface ModPackPanelProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onImported?: () => void;
}

const SECTION_LABELS: Array<{
  key:
    | 'incluir_jogadores'
    | 'incluir_clubes_ligas'
    | 'incluir_taticas'
    | 'incluir_idioma'
    | 'incluir_compdata'
    | 'incluir_graficos';
  label: string;
}> = [
  { key: 'incluir_jogadores', label: 'Jogadores & elencos' },
  { key: 'incluir_clubes_ligas', label: 'Clubes, ligas & kits' },
  { key: 'incluir_taticas', label: 'Formações, estádios & treinadores' },
  { key: 'incluir_idioma', label: 'Textos de idioma' },
  { key: 'incluir_compdata', label: 'Arquivos compdata' },
  { key: 'incluir_graficos', label: 'Imagens (minifaces, escudos, kits)' },
];

const COUNT_LABELS: Array<[keyof ModpackResult['resumo'], string]> = [
  ['jogadores', 'Jogadores'],
  ['nomes', 'Nomes'],
  ['vinculos', 'Vínculos'],
  ['ligas', 'Ligas'],
  ['clubes', 'Clubes'],
  ['kits', 'Kits'],
  ['escudos', 'Escudos'],
  ['estadios', 'Estádios'],
  ['treinadores', 'Treinadores'],
  ['formacoes', 'Formações'],
  ['textos_idioma', 'Idioma'],
  ['compdata', 'Compdata'],
  ['imagens', 'Imagens'],
];

export function ModPackPanel({ projectId, onNotify, onImported }: ModPackPanelProps) {
  const [subTab, setSubTab] = useState<'export' | 'import'>('export');

  // Export state
  const [packName, setPackName] = useState('Meu Mod FIFA 14');
  const [author, setAuthor] = useState('');
  const [description, setDescription] = useState('');
  const [exportOpts, setExportOpts] = useState({
    incluir_jogadores: true,
    incluir_clubes_ligas: true,
    incluir_taticas: true,
    incluir_idioma: true,
    incluir_compdata: true,
    incluir_graficos: true,
  });
  const [exporting, setExporting] = useState(false);

  // Import state
  const [importFile, setImportFile] = useState<File | null>(null);
  const [overwrite, setOverwrite] = useState(true);
  const [importOpts, setImportOpts] = useState({
    incluir_jogadores: true,
    incluir_clubes_ligas: true,
    incluir_taticas: true,
    incluir_idioma: true,
    incluir_compdata: true,
    incluir_graficos: true,
  });
  const [importBusy, setImportBusy] = useState<'preview' | 'apply' | null>(null);
  const [importResult, setImportResult] = useState<ModpackResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fileRef = useRef<HTMLInputElement | null>(null);

  const handleExport = async () => {
    setExporting(true);
    setError(null);
    try {
      const { filename, blob } = await api.exportModpack(projectId, {
        nome: packName.trim() || 'Meu Mod FIFA 14',
        autor: author.trim(),
        descricao: description.trim(),
        ...exportOpts,
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      onNotify('success', `Pacote '${filename}' exportado com sucesso.`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao exportar pacote do mod.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setExporting(false);
    }
  };

  const handleImport = async (dryRun: boolean) => {
    if (!importFile) return;
    setImportBusy(dryRun ? 'preview' : 'apply');
    setError(null);
    try {
      const res = await api.importModpack(projectId, importFile, {
        dry_run: dryRun,
        overwrite,
        ...importOpts,
      });
      setImportResult(res);
      if (!dryRun) {
        onNotify('success', res.mensagem);
        onImported?.();
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao importar pacote do mod.';
      setError(msg);
      if (!dryRun) onNotify('error', msg);
    } finally {
      setImportBusy(null);
    }
  };

  return (
    <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1a1f26]">
          <Package className="h-4 w-4 text-[#005a9e]" />
          Pacote do Mod (.fifa14mod.zip) — Exportar &amp; Importar
        </div>
        <div className="inline-flex border border-[#adadad] bg-white text-[11px]">
          <button
            type="button"
            onClick={() => {
              setSubTab('export');
              setError(null);
            }}
            className={`inline-flex items-center gap-1 px-2.5 py-1 transition-colors duration-150 ${
              subTab === 'export'
                ? 'bg-[#0078d7] font-medium text-white'
                : 'text-[#222] hover:bg-[#e5f1fb]'
            }`}
          >
            <Download className="h-3.5 w-3.5" />
            Exportar mod
          </button>
          <button
            type="button"
            onClick={() => {
              setSubTab('import');
              setError(null);
            }}
            className={`inline-flex items-center gap-1 border-l border-[#adadad] px-2.5 py-1 transition-colors duration-150 ${
              subTab === 'import'
                ? 'bg-[#0078d7] font-medium text-white'
                : 'text-[#222] hover:bg-[#e5f1fb]'
            }`}
          >
            <Upload className="h-3.5 w-3.5" />
            Importar mod
          </button>
        </div>
      </div>

      <div className="space-y-3 bg-white p-4 text-[12px]">
        {error && (
          <div className="flex items-start gap-2 border border-[#d69e9e] bg-[#fdf2f2] px-3 py-2 text-[#991b1b]">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div key={subTab} className="subtab-fade">
        {subTab === 'export' ? (
          <div className="space-y-3">
            <p className="text-[11px] text-[#4b5563]">
              Empacota apenas as alterações e criações deste projeto (dados + imagens) em um único
              arquivo <strong>.fifa14mod.zip</strong> verificado por SHA-256 para compartilhar ou
              levar para outro computador.
            </p>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <label className="space-y-1">
                <span className="text-[11px] font-medium text-[#222]">Nome do pacote</span>
                <input
                  type="text"
                  maxLength={100}
                  value={packName}
                  onChange={(e) => setPackName(e.target.value)}
                  className="h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] font-medium text-[#222]">Autor (opcional)</span>
                <input
                  type="text"
                  maxLength={80}
                  value={author}
                  onChange={(e) => setAuthor(e.target.value)}
                  placeholder="Seu nome ou equipe"
                  className="h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="space-y-1 sm:col-span-2">
                <span className="text-[11px] font-medium text-[#222]">Descrição (opcional)</span>
                <input
                  type="text"
                  maxLength={500}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Resumo do que o mod altera (ex.: elencos atualizados, kits e minifaces)"
                  className="h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                />
              </label>
            </div>

            <div className="grid grid-cols-1 gap-2 border border-[#d0d5db] bg-[#f5f6f7] p-2.5 text-[11px] sm:grid-cols-2 lg:grid-cols-3">
              {SECTION_LABELS.map(({ key, label }) => (
                <label key={key} className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={exportOpts[key]}
                    onChange={(e) =>
                      setExportOpts((prev) => ({ ...prev, [key]: e.target.checked }))
                    }
                  />
                  {label}
                </label>
              ))}
            </div>

            <div className="flex justify-end">
              <button
                type="button"
                disabled={exporting}
                onClick={() => void handleExport()}
                className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3.5 py-1.5 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                {exporting ? 'Empacotando...' : 'Exportar pacote (.zip)'}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border border-dashed border-[#9aa5b1] bg-[#f8f9fa] px-3 py-3">
              <div className="text-[12px] text-[#222]">
                {importFile ? (
                  <>
                    Selecionado: <strong>{importFile.name}</strong>{' '}
                    <span className="text-[#555]">
                      ({(importFile.size / (1024 * 1024)).toFixed(2)} MB)
                    </span>
                  </>
                ) : (
                  'Selecione um pacote .fifa14mod.zip (até 150 MB) para validar e mesclar neste projeto.'
                )}
              </div>
              <input
                ref={fileRef}
                type="file"
                accept=".zip,application/zip"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0] ?? null;
                  setImportFile(f);
                  setImportResult(null);
                  setError(null);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
              >
                Escolher pacote .zip
              </button>
            </div>

            <div className="grid grid-cols-1 gap-2 border border-[#d0d5db] bg-[#f5f6f7] p-2.5 text-[11px] sm:grid-cols-2 lg:grid-cols-3">
              {SECTION_LABELS.map(({ key, label }) => (
                <label key={key} className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={importOpts[key]}
                    onChange={(e) => {
                      setImportOpts((prev) => ({ ...prev, [key]: e.target.checked }));
                      setImportResult(null);
                    }}
                  />
                  {label}
                </label>
              ))}
              <label className="inline-flex cursor-pointer items-center gap-1.5 sm:col-span-2 lg:col-span-3">
                <input
                  type="checkbox"
                  checked={overwrite}
                  onChange={(e) => {
                    setOverwrite(e.target.checked);
                    setImportResult(null);
                  }}
                />
                Substituir registros e imagens já existentes com o mesmo ID
              </label>
            </div>

            {importResult && (
              <div className="space-y-2 border border-[#86efac] bg-[#f0fdf4] p-3 text-[11px] text-[#166534]">
                <div className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <div className="font-semibold">
                      {importResult.manifest.nome}
                      {importResult.manifest.autor ? ` — ${importResult.manifest.autor}` : ''}
                    </div>
                    <div>{importResult.mensagem}</div>
                    {importResult.manifest.descricao && (
                      <div className="mt-0.5 text-[#15803d]">
                        {importResult.manifest.descricao}
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {COUNT_LABELS.filter(([k]) => importResult.resumo[k] > 0).map(([k, lbl]) => (
                    <span
                      key={k}
                      className="border border-[#86efac] bg-white px-2 py-0.5 font-mono text-[10px] text-[#166534]"
                    >
                      {lbl}: {importResult.resumo[k]}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              <button
                type="button"
                disabled={!importFile || Boolean(importBusy)}
                onClick={() => void handleImport(true)}
                className="border border-[#005a9e] bg-[#e5f1fb] px-3 py-1 text-[12px] font-medium text-[#004578] hover:bg-[#cce4f7] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {importBusy === 'preview' ? 'Verificando...' : 'Pré-visualizar'}
              </button>
              <button
                type="button"
                disabled={!importFile || Boolean(importBusy) || Boolean(importResult && !importResult.dry_run)}
                onClick={() => void handleImport(false)}
                className="border border-[#15803d] bg-[#16a34a] px-3.5 py-1 text-[12px] font-medium text-white hover:bg-[#15803d] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {importBusy === 'apply' ? 'Importando...' : 'Importar no projeto'}
              </button>
            </div>
          </div>
        )}
        </div>
      </div>
    </div>
  );
}
