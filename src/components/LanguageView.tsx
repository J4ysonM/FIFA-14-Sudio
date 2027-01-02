import { useCallback, useEffect, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Globe,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
} from 'lucide-react';
import { useReportUnsaved } from '../lib/unsavedChanges';
import {
  api,
  ApiError,
  type LangFileInfo,
  type LangStringItem,
  type LangStringsPage,
} from '../services/api';

interface LanguageViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onChanged?: () => void;
}

const CATEGORIES: Array<{ id: string; label: string }> = [
  { id: 'todos', label: 'Todos' },
  { id: 'club', label: 'Clubes' },
  { id: 'league', label: 'Ligas' },
  { id: 'stadium', label: 'Estádios' },
  { id: 'custom', label: 'Outros' },
  { id: 'modificados', label: 'Modificados' },
];

const ENTITY_LABELS: Record<LangStringItem['entity_type'], string> = {
  club: 'Clube',
  league: 'Liga',
  stadium: 'Estádio',
  custom: 'Outro',
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function LanguageView({ projectId, onNotify, onChanged }: LanguageViewProps) {
  const [files, setFiles] = useState<LangFileInfo[]>([]);
  const [selectedPath, setSelectedPath] = useState<string>('');
  const [loadingFiles, setLoadingFiles] = useState(true);
  const [loadingRows, setLoadingRows] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [savingHash, setSavingHash] = useState<number | null>(null);

  const [searchInput, setSearchInput] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [category, setCategory] = useState('todos');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<LangStringsPage | null>(null);
  const [drafts, setDrafts] = useState<Record<number, string>>({});

  const hasDirtyLangRows = (data?.itens ?? []).some(
    (item) => (drafts[item.hashid] ?? item.current_text).trim() !== item.current_text,
  );
  useReportUnsaved('lang', hasDirtyLangRows);

  const loadFiles = useCallback(async () => {
    setLoadingFiles(true);
    try {
      const list = await api.listLangFiles(projectId);
      setFiles(list);
      setSelectedPath((curr) => {
        if (curr && list.some((f) => f.caminho === curr)) return curr;
        return list[0]?.caminho ?? '';
      });
    } catch (err) {
      onNotify(
        'error',
        err instanceof ApiError ? err.message : 'Erro ao listar arquivos de idioma.',
      );
    } finally {
      setLoadingFiles(false);
    }
  }, [projectId, onNotify]);

  useEffect(() => {
    void loadFiles();
  }, [loadFiles]);

  const loadStrings = useCallback(async () => {
    if (!selectedPath) {
      setData(null);
      return;
    }
    setLoadingRows(true);
    try {
      const res = await api.listLangStrings(projectId, {
        lang_db_path: selectedPath,
        search: appliedSearch,
        category,
        page,
        page_size: 50,
      });
      setData(res);
      const nextDrafts: Record<number, string> = {};
      for (const item of res.itens) {
        nextDrafts[item.hashid] = item.current_text;
      }
      setDrafts(nextDrafts);
    } catch (err) {
      onNotify(
        'error',
        err instanceof ApiError ? err.message : 'Erro ao ler strings do arquivo de idioma.',
      );
      setData(null);
    } finally {
      setLoadingRows(false);
    }
  }, [projectId, selectedPath, appliedSearch, category, page, onNotify]);

  useEffect(() => {
    void loadStrings();
  }, [loadStrings]);

  const handleSave = async (item: LangStringItem) => {
    const val = (drafts[item.hashid] ?? '').trim();
    if (!val) {
      onNotify('error', 'O texto não pode ficar vazio.');
      return;
    }
    setSavingHash(item.hashid);
    try {
      await api.saveLangString(projectId, {
        lang_db_path: selectedPath,
        hashid: item.hashid,
        new_text: val,
        stringid: item.stringid,
        original_text: item.original_text,
      });
      onNotify('success', `Texto "${item.stringid || item.hashid}" salvo no projeto.`);
      onChanged?.();
      await Promise.all([loadStrings(), loadFiles()]);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar texto.');
    } finally {
      setSavingHash(null);
    }
  };

  const handleRevert = async (item: LangStringItem) => {
    setSavingHash(item.hashid);
    try {
      await api.deleteLangString(projectId, item.hashid, selectedPath);
      onNotify('success', `Alteração de "${item.stringid || item.hashid}" revertida.`);
      onChanged?.();
      await Promise.all([loadStrings(), loadFiles()]);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao reverter texto.');
    } finally {
      setSavingHash(null);
    }
  };

  const handleSync = async (onlyModified: boolean) => {
    if (!selectedPath) return;
    setSyncing(true);
    try {
      const res = await api.syncLangStrings(projectId, {
        lang_db_path: selectedPath,
        apenas_modificados: onlyModified,
      });
      onNotify(
        'success',
        res.sincronizados > 0
          ? `${res.sincronizados} nome(s) sincronizado(s) com ${res.arquivo}. Aplique na aba Patch para gravar no jogo.`
          : `Nenhuma diferença encontrada para sincronizar em ${res.arquivo}.`,
      );
      onChanged?.();
      await Promise.all([loadStrings(), loadFiles()]);
    } catch (err) {
      onNotify(
        'error',
        err instanceof ApiError ? err.message : 'Erro ao sincronizar nomes com o arquivo de idioma.',
      );
    } finally {
      setSyncing(false);
    }
  };

  const totalPages = data ? Math.max(1, Math.ceil(data.total_filtrado / data.page_size)) : 1;
  const currentFile = files.find((f) => f.caminho === selectedPath) ?? null;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-3">
      <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
          <div className="flex items-center gap-2">
            <Globe className="h-4 w-4 text-[#005a9e]" />
            <h2 className="text-[13px] font-semibold text-[#1a1f26]">
              Nomes no Arquivo de Idioma do Jogo (data/loc)
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!selectedPath || syncing}
              onClick={() => void handleSync(true)}
              className="inline-flex items-center gap-1.5 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              Sincronizar editados
            </button>
            <button
              type="button"
              disabled={!selectedPath || syncing}
              onClick={() => void handleSync(false)}
              className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
              title="Compara todos os clubes e ligas do projeto com o arquivo de idioma"
            >
              Sincronizar todos
            </button>
            <button
              type="button"
              disabled={loadingFiles || loadingRows}
              onClick={() => {
                void loadFiles();
                void loadStrings();
              }}
              className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingRows ? 'animate-spin' : ''}`} />
              Atualizar
            </button>
          </div>
        </div>

        <div className="space-y-3 bg-white p-4 text-[12px]">
          {loadingFiles ? (
            <div className="border border-[#d0d5db] bg-[#f8f9fa] px-4 py-8 text-center text-[#495057]">
              Procurando arquivos de idioma (<code>por_br.db</code>, <code>eng_us.db</code>...) na
              instalação do FIFA 14...
            </div>
          ) : files.length === 0 ? (
            <div className="border border-[#d97706]/60 bg-[#fffbeb] px-4 py-6 text-center text-[#92400e]">
              Nenhum arquivo de idioma encontrado na pasta <code>data/loc</code> deste projeto.
              Verifique se o projeto aponta para uma instalação completa do FIFA 14 no Windows.
            </div>
          ) : (
            <>
              {/* Seletor de idioma e busca */}
              <div className="flex flex-wrap items-center gap-2 border border-[#d0d5db] bg-[#f8f9fa] p-2.5">
                <label className="text-[11px] font-semibold text-[#333]">Arquivo:</label>
                <select
                  value={selectedPath}
                  onChange={(e) => {
                    setSelectedPath(e.target.value);
                    setPage(1);
                  }}
                  className="h-7 min-w-[260px] border border-[#adadad] bg-white px-2 text-[12px] text-[#111] focus:border-[#0078d7] focus:outline-none"
                >
                  {files.map((f) => (
                    <option key={f.caminho} value={f.caminho}>
                      {f.label} — {formatBytes(f.tamanho_bytes)}
                      {f.pendentes > 0 ? ` (${f.pendentes} pendente)` : ''}
                    </option>
                  ))}
                </select>

                <form
                  className="flex min-w-[240px] flex-1 items-center gap-1"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setAppliedSearch(searchInput.trim());
                    setPage(1);
                  }}
                >
                  <div className="relative flex-1">
                    <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
                    <input
                      type="text"
                      value={searchInput}
                      onChange={(e) => setSearchInput(e.target.value)}
                      placeholder="Buscar por chave (TeamName_241), nome ou ID..."
                      className="h-7 w-full border border-[#adadad] bg-white pl-7 pr-2 text-[12px] text-[#111] focus:border-[#0078d7] focus:outline-none"
                    />
                  </div>
                  <button
                    type="submit"
                    className="h-7 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1]"
                  >
                    Buscar
                  </button>
                </form>
              </div>

              {currentFile && (
                <div className="text-[11px] text-[#495057]">
                  Arquivo ativo: <code className="font-mono">{currentFile.caminho}</code>
                  {currentFile.meta_xml ? (
                    <span> · Schema: <code className="font-mono">{currentFile.meta_xml}</code></span>
                  ) : (
                    <span> · Schema padrão <code>LanguageStrings</code></span>
                  )}
                  {' · '}
                  As edições ficam salvas no projeto e são gravadas com backup automático ao aplicar
                  na aba <strong>Patch</strong>.
                </div>
              )}

              {/* Filtros */}
              {data && (
                <div className="flex flex-wrap items-center gap-1 border-b border-[#d0d5db] pb-2">
                  {CATEGORIES.map((cat) => {
                    const count =
                      data.contadores[cat.id as keyof LangStringsPage['contadores']] ?? 0;
                    const active = category === cat.id;
                    return (
                      <button
                        key={cat.id}
                        type="button"
                        onClick={() => {
                          setCategory(cat.id);
                          setPage(1);
                        }}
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
              )}

              {/* Tabela */}
              <div className="overflow-auto border border-[#d0d5db]">
                <table className="w-full border-collapse text-left text-[12px]">
                  <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                    <tr>
                      <th className="w-44 border-b border-r border-[#c8cdd3] px-2 py-1.5">Chave</th>
                      <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">
                        Tipo
                      </th>
                      <th className="w-44 border-b border-r border-[#c8cdd3] px-2 py-1.5">
                        Original
                      </th>
                      <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5">
                        Texto no jogo
                      </th>
                      <th className="w-28 border-b border-[#c8cdd3] px-2 py-1.5 text-center">
                        Ação
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {loadingRows ? (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-[#555]">
                          Carregando strings do arquivo de idioma...
                        </td>
                      </tr>
                    ) : !data || data.itens.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-[#555]">
                          Nenhum texto encontrado para este filtro.
                        </td>
                      </tr>
                    ) : (
                      data.itens.map((item, idx) => {
                        const draft = drafts[item.hashid] ?? item.current_text;
                        const dirty = draft.trim() !== item.current_text;
                        const isBusy = savingHash === item.hashid;
                        return (
                          <tr
                            key={item.hashid}
                            className={
                              item.modificado
                                ? 'bg-[#f0fdf4]'
                                : idx % 2 === 1
                                  ? 'bg-[#f7f9fb]'
                                  : 'bg-white'
                            }
                          >
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1">
                              <div className="font-mono text-[11px] text-[#111]">
                                {item.stringid || `hash:${item.hashid}`}
                              </div>
                              {item.project_name && (
                                <div className="text-[10px] text-[#005a9e]">
                                  Projeto: {item.project_name}
                                </div>
                              )}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center text-[11px] text-[#333]">
                              {ENTITY_LABELS[item.entity_type]}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-[11px] text-[#495057]">
                              {item.original_text}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2 py-1">
                              <input
                                type="text"
                                value={draft}
                                maxLength={256}
                                onChange={(e) =>
                                  setDrafts((prev) => ({
                                    ...prev,
                                    [item.hashid]: e.target.value,
                                  }))
                                }
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter' && dirty) {
                                    void handleSave(item);
                                  }
                                }}
                                className="h-7 w-full border border-[#c5cbd3] bg-white px-2 text-[12px] text-[#111] focus:border-[#0078d7] focus:outline-none"
                              />
                            </td>
                            <td className="border-b border-[#e2e6ea] px-2 py-1 text-center">
                              <div className="flex items-center justify-center gap-1">
                                <button
                                  type="button"
                                  disabled={isBusy || !dirty}
                                  onClick={() => void handleSave(item)}
                                  title="Salvar alteração no projeto"
                                  className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-2 text-[11px] text-white hover:bg-[#0063b1] disabled:opacity-40"
                                >
                                  <Save className="h-3 w-3" />
                                  Salvar
                                </button>
                                {item.modificado && (
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() => void handleRevert(item)}
                                    title="Reverter para texto original"
                                    className="inline-flex h-6 items-center border border-[#adadad] bg-[#e1e1e1] px-1.5 text-[11px] text-[#111] hover:border-[#dc2626] hover:bg-[#fef2f2] disabled:opacity-40"
                                  >
                                    <RotateCcw className="h-3 w-3" />
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              {/* Paginação */}
              {data && (
                <div className="flex items-center justify-between text-[11px] text-[#495057]">
                  <span>
                    Exibindo {data.itens.length} de {data.total_filtrado} registro(s) · Página{' '}
                    {data.page} de {totalPages}
                  </span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={page <= 1 || loadingRows}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="inline-flex h-6 items-center gap-0.5 border border-[#adadad] bg-[#e1e1e1] px-2 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-45"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      Anterior
                    </button>
                    <button
                      type="button"
                      disabled={page >= totalPages || loadingRows}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      className="inline-flex h-6 items-center gap-0.5 border border-[#adadad] bg-[#e1e1e1] px-2 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-45"
                    >
                      Próxima
                      <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
