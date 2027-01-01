import { useCallback, useEffect, useState } from 'react';
import { Pencil, Plus, Search, Shield, Trash2, X } from 'lucide-react';
import { api, ApiError, type LeagueItem, type NationItem } from '../services/api';

interface LeaguesViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onOpenLeagueClubs: (leagueId: number) => void;
}

interface LeagueFormState {
  mode: 'create' | 'edit';
  leagueid: string;
  leaguename: string;
  leagueabbr: string;
  nationid: string;
  level: string;
}

export function LeaguesView({ projectId, onNotify, onOpenLeagueClubs }: LeaguesViewProps) {
  const [leagues, setLeagues] = useState<LeagueItem[]>([]);
  const [nations, setNations] = useState<NationItem[]>([]);
  const [searchInput, setSearchInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<LeagueFormState | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<LeagueItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadData = useCallback(
    async (query = searchInput) => {
      setLoading(true);
      setError(null);
      try {
        const [lgList, natList] = await Promise.all([
          api.listLeagues(projectId, query),
          nations.length > 0 ? Promise.resolve(nations) : api.listNations(projectId),
        ]);
        setLeagues(lgList);
        if (nations.length === 0) setNations(natList);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Erro ao carregar ligas.');
      } finally {
        setLoading(false);
      }
    },
    [projectId, searchInput, nations],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadData(searchInput);
    }, 150);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, searchInput]);

  const handleSave = useCallback(async () => {
    if (!form) return;
    const name = form.leaguename.trim();
    if (!name) {
      onNotify('error', 'Informe o nome da liga.');
      return;
    }

    setSaving(true);
    try {
      const payload = {
        leaguename: name,
        leagueabbr: form.leagueabbr.trim().toUpperCase(),
        nationid: form.nationid ? Number(form.nationid) : null,
        level: Number(form.level) || 1,
      };
      if (form.mode === 'create') {
        const customId = form.leagueid.trim() ? Number(form.leagueid.trim()) : undefined;
        await api.createLeague(projectId, {
          ...payload,
          ...(customId ? { leagueid: customId } : {}),
        });
        onNotify('success', `Liga "${name}" criada com sucesso.`);
      } else {
        await api.updateLeague(projectId, Number(form.leagueid), payload);
        onNotify('success', `Liga "${name}" atualizada.`);
      }
      setForm(null);
      loadData(searchInput);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar liga.');
    } finally {
      setSaving(false);
    }
  }, [form, loadData, onNotify, projectId, searchInput]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (form && !saving) {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [form, saving, handleSave]);

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api.deleteLeague(projectId, deleteTarget.leagueid);
      onNotify(
        'success',
        `Liga "${deleteTarget.leaguename}" removida (${res.clubes_desvinculados} clube(s) desvinculado(s)).`,
      );
      setDeleteTarget(null);
      loadData(searchInput);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover liga.');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-[#adb5bd] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#f5f6f7] px-2.5 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <label htmlFor="leagues-search" className="whitespace-nowrap text-[12px] font-medium text-[#222]">
            Buscar liga:
          </label>
          <div className="relative min-w-[200px] max-w-sm flex-1">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#666]" />
            <input
              id="leagues-search"
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Nome, sigla ou ID..."
              className="h-7 w-full rounded-[2px] border border-[#adadad] bg-white pl-7 pr-7 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => setSearchInput('')}
                aria-label="Limpar busca de ligas"
                className="absolute right-1 top-1/2 -translate-y-1/2 rounded-[2px] p-0.5 text-[#666] hover:bg-[#e5f1fb]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <span className="text-[11px] text-[#495057]">
            <strong className="font-mono tabular-nums text-[#111]">{leagues.length}</strong> liga(s)
          </span>
        </div>

        <button
          type="button"
          onClick={() =>
            setForm({
              mode: 'create',
              leagueid: '',
              leaguename: '',
              leagueabbr: '',
              nationid: '',
              level: '1',
            })
          }
          className="inline-flex h-7 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1]"
        >
          <Plus className="h-3.5 w-3.5" />
          Nova liga
        </button>
      </div>

      {error && (
        <div className="border-b border-[#dc2626] bg-[#fef2f2] px-3 py-2 text-[12px] text-[#991b1b]">
          {error}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto bg-white">
        <table className="w-full border-collapse text-left text-[12px]">
          <thead className="sticky top-0 z-10 bg-[#eceff2]">
            <tr className="text-[11px] font-semibold text-[#222]">
              <th className="w-16 border-b border-r border-[#c8cdd3] px-2.5 py-1.5 text-right">ID</th>
              <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nome da Liga</th>
              <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Sigla</th>
              <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">País</th>
              <th className="w-16 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Div.</th>
              <th className="w-20 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">Clubes</th>
              <th className="w-36 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Ações</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: 10 }).map((_, idx) => (
                <tr key={idx} className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}>
                  <td colSpan={7} className="border-b border-[#e2e6ea] px-2.5 py-1.5">
                    <div className="h-3.5 rounded-[2px] bg-[#e9ecef]" />
                  </td>
                </tr>
              ))
            ) : leagues.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-6 py-12 text-center text-[12px] text-[#555]">
                  Nenhuma liga encontrada para esse filtro.
                </td>
              </tr>
            ) : (
              leagues.map((lg, idx) => (
                <tr
                  key={lg.leagueid}
                  onDoubleClick={() =>
                    setForm({
                      mode: 'edit',
                      leagueid: String(lg.leagueid),
                      leaguename: lg.leaguename,
                      leagueabbr: lg.leagueabbr,
                      nationid: lg.nationid ? String(lg.nationid) : '',
                      level: String(lg.level),
                    })
                  }
                  className={`h-7 cursor-default ${
                    idx % 2 === 1 ? 'bg-[#f7f9fb] hover:bg-[#e5f1fb]' : 'bg-white hover:bg-[#e5f1fb]'
                  }`}
                >
                  <td className="border-b border-r border-[#e2e6ea] px-2.5 py-0.5 text-right font-mono text-[11px] tabular-nums text-[#555]">
                    {lg.leagueid}
                  </td>
                  <td className="border-b border-r border-[#e2e6ea] px-2.5 py-0.5 font-medium text-[#111]">
                    {lg.leaguename}
                    {(lg.is_custom || lg.is_modified) && (
                      <span className="ml-1.5 text-[11px] font-normal text-[#b45309]">
                        · {lg.is_custom ? 'criada' : 'editada'}
                      </span>
                    )}
                  </td>
                  <td className="border-b border-r border-[#e2e6ea] px-2 py-0.5 text-center font-mono text-[11px] text-[#333]">
                    {lg.leagueabbr || '—'}
                  </td>
                  <td className="border-b border-r border-[#e2e6ea] px-2.5 py-0.5 text-[#333]">
                    {lg.nation_name}
                  </td>
                  <td className="border-b border-r border-[#e2e6ea] px-2 py-0.5 text-center font-mono text-[11px] text-[#333]">
                    {lg.level}ª
                  </td>
                  <td className="border-b border-r border-[#e2e6ea] px-2 py-0.5 text-right font-mono text-[12px] tabular-nums text-[#111]">
                    {lg.club_count}
                  </td>
                  <td className="whitespace-nowrap border-b border-[#e2e6ea] px-1 py-0.5 text-center">
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => onOpenLeagueClubs(lg.leagueid)}
                        title="Abrir clubes desta liga"
                        className="inline-flex items-center gap-1 rounded-[2px] border border-[#c5cbd3] bg-[#f5f6f7] px-1.5 py-0.5 text-[11px] text-[#1a1a1a] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                      >
                        <Shield className="h-3 w-3" />
                        Clubes
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setForm({
                            mode: 'edit',
                            leagueid: String(lg.leagueid),
                            leaguename: lg.leaguename,
                            leagueabbr: lg.leagueabbr,
                            nationid: lg.nationid ? String(lg.nationid) : '',
                            level: String(lg.level),
                          })
                        }
                        title="Editar liga"
                        aria-label={`Editar ${lg.leaguename}`}
                        className="rounded-[2px] p-1 text-[#333] hover:bg-[#b8d8f5]"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteTarget(lg)}
                        title="Remover liga"
                        aria-label={`Remover ${lg.leaguename}`}
                        className="rounded-[2px] p-1 text-[#555] hover:bg-[#fee2e2] hover:text-[#b91c1c]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Modal Criar / Editar Liga */}
      {form && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={form.mode === 'create' ? 'Nova liga' : 'Editar liga'}
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>{form.mode === 'create' ? 'Nova Liga' : `Editar Liga (ID ${form.leagueid})`}</span>
              <button
                type="button"
                onClick={() => setForm(null)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px]">
              <div>
                <label className="mb-1 block font-medium text-[#222]">Nome da liga</label>
                <input
                  type="text"
                  value={form.leaguename}
                  onChange={(e) => setForm({ ...form, leaguename: e.target.value })}
                  placeholder="Ex: Brasileirão Série A"
                  autoFocus
                  className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Sigla</label>
                  <input
                    type="text"
                    maxLength={10}
                    value={form.leagueabbr}
                    onChange={(e) => setForm({ ...form, leagueabbr: e.target.value.toUpperCase() })}
                    placeholder="BRA"
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono uppercase outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-[#222]">Divisão</label>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={form.level}
                    onChange={(e) => setForm({ ...form, level: e.target.value })}
                    className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                {form.mode === 'create' && (
                  <div>
                    <label className="mb-1 block font-medium text-[#222]" title="Deixe em branco para gerar automaticamente">
                      ID (opcional)
                    </label>
                    <input
                      type="number"
                      min={1}
                      value={form.leagueid}
                      onChange={(e) => setForm({ ...form, leagueid: e.target.value })}
                      placeholder="Auto"
                      className="h-7 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                    />
                  </div>
                )}
              </div>
              <div>
                <label className="mb-1 block font-medium text-[#222]">País / Região</label>
                <select
                  value={form.nationid}
                  onChange={(e) => setForm({ ...form, nationid: e.target.value })}
                  className="h-7 w-full border border-[#adadad] bg-white px-2 outline-none focus:border-[#0078d7]"
                >
                  <option value="">Internacional / Sem país específico</option>
                  {nations.map((n) => (
                    <option key={n.nationid} value={n.nationid}>
                      {n.nationname}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex justify-end gap-2 border-t border-[#d0d5db] pt-3">
                <button
                  type="button"
                  onClick={() => setForm(null)}
                  disabled={saving}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={saving}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {saving ? 'Salvando...' : 'Salvar (Ctrl+S)'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Confirmar exclusão de liga */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar remoção da liga"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Remover liga
            </div>
            <div className="p-4 text-[12px] leading-relaxed text-[#222]">
              Remover <strong>{deleteTarget.leaguename}</strong>? Os{' '}
              <strong>{deleteTarget.club_count}</strong> clube(s) desta liga continuarão salvos no
              projeto, apenas ficando como <em>Sem liga</em>.
              <div className="mt-4 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={deleting}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={confirmDelete}
                  disabled={deleting}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deleting ? 'Removendo...' : 'Remover'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
