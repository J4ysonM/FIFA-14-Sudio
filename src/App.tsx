/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Check,
  ChevronRight,
  Copy,
  FolderOpen,
  FolderX,
  Globe,
  LogOut,
  Moon,
  Plus,
  RefreshCw,
  Save,
  Search,
  Sun,
  Trash2,
} from 'lucide-react';
import { LOCALE_OPTIONS, useI18n, type TranslationKey } from './lib/i18n';
import { useHasUnsavedChanges } from './lib/unsavedChanges';
import { ClubsView } from './components/ClubsView';
import { CompdataView } from './components/CompdataView';
import { CsvImportView } from './components/CsvImportView';
import { GeneratorView } from './components/GeneratorView';
import { HistoryView } from './components/HistoryView';
import { LanguageView } from './components/LanguageView';
import { LeaguesView } from './components/LeaguesView';
import { MenuTabIcon } from './components/MenuIcons';
import { PatchView } from './components/PatchView';
import { PlayersView } from './components/PlayersView';
import { ProjectsView } from './components/ProjectsView';
import { ValidationView } from './components/ValidationView';
import { WorldView } from './components/WorldView';
import {
  api,
  ApiError,
  type DetectedFifaInstall,
  type ProjectSummary,
  type UndoEntry,
} from './services/api';

type Tab = 'players' | 'leagues' | 'clubs' | 'world' | 'compdata' | 'lang' | 'generator' | 'csv' | 'validation' | 'patch' | 'history' | 'projects';
type MenuId = 'arquivo' | 'ferramentas' | 'patch' | 'projeto' | 'exibir' | 'ajuda' | null;
type ThemeMode = 'light' | 'dark';

interface RecentItem {
  id: string;
  nome: string;
  sourcePath: string;
  openedAt: string;
}

interface OpenFifaDialogState {
  mode: 'install_picker' | 'select_all' | 'select_lan';
  message?: string;
  installs: DetectedFifaInstall[];
  fifaPath: string;
  metaPath: string;
  lanDbPath: string;
  projectName: string;
  forceReimport: boolean;
}

const LAST_PROJECT_STORAGE_KEY = 'fifa14_studio_last_project';
const RECENTS_STORAGE_KEY = 'fifa14_studio_recents_v1';
const THEME_STORAGE_KEY = 'fifa14_studio_theme_v1';

function readInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'dark' || saved === 'light') {
      document.documentElement.classList.toggle('dark', saved === 'dark');
      return saved;
    }
  } catch {
    // localStorage indisponível
  }
  return 'light';
}

const TOOLBAR_ITEMS: Array<{
  id: Tab;
  labelKey: TranslationKey;
  titleKey: TranslationKey;
  requiresProject: boolean;
}> = [
  { id: 'projects', labelKey: 'tab.projects', titleKey: 'tab.projectsTitle', requiresProject: false },
  { id: 'players', labelKey: 'tab.players', titleKey: 'tab.playersTitle', requiresProject: true },
  { id: 'leagues', labelKey: 'tab.leagues', titleKey: 'tab.leaguesTitle', requiresProject: true },
  { id: 'clubs', labelKey: 'tab.clubs', titleKey: 'tab.clubsTitle', requiresProject: true },
  { id: 'world', labelKey: 'tab.world', titleKey: 'tab.worldTitle', requiresProject: true },
  { id: 'compdata', labelKey: 'tab.compdata', titleKey: 'tab.compdataTitle', requiresProject: true },
  { id: 'lang', labelKey: 'tab.lang', titleKey: 'tab.langTitle', requiresProject: true },
  { id: 'generator', labelKey: 'tab.generator', titleKey: 'tab.generatorTitle', requiresProject: true },
  { id: 'csv', labelKey: 'tab.csv', titleKey: 'tab.csvTitle', requiresProject: true },
  { id: 'validation', labelKey: 'tab.validation', titleKey: 'tab.validationTitle', requiresProject: true },
  { id: 'patch', labelKey: 'tab.patch', titleKey: 'tab.patchTitle', requiresProject: true },
  { id: 'history', labelKey: 'tab.history', titleKey: 'tab.historyTitle', requiresProject: true },
];

const LOCAL_START_STEPS: Array<{
  id: string;
  labelKey: TranslationKey;
  cmd: string;
}> = [
  {
    id: 'server',
    labelKey: 'app.offlineStep1',
    cmd: 'cd "C:\\Users\\DELL\\Downloads\\fifa-14-studio"; py -m pip install -r backend\\requirements.txt; py -m uvicorn backend.app.main:app --port 8000',
  },
  {
    id: 'ui',
    labelKey: 'app.offlineStep2',
    cmd: 'cd "C:\\Users\\DELL\\Downloads\\fifa-14-studio"; npm install --legacy-peer-deps; npm run dev',
  },
];

export default function App() {
  const { locale, setLocale, t } = useI18n();
  const [theme, setTheme] = useState<ThemeMode>(readInitialTheme);
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [apiVersion, setApiVersion] = useState<string>('0.1.0');
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('projects');
  const [openMenu, setOpenMenu] = useState<MenuId>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // localStorage indisponível
    }
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);
  const [showRecentsSubmenu, setShowRecentsSubmenu] = useState(false);
  const [showAbout, setShowAbout] = useState(false);
  const [openingFifa14, setOpeningFifa14] = useState(false);
  const [openDialog, setOpenDialog] = useState<OpenFifaDialogState | null>(null);
  const [dialogBrowsing, setDialogBrowsing] = useState<'folder' | 'db' | 'xml' | 'lan' | null>(null);
  const [recents, setRecents] = useState<RecentItem[]>(() => {
    try {
      const raw = window.localStorage.getItem(RECENTS_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });
  const [playersRefreshKey, setPlayersRefreshKey] = useState(0);
  const [validationRunKey, setValidationRunKey] = useState(0);
  const [selectedLeagueForClubs, setSelectedLeagueForClubs] = useState<number | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [undoCount, setUndoCount] = useState(0);
  const [nextUndo, setNextUndo] = useState<UndoEntry | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const [deleteConfirmProject, setDeleteConfirmProject] = useState<ProjectSummary | null>(null);
  const [deletingProject, setDeletingProject] = useState(false);
  const [showExitConfirm, setShowExitConfirm] = useState(false);
  const [exitingApp, setExitingApp] = useState(false);
  const [newProjectTrigger, setNewProjectTrigger] = useState(0);
  const [statusMessage, setStatusMessage] = useState<{ kind: 'info' | 'success' | 'error'; text: string }>(
    () => ({
      kind: 'info',
      text: t('status.ready'),
    }),
  );

  const hasUnsavedChanges = useHasUnsavedChanges();
  const shouldConfirmExit = Boolean(activeProjectId) || hasUnsavedChanges;
  const bypassBeforeUnloadRef = useRef(false);
  const menuBarRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (openMenu !== 'arquivo') {
      setShowRecentsSubmenu(false);
    }
  }, [openMenu]);

  const recordRecent = useCallback((entry: { id: string; nome: string; sourcePath?: string | null }) => {
    setRecents((prev) => {
      const nextItem: RecentItem = {
        id: entry.id,
        nome: entry.nome,
        sourcePath: entry.sourcePath || '',
        openedAt: new Date().toISOString(),
      };
      const filtered = prev.filter((item) => item.id !== entry.id);
      const updated = [nextItem, ...filtered].slice(0, 8);
      try {
        window.localStorage.setItem(RECENTS_STORAGE_KEY, JSON.stringify(updated));
      } catch {
        // localStorage indisponível
      }
      return updated;
    });
  }, []);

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
      setStatusMessage({ kind: 'info', text: t('status.noUndo') });
      return;
    }
    setUndoBusy(true);
    try {
      const res = await api.undoLast(activeProjectId);
      setUndoCount(res.undo_count);
      setNextUndo(res.next_undo);
      setPlayersRefreshKey((k) => k + 1);
      setStatusMessage({ kind: 'success', text: t('status.undone', { summary: res.summary }) });
    } catch (err) {
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : t('status.undoError'),
      });
    } finally {
      setUndoBusy(false);
    }
  }, [activeProjectId, undoBusy, undoCount, t]);

  const triggerValidation = useCallback(() => {
    setOpenMenu(null);
    if (!activeProjectId) {
      setStatusMessage({ kind: 'error', text: t('status.openBeforeValidate') });
      return;
    }
    setTab('validation');
    setValidationRunKey((k) => k + 1);
  }, [activeProjectId, t]);

  const triggerSave = useCallback(() => {
    setOpenMenu(null);
    const ev = new CustomEvent('fifa14:save', { cancelable: true });
    const unhandled = window.dispatchEvent(ev);
    if (unhandled) {
      setStatusMessage({
        kind: 'info',
        text: activeProjectId ? t('status.savedHint') : t('status.openFirstHint'),
      });
    }
  }, [activeProjectId, t]);

  const finishOpenProject = useCallback(
    async (
      id: string,
      nome: string,
      opts?: { total?: number; reused?: boolean; sourcePath?: string | null; customMessage?: string },
    ) => {
      const list = await api.listProjects();
      setProjects(list);
      setActiveProjectId(id);
      setPlayersRefreshKey((k) => k + 1);
      recordRecent({ id, nome, sourcePath: opts?.sourcePath });
      setTab((prev) => (prev === 'projects' ? 'players' : prev));
      const formattedTotal = (opts?.total ?? 0).toLocaleString(locale);
      const msg =
        opts?.customMessage ||
        t(opts?.reused ? 'status.fifaOpened' : 'status.fifaLoaded', {
          name: nome,
          count: formattedTotal,
        });
      setStatusMessage({ kind: 'success', text: msg });
    },
    [recordRecent, locale, t],
  );

  const openFifa14WithPayload = useCallback(
    async (payload?: {
      install_dir?: string;
      fifa_path?: string;
      meta_path?: string;
      lan_db_path?: string;
      project_name?: string;
      force_reimport?: boolean;
    }) => {
      setOpenMenu(null);
      setOpeningFifa14(true);
      setStatusMessage({ kind: 'info', text: t('status.readingFifa') });
      try {
        const res = await api.openFifa14(payload ?? {});
        if (res.status === 'opened' && res.id) {
          setOpenDialog(null);
          await finishOpenProject(res.id, res.nome || 'FIFA 14', {
            total: res.total_jogadores,
            reused: res.reused,
            sourcePath: res.fifa_path,
          });
          return;
        }
        if (res.status === 'multiple' && res.installs) {
          setOpenDialog({
            mode: 'install_picker',
            message: res.mensagem,
            installs: res.installs,
            fifaPath: res.installs[0]?.fifa_path ?? '',
            metaPath: res.installs[0]?.meta_path ?? '',
            lanDbPath: '',
            projectName: 'FIFA 14',
            forceReimport: Boolean(payload?.force_reimport),
          });
          setStatusMessage({ kind: 'info', text: res.mensagem || t('status.chooseInstall') });
          return;
        }
        setOpenDialog({
          mode: 'select_all',
          message: res.mensagem,
          installs: res.installs ?? [],
          fifaPath: res.fifa_path || '',
          metaPath: '',
          lanDbPath: payload?.lan_db_path || '',
          projectName: 'FIFA 14',
          forceReimport: Boolean(payload?.force_reimport),
        });
        setStatusMessage({ kind: 'info', text: res.mensagem || t('status.provideFolderOrFiles') });
      } catch (err) {
        setStatusMessage({
          kind: 'error',
          text: err instanceof ApiError ? err.message : t('status.openFifaError'),
        });
      } finally {
        setOpeningFifa14(false);
      }
    },
    [finishOpenProject, t],
  );

  const handleOpenSelectLanDb = useCallback(async () => {
    setOpenMenu(null);
    setOpeningFifa14(true);
    try {
      const browse = await api.browseFile({ kind: 'lan' });
      if (!browse.unsupported && !browse.cancelled && browse.path) {
        setOpeningFifa14(false);
        await openFifa14WithPayload({
          lan_db_path: browse.path,
          fifa_path: browse.fifa_path ?? undefined,
          meta_path: browse.meta_path ?? undefined,
        });
        return;
      }
      if (browse.cancelled && !browse.unsupported) {
        setOpeningFifa14(false);
        return;
      }
      const detected = await api.detectFifa14();
      const first = detected.installs[0];
      setOpenDialog({
        mode: 'select_lan',
        message: browse.mensagem || t('status.selectLanPrompt'),
        installs: detected.installs,
        fifaPath: first?.fifa_path ?? '',
        metaPath: first?.meta_path ?? '',
        lanDbPath: first?.lan_dbs?.[0]?.path ?? '',
        projectName: '',
        forceReimport: false,
      });
    } catch (err) {
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : t('status.selectLanError'),
      });
    } finally {
      setOpeningFifa14(false);
    }
  }, [openFifa14WithPayload, t]);

  const handleOpenSelectAll = useCallback(async () => {
    setOpenMenu(null);
    try {
      const detected = await api.detectFifa14();
      const first = detected.installs[0];
      setOpenDialog({
        mode: 'select_all',
        installs: detected.installs,
        fifaPath: first?.fifa_path ?? '',
        metaPath: first?.meta_path ?? '',
        lanDbPath: first?.lan_dbs?.[0]?.path ?? '',
        projectName: first ? 'FIFA 14' : '',
        forceReimport: false,
      });
    } catch {
      setOpenDialog({
        mode: 'select_all',
        installs: [],
        fifaPath: '',
        metaPath: '',
        lanDbPath: '',
        projectName: 'FIFA 14',
        forceReimport: false,
      });
    }
  }, []);

  const handleCloseProject = useCallback(() => {
    setOpenMenu(null);
    setActiveProjectId(null);
    setSelectedLeagueForClubs(null);
    try {
      window.localStorage.removeItem(LAST_PROJECT_STORAGE_KEY);
    } catch {
      // ignorar
    }
    setTab('projects');
    setStatusMessage({ kind: 'info', text: t('status.closed') });
  }, [t]);

  const performExitNow = useCallback(async () => {
    setExitingApp(true);
    bypassBeforeUnloadRef.current = true;
    try {
      const res = await api.exitApp();
      setStatusMessage({
        kind: res.exited ? 'success' : 'info',
        text: res.mensagem || t('status.exiting'),
      });
      if (!res.exited) {
        setShowExitConfirm(false);
        try {
          window.close();
        } catch {
          // navegadores podem bloquear window.close()
        }
      }
    } catch (err) {
      bypassBeforeUnloadRef.current = false;
      setShowExitConfirm(false);
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : t('status.exitError'),
      });
    } finally {
      setExitingApp(false);
    }
  }, [t]);

  const handleExitApp = useCallback(async () => {
    setOpenMenu(null);
    if (shouldConfirmExit) {
      setShowExitConfirm(true);
      return;
    }
    await performExitNow();
  }, [shouldConfirmExit, performExitNow]);

  const handleSaveAndExit = useCallback(async () => {
    setExitingApp(true);
    const ev = new CustomEvent('fifa14:save', { cancelable: true });
    window.dispatchEvent(ev);
    window.setTimeout(() => {
      void performExitNow();
    }, 550);
  }, [performExitNow]);

  const handleStartNewProject = useCallback(() => {
    setOpenMenu(null);
    setTab('projects');
    setNewProjectTrigger((k) => k + 1);
    setStatusMessage({
      kind: 'info',
      text: t('status.newProjectHint'),
    });
  }, [t]);

  const handleConfirmDeleteProject = useCallback(async () => {
    if (!deleteConfirmProject) return;
    const removed = deleteConfirmProject;
    setDeletingProject(true);
    try {
      await api.deleteProject(removed.id);
      const list = await api.listProjects();
      setProjects(list);
      setRecents((prev) => {
        const updated = prev.filter((item) => item.id !== removed.id);
        try {
          window.localStorage.setItem(RECENTS_STORAGE_KEY, JSON.stringify(updated));
        } catch {
          // ignorar
        }
        return updated;
      });
      if (activeProjectId === removed.id) {
        setActiveProjectId(null);
        setSelectedLeagueForClubs(null);
        try {
          window.localStorage.removeItem(LAST_PROJECT_STORAGE_KEY);
        } catch {
          // ignorar
        }
        setTab('projects');
        setNewProjectTrigger((k) => k + 1);
      }
      setDeleteConfirmProject(null);
      notify('success', t('status.projectDeleted', { name: removed.nome }));
    } catch (err) {
      notify('error', err instanceof ApiError ? err.message : t('status.projectDeleteError'));
    } finally {
      setDeletingProject(false);
    }
  }, [activeProjectId, deleteConfirmProject, notify, t]);

  // Atalhos globais clássicos de modding FIFA (Ctrl+O, Ctrl+S, F5, Ctrl+1..5, Esc)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (openMenu !== null) {
          setOpenMenu(null);
        } else if (showExitConfirm && !exitingApp) {
          setShowExitConfirm(false);
        } else if (deleteConfirmProject && !deletingProject) {
          setDeleteConfirmProject(null);
        } else if (openDialog) {
          setOpenDialog(null);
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
          setStatusMessage({ kind: 'info', text: t('status.projectManagerKey') });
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
  }, [
    backendStatus,
    activeProjectId,
    openMenu,
    deleteConfirmProject,
    deletingProject,
    showExitConfirm,
    exitingApp,
    openDialog,
    showAbout,
    triggerSave,
    triggerValidation,
    triggerUndo,
    t,
  ]);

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
      const nextProject = savedId ? list.find((p) => p.id === savedId) : undefined;
      setActiveProjectId((prev) => {
        if (prev && list.some((p) => p.id === prev)) return prev;
        return nextProject ? nextProject.id : null;
      });
      if (nextProject) {
        setTab((prev) => (prev === 'projects' ? 'players' : prev));
        setStatusMessage({ kind: 'info', text: t('status.restored', { name: nextProject.nome }) });
      } else {
        setTab('projects');
        setStatusMessage({
          kind: 'info',
          text: list.length > 0 ? t('status.noneOpenChoose') : t('status.noneOpen'),
        });
      }
    } catch {
      setBackendStatus('offline');
    }
  }, [t]);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null;

  useEffect(() => {
    if (backendStatus !== 'online') return;
    void api
      .setCloseGuard({
        should_confirm: shouldConfirmExit,
        has_unsaved: hasUnsavedChanges,
        project_name: activeProject?.nome ?? '',
        locale,
      })
      .catch(() => {});
  }, [backendStatus, shouldConfirmExit, hasUnsavedChanges, activeProject?.nome, locale]);

  useEffect(() => {
    const onCloseRequested = () => {
      setOpenMenu(null);
      setShowExitConfirm(true);
    };
    window.addEventListener('fifa14:close-requested', onCloseRequested);
    return () => window.removeEventListener('fifa14:close-requested', onCloseRequested);
  }, []);

  useEffect(() => {
    if (!shouldConfirmExit) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (bypassBeforeUnloadRef.current) return;
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [shouldConfirmExit]);

  const copyCommand = async (id: string, cmd: string) => {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1800);
    } catch {
      notify('error', t('status.copyFailed'));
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
        setStatusMessage({ kind: 'success', text: t('status.folderOpened', { path: res.path }) });
      } else {
        try {
          await navigator.clipboard.writeText(res.path);
          setStatusMessage({
            kind: 'success',
            text: t('status.folderWindowsOnly', { path: res.path }),
          });
        } catch {
          setStatusMessage({
            kind: 'info',
            text: `${res.mensagem || ''} ${res.path}`.trim(),
          });
        }
      }
    } catch (err) {
      setStatusMessage({
        kind: 'error',
        text: err instanceof ApiError ? err.message : t('status.folderNotFound'),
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
          className="menu-fade absolute left-0 top-full z-50 min-w-[210px] border border-[#b8bec6] bg-[#f8f9fa] py-1 shadow-md"
        >
          {children}
        </div>
      )}
    </div>
  );

  const menuItemClass =
    'flex w-full items-center justify-between px-3 py-1.5 text-left text-[12px] text-[#1a1a1a] hover:bg-[#0078d7] hover:text-white disabled:cursor-not-allowed disabled:text-[#8f96a0] disabled:hover:bg-transparent';

  const topBarControls = (
    <div className="ml-auto flex items-center gap-1.5">
      <div
        role="group"
        aria-label={t('topbar.languageTitle')}
        className="inline-flex h-5 items-center overflow-hidden rounded-[2px] border border-[#c5cbd3] bg-[#e9edf2]"
      >
        {LOCALE_OPTIONS.map((opt, idx) => {
          const active = locale === opt.id;
          return (
            <button
              key={opt.id}
              type="button"
              onClick={() => {
                setLocale(opt.id);
                setOpenMenu(null);
              }}
              title={opt.label}
              aria-pressed={active}
              className={`h-full px-1.5 text-[10px] font-semibold transition-colors ${
                idx > 0 ? 'border-l border-[#c5cbd3]' : ''
              } ${
                active
                  ? 'bg-[#0078d7] text-white'
                  : 'text-[#333] hover:bg-[#e5f1fb] hover:text-[#003c74]'
              }`}
            >
              {opt.short}
            </button>
          );
        })}
      </div>

      <button
        type="button"
        onClick={toggleTheme}
        title={theme === 'dark' ? t('theme.toLight') : t('theme.toDark')}
        aria-label={theme === 'dark' ? t('theme.toLight') : t('theme.toDark')}
        className="inline-flex h-5 items-center gap-1.5 rounded-[2px] border border-[#c5cbd3] bg-[#e9edf2] px-2 text-[11px] font-medium text-[#1a1a1a] transition-colors hover:border-[#0078d7] hover:bg-[#e5f1fb]"
      >
        {theme === 'dark' ? (
          <>
            <Sun className="h-3 w-3 text-[#f59e0b]" />
            <span>{t('theme.lightShort')}</span>
          </>
        ) : (
          <>
            <Moon className="h-3 w-3 text-[#005a9e]" />
            <span>{t('theme.darkShort')}</span>
          </>
        )}
      </button>
    </div>
  );

  if (backendStatus === 'checking') {
    return (
      <div className="flex h-screen flex-col bg-[#d5e3f2]">
        <div className="flex h-7 items-center border-b border-[#c5c5c5] bg-[#f5f6f7] px-2 text-[12px] text-[#333]">
          <span>{t('app.name')}</span>
          {topBarControls}
        </div>
        <div className="flex flex-1 items-center justify-center text-[13px] text-[#2b3a4a]">
          {t('app.checking')}
        </div>
      </div>
    );
  }

  if (backendStatus === 'offline') {
    return (
      <div className="flex h-screen flex-col bg-[#dce6f2] text-[#1a1f26]">
        <div className="flex h-7 items-center border-b border-[#b9c2cc] bg-[#f5f6f7] px-3 text-[12px] text-[#1a1a1a]">
          <span>{t('app.offlineTitle')}</span>
          {topBarControls}
        </div>

        <main className="flex flex-1 items-center justify-center p-6">
          <div className="w-full max-w-2xl border border-[#9aa5b1] bg-[#f5f6f7] shadow-sm">
            <div className="border-b border-[#cfd5dc] bg-[#e9edf2] px-4 py-2.5 text-[13px] font-semibold text-[#1a1f26]">
              {t('app.offlineHeader')}
            </div>
            <div className="space-y-4 bg-white p-5">
              <p className="text-[13px] text-[#3b4450]">{t('app.offlineDesc')}</p>

              {LOCAL_START_STEPS.map((step) => (
                <div key={step.id}>
                  <p className="mb-1 text-[12px] font-medium text-[#333]">{t(step.labelKey)}</p>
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
                          {t('app.copied')}
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" />
                          {t('app.copy')}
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
                  {t('app.retry')}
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
          t('menu.file'),
          <>
            <button
              type="button"
              disabled={openingFifa14}
              onClick={() => openFifa14WithPayload()}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <FolderOpen className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.openFifa')}
              </span>
            </button>
            <button
              type="button"
              disabled={openingFifa14}
              onClick={handleOpenSelectLanDb}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.openLan')}</span>
            </button>
            <button
              type="button"
              disabled={openingFifa14}
              onClick={handleOpenSelectAll}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.openAll')}</span>
            </button>
            <div
              className="relative"
              onMouseEnter={() => setShowRecentsSubmenu(true)}
              onMouseLeave={() => setShowRecentsSubmenu(false)}
            >
              <button
                type="button"
                onClick={() => setShowRecentsSubmenu((v) => !v)}
                className={menuItemClass}
              >
                <span className="pl-5">{t('menu.file.recents')}</span>
                <ChevronRight className="ml-4 h-3.5 w-3.5 opacity-75" />
              </button>
              {showRecentsSubmenu && (
                <div
                  role="menu"
                  className="menu-fade absolute left-full top-0 z-50 min-w-[240px] max-w-[320px] border border-[#b8bec6] bg-[#f8f9fa] py-1 shadow-md"
                >
                  {(() => {
                    const validRecents = recents.filter((r) => projects.some((p) => p.id === r.id));
                    const fallbackList =
                      validRecents.length > 0
                        ? validRecents
                        : projects.slice(0, 6).map((p) => ({
                            id: p.id,
                            nome: p.nome,
                            sourcePath: p.source_db_path || p.fifa_path || '',
                            openedAt: p.criado_em || '',
                          }));
                    if (fallbackList.length === 0) {
                      return (
                        <div className="px-3 py-1.5 text-[12px] text-[#7a828c]">
                          {t('menu.file.noRecents')}
                        </div>
                      );
                    }
                    return fallbackList.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setOpenMenu(null);
                          const match = projects.find((p) => p.id === item.id);
                          setActiveProjectId(item.id);
                          setTab('players');
                          recordRecent({
                            id: item.id,
                            nome: match?.nome || item.nome,
                            sourcePath: match?.source_db_path || match?.fifa_path || item.sourcePath,
                          });
                          setStatusMessage({
                            kind: 'info',
                            text: t('status.opened', { name: match?.nome || item.nome }),
                          });
                        }}
                        className={menuItemClass}
                      >
                        <div className="min-w-0 flex-1 text-left">
                          <div className="truncate font-medium">{item.nome}</div>
                          {item.sourcePath && (
                            <div className="truncate font-mono text-[10px] opacity-70">
                              {item.sourcePath}
                            </div>
                          )}
                        </div>
                        {item.id === activeProjectId && <Check className="ml-2 h-3.5 w-3.5 shrink-0" />}
                      </button>
                    ));
                  })()}
                </div>
              )}
            </div>

            <div className="my-1 border-t border-[#d8dde3]" />

            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerSave}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Save className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.save')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+S</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('patch')}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.applyPatch')}</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+8</span>
            </button>

            <div className="my-1 border-t border-[#d8dde3]" />

            <button
              type="button"
              onClick={handleStartNewProject}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Plus className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.newProject')}
              </span>
            </button>
            <button
              type="button"
              onClick={() => navigate('projects')}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.projectManager')}</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+O</span>
            </button>
            <button
              type="button"
              disabled={!activeProject}
              onClick={() => {
                if (!activeProject) return;
                setOpenMenu(null);
                setDeleteConfirmProject(activeProject);
              }}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Trash2 className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.deleteCurrent')}
              </span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('csv')}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.importCsv')}</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+6</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId || undoCount === 0 || undoBusy}
              onClick={triggerUndo}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.undo')}</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+Z</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('history')}
              className={menuItemClass}
            >
              <span className="pl-5">{t('menu.file.history')}</span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+9</span>
            </button>

            <div className="my-1 border-t border-[#d8dde3]" />

            <button
              type="button"
              disabled={!activeProjectId}
              onClick={handleCloseProject}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <FolderX className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.close')}
              </span>
            </button>
            <button
              type="button"
              onClick={handleExitApp}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <LogOut className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.exit')}
              </span>
            </button>
          </>,
        )}

        {renderMenuButton(
          'ferramentas',
          t('menu.tools'),
          <>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('players')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="players" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.players')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+2</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('leagues')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="leagues" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.leagues')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+3</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('clubs')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="clubs" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.clubs')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+4</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('world')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="world" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.world')}
              </span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('compdata')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="compdata" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.compdata')}
              </span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('lang')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="lang" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.lang')}
              </span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('generator')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="generator" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.generator')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+5</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('csv')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="csv" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.csv')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+6</span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerValidation}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="validation" size="menu" disabled={!activeProjectId} />
                {t('menu.tools.validate')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">F5</span>
            </button>
          </>,
        )}

        {renderMenuButton(
          'patch',
          t('menu.patch'),
          <>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={() => navigate('patch')}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="patch" size="menu" disabled={!activeProjectId} />
                {t('menu.patch.apply')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">Ctrl+8</span>
            </button>
            <button
              type="button"
              disabled={!activeProjectId}
              onClick={triggerValidation}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <MenuTabIcon id="validation" size="menu" disabled={!activeProjectId} />
                {t('menu.patch.validate')}
              </span>
              <span className="ml-6 font-mono text-[11px] opacity-70">F5</span>
            </button>
          </>,
        )}

        {renderMenuButton(
          'projeto',
          t('menu.project'),
          <>
            <button
              type="button"
              onClick={handleStartNewProject}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Plus className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.newProject')}
              </span>
            </button>
            <button
              type="button"
              disabled={!activeProject}
              onClick={() => {
                if (!activeProject) return;
                setOpenMenu(null);
                setDeleteConfirmProject(activeProject);
              }}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Trash2 className="h-3.5 w-3.5 opacity-80" />
                {t('menu.file.deleteCurrent')}
              </span>
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            {projects.length === 0 ? (
              <div className="px-3 py-1.5 text-[12px] text-[#7a828c]">
                {t('menu.project.noneSaved')}
              </div>
            ) : (
              projects.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => {
                    setActiveProjectId(p.id);
                    setTab('players');
                    setOpenMenu(null);
                    setStatusMessage({ kind: 'info', text: t('status.opened', { name: p.nome }) });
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
              {t('menu.project.openProjectsFolder')}
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('backups')}
              className={menuItemClass}
            >
              {t('menu.project.openBackupsFolder')}
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('exports')}
              className={menuItemClass}
            >
              {t('menu.project.openExportsFolder')}
            </button>
            <button
              type="button"
              onClick={() => openFolderShortcut('documents_fifa')}
              className={menuItemClass}
            >
              {t('menu.project.openDocsFifa')}
            </button>
          </>,
        )}

        {renderMenuButton(
          'exibir',
          t('menu.view'),
          <>
            <button
              type="button"
              onClick={() => {
                setTheme('light');
                setOpenMenu(null);
              }}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Sun className="h-3.5 w-3.5 opacity-85" />
                {t('theme.lightMenu')}
              </span>
              {theme === 'light' && <Check className="ml-4 h-3.5 w-3.5 shrink-0" />}
            </button>
            <button
              type="button"
              onClick={() => {
                setTheme('dark');
                setOpenMenu(null);
              }}
              className={menuItemClass}
            >
              <span className="inline-flex items-center gap-2">
                <Moon className="h-3.5 w-3.5 opacity-85" />
                {t('theme.darkMenu')}
              </span>
              {theme === 'dark' && <Check className="ml-4 h-3.5 w-3.5 shrink-0" />}
            </button>
            <div className="my-1 border-t border-[#d8dde3]" />
            <div className="px-3 py-1 text-[10px] font-semibold uppercase tracking-wide text-[#6b7280]">
              {t('menu.languageSubheader')}
            </div>
            {LOCALE_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => {
                  setLocale(opt.id);
                  setOpenMenu(null);
                }}
                className={menuItemClass}
              >
                <span className="inline-flex items-center gap-2">
                  <Globe className="h-3.5 w-3.5 opacity-80" />
                  {opt.label}
                </span>
                {locale === opt.id && <Check className="ml-4 h-3.5 w-3.5 shrink-0" />}
              </button>
            ))}
          </>,
        )}

        {renderMenuButton(
          'ajuda',
          t('menu.help'),
          <button
            type="button"
            onClick={() => {
              setOpenMenu(null);
              setShowAbout(true);
            }}
            className={menuItemClass}
          >
            {t('menu.help.about')}
          </button>,
        )}

        {topBarControls}
      </div>

      {/* Barra de ícones horizontal clássica (estilo Creation Master 14) */}
      <div className="flex shrink-0 items-center justify-between gap-4 border-b border-[#adb5bd] bg-[#f0f0f0] px-2 py-1.5 select-none">
        <div className="flex items-center gap-0.5 overflow-x-auto">
          {TOOLBAR_ITEMS.map(({ id, labelKey, titleKey, requiresProject }, idx) => {
            const disabled = requiresProject && !activeProjectId;
            const active = tab === id;
            return (
              <div key={id} className="flex items-center">
                {idx === 1 && <div className="mx-1.5 h-10 w-px bg-[#c8cdd3]" aria-hidden="true" />}
                <button
                  type="button"
                  disabled={disabled}
                  title={t(titleKey)}
                  onClick={() => setTab(id)}
                  className={`flex min-w-[68px] flex-col items-center justify-center gap-1 rounded-[2px] border px-2.5 py-1.5 text-[11px] transition-all duration-150 ease-out whitespace-nowrap shrink-0 ${
                    active
                      ? 'border-[#0078d7] bg-[#dcebfa] font-semibold text-[#003c74] shadow-[inset_0_-2px_0_#0078d7]'
                      : disabled
                        ? 'cursor-not-allowed border-transparent text-[#98a0aa]'
                        : 'border-transparent text-[#24292f] hover:border-[#b4cce2] hover:bg-[#e8f2fc]'
                  }`}
                >
                  <MenuTabIcon id={id} size="toolbar" disabled={disabled} />
                  <span>{t(labelKey)}</span>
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
                ? t('tab.undoTitle', { summary: nextUndo.summary })
                : t('tab.undoEmptyTitle')
            }
            onClick={triggerUndo}
            className={`relative flex min-w-[68px] shrink-0 flex-col items-center justify-center gap-1 whitespace-nowrap rounded-[2px] border px-2.5 py-1.5 text-[11px] transition-colors ${
              !activeProjectId || undoCount === 0 || undoBusy
                ? 'cursor-not-allowed border-transparent text-[#98a0aa]'
                : 'border-transparent text-[#24292f] hover:border-[#b4cce2] hover:bg-[#e8f2fc]'
            }`}
          >
            <MenuTabIcon
              id="undo"
              size="toolbar"
              disabled={!activeProjectId || undoCount === 0 || undoBusy}
            />
            <span>
              {t('tab.undo')}
              {undoCount > 0 ? ` (${undoCount})` : ''}
            </span>
          </button>
        </div>

        {/* Seletor discreto do projeto ativo + ações rápidas */}
        <div className="hidden items-center gap-1.5 pr-1 sm:flex">
          <label htmlFor="active-project-select" className="whitespace-nowrap text-[12px] text-[#495057]">
            {t('topbar.projectLabel')}
          </label>
          <select
            id="active-project-select"
            value={activeProjectId ?? ''}
            onChange={(e) => {
              const id = e.target.value || null;
              setActiveProjectId(id);
              const found = projects.find((p) => p.id === id);
              if (found) {
                setStatusMessage({ kind: 'info', text: t('status.opened', { name: found.nome }) });
                if (tab === 'projects') setTab('players');
              }
            }}
            className="h-7 min-w-[160px] rounded-[2px] border border-[#adadad] bg-white px-2 text-[12px] text-[#1a1a1a] outline-none focus:border-[#0078d7]"
          >
            {projects.length === 0 ? (
              <option value="">{t('topbar.noProjectOption')}</option>
            ) : (
              projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nome}
                </option>
              ))
            )}
          </select>
          <button
            type="button"
            onClick={handleStartNewProject}
            title={t('topbar.newTitle')}
            className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-[2px] border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] font-medium text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
          >
            <Plus className="h-3.5 w-3.5 text-[#005a9e]" />
            {t('topbar.new')}
          </button>
          <button
            type="button"
            disabled={!activeProject}
            onClick={() => activeProject && setDeleteConfirmProject(activeProject)}
            title={
              activeProject
                ? t('topbar.deleteTitle', { name: activeProject.nome })
                : t('topbar.deleteEmptyTitle')
            }
            className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-[2px] border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] font-medium text-[#991b1b] hover:border-[#dc2626] hover:bg-[#fef2f2] disabled:cursor-not-allowed disabled:text-[#98a0aa] disabled:hover:border-[#adadad] disabled:hover:bg-[#e1e1e1]"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {t('topbar.delete')}
          </button>
        </div>
      </div>

      {/* Área principal de trabalho */}
      <main
        className={`flex min-h-0 flex-1 flex-col overflow-auto transition-[background-color,padding] duration-200 ease-out ${
          activeProjectId && (tab === 'players' || tab === 'leagues' || tab === 'clubs' || tab === 'history')
            ? 'bg-[#f0f2f5] p-2'
            : 'bg-[#8ec5f0]/55 p-4'
        }`}
      >
        <div
          key={`${activeProjectId ? tab : 'projects'}-${activeProjectId ?? 'none'}`}
          className="view-fade flex min-h-0 flex-1 flex-col"
        >
        {tab === 'projects' || !activeProjectId ? (
          <ProjectsView
            projects={projects}
            activeProjectId={activeProjectId}
            focusNewKey={newProjectTrigger}
            openingFifa14={openingFifa14}
            onQuickOpenFifa14={() => openFifa14WithPayload()}
            onOpenSelectLanDb={handleOpenSelectLanDb}
            onOpenSelectAll={handleOpenSelectAll}
            onRequestDelete={(p) => setDeleteConfirmProject(p)}
            onSelectProject={(id) => {
              setActiveProjectId(id);
              const found = projects.find((p) => p.id === id);
              if (found) {
                recordRecent({
                  id: found.id,
                  nome: found.nome,
                  sourcePath: found.source_db_path || found.fifa_path,
                });
                setStatusMessage({ kind: 'info', text: t('status.opened', { name: found.nome }) });
              }
              setTab('players');
            }}
            onCreated={async (id, total) => {
              const list = await api.listProjects();
              setProjects(list);
              setActiveProjectId(id);
              const found = list.find((p) => p.id === id);
              if (found) {
                recordRecent({
                  id: found.id,
                  nome: found.nome,
                  sourcePath: found.source_db_path || found.fifa_path,
                });
              }
              setTab('players');
              notify('success', t('status.projectCreated', { count: total.toLocaleString(locale) }));
            }}
            onDeleted={async (id, nome) => {
              const list = await api.listProjects();
              setProjects(list);
              setRecents((prev) => {
                const updated = prev.filter((item) => item.id !== id);
                try {
                  window.localStorage.setItem(RECENTS_STORAGE_KEY, JSON.stringify(updated));
                } catch {
                  // ignorar
                }
                return updated;
              });
              if (activeProjectId === id) {
                setActiveProjectId(null);
                setSelectedLeagueForClubs(null);
                try {
                  window.localStorage.removeItem(LAST_PROJECT_STORAGE_KEY);
                } catch {
                  // ignorar
                }
                setTab('projects');
              }
              notify('success', t('status.projectDeleted', { name: nome }));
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
        ) : tab === 'world' ? (
          <WorldView
            projectId={activeProjectId}
            onNotify={notify}
            onChanged={() => setPlayersRefreshKey((k) => k + 1)}
          />
        ) : tab === 'compdata' ? (
          <CompdataView
            projectId={activeProjectId}
            onNotify={notify}
            onChanged={() => setPlayersRefreshKey((k) => k + 1)}
          />
        ) : tab === 'lang' ? (
          <LanguageView
            projectId={activeProjectId}
            onNotify={notify}
            onChanged={() => setPlayersRefreshKey((k) => k + 1)}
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
        </div>
      </main>

      {/* Barra de status inferior clássica (estilo Creation Master 14) */}
      <footer className="flex h-6 shrink-0 items-center justify-between border-t border-[#adb5bd] bg-[#f0f0f0] px-3 text-[11px] text-[#333] select-none">
        <span
          className={`truncate transition-colors duration-200 ${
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
          {activeProject
            ? t('status.isolatedSuffix', { name: activeProject.nome })
            : t('status.empty')}
        </span>
      </footer>

      {/* Modal Abrir FIFA 14 / Selecionar lan.db / Selecionar tudo */}
      {openDialog && (
        <div
          className="modal-backdrop-fade fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t('dialog.open.submit')}
        >
          <div className="modal-panel-fade w-full max-w-xl border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>
                {openDialog.mode === 'install_picker'
                  ? t('dialog.open.installPicker')
                  : openDialog.mode === 'select_lan'
                    ? t('dialog.open.selectLan')
                    : t('dialog.open.selectAll')}
              </span>
              <button
                type="button"
                disabled={openingFifa14}
                onClick={() => setOpenDialog(null)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white disabled:opacity-50"
              >
                ×
              </button>
            </div>

            <div className="space-y-3 p-4 text-[12px] text-[#222]">
              {openDialog.message && (
                <div className="border border-[#b4cce2] bg-[#f0f7fe] px-2.5 py-2 text-[11px] text-[#003c74]">
                  {openDialog.message}
                </div>
              )}

              {openDialog.installs.length > 0 && (
                <div className="space-y-1.5 border border-[#c5cbd3] bg-white p-2.5">
                  <div className="text-[11px] font-semibold text-[#333]">
                    {t('dialog.open.foundInstalls')}
                  </div>
                  {openDialog.installs.map((inst) => (
                    <div
                      key={inst.fifa_path}
                      className="flex flex-wrap items-center justify-between gap-2 border border-[#dce1e7] bg-[#f8f9fa] px-2.5 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold text-[#111]">{inst.install_dir}</div>
                        <div className="truncate font-mono text-[10px] text-[#555]">{inst.fifa_path}</div>
                      </div>
                      <button
                        type="button"
                        disabled={openingFifa14}
                        onClick={() => {
                          if (openDialog.mode === 'install_picker') {
                            openFifa14WithPayload({
                              fifa_path: inst.fifa_path,
                              meta_path: inst.meta_path || undefined,
                              force_reimport: openDialog.forceReimport,
                            });
                          } else {
                            setOpenDialog((curr) =>
                              curr
                                ? {
                                    ...curr,
                                    fifaPath: inst.fifa_path,
                                    metaPath: inst.meta_path || curr.metaPath,
                                    lanDbPath: inst.lan_dbs?.[0]?.path ?? curr.lanDbPath,
                                  }
                                : null,
                            );
                          }
                        }}
                        className="border border-[#005a9e] bg-[#0078d7] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                      >
                        {openDialog.mode === 'install_picker'
                          ? t('dialog.open.openThis')
                          : t('dialog.open.fill')}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {openDialog.mode !== 'install_picker' && (
                <div className="space-y-2.5 border border-[#c5cbd3] bg-white p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e5e9ee] pb-2">
                    <span className="text-[11px] text-[#495057]">
                      {t('dialog.open.orFolder')}
                    </span>
                    <button
                      type="button"
                      disabled={dialogBrowsing !== null || openingFifa14}
                      onClick={async () => {
                        setDialogBrowsing('folder');
                        try {
                          const res = await api.browseFile({ kind: 'folder' });
                          if (res.unsupported) {
                            notify('error', res.mensagem || t('status.browseUnsupported'));
                            return;
                          }
                          if (res.cancelled || !res.path) return;
                          if (res.fifa_path) {
                            setOpenDialog((curr) =>
                              curr
                                ? {
                                    ...curr,
                                    fifaPath: res.fifa_path || curr.fifaPath,
                                    metaPath: res.meta_path || curr.metaPath,
                                  }
                                : null,
                            );
                            notify('success', t('status.dbAndXmlFound'));
                          } else {
                            await openFifa14WithPayload({
                              install_dir: res.path,
                              force_reimport: openDialog.forceReimport,
                            });
                          }
                        } catch (err) {
                          notify(
                            'error',
                            err instanceof ApiError ? err.message : t('status.browseFolderError'),
                          );
                        } finally {
                          setDialogBrowsing(null);
                        }
                      }}
                      className="inline-flex h-6 items-center gap-1 border border-[#0078d7] bg-[#e5f1fb] px-2.5 text-[11px] font-medium text-[#003c74] hover:bg-[#cce4f7] disabled:opacity-50"
                    >
                      <Search className="h-3 w-3" />
                      {dialogBrowsing === 'folder' ? '...' : t('dialog.open.browseFolder')}
                    </button>
                  </div>

                  {openDialog.mode === 'select_lan' && (
                    <div>
                      <label className="block text-[11px] font-medium text-[#333]">
                        {t('dialog.open.lanLabel')}
                        <div className="mt-1 flex gap-1">
                          <input
                            type="text"
                            value={openDialog.lanDbPath}
                            onChange={(e) =>
                              setOpenDialog((c) => (c ? { ...c, lanDbPath: e.target.value } : null))
                            }
                            placeholder={t('dialog.open.lanPlaceholder')}
                            className="h-7 min-w-0 flex-1 border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                          />
                          <button
                            type="button"
                            disabled={dialogBrowsing !== null}
                            onClick={async () => {
                              setDialogBrowsing('lan');
                              try {
                                const res = await api.browseFile({
                                  kind: 'lan',
                                  initial_dir: openDialog.lanDbPath || openDialog.fifaPath,
                                });
                                if (!res.cancelled && res.path) {
                                  setOpenDialog((c) =>
                                    c
                                      ? {
                                          ...c,
                                          lanDbPath: res.path || c.lanDbPath,
                                          fifaPath: res.fifa_path || c.fifaPath,
                                          metaPath: res.meta_path || c.metaPath,
                                        }
                                      : null,
                                  );
                                } else if (res.unsupported && res.mensagem) {
                                  notify('error', res.mensagem);
                                }
                              } finally {
                                setDialogBrowsing(null);
                              }
                            }}
                            className="h-7 shrink-0 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                          >
                            {dialogBrowsing === 'lan' ? '...' : t('dialog.open.browse')}
                          </button>
                        </div>
                      </label>
                      {openDialog.installs[0]?.lan_dbs && openDialog.installs[0].lan_dbs.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {openDialog.installs[0].lan_dbs.map((ldb) => (
                            <button
                              key={ldb.path}
                              type="button"
                              onClick={() =>
                                setOpenDialog((c) => (c ? { ...c, lanDbPath: ldb.path } : null))
                              }
                              className="border border-[#c5cbd3] bg-[#f5f6f7] px-2 py-0.5 font-mono text-[10px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                            >
                              {ldb.label}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <label className="block text-[11px] font-medium text-[#333]">
                    {t('dialog.open.dbLabel')}
                    <div className="mt-1 flex gap-1">
                      <input
                        type="text"
                        value={openDialog.fifaPath}
                        onChange={(e) =>
                          setOpenDialog((c) => (c ? { ...c, fifaPath: e.target.value } : null))
                        }
                        placeholder={t('dialog.open.dbPlaceholder')}
                        className="h-7 min-w-0 flex-1 border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                      />
                      <button
                        type="button"
                        disabled={dialogBrowsing !== null}
                        onClick={async () => {
                          setDialogBrowsing('db');
                          try {
                            const res = await api.browseFile({
                              kind: 'db',
                              initial_dir: openDialog.fifaPath,
                            });
                            if (!res.cancelled && res.path) {
                              setOpenDialog((c) =>
                                c
                                  ? {
                                      ...c,
                                      fifaPath: res.path || c.fifaPath,
                                      metaPath: res.meta_path || c.metaPath,
                                    }
                                  : null,
                              );
                            } else if (res.unsupported && res.mensagem) {
                              notify('error', res.mensagem);
                            }
                          } finally {
                            setDialogBrowsing(null);
                          }
                        }}
                        className="h-7 shrink-0 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                      >
                        {dialogBrowsing === 'db' ? '...' : t('dialog.open.browse')}
                      </button>
                    </div>
                  </label>

                  <label className="block text-[11px] font-medium text-[#333]">
                    {t('dialog.open.xmlLabel')}
                    <div className="mt-1 flex gap-1">
                      <input
                        type="text"
                        value={openDialog.metaPath}
                        onChange={(e) =>
                          setOpenDialog((c) => (c ? { ...c, metaPath: e.target.value } : null))
                        }
                        placeholder={t('dialog.open.xmlPlaceholder')}
                        className="h-7 min-w-0 flex-1 border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                      />
                      <button
                        type="button"
                        disabled={dialogBrowsing !== null}
                        onClick={async () => {
                          setDialogBrowsing('xml');
                          try {
                            const res = await api.browseFile({
                              kind: 'xml',
                              initial_dir: openDialog.metaPath || openDialog.fifaPath,
                            });
                            if (!res.cancelled && res.path) {
                              setOpenDialog((c) => (c ? { ...c, metaPath: res.path || c.metaPath } : null));
                            } else if (res.unsupported && res.mensagem) {
                              notify('error', res.mensagem);
                            }
                          } finally {
                            setDialogBrowsing(null);
                          }
                        }}
                        className="h-7 shrink-0 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                      >
                        {dialogBrowsing === 'xml' ? '...' : t('dialog.open.browse')}
                      </button>
                    </div>
                  </label>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <label className="block text-[11px] text-[#333]">
                      {t('dialog.open.nameOpt')}
                      <input
                        type="text"
                        value={openDialog.projectName}
                        onChange={(e) =>
                          setOpenDialog((c) => (c ? { ...c, projectName: e.target.value } : null))
                        }
                        placeholder="FIFA 14"
                        className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                      />
                    </label>
                    <label className="flex cursor-pointer items-center gap-2 pt-5 text-[11px] text-[#333]">
                      <input
                        type="checkbox"
                        checked={openDialog.forceReimport}
                        onChange={(e) =>
                          setOpenDialog((c) => (c ? { ...c, forceReimport: e.target.checked } : null))
                        }
                      />
                      {t('dialog.open.forceReload')}
                    </label>
                  </div>
                </div>
              )}

              {openDialog.mode === 'install_picker' && (
                <label className="flex cursor-pointer items-center gap-2 text-[11px] text-[#333]">
                  <input
                    type="checkbox"
                    checked={openDialog.forceReimport}
                    onChange={(e) =>
                      setOpenDialog((c) => (c ? { ...c, forceReimport: e.target.checked } : null))
                    }
                  />
                  {t('dialog.open.forceReloadPicker')}
                </label>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={openingFifa14}
                  onClick={() => setOpenDialog(null)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                >
                  {t('dialog.open.cancel')}
                </button>
                {openDialog.mode !== 'install_picker' && (
                  <button
                    type="button"
                    disabled={openingFifa14}
                    onClick={() =>
                      openFifa14WithPayload({
                        fifa_path: openDialog.fifaPath.trim() || undefined,
                        meta_path: openDialog.metaPath.trim() || undefined,
                        lan_db_path: openDialog.lanDbPath.trim() || undefined,
                        project_name: openDialog.projectName.trim() || undefined,
                        force_reimport: openDialog.forceReimport,
                      })
                    }
                    className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                  >
                    {openingFifa14 ? t('dialog.open.opening') : t('dialog.open.submit')}
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Janela Sobre */}
      {showAbout && (
        <div
          className="modal-backdrop-fade fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t('dialog.about.title')}
        >
          <div className="modal-panel-fade w-full max-w-sm border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>{t('dialog.about.title')}</span>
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
                  <p className="text-[11px] text-[#555]">{t('dialog.about.subtitle')}</p>
                </div>
              </div>
              <p className="text-[#495057]">{t('dialog.about.desc')}</p>
              <div className="flex justify-end pt-3">
                <button
                  type="button"
                  onClick={() => setShowAbout(false)}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] text-white hover:bg-[#0063b1]"
                >
                  {t('dialog.about.ok')}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal confirmar exclusão de projeto */}
      {deleteConfirmProject && (
        <div
          className="modal-backdrop-fade fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t('dialog.delete.title')}
        >
          <div className="modal-panel-fade w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span>{t('dialog.delete.title')}</span>
              <button
                type="button"
                disabled={deletingProject}
                onClick={() => setDeleteConfirmProject(null)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white disabled:opacity-50"
              >
                ×
              </button>
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p>{t('dialog.delete.confirm', { name: deleteConfirmProject.nome })}</p>
              <p className="text-[#495057]">{t('dialog.delete.safeNote')}</p>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  disabled={deletingProject}
                  onClick={() => setDeleteConfirmProject(null)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                >
                  {t('dialog.delete.cancel')}
                </button>
                <button
                  type="button"
                  disabled={deletingProject}
                  onClick={handleConfirmDeleteProject}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 font-medium text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deletingProject ? t('dialog.delete.deleting') : t('dialog.delete.confirmBtn')}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal confirmar saída ao clicar no X ou Sair durante edição */}
      {showExitConfirm && (
        <div
          className="modal-backdrop-fade fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t('dialog.exit.title')}
        >
          <div className="modal-panel-fade w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              <span className="inline-flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-[#d97706]" />
                {t('dialog.exit.title')}
              </span>
              <button
                type="button"
                disabled={exitingApp}
                onClick={() => setShowExitConfirm(false)}
                className="px-1.5 text-[#555] hover:bg-[#e81123] hover:text-white disabled:opacity-50"
              >
                ×
              </button>
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p className="font-medium text-[#111]">
                {hasUnsavedChanges
                  ? t('dialog.exit.unsavedMsg')
                  : t('dialog.exit.editingMsg', {
                      name: activeProject?.nome ?? 'FIFA 14',
                    })}
              </p>
              <p className="text-[#495057]">
                {hasUnsavedChanges ? t('dialog.exit.unsavedNote') : t('dialog.exit.editingNote')}
              </p>
              <div className="flex flex-wrap justify-end gap-2 pt-3">
                <button
                  type="button"
                  disabled={exitingApp}
                  onClick={() => setShowExitConfirm(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-3.5 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                >
                  {t('dialog.exit.cancel')}
                </button>
                {hasUnsavedChanges && (
                  <button
                    type="button"
                    disabled={exitingApp}
                    onClick={() => void handleSaveAndExit()}
                    className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3.5 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                  >
                    <Save className="h-3.5 w-3.5" />
                    {t('dialog.exit.saveAndExit')}
                  </button>
                )}
                <button
                  type="button"
                  disabled={exitingApp}
                  onClick={() => void performExitNow()}
                  className="border border-[#991b1b] bg-[#dc2626] px-3.5 py-1 font-medium text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {exitingApp
                    ? t('dialog.exit.exiting')
                    : hasUnsavedChanges
                      ? t('dialog.exit.abandonBtn')
                      : t('dialog.exit.confirmBtn')}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
