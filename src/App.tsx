/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Check,
  Copy,
  FileSpreadsheet,
  FolderOpen,
  HardDriveUpload,
  History,
  RefreshCw,
  Shield,
  ShieldCheck,
  Trophy,
  Undo2,
  UserPlus,
  Users,
} from 'lucide-react';
import { ClubsView } from './components/ClubsView';
import { CsvImportView } from './components/CsvImportView';
import { GeneratorView } from './components/GeneratorView';
import { HistoryView } from './components/HistoryView';
import { LeaguesView } from './components/LeaguesView';
import { PatchView } from './components/PatchView';
import { PlayersView } from './components/PlayersView';
import { ProjectsView } from './components/ProjectsView';
import { ValidationView } from './components/ValidationView';
import { api, ApiError, type ProjectSummary, type UndoEntry } from './services/api';

type Tab = 'players' | 'leagues' | 'clubs' | 'generator' | 'csv' | 'validation' | 'patch' | 'history' | 'projects';
type MenuId = 'arquivo' | 'ferramentas' | 'patch' | 'projeto' | 'ajuda' | null;

const LAST_PROJECT_STORAGE_KEY = 'fifa14_studio_last_project';

const TOOLBAR_ITEMS: Array<{
  id: Tab;
  label: string;
  title: string;
  icon: typeof Users;
  requiresProject: boolean;
}> = [
  { id: 'projects', label: 'Projetos', title: 'Abrir ou criar projeto (Ctrl+O)', icon: FolderOpen, requiresProject: false },
  { id: 'players', label: 'Jogadores', title: 'Grade editável de jogadores (Ctrl+2)', icon: Users, requiresProject: true },
  { id: 'leagues', label: 'Ligas', title: 'Editar, adicionar e remover ligas (Ctrl+3)', icon: Trophy, requiresProject: true },
  { id: 'clubs', label: 'Clubes', title: 'Clubes, logos e uniformes / kits (Ctrl+4)', icon: Shield, requiresProject: true },
  { id: 'generator', label: 'Gerar', title: 'Geração procedural de jogadores (Ctrl+5)', icon: UserPlus, requiresProject: true },
  { id: 'csv', label: 'CSV', title: 'Importação em massa via CSV (Ctrl+6)', icon: FileSpreadsheet, requiresProject: true },
  { id: 'validation', label: 'Validar', title: 'Validar integridade do banco (F5)', icon: ShieldCheck, requiresProject: true },
  { id: 'patch', label: 'Patch', title: 'Aplicar patch seguro no FIFA 14 / Backup (Ctrl+8)', icon: HardDriveUpload, requiresProject: true },
  { id: 'history', label: 'Histórico', title: 'Histórico de alterações e Desfazer (Ctrl+9)', icon: History, requiresProject: true },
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
    cmd: 'cd "C:\\Users\\DELL\\Downloads\\fifa-14-studio"; npm install --legacy-peer-deps; npm run dev',
  },
];

export default function App() {
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [apiVersion, setApiVersion] = useState<string>('0.1.0');
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('projects');
  const [openMenu, setOpenMenu] = useState<MenuId>(null);
  const [showAbout, setShowAbout] = useState(false);
  const [playersRefreshKey, setPlayersRefreshKey] = useState(0);
  const [validationRunKey, setValidationRunKey] = useState(0);
  const [selectedLeagueForClubs, setSelectedLeagueForClubs] = useState<number | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [undoCount, setUndoCount] = useState(0);
  const [nextUndo, setNextUndo] = useState<UndoEntry | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ kind: 'info' | 'success' | 'error'; text: string }>({
    kind: 'info',
    text: 'Pronto',
  });

  const menuBarRef = useRef<HTMLDivElement | null>(null);

  const refreshUndoState = useCallback(async (projectId: string | null) => {
    if (!projectId) {
      setUndoCount(0);
      setNextUndo(null);
      return;
    }
    try {
      const res = await api.getHistory(projectId, { limit: 1 });
      setUndoCount(res.undo_count);
      setNextUndo(res.next_undo);
    } catch {
      // silencioso
    }
  }, []);

  useEffect(() => {
    refreshUndoState(activeProjectId);
    try {
      if (activeProjectId) {
        window.localStorage.setItem(LAST_PROJECT_STORAGE_KEY, activeProjectId);
      }
    } catch {
      // localStorage indisponível
    }
  }, [activeProjectId, refreshUndoState]);

  const notify = useCallback(
    (kind: 'success' | 'error', message: string) => {
      setStatusMessage({ kind, text: message });
      if (kind === 'success' && activeProjectId) {
        refreshUndoState(activeProjectId);
      }
    },
    [activeProjectId, refreshUndoState],
  );

  const triggerUndo = useCallback(async () => {
    setOpenMenu(null);
    if (!activeProjectId || undoBusy) return;
    if (undoCount === 0) {
      setStatusMessage({ kind: 'info', text: 'Nenhuma alteração disponível para desfazer.' });
      return;
    }
    setUndoBusy(true);
    try {
      const res = await api.undoLast(activeProjectId);
      setUndoCount(res.undo_count);
      setNextUndo(res.next_undo);
      setPlayersRefreshKey((k) => k + 1);
      setStatusMessage({ kind: 'success', text: `Desfeito: ${res.summary}` });
    } catch (err) {
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : 'Erro ao desfazer última alteração.',
      });
    } finally {
      setUndoBusy(false);
    }
  }, [activeProjectId, undoBusy, undoCount]);

  const triggerValidation = useCallback(() => {
    setOpenMenu(null);
    if (!activeProjectId) {
      setStatusMessage({ kind: 'error', text: 'Abra um projeto antes de validar o banco (Ctrl+O).' });
      return;
    }
    setTab('validation');
    setValidationRunKey((k) => k + 1);
  }, [activeProjectId]);

  const triggerSave = useCallback(() => {
    setOpenMenu(null);
    const ev = new CustomEvent('fifa14:save', { cancelable: true });
    const unhandled = window.dispatchEvent(ev);
    if (unhandled) {
      setStatusMessage({
        kind: 'info',
        text: activeProjectId
          ? 'Nenhuma alteração pendente para salvar.'
          : 'Abra um projeto primeiro (Ctrl+O).',
      });
    }
  }, [activeProjectId]);

  // Atalhos globais clássicos de modding FIFA (Ctrl+O, Ctrl+S, F5, Ctrl+1..5, Esc)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (openMenu !== null) {
          setOpenMenu(null);
        } else if (showAbout) {
          setShowAbout(false);
        }
        return;
      }

      if (e.key === 'F5') {
        e.preventDefault();
        if (backendStatus === 'online') triggerValidation();
        return;
      }

      const mod = e.ctrlKey || e.metaKey;
      if (!mod) return;

      const key = e.key.toLowerCase();
      if (key === 'o') {
        e.preventDefault();
        if (backendStatus === 'online') {
          setOpenMenu(null);
          setTab('projects');
          setStatusMessage({ kind: 'info', text: 'Gerenciador de Projetos (Ctrl+O)' });
        }
        return;
      }

      if (key === 's') {
        e.preventDefault();
        if (backendStatus === 'online') triggerSave();
        return;
      }

      if (key === 'z' && !e.shiftKey) {
        const el = document.activeElement as HTMLElement | null;
        const isTyping =
          el &&
          (el.tagName === 'INPUT' ||
            el.tagName === 'TEXTAREA' ||
            el.tagName === 'SELECT' ||
            el.isContentEditable);
        if (!isTyping && backendStatus === 'online' && activeProjectId) {
          e.preventDefault();
          triggerUndo();
        }
        return;
      }

      if (backendStatus === 'online' && activeProjectId) {
        const quickTabs: Record<string, Tab> = {
          '1': 'projects',
          '2': 'players',
          '3': 'leagues',
          '4': 'clubs',
          '5': 'generator',
          '6': 'csv',
          '7': 'validation',
          '8': 'patch',
          '9': 'history',
        };
        if (quickTabs[key]) {
          e.preventDefault();
          setOpenMenu(null);
          setTab(quickTabs[key]);
        }
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [backendStatus, activeProjectId, openMenu, showAbout, triggerSave, triggerValidation, triggerUndo]);

  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      if (menuBarRef.current && !menuBarRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    };
    window.addEventListener('mousedown', handleOutsideClick);
    return () => window.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const bootstrap = useCallback(async () => {
    setBackendStatus('checking');
    try {
      const h = await api.health();
      setApiVersion(h.versao);
      const list = await api.listProjects();
      setProjects(list);
      setBackendStatus('online');
      let savedId: string | null = null;
      try {
        savedId = window.localStorage.getItem(LAST_PROJECT_STORAGE_KEY);
      } catch {
        savedId = null;
      }
      const nextProject =
        (savedId ? list.find((p) => p.id === savedId) : undefined) ?? (list.length > 0 ? list[0] : undefined);
      setActiveProjectId((prev) => {
        if (prev && list.some((p) => p.id === prev)) return prev;
        return nextProject ? nextProject.id : null;
      });
      if (nextProject) {
        setTab((prev) => (prev === 'projects' ? 'players' : prev));
        setStatusMessage({ kind: 'info', text: `Projeto carregado: ${nextProject.nome}` });
      } else {
        setTab('projects');
        setStatusMessage({ kind: 'info', text: 'Nenhum projeto aberto' });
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

  const navigate = (next: Tab) => {
    setOpenMenu(null);
    setTab(next);
  };

  const openFolderShortcut = async (
    target: 'projects' | 'backups' | 'exports' | 'documents_fifa',
  ) => {
    setOpenMenu(null);
    try {
      const res = await api.openFolder({
        target,
        project_id: target === 'backups' && activeProjectId ? activeProjectId : undefined,
      });
      if (res.opened) {
        setStatusMessage({ kind: 'success', text: `Pasta aberta no Explorador: ${res.path}` });
      } else {
        try {
          await navigator.clipboard.writeText(res.path);
          setStatusMessage({
            kind: 'success',
            text: `Abertura direta só no Windows. Caminho copiado: ${res.path}`,
          });
        } catch {
          setStatusMessage({
            kind: 'info',
            text: `${res.mensagem || 'Pasta:'} ${res.path}`,
          });
        }
      }
    } catch (err) {
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : 'Pasta ainda não encontrada neste computador.',
      });
    }
  };

  const renderMenuButton = (id: Exclude<MenuId, null>, label: string, children: React.ReactNode) => (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpenMenu((curr) => (curr === id ? null : id))}
        onMouseEnter={() => {
          if (openMenu !== null) setOpenMenu(id);
        }}
        className={`whitespace-nowrap px-2.5 py-1 text-[12px] text-[#1a1a1a] transition-colors ${
          openMenu === id ? 'bg-[#cce4f7] text-[#000000]' : 'hover:bg-[#e5f1fb]'
        }`}
      >
        {label}
      </button>
      {openMenu === id && (
        <div
          role="menu"
          className="absolute left-0 top-full z-50 min-w-[210px] border border-[#b8bec6] bg-[#f8f9fa] py-1 shadow-md"
        >
          {children}
        </div>
      )}
    </div>
  );

  const menuItemClass =
    'flex w-full items-center justify-between px-3 py-1.5 text-left text-[12px] text-[#1a1a1a] hover:bg-[#0078d7] hover:text-white disabled:cursor-not-allowed disabled:text-[#8f96a0] disabled:hover:bg-transparent';

  if (backendStatus === 'checking') {
    return (
      <div className="flex h-screen flex-col bg-[#d5e3f2]">
        <div className="flex h-7 items-center border-b border-[#c5c5c5] bg-[#f5f6f7] px-2 text-[12px] text-[#333]">
          FIFA 14 Studio
        </div>
        <div className="flex flex-1 items-center justify-center text-[13px] text-[#2b3a4a]">
          Carregando banco local...
        </div>
      </div>
    );
  }

  if (backendStatus === 'offline') {
    return (
      <div className="flex h-screen flex-col bg-[#dce6f2] text-[#1a1f26]">
        <div className="flex h-7 items-center border-b border-[#b9c2cc] bg-[#f5f6f7] px-3 text-[12px] text-[#1a1a1a]">
          FIFA 14 Studio — Servidor desconectado
        </div>

        <main className="flex flex-1 items-center justify-center p-6">
          <div className="w-full max-w-2xl border border-[#9aa5b1] bg-[#f5f6f7] shadow-sm">
            <div className="border-b border-[#cfd5dc] bg-[#e9edf2] px-4 py-2.5 text-[13px] font-semibold text-[#1a1f26]">
              Não foi possível conectar ao servidor local (localhost:8000)
            </div>
            <div className="space-y-4 bg-white p-5">
              <p className="text-[13px] text-[#3b4450]">
                No aplicativo <strong>.exe</strong> isso inicia automaticamente. Se você estiver
                abrindo pelo navegador, ligue as duas janelas abaixo:
              </p>

              {LOCAL_START_STEPS.map((step) => (
                <div key={step.id}>
                  <p className="mb-1 text-[12px] font-medium text-[#333]">{step.label}</p>
                  <div className="flex items-start gap-2 border border-[#b9c2cc] bg-[#f8f9fa] p-2.5">
                    <code className="flex-1 break-all font-mono text-[11px] leading-relaxed text-[#1a1f26]">
                      {step.cmd}
                    </code>
                    <button
                      type="button"
                      onClick={() => copyCommand(step.id, step.cmd)}
                      className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap border border-[#adadad] bg-[#e1e1e1] px-2.5 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                    >
                      {copiedId === step.id ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-[#15803d]" />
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

              <div className="flex justify-end border-t border-[#e1e5ea] pt-3">
                <button
                  type="button"
                  onClick={bootstrap}
                  className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 py-1.5 text-[12px] font-medium text-white hover:bg-[#0063b1]"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Tentar novamente
                </button>
              </div>
            </div>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#dce6f2] text-[#1a1f26]">
      {/* Barra de menus clássica Windows (estilo Creation Master 14) */}
      <div
        ref={menuBarRef}
        className="flex h-7 shrink-0 items-center border-b border-[#d0d5db] bg-[#f7f7f7] px-1 select-none"
      >
        {renderMenuButton(
          'arquivo',
          'Arquivo',
          <>
            <button type="button" onClick={() => navigate('projects')} className={menuItemClass}>
              <span>Abrir / Novo Projeto...</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+O</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerSave}
              className={menuItemClass}
            >
              <span>Salvar alterações</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+S</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('csv')}
              className={menuItemClass}
            >
              <span>Importar CSV...</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+6</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId || undoCount === 0 || undoBusy}
              onClick={triggerUndo}
              className={menuItemClass}
            >
              <span>Desfazer última ação</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+Z</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('history')}
              className={menuItemClass}
            >
              <span>Histórico de alterações</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+9</span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              onClick={() => {
                setOpenMenu(null);
                bootstrap();
              }}
              className={menuItemClass}
            >
              Recarregar lista de projetos
            </button>
          </>,
        )}

        {renderMenuButton(
          'ferramentas',
          'Ferramentas',
          <>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('players')}
              className={menuItemClass}
            >
              <span>Editor de Jogadores</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+2</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('leagues')}
              className={menuItemClass}
            >
              <span>Editor de Ligas</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+3</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('clubs')}
              className={menuItemClass}
            >
              <span>Clubes, Kits &amp; Logos</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+4</span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('generator')}
              className={menuItemClass}
            >
              <span>Gerador Procedural...</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+5</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('csv')}
              className={menuItemClass}
            >
              <span>Importador em Massa (CSV)</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+6</span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerValidation}
              className={menuItemClass}
            >
              <span>Validar Integridade do Banco</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">F5</span>
            </button>
          </>,
        )}

        {renderMenuButton(
          'patch',
          'Patch',
          <>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('patch')}
              className={menuItemClass}
            >
              <span>Aplicar / Exportar Patch...</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+8</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerValidation}
              className={menuItemClass}
            >
              <span>Validar antes de exportar</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">F5</span>
            </button>
          </>,
        )}

        {renderMenuButton(
          'projeto',
          'Projeto',
          <>
            {projects.length === 0 ? (
              <div className="px-3 py-1.5 text-[12px] text-[#7a828c]">Nenhum projeto salvo</div>
            ) : (
              projects.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => {
                    setActiveProjectId(p.id);
                    setTab('players');
                    setOpenMenu(null);
                    setStatusMessage({ kind: 'info', text: `Projeto aberto: ${p.nome}` });
                  }}
                  className={menuItemClass}
                >
                  <span className="truncate">{p.nome}</span>
                  {p.id === activeProjectId && <Check className="ml-2 h-3.5 w-3.5 shrink-0" />}
                </button>
              ))
            )}
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              onClick={() => openFolderShortcut('projects')}
              className={menuItemClass}
            >
              Abrir pasta de Projetos
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('backups')}
              className={menuItemClass}
            >
              Abrir pasta de Backups
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('exports')}
              className={menuItemClass}
            >
              Abrir pasta de Exportados
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('documents_fifa')}
              className={menuItemClass}
            >
              Abrir Documentos / FIFA 14
            </button>
          </>,
        )}

        {renderMenuButton(
          'ajuda',
          'Ajuda',
          <button
            type="button"
            onClick={() => {
              setOpenMenu(null);
              setShowAbout(true);
            }}
            className={menuItemClass}
          >
            Sobre o FIFA 14 Studio...
          </button>,
        )}
      </div>

      {/* Barra de ícones horizontal clássica (estilo Creation Master 14) */}
      <div className="flex shrink-0 items-center justify-between gap-4 border-b border-[#adb5bd] bg-[#f0f0f0] px-2 py-1.5 select-none">
        <div className="flex items-center gap-0.5 overflow-x-auto">
          {TOOLBAR_ITEMS.map(({ id, label, title, icon: Icon, requiresProject }, idx) => {
            const disabled = requiresProject && !activeProjectId;
            const active = tab === id;
            return (
              <div key={id} className="flex items-center">
                {idx === 1 && <div className="mx-1.5 h-10 w-px bg-[#c8cdd3]" aria-hidden="true" />}
                <button
                  type="button"
                  disabled={disabled}
                  title={title}
                  onClick={() => setTab(id)}
                  className={`flex min-w-[68px] flex-col items-center justify-center gap-1 rounded-[2px] border px-2.5 py-1.5 text-[11px] transition-colors whitespace-nowrap shrink-0 ${
                    active
                      ? 'border-[#0078d7] bg-[#dcebfa] font-semibold text-[#003c74]'
                      : disabled
                        ? 'cursor-not-allowed border-transparent text-[#98a0aa]'
                        : 'border-transparent text-[#24292f] hover:border-[#b4cce2] hover:bg-[#e8f2fc]'
                  }`}
                >
                  <Icon
                    className={`h-6 w-6 stroke-[1.6] ${
                      disabled
                        ? 'text-[#aeb5be]'
                        : active
                          ? 'text-[#005a9e]'
                          : 'text-[#3c4856]'
                    }`}
                    aria-hidden="true"
                  />
                  <span>{label}</span>
                </button>
              </div>
            );
          })}
          <div className="mx-1.5 h-10 w-px bg-[#c8cdd3]" aria-hidden="true" />
          <button
            type="button"
            disabled={!activeProjectId || undoCount === 0 || undoBusy}
            title={
              nextUndo
                ? `Desfazer: ${nextUndo.summary} (Ctrl+Z)`
                : 'Nenhuma alteração disponível para desfazer (Ctrl+Z)'
            }
            onClick={triggerUndo}
            className={`relative flex min-w-[68px] shrink-0 flex-col items-center justify-center gap-1 whitespace-nowrap rounded-[2px] border px-2.5 py-1.5 text-[11px] transition-colors ${
              !activeProjectId || undoCount === 0 || undoBusy
                ? 'cursor-not-allowed border-transparent text-[#98a0aa]'
                : 'border-transparent text-[#24292f] hover:border-[#b4cce2] hover:bg-[#e8f2fc]'
            }`}
          >
            <Undo2
              className={`h-6 w-6 stroke-[1.6] ${
                !activeProjectId || undoCount === 0 || undoBusy
                  ? 'text-[#aeb5be]'
                  : 'text-[#005a9e]'
              }`}
              aria-hidden="true"
            />
            <span>Desfazer{undoCount > 0 ? ` (${undoCount})` : ''}</span>
          </button>
        </div>

        {/* Seletor discreto do projeto ativo */}
        <div className="hidden items-center gap-2 pr-1 sm:flex">
          <label htmlFor="active-project-select" className="whitespace-nowrap text-[12px] text-[#495057]">
            Projeto:
          </label>
          <select
            id="active-project-select"
            value={activeProjectId ?? ''}
            onChange={(e) => {
              const id = e.target.value || null;
              setActiveProjectId(id);
              const found = projects.find((p) => p.id === id);
              if (found) {
                setStatusMessage({ kind: 'info', text: `Projeto aberto: ${found.nome}` });
                if (tab === 'projects') setTab('players');
              }
            }}
            className="h-7 min-w-[180px] rounded-[2px] border border-[#adadad] bg-white px-2 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
          >
            {projects.length === 0 ? (
              <option value="">(Nenhum projeto)</option>
            ) : (
              projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nome}
                </option>
              ))
            )}
          </select>
        </div>
      </div>

      {/* Área principal de trabalho */}
      <main
        className={`flex min-h-0 flex-1 flex-col overflow-auto ${
          activeProjectId && (tab === 'players' || tab === 'leagues' || tab === 'clubs' || tab === 'history')
            ? 'bg-[#f0f2f5] p-2'
            : 'bg-[#8ec5f0]/55 p-4'
        }`}
      >
        {tab === 'projects' || !activeProjectId ? (
          <ProjectsView
            projects={projects}
            activeProjectId={activeProjectId}
            onSelectProject={(id) => {
              setActiveProjectId(id);
              const found = projects.find((p) => p.id === id);
              setTab('players');
              if (found) setStatusMessage({ kind: 'info', text: `Projeto aberto: ${found.nome}` });
            }}
            onCreated={async (id, total) => {
              const list = await api.listProjects();
              setProjects(list);
              setActiveProjectId(id);
              setTab('players');
              notify('success', `Projeto criado com ${total.toLocaleString('pt-BR')} jogadores.`);
            }}
            onDeleted={async (id, nome) => {
              const list = await api.listProjects();
              setProjects(list);
              if (activeProjectId === id) {
                const nextId = list.length > 0 ? list[0].id : null;
                setActiveProjectId(nextId);
                try {
                  if (nextId) {
                    window.localStorage.setItem(LAST_PROJECT_STORAGE_KEY, nextId);
                  } else {
                    window.localStorage.removeItem(LAST_PROJECT_STORAGE_KEY);
                  }
                } catch {
                  // ignorar
                }
                setTab('projects');
              }
              notify('success', `Projeto "${nome}" excluído com segurança (FIFA 14 original intacto).`);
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
        ) : tab === 'leagues' ? (
          <LeaguesView
            key={`${activeProjectId}-${playersRefreshKey}`}
            projectId={activeProjectId}
            onNotify={notify}
            onOpenLeagueClubs={(leagueId) => {
              setSelectedLeagueForClubs(leagueId);
              setTab('clubs');
            }}
          />
        ) : tab === 'clubs' ? (
          <ClubsView
            key={`${activeProjectId}-${playersRefreshKey}`}
            projectId={activeProjectId}
            initialLeagueId={selectedLeagueForClubs}
            onNotify={notify}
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
        ) : tab === 'patch' ? (
          <PatchView
            key={`${activeProjectId}-${playersRefreshKey}`}
            projectId={activeProjectId}
            onNotify={notify}
            onApplied={() => setPlayersRefreshKey((k) => k + 1)}
          />
        ) : tab === 'history' ? (
          <HistoryView
            key={`${activeProjectId}-${playersRefreshKey}`}
            projectId={activeProjectId}
            onNotify={notify}
            onUndone={(_summary, count, next) => {
              setUndoCount(count);
              setNextUndo(next);
              setPlayersRefreshKey((k) => k + 1);
            }}
          />
        ) : (
          <ValidationView
            projectId={activeProjectId}
            autoRunKey={validationRunKey}
            onNotify={notify}
          />
        )}
      </main>

      {/* Barra de status inferior clássica (estilo Creation Master 14) */}
      <footer className="flex h-6 shrink-0 items-center justify-between border-t border-[#adb5bd] bg-[#f0f0f0] px-3 text-[11px] text-[#333] select-none">
        <span
          className={`truncate ${
            statusMessage.kind === 'error'
              ? 'font-semibold text-[#b91c1c]'
              : statusMessage.kind === 'success'
                ? 'font-medium text-[#166534]'
                : 'text-[#333]'
          }`}
        >
          {statusMessage.text}
        </span>
        <span className="ml-4 shrink-0 whitespace-nowrap text-[#555]">
          {activeProject ? `${activeProject.nome} · Banco isolado` : 'Vazio'}
        </span>
      </footer>

      {/* Janela Sobre */}
      {showAbout && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Sobre o FIFA 14 Studio"
        >
          <div className="w-full max-w-sm border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>Sobre o FIFA 14 Studio</span>
              <button
                type="button"
                onClick={() => setShowAbout(false)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="space-y-3 p-4 text-[12px] text-[#222]">
              <div className="flex items-center gap-3">
                <img
                  src="/app-logo.png"
                  alt="Logo FIFA 14 Studio"
                  className="h-14 w-14 shrink-0 object-contain"
                />
                <div>
                  <p className="text-[14px] font-semibold">FIFA 14 Studio v{apiVersion}</p>
                  <p className="text-[11px] text-[#555]">Editor para FIFA 14 (PC)</p>
                </div>
              </div>
              <p className="text-[#495057]">
                Editor desktop para FIFA 14 (PC) com projetos SQLite isolados, edição de jogadores,
                ligas, clubes, uniformes, logos, validação de integridade, importação CSV e geração
                procedural.
              </p>
              <div className="flex justify-end pt-3">
                <button
                  type="button"
                  onClick={() => setShowAbout(false)}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] text-white hover:bg-[#0063b1]"
                >
                  OK
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
