/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useEffect, useState } from 'react';
import {
  Check,
  Copy,
  FileSpreadsheet,
  FolderOpen,
  RefreshCw,
  ShieldCheck,
  UserPlus,
  Users,
} from 'lucide-react';
import { CsvImportView } from './components/CsvImportView';
import { GeneratorView } from './components/GeneratorView';
import { PlayersView } from './components/PlayersView';
import { ProjectsView } from './components/ProjectsView';
import { ValidationView } from './components/ValidationView';
import { api, type ProjectSummary } from './services/api';

type Tab = 'players' | 'generator' | 'csv' | 'validation' | 'projects';

const NAV_ITEMS: Array<{ id: Tab; label: string; icon: typeof Users; requiresProject: boolean }> = [
  { id: 'players', label: 'Jogadores', icon: Users, requiresProject: true },
  { id: 'generator', label: 'Gerar Jogadores', icon: UserPlus, requiresProject: true },
  { id: 'csv', label: 'Importar CSV', icon: FileSpreadsheet, requiresProject: true },
  { id: 'validation', label: 'Validação', icon: ShieldCheck, requiresProject: true },
  { id: 'projects', label: 'Projetos', icon: FolderOpen, requiresProject: false },
];

const LOCAL_START_STEPS = [
  {
    id: 'server',
    label: '1. Janela 1 do PowerShell (liga o servidor)',
    cmd: 'cd "C:\\Users\\DELL\\Downloads\\fifa-14-studio"; py -m pip install -r backend\\requirements.txt; py -m uvicorn backend.app.main:app --port 8000',
  },
  {
    id: 'ui',
    label: '2. Janela 2 do PowerShell (abre a tela visual)',
    cmd: 'cd "C:\\Users\\DELL\\Downloads\\fifa-14-studio"; npm install; npm run dev',
  },
];

export default function App() {
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('players');
  const [playersRefreshKey, setPlayersRefreshKey] = useState(0);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: 'success' | 'error'; message: string } | null>(null);

  const notify = useCallback((kind: 'success' | 'error', message: string) => {
    setToast({ kind, message });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 4200);
    return () => window.clearTimeout(t);
  }, [toast]);

  const bootstrap = useCallback(async () => {
    setBackendStatus('checking');
    try {
      await api.health();
      const list = await api.listProjects();
      setProjects(list);
      setBackendStatus('online');
      setActiveProjectId((prev) => {
        if (prev && list.some((p) => p.id === prev)) return prev;
        return list.length > 0 ? list[0].id : null;
      });
      if (list.length === 0) {
        setTab('projects');
      }
    } catch {
      setBackendStatus('offline');
    }
  }, []);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null;

  const copyCommand = async (id: string, cmd: string) => {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1800);
    } catch {
      notify('error', 'Não foi possível copiar automaticamente.');
    }
  };

  const tabTitle: Record<Tab, string> = {
    players: 'Jogadores',
    generator: 'Gerar Jogadores',
    csv: 'Importar CSV',
    validation: 'Validação',
    projects: 'Projetos',
  };

  if (backendStatus === 'checking') {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#0f1115] px-6 text-[#e6e8ec]">
        <div className="text-center">
          <h1 className="text-2xl font-bold tracking-tight text-white">FIFA 14 Studio</h1>
          <p className="mt-2 text-sm text-[#929bad]">Conectando ao servidor local...</p>
        </div>
      </main>
    );
  }

  if (backendStatus === 'offline') {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#0f1115] px-6 py-12 text-[#e6e8ec]">
        <div className="w-full max-w-2xl">
          <header className="mb-8">
            <h1 className="text-3xl font-bold tracking-tight text-white">FIFA 14 Studio</h1>
            <p className="mt-2 text-sm leading-relaxed text-[#9ea6b8]">
              A interface visual está pronta, mas ainda não conseguiu falar com o servidor local
              onde ficam o seu FIFA 14 e o seu projeto salvo (<span className="font-mono">localhost:8000</span>).
            </p>
          </header>

          <section className="space-y-5 rounded-xl border border-[#232836] bg-[#151820] p-6">
            <h2 className="text-base font-semibold text-white">
              Como abrir no seu computador (sem precisar programar)
            </h2>

            <div className="space-y-4">
              {LOCAL_START_STEPS.map((step) => (
                <div key={step.id}>
                  <p className="mb-1.5 text-xs font-medium text-[#9ea6b8]">{step.label}</p>
                  <div className="flex items-start gap-2 rounded-lg border border-[#2a3040] bg-[#0f1115] p-3">
                    <code className="flex-1 break-all font-mono text-xs leading-relaxed text-[#e6e8ec]">
                      {step.cmd}
                    </code>
                    <button
                      type="button"
                      onClick={() => copyCommand(step.id, step.cmd)}
                      className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-[#2a3040] px-2.5 py-1.5 text-xs font-medium text-[#c5cbd6] transition-colors hover:bg-[#1e2330] hover:text-white"
                    >
                      {copiedId === step.id ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-[#16a34a]" />
                          Copiado
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" />
                          Copiar
                        </>
                      )}
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#232836] pt-4">
              <p className="text-xs text-[#929bad]">
                Depois de ligar os dois passos, abra <span className="font-mono text-white">http://localhost:5173</span> (ou a URL mostrada no terminal).
              </p>
              <button
                type="button"
                onClick={bootstrap}
                className="inline-flex items-center gap-2 whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d]"
              >
                <RefreshCw className="h-4 w-4" />
                Tentar conectar novamente
              </button>
            </div>
          </section>
        </div>
      </main>
    );
  }

  return (
    <div className="flex min-h-screen bg-[#0f1115] text-[#e6e8ec]">
      {/* Sidebar fixa desktop */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-[#1f2430] bg-[#12151c] md:flex">
        <div className="flex h-16 items-center border-b border-[#1f2430] px-6">
          <span className="whitespace-nowrap text-lg font-bold tracking-tight text-white">
            FIFA 14 Studio
          </span>
        </div>

        <div className="px-4 pt-5">
          <label className="block text-xs font-medium text-[#7e879b]">
            Projeto ativo
            <select
              value={activeProjectId ?? ''}
              onChange={(e) => {
                const id = e.target.value || null;
                setActiveProjectId(id);
                if (id && tab === 'projects') setTab('players');
              }}
              className="mt-1.5 w-full rounded-lg border border-[#252b3b] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
            >
              {projects.length === 0 ? (
                <option value="">Nenhum projeto</option>
              ) : (
                projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.nome}
                  </option>
                ))
              )}
            </select>
          </label>
        </div>

        <nav className="mt-5 flex-1 space-y-1 px-3" aria-label="Navegação principal">
          {NAV_ITEMS.map(({ id, label, icon: Icon, requiresProject }) => {
            const disabled = requiresProject && !activeProjectId;
            const active = tab === id;
            return (
              <button
                key={id}
                type="button"
                disabled={disabled}
                onClick={() => setTab(id)}
                className={`flex w-full items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  active
                    ? 'bg-[#1b2230] text-white'
                    : disabled
                      ? 'cursor-not-allowed text-[#50586a]'
                      : 'text-[#9ea6b8] hover:bg-[#181d27] hover:text-white'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-[#1f2430] px-6 py-4 text-xs text-[#7e879b]">
          Edição segura em projeto isolado
        </div>
      </aside>

      {/* Área principal */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar (breadcrumb + 1 ação principal) */}
        <header className="flex h-16 items-center justify-between gap-6 border-b border-[#1f2430] bg-[#12151c] px-6">
          <div className="flex min-w-0 items-center gap-2 text-sm">
            <span className="hidden text-[#7e879b] sm:inline whitespace-nowrap">
              {activeProject ? activeProject.nome : 'Projetos'}
            </span>
            <span className="hidden text-[#50586a] sm:inline" aria-hidden="true">
              /
            </span>
            <h1 className="truncate font-semibold text-white">{tabTitle[tab]}</h1>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => setTab(activeProjectId ? 'validation' : 'projects')}
              className="whitespace-nowrap shrink-0 rounded-lg border border-[#2a3040] px-3.5 py-1.5 text-xs font-medium text-[#e6e8ec] transition-colors hover:bg-[#1e2330] hover:text-white"
            >
              {activeProjectId ? 'Validar projeto' : 'Abrir projeto'}
            </button>
          </div>
        </header>

        {/* Navegação compacta mobile */}
        <nav
          className="flex gap-1 overflow-x-auto border-b border-[#1f2430] bg-[#12151c] px-4 py-2 md:hidden"
          aria-label="Navegação móvel"
        >
          {NAV_ITEMS.map(({ id, label, requiresProject }) => {
            const disabled = requiresProject && !activeProjectId;
            return (
              <button
                key={id}
                type="button"
                disabled={disabled}
                onClick={() => setTab(id)}
                className={`whitespace-nowrap shrink-0 rounded-md px-3 py-1.5 text-xs font-medium ${
                  tab === id
                    ? 'bg-[#1b2230] text-white'
                    : disabled
                      ? 'text-[#50586a]'
                      : 'text-[#9ea6b8]'
                }`}
              >
                {label}
              </button>
            );
          })}
        </nav>

        {/* Conteúdo */}
        <main className="mx-auto w-full max-w-[1360px] flex-1 px-6 py-7">
          {tab === 'projects' || !activeProjectId ? (
            <ProjectsView
              projects={projects}
              activeProjectId={activeProjectId}
              onSelectProject={(id) => {
                setActiveProjectId(id);
                setTab('players');
              }}
              onCreated={async (id, total) => {
                const list = await api.listProjects();
                setProjects(list);
                setActiveProjectId(id);
                setTab('players');
                notify('success', `Projeto criado com ${total.toLocaleString('pt-BR')} jogadores.`);
              }}
              onNotify={notify}
            />
          ) : tab === 'players' ? (
            <PlayersView
              key={`${activeProjectId}-${playersRefreshKey}`}
              projectId={activeProjectId}
              onNotify={notify}
              onOpenGenerator={() => setTab('generator')}
            />
          ) : tab === 'generator' ? (
            <GeneratorView
              projectId={activeProjectId}
              onNotify={notify}
              onCommitted={() => {
                setPlayersRefreshKey((k) => k + 1);
                setTab('players');
              }}
            />
          ) : tab === 'csv' ? (
            <CsvImportView
              projectId={activeProjectId}
              onNotify={notify}
              onImported={() => setPlayersRefreshKey((k) => k + 1)}
            />
          ) : (
            <ValidationView projectId={activeProjectId} onNotify={notify} />
          )}
        </main>
      </div>

      {/* Feedback discreto */}
      {toast && (
        <div
          role="status"
          className={`fixed bottom-5 right-5 z-50 max-w-sm rounded-lg border px-4 py-3 text-sm shadow-xl ${
            toast.kind === 'success'
              ? 'border-emerald-800/80 bg-[#122018] text-emerald-100'
              : 'border-red-900/80 bg-[#241315] text-red-100'
          }`}
        >
          {toast.message}
        </div>
      )}
    </div>
  );
}
