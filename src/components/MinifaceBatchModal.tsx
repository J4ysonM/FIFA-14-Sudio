import { useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileArchive,
  FolderOpen,
  Images,
  Upload,
  X,
} from 'lucide-react';
import {
  api,
  ApiError,
  type MinifaceBatchItem,
  type MinifaceBatchResult,
} from '../services/api';

interface MinifaceBatchModalProps {
  projectId: string;
  onClose: () => void;
  onImported: () => void;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

type StatusFilter = 'todos' | 'aplicaveis' | 'sem_correspondencia' | 'problemas';

const STATUS_BADGE: Record<MinifaceBatchItem['status'], { label: string; cls: string }> = {
  importado: { label: 'Nova', cls: 'border-[#86efac] bg-[#dcfce7] text-[#166534]' },
  substituido: { label: 'Substituir', cls: 'border-[#93c5fd] bg-[#dbeafe] text-[#1e40af]' },
  ignorado_existente: { label: 'Já existe', cls: 'border-[#cbd5e1] bg-[#f1f5f9] text-[#475569]' },
  sem_correspondencia: { label: 'Sem ID', cls: 'border-[#fcd34d] bg-[#fef3c7] text-[#92400e]' },
  duplicado: { label: 'Duplicado', cls: 'border-[#fcd34d] bg-[#fef3c7] text-[#92400e]' },
  invalido: { label: 'Inválido', cls: 'border-[#fca5a5] bg-[#fee2e2] text-[#991b1b]' },
};

const IMAGE_EXT_RE = /\.(png|jpe?g|webp)$/i;

export function MinifaceBatchModal({
  projectId,
  onClose,
  onImported,
  onNotify,
}: MinifaceBatchModalProps) {
  const [mode, setMode] = useState<'zip' | 'folder'>('zip');
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [overwrite, setOverwrite] = useState(true);
  const [matchHeadassetid, setMatchHeadassetid] = useState(true);
  const [dragging, setDragging] = useState(false);

  const [busy, setBusy] = useState<'preview' | 'apply' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<MinifaceBatchResult | null>(null);
  const [filter, setFilter] = useState<StatusFilter>('todos');

  const zipInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const imagesInputRef = useRef<HTMLInputElement | null>(null);

  const hasSelection = mode === 'zip' ? Boolean(zipFile) : selectedFiles.length > 0;

  const resetPreview = () => {
    setResult(null);
    setError(null);
    setFilter('todos');
  };

  const acceptDroppedFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const arr = Array.from(fileList);
    if (arr.length === 1 && arr[0].name.toLowerCase().endsWith('.zip')) {
      setMode('zip');
      setZipFile(arr[0]);
      setSelectedFiles([]);
      resetPreview();
      return;
    }
    const imgs = arr.filter((f) => IMAGE_EXT_RE.test(f.name));
    if (imgs.length === 0) {
      setError('Solte um arquivo .zip ou imagens PNG, JPG ou WEBP.');
      return;
    }
    setMode('folder');
    setZipFile(null);
    setSelectedFiles(imgs);
    resetPreview();
  };

  const runBatch = async (dryRun: boolean) => {
    if (!hasSelection) return;
    setBusy(dryRun ? 'preview' : 'apply');
    setError(null);
    try {
      const res = await api.batchImportMinifaces(projectId, {
        zipFile: mode === 'zip' ? zipFile : null,
        files: mode === 'folder' ? selectedFiles : undefined,
        overwrite,
        dryRun,
        matchHeadassetid,
      });
      setResult(res);
      if (!dryRun) {
        const applied = res.resumo.importados + res.resumo.substituidos;
        if (applied > 0) {
          onImported();
          onNotify(
            'success',
            `${applied} miniface(s) importada(s). Aplique o Patch para gravar os arquivos .dds no FIFA 14.`,
          );
        } else {
          onNotify('success', 'Nenhuma nova miniface precisou ser aplicada.');
        }
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao processar minifaces em lote.';
      setError(msg);
      if (!dryRun) onNotify('error', msg);
    } finally {
      setBusy(null);
    }
  };

  const filteredItems = (result?.itens ?? []).filter((item) => {
    if (filter === 'todos') return true;
    if (filter === 'aplicaveis') return item.status === 'importado' || item.status === 'substituido';
    if (filter === 'sem_correspondencia') return item.status === 'sem_correspondencia';
    return item.status === 'invalido' || item.status === 'duplicado';
  });

  const applicableCount = result ? result.resumo.importados + result.resumo.substituidos : 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Importar minifaces em lote"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div className="modal-panel-fade flex max-h-[90vh] w-full max-w-4xl flex-col border border-[#7a8694] bg-[#f5f6f7] shadow-xl">
        {/* Cabeçalho */}
        <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-2 text-[12px] font-semibold text-[#1a1f26]">
          <span className="inline-flex items-center gap-1.5">
            <Images className="h-4 w-4 text-[#005a9e]" />
            Importar minifaces em lote (ZIP ou pasta)
          </span>
          <button
            type="button"
            disabled={Boolean(busy)}
            onClick={onClose}
            aria-label="Fechar"
            className="p-0.5 text-[#555] hover:bg-[#dce3ea] hover:text-[#111] disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Conteúdo */}
        <div className="flex-1 space-y-3 overflow-y-auto bg-white p-3.5 text-[12px]">
          {/* Seletor de origem */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex border border-[#b8bec6] bg-[#f0f2f5]">
              <button
                type="button"
                onClick={() => {
                  setMode('zip');
                  resetPreview();
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1 text-[12px] transition-colors duration-150 ${
                  mode === 'zip'
                    ? 'bg-[#0078d7] font-medium text-white'
                    : 'text-[#222] hover:bg-[#e5f1fb]'
                }`}
              >
                <FileArchive className="h-3.5 w-3.5" />
                Arquivo ZIP
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('folder');
                  resetPreview();
                }}
                className={`inline-flex items-center gap-1.5 border-l border-[#b8bec6] px-3 py-1 text-[12px] transition-colors duration-150 ${
                  mode === 'folder'
                    ? 'bg-[#0078d7] font-medium text-white'
                    : 'text-[#222] hover:bg-[#e5f1fb]'
                }`}
              >
                <FolderOpen className="h-3.5 w-3.5" />
                Pasta / Imagens
              </button>
            </div>

            <span className="text-[11px] text-[#555]">
              Nomes aceitos: <code className="bg-[#f0f2f5] px-1">p158023.png</code>,{' '}
              <code className="bg-[#f0f2f5] px-1">158023.jpg</code>,{' '}
              <code className="bg-[#f0f2f5] px-1">player_158023.webp</code>
            </span>
          </div>

          {/* Área de upload / drag & drop */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              acceptDroppedFiles(e.dataTransfer.files);
            }}
            className={`flex flex-col items-center justify-center gap-2 border border-dashed p-4 text-center transition-colors ${
              dragging
                ? 'border-[#0078d7] bg-[#e8f2fc]'
                : 'border-[#9aa5b1] bg-[#f8f9fa]'
            }`}
          >
            <Upload className="h-5 w-5 text-[#005a9e]" />
            {mode === 'zip' ? (
              <>
                <p className="text-[12px] text-[#1a1f26]">
                  {zipFile ? (
                    <>
                      Selecionado: <strong>{zipFile.name}</strong>{' '}
                      <span className="text-[#555]">
                        ({(zipFile.size / (1024 * 1024)).toFixed(2)} MB)
                      </span>
                    </>
                  ) : (
                    'Arraste um pacote .zip com minifaces aqui ou selecione abaixo (até 100 MB)'
                  )}
                </p>
                <input
                  ref={zipInputRef}
                  type="file"
                  accept=".zip,application/zip"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0] ?? null;
                    setZipFile(f);
                    resetPreview();
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  onClick={() => zipInputRef.current?.click()}
                  className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Escolher arquivo .zip
                </button>
              </>
            ) : (
              <>
                <p className="text-[12px] text-[#1a1f26]">
                  {selectedFiles.length > 0 ? (
                    <>
                      <strong>{selectedFiles.length}</strong> imagem(ns) pronta(s) para análise
                    </>
                  ) : (
                    'Arraste várias imagens (PNG, JPG, WEBP) ou escolha uma pasta inteira'
                  )}
                </p>
                <input
                  ref={folderInputRef}
                  type="file"
                  multiple
                  webkitdirectory=""
                  className="hidden"
                  onChange={(e) => {
                    const imgs = Array.from(e.target.files ?? []).filter((f) =>
                      IMAGE_EXT_RE.test(f.name),
                    );
                    setSelectedFiles(imgs);
                    resetPreview();
                    e.target.value = '';
                  }}
                />
                <input
                  ref={imagesInputRef}
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    const imgs = Array.from(e.target.files ?? []).filter((f) =>
                      IMAGE_EXT_RE.test(f.name),
                    );
                    setSelectedFiles(imgs);
                    resetPreview();
                    e.target.value = '';
                  }}
                />
                <div className="flex flex-wrap items-center justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => folderInputRef.current?.click()}
                    className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                    Escolher pasta
                  </button>
                  <button
                    type="button"
                    onClick={() => imagesInputRef.current?.click()}
                    className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                  >
                    <Images className="h-3.5 w-3.5" />
                    Escolher imagens
                  </button>
                </div>
              </>
            )}
          </div>

          {/* Opções */}
          <div className="flex flex-wrap items-center gap-4 border border-[#d0d5db] bg-[#f5f6f7] px-3 py-2 text-[11px] text-[#222]">
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={overwrite}
                onChange={(e) => {
                  setOverwrite(e.target.checked);
                  setResult(null);
                }}
              />
              Substituir minifaces customizadas já existentes
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={matchHeadassetid}
                onChange={(e) => {
                  setMatchHeadassetid(e.target.checked);
                  setResult(null);
                }}
              />
              Tentar combinar também por <code>headassetid</code> (quando único)
            </label>
          </div>

          {error && (
            <div className="flex items-start gap-2 border border-[#d69e9e] bg-[#fdf2f2] px-3 py-2 text-[12px] text-[#991b1b]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Resumo + prévia */}
          {result && (
            <div className="space-y-2.5">
              <div
                className={`flex items-center gap-2 border px-3 py-1.5 text-[12px] ${
                  result.dry_run
                    ? 'border-[#93c5fd] bg-[#eff6ff] text-[#1e3a8a]'
                    : 'border-[#86efac] bg-[#f0fdf4] text-[#166534]'
                }`}
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>
                  {result.dry_run
                    ? `Prévia pronta: ${applicableCount} miniface(s) pronta(s) para importar.`
                    : `Concluído: ${applicableCount} miniface(s) aplicada(s) no projeto. Use a aba Patch para gravar no FIFA 14.`}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-6">
                <div className="border border-[#d0d5db] bg-[#f8f9fa] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#111]">
                    {result.resumo.total_arquivos}
                  </div>
                  <div className="text-[10px] text-[#555]">Arquivos</div>
                </div>
                <div className="border border-[#86efac] bg-[#f0fdf4] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#166534]">
                    {result.resumo.importados}
                  </div>
                  <div className="text-[10px] text-[#166534]">Novas</div>
                </div>
                <div className="border border-[#93c5fd] bg-[#eff6ff] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#1e40af]">
                    {result.resumo.substituidos}
                  </div>
                  <div className="text-[10px] text-[#1e40af]">Substituir</div>
                </div>
                <div className="border border-[#cbd5e1] bg-[#f8fafc] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#475569]">
                    {result.resumo.ignorados_existente}
                  </div>
                  <div className="text-[10px] text-[#475569]">Mantidas</div>
                </div>
                <div className="border border-[#fcd34d] bg-[#fffbeb] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#92400e]">
                    {result.resumo.sem_correspondencia}
                  </div>
                  <div className="text-[10px] text-[#92400e]">Sem ID</div>
                </div>
                <div className="border border-[#fca5a5] bg-[#fef2f2] px-2 py-1.5 text-center">
                  <div className="font-mono text-[14px] font-semibold text-[#991b1b]">
                    {result.resumo.invalidos + result.resumo.duplicados_no_lote}
                  </div>
                  <div className="text-[10px] text-[#991b1b]">Inválidos/Dup.</div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1 text-[11px]">
                  {(
                    [
                      ['todos', 'Todos'],
                      ['aplicaveis', 'Novas / Substituir'],
                      ['sem_correspondencia', 'Sem jogador'],
                      ['problemas', 'Inválidos / Duplicados'],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setFilter(id)}
                      className={`border px-2 py-0.5 ${
                        filter === id
                          ? 'border-[#0078d7] bg-[#dcebfa] font-medium text-[#003c74]'
                          : 'border-[#c5cbd3] bg-white text-[#333] hover:bg-[#f0f2f5]'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                {result.itens_truncados && (
                  <span className="text-[10px] text-[#666]">
                    Mostrando os primeiros 300 itens na prévia.
                  </span>
                )}
              </div>

              <div className="max-h-60 overflow-y-auto border border-[#c5cbd3]">
                <table className="w-full border-collapse text-[11px]">
                  <thead className="sticky top-0 bg-[#e9edf2] text-left text-[#222]">
                    <tr>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Arquivo</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">ID</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Jogador</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Status</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Detalhe</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredItems.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-2 py-4 text-center text-[#666]">
                          Nenhum item neste filtro.
                        </td>
                      </tr>
                    ) : (
                      filteredItems.map((it, idx) => {
                        const badge = STATUS_BADGE[it.status];
                        return (
                          <tr
                            key={`${it.arquivo}-${idx}`}
                            className="border-b border-[#e5e7eb] odd:bg-white even:bg-[#f9fafb]"
                          >
                            <td className="px-2 py-1 font-mono text-[10px] text-[#111]">
                              {it.arquivo}
                            </td>
                            <td className="px-2 py-1 font-mono text-[#333]">
                              {it.playerid ?? '—'}
                            </td>
                            <td className="px-2 py-1 text-[#111]">
                              {it.nome_jogador || '—'}
                              {it.clube && (
                                <span className="ml-1 text-[10px] text-[#666]">({it.clube})</span>
                              )}
                            </td>
                            <td className="px-2 py-1">
                              <span
                                className={`inline-block whitespace-nowrap border px-1.5 py-0.5 text-[10px] font-medium ${badge.cls}`}
                              >
                                {badge.label}
                              </span>
                            </td>
                            <td className="px-2 py-1 text-[#555]">{it.detalhe}</td>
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

        {/* Rodapé */}
        <div className="flex items-center justify-between border-t border-[#c5cbd3] bg-[#e9edf2] px-3 py-2">
          <span className="text-[11px] text-[#4b5563]">
            Imagens são validadas (PNG/JPG/WEBP, até 5 MB cada) e convertidas para DDS no Patch.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={Boolean(busy)}
              onClick={onClose}
              className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:bg-[#d5d5d5] disabled:opacity-50"
            >
              Fechar
            </button>
            <button
              type="button"
              disabled={!hasSelection || Boolean(busy)}
              onClick={() => runBatch(true)}
              className="border border-[#005a9e] bg-[#e5f1fb] px-3 py-1 text-[12px] font-medium text-[#004578] hover:bg-[#cce4f7] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === 'preview' ? 'Analisando...' : 'Pré-visualizar'}
            </button>
            <button
              type="button"
              disabled={!hasSelection || Boolean(busy) || Boolean(result && !result.dry_run)}
              onClick={() => runBatch(false)}
              className="border border-[#15803d] bg-[#16a34a] px-3.5 py-1 text-[12px] font-medium text-white hover:bg-[#15803d] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === 'apply'
                ? 'Importando...'
                : result?.dry_run && applicableCount > 0
                  ? `Importar ${applicableCount} miniface(s)`
                  : 'Importar minifaces'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
