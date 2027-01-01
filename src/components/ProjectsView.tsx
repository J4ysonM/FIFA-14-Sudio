import { useState, type FormEvent } from 'react';
import { FolderOpen, Plus } from 'lucide-react';
import { api, ApiError, type ProjectSummary } from '../services/api';

interface ProjectsViewProps {
  projects: ProjectSummary[];
  activeProjectId: string | null;
  onSelectProject: (id: string) => void;
  onCreated: (id: string, total: number) => void;
  onNotify: (kind: 'success' | 'error', message: string) => void;
}

export function ProjectsView({
  projects,
  activeProjectId,
  onSelectProject,
  onCreated,
  onNotify,
}: ProjectsViewProps) {
  const [nome, setNome] = useState('');
  const [fifaPath, setFifaPath] = useState('C:\\Games\\FIFA 14\\Game\\data\\db\\fifa_ng_db.db');
  const [metaPath, setMetaPath] = useState('C:\\Games\\FIFA 14\\Game\\data\\db\\fifa_ng_db-meta.xml');
  const [creating, setCreating] = useState(false);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!nome.trim()) {
      onNotify('error', 'Digite um nome para o novo projeto.');
      return;
    }
    setCreating(true);
    try {
      const created = await api.createProject({
        nome: nome.trim(),
        fifa_path: fifaPath.trim(),
        meta_path: metaPath.trim(),
      });
      setNome('');
      onCreated(created.id, created.total_jogadores);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao criar projeto.');
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2 text-[13px] font-semibold text-[#1a1f26]">
        Gerenciador de Projetos — FIFA 14 Studio
      </div>

      <div className="space-y-4 bg-white p-4">
        <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
            Projetos salvos
          </legend>

          {projects.length === 0 ? (
            <p className="py-4 text-center text-[12px] text-[#555]">
              Nenhum projeto criado ainda. Importe uma cópia segura do seu FIFA 14 abaixo.
            </p>
          ) : (
            <div className="mt-1 overflow-x-auto border border-[#adb5bd]">
              <table className="w-full border-collapse text-left text-[12px]">
                <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                  <tr>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nome</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">ID</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Banco original</th>
                    <th className="w-24 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Abrir</th>
                  </tr>
                </thead>
                <tbody>
                  {projects.map((p, idx) => {
                    const isActive = p.id === activeProjectId;
                    return (
                      <tr
                        key={p.id}
                        className={
                          isActive
                            ? 'bg-[#cce4f7]'
                            : idx % 2 === 1
                              ? 'bg-[#f7f9fb] hover:bg-[#e5f1fb]'
                              : 'bg-white hover:bg-[#e5f1fb]'
                        }
                      >
                        <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1.5 font-medium text-[#111]">
                          {p.nome}
                        </td>
                        <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1.5 font-mono text-[11px] text-[#444]">
                          {p.id}
                        </td>
                        <td className="max-w-[260px] truncate border-b border-r border-[#e2e6ea] px-2.5 py-1.5 font-mono text-[11px] text-[#555]">
                          {p.fifa_path || '-'}
                        </td>
                        <td className="border-b border-[#e2e6ea] px-2 py-1 text-center">
                          <button
                            type="button"
                            onClick={() => onSelectProject(p.id)}
                            className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                          >
                            <FolderOpen className="h-3 w-3" />
                            Abrir
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </fieldset>

        <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
            Criar novo projeto (cópia isolada)
          </legend>
          <form onSubmit={handleCreate} className="mt-1 space-y-3">
            <label className="block text-[11px] text-[#333]">
              Nome do projeto
              <input
                type="text"
                value={nome}
                onChange={(e) => setNome(e.target.value)}
                placeholder="ex: Brasileirão 2014 Atualizado"
                className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] text-[#111] outline-none focus:border-[#0078d7]"
              />
            </label>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <label className="block text-[11px] text-[#333]">
                Caminho do fifa_ng_db.db
                <input
                  type="text"
                  value={fifaPath}
                  onChange={(e) => setFifaPath(e.target.value)}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="block text-[11px] text-[#333]">
                Caminho do fifa_ng_db-meta.xml
                <input
                  type="text"
                  value={metaPath}
                  onChange={(e) => setMetaPath(e.target.value)}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                />
              </label>
            </div>

            <div className="flex items-center justify-between pt-1">
              <span className="text-[11px] text-[#555]">
                O arquivo original do jogo nunca é modificado durante a edição.
              </span>
              <button
                type="submit"
                disabled={creating}
                className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                {creating ? 'Importando jogadores...' : 'Criar projeto'}
              </button>
            </div>
          </form>
        </fieldset>
      </div>
    </div>
  );
}
