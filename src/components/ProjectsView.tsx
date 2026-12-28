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
    <div className="space-y-8">
      <section>
        <h2 className="text-xl font-semibold text-white">Seus Projetos</h2>
        <p className="mt-1 text-sm text-[#929bad]">
          Cada projeto é uma cópia isolada do banco do FIFA 14. O seu jogo original nunca é alterado
          enquanto você edita aqui.
        </p>

        {projects.length === 0 ? (
          <div className="mt-5 rounded-xl border border-[#232836] bg-[#151820] px-6 py-10 text-center">
            <p className="text-sm font-medium text-white">Nenhum projeto criado ainda</p>
            <p className="mt-1 text-xs text-[#929bad]">
              Use o formulário abaixo para importar uma cópia segura do seu FIFA 14.
            </p>
          </div>
        ) : (
          <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
            {projects.map((p) => {
              const isActive = p.id === activeProjectId;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onSelectProject(p.id)}
                  className={`flex flex-col items-start rounded-xl border p-5 text-left transition-colors ${
                    isActive
                      ? 'border-[#16a34a] bg-[#16201a]'
                      : 'border-[#232836] bg-[#151820] hover:border-[#343c52]'
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-3">
                    <span className="truncate text-base font-semibold text-white">{p.nome}</span>
                    <FolderOpen className="h-4 w-4 shrink-0 text-[#929bad]" />
                  </div>
                  <p className="mt-1.5 text-xs text-[#929bad]">
                    ID <span className="font-mono">{p.id}</span>
                    {p.criado_em ? ` · ${p.criado_em}` : ''}
                  </p>
                  {p.fifa_path && (
                    <p className="mt-2 w-full truncate font-mono text-xs text-[#6f788c]">
                      {p.fifa_path}
                    </p>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </section>

      <section className="border-t border-[#1e2330] pt-7">
        <h3 className="text-base font-semibold text-white">Criar novo projeto</h3>
        <form
          onSubmit={handleCreate}
          className="mt-4 space-y-4 rounded-xl border border-[#232836] bg-[#151820] p-6"
        >
          <label className="block text-xs text-[#929bad]">
            Nome do projeto
            <input
              type="text"
              value={nome}
              onChange={(e) => setNome(e.target.value)}
              placeholder="ex: Brasileirão 2014 Atualizado"
              className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white placeholder-[#687084] outline-none focus:border-[#16a34a]"
            />
          </label>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <label className="block text-xs text-[#929bad]">
              Caminho do fifa_ng_db.db
              <input
                type="text"
                value={fifaPath}
                onChange={(e) => setFifaPath(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-xs text-white outline-none focus:border-[#16a34a]"
              />
            </label>
            <label className="block text-xs text-[#929bad]">
              Caminho do fifa_ng_db-meta.xml
              <input
                type="text"
                value={metaPath}
                onChange={(e) => setMetaPath(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-xs text-white outline-none focus:border-[#16a34a]"
              />
            </label>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center gap-2 whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d] disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              {creating ? 'Importando jogadores...' : 'Criar projeto'}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
