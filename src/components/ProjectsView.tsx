import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, Folder, FolderOpen, Info, Plus, Search, ShieldCheck, Trash2 } from 'lucide-react';
import { useI18n } from '../lib/i18n';
import { api, ApiError, type DetectedFifaInstall, type ProjectSummary } from '../services/api';

interface ProjectsViewProps {
  projects: ProjectSummary[];
  activeProjectId: string | null;
  focusNewKey?: number;
  onSelectProject: (id: string) => void;
  onCreated: (id: string, total: number) => void;
  onDeleted: (id: string, nome: string) => void;
  onRequestDelete?: (project: ProjectSummary) => void;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onQuickOpenFifa14?: () => void;
  onOpenSelectLanDb?: () => void;
  onOpenSelectAll?: () => void;
  openingFifa14?: boolean;
}

const DEFAULT_FIFA_PATH = 'C:\\Games\\FIFA 14\\Game\\data\\db\\fifa_ng_db.db';
const DEFAULT_META_PATH = 'C:\\Games\\FIFA 14\\Game\\data\\db\\fifa_ng_db-meta.xml';

export function ProjectsView({
  projects,
  activeProjectId,
  focusNewKey = 0,
  onSelectProject,
  onCreated,
  onDeleted,
  onRequestDelete,
  onNotify,
  onQuickOpenFifa14,
  onOpenSelectLanDb,
  onOpenSelectAll,
  openingFifa14 = false,
}: ProjectsViewProps) {
  const { t } = useI18n();
  const [nome, setNome] = useState('');
  const [fifaPath, setFifaPath] = useState(DEFAULT_FIFA_PATH);
  const [metaPath, setMetaPath] = useState(DEFAULT_META_PATH);
  const [creating, setCreating] = useState(false);

  const [detecting, setDetecting] = useState(false);
  const [detectedList, setDetectedList] = useState<DetectedFifaInstall[] | null>(null);
  const [detectNote, setDetectNote] = useState<string | null>(null);
  const [browsing, setBrowsing] = useState<'db' | 'xml' | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<ProjectSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  const newFieldsetRef = useRef<HTMLFieldSetElement | null>(null);
  const newNameInputRef = useRef<HTMLInputElement | null>(null);
  const autoDetectedRef = useRef(false);

  useEffect(() => {
    if (focusNewKey > 0) {
      newFieldsetRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      window.setTimeout(() => {
        newNameInputRef.current?.focus();
      }, 60);
    }
  }, [focusNewKey]);

  useEffect(() => {
    if (fifaPath !== DEFAULT_FIFA_PATH) return;
    const withSource = projects.find((p) => p.source_db_path);
    if (withSource?.source_db_path) {
      setFifaPath(withSource.source_db_path);
      const sep = withSource.source_db_path.includes('\\') ? '\\' : '/';
      const dir = withSource.source_db_path.slice(0, withSource.source_db_path.lastIndexOf(sep));
      if (dir) {
        setMetaPath(`${dir}${sep}fifa_ng_db-meta.xml`);
      }
      return;
    }
    if (autoDetectedRef.current) return;
    autoDetectedRef.current = true;
    api
      .detectFifa14()
      .then((res) => {
        if (res.installs.length > 0) {
          setDetectedList(res.installs);
          const first = res.installs[0];
          setFifaPath((curr) => (curr === DEFAULT_FIFA_PATH ? first.fifa_path : curr));
          if (first.meta_path) {
            setMetaPath((curr) => (curr === DEFAULT_META_PATH ? first.meta_path! : curr));
          }
        }
      })
      .catch(() => {
        // detecção silenciosa
      });
  }, [projects, fifaPath]);

  const applyInstall = (inst: DetectedFifaInstall) => {
    setFifaPath(inst.fifa_path);
    if (inst.meta_path) {
      setMetaPath(inst.meta_path);
    }
    setDetectNote(
      inst.meta_exists
        ? t('projects.msgInstallSelected', { dir: inst.install_dir })
        : t('projects.msgMetaMissing', { dir: inst.db_dir }),
    );
    onNotify('success', t('projects.msgPathsFilled', { dir: inst.install_dir }));
  };

  const handleDetect = async () => {
    setDetecting(true);
    setDetectNote(null);
    setDetectedList(null);
    try {
      const res = await api.detectFifa14();
      setDetectedList(res.installs);
      if (res.installs.length === 1) {
        applyInstall(res.installs[0]);
      } else if (res.installs.length > 1) {
        setDetectNote(t('projects.msgMultiInstalls', { count: res.installs.length }));
      } else if (!res.is_windows) {
        setDetectNote(t('projects.msgWindowsDetect'));
      } else {
        setDetectNote(t('projects.msgNoInstalls'));
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('projects.msgDetectError'));
    } finally {
      setDetecting(false);
    }
  };

  const handleBrowse = async (kind: 'db' | 'xml') => {
    setBrowsing(kind);
    try {
      const res = await api.browseFile({
        kind,
        initial_dir: kind === 'db' ? fifaPath.trim() : metaPath.trim() || fifaPath.trim(),
      });
      if (res.unsupported) {
        onNotify('error', res.mensagem || t('status.browseUnsupported'));
        return;
      }
      if (res.cancelled || !res.path) return;
      if (kind === 'db') {
        setFifaPath(res.path);
        if (res.meta_path) {
          setMetaPath(res.meta_path);
          onNotify('success', t('projects.msgDbAndXmlSelected'));
        } else {
          onNotify('success', t('projects.msgDbSelected'));
        }
      } else {
        setMetaPath(res.path);
        onNotify('success', t('projects.msgXmlSelected'));
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('projects.msgBrowseError'));
    } finally {
      setBrowsing(null);
    }
  };

  const handleOpenFolder = async (
    target: 'projects' | 'backups' | 'exports' | 'documents_fifa' | 'project_assets',
    projectId?: string,
  ) => {
    try {
      const res = await api.openFolder({ target, project_id: projectId });
      if (res.opened) {
        onNotify('success', t('status.folderOpened', { path: res.path }));
      } else {
        try {
          await navigator.clipboard.writeText(res.path);
          onNotify('success', t('status.folderWindowsOnly', { path: res.path }));
        } catch {
          onNotify('success', `${res.mensagem || ''} ${res.path}`.trim());
        }
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('status.folderNotFound'));
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.deleteProject(deleteTarget.id);
      const removed = deleteTarget;
      setDeleteTarget(null);
      onDeleted(removed.id, removed.nome);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : t('projects.msgDeleteError'));
    } finally {
      setDeleting(false);
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!nome.trim()) {
      onNotify('error', t('projects.msgEnterName'));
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
      onNotify('error', err instanceof ApiError ? err.message : t('projects.msgCreateError'));
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
        <span className="text-[13px] font-semibold text-[#1a1f26]">
          {t('projects.header')}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => handleOpenFolder('projects')}
            className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            title={t('projects.folderProjectsTitle')}
          >
            <Folder className="h-3 w-3" />
            {t('projects.folderProjects')}
          </button>
          <button
            type="button"
            onClick={() => handleOpenFolder('backups')}
            className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            title={t('projects.folderBackupsTitle')}
          >
            <Folder className="h-3 w-3" />
            {t('projects.folderBackups')}
          </button>
          <button
            type="button"
            onClick={() => handleOpenFolder('exports')}
            className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            title={t('projects.folderExportsTitle')}
          >
            <Folder className="h-3 w-3" />
            {t('projects.folderExports')}
          </button>
          <button
            type="button"
            onClick={() => handleOpenFolder('documents_fifa')}
            className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            title={t('projects.folderDocsTitle')}
          >
            <Folder className="h-3 w-3" />
            {t('projects.folderDocs')}
          </button>
        </div>
      </div>

      <div className="space-y-4 bg-white p-4">
        {!activeProjectId && (
          <div className="subtab-fade border border-[#8ab4d8] bg-[#eff6fd] p-3.5 text-[#1a2b3c]">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#cfe2f3] pb-2">
              <div className="flex items-center gap-2">
                <Info className="h-4 w-4 shrink-0 text-[#005a9e]" />
                <div>
                  <h2 className="text-[13px] font-semibold text-[#003c74]">
                    {t('projects.wizardTitle')}
                  </h2>
                  <p className="text-[11px] text-[#3a5068]">
                    {t('projects.wizardDesc')}
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1 border border-[#b4cce2] bg-white px-2 py-0.5 text-[10px] font-medium text-[#005a9e]">
                <ShieldCheck className="h-3 w-3 text-[#15803d]" />
                {t('projects.wizardSafe')}
              </span>
            </div>

            <div className="mt-2.5 grid grid-cols-1 gap-2.5 md:grid-cols-3">
              <div className="flex flex-col justify-between gap-2 border border-[#cfe2f3] bg-white p-2.5">
                <div>
                  <div className="text-[11px] font-semibold text-[#003c74]">
                    {t('projects.wizardStep1Title')}
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug text-[#495057]">
                    {t('projects.wizardStep1Desc')}
                  </p>
                </div>
                {onQuickOpenFifa14 && (
                  <button
                    type="button"
                    disabled={openingFifa14}
                    onClick={onQuickOpenFifa14}
                    className="inline-flex h-7 items-center justify-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-2.5 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                    {openingFifa14 ? t('projects.wizardStep1Busy') : t('projects.wizardStep1Btn')}
                  </button>
                )}
              </div>

              <div className="flex flex-col justify-between gap-2 border border-[#cfe2f3] bg-white p-2.5">
                <div>
                  <div className="text-[11px] font-semibold text-[#003c74]">
                    {t('projects.wizardStep2Title')}
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug text-[#495057]">
                    {t('projects.wizardStep2Desc')}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    newFieldsetRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    window.setTimeout(() => newNameInputRef.current?.focus(), 120);
                  }}
                  className="inline-flex h-7 items-center justify-center gap-1 border border-[#0078d7] bg-[#e5f1fb] px-2.5 text-[11px] font-medium text-[#003c74] hover:bg-[#cce4f7]"
                >
                  <Plus className="h-3.5 w-3.5" />
                  {t('projects.wizardStep2Btn')}
                </button>
              </div>

              <div className="flex flex-col justify-between gap-2 border border-[#cfe2f3] bg-white p-2.5">
                <div>
                  <div className="text-[11px] font-semibold text-[#003c74]">
                    {t('projects.wizardStep3Title')}
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug text-[#495057]">
                    {projects.length > 0
                      ? t('projects.wizardStep3DescSome', { count: projects.length })
                      : t('projects.wizardStep3DescNone')}
                  </p>
                </div>
                {projects.length > 0 ? (
                  <button
                    type="button"
                    onClick={() => onSelectProject(projects[0].id)}
                    className="inline-flex h-7 items-center justify-center gap-1 border border-[#15803d] bg-[#16a34a] px-2.5 text-[11px] font-medium text-white hover:bg-[#15803d]"
                  >
                    <ArrowRight className="h-3.5 w-3.5" />
                    {t('projects.wizardStep3BtnOpen', { name: projects[0].nome })}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onOpenSelectAll?.()}
                    disabled={!onOpenSelectAll || openingFifa14}
                    className="inline-flex h-7 items-center justify-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    <Search className="h-3.5 w-3.5" />
                    {t('projects.wizardStep3BtnBrowse')}
                  </button>
                )}
              </div>
            </div>
          </div>
        )}

        {onQuickOpenFifa14 && (
          <fieldset className="border border-[#8ab4d8] bg-[#f4f8fc] px-3.5 pb-3 pt-2">
            <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
              {t('projects.quickLegend')}
            </legend>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="max-w-lg text-[11px] leading-relaxed text-[#2c3a47]">
                {t('projects.quickDesc')}
              </p>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  disabled={openingFifa14}
                  onClick={onQuickOpenFifa14}
                  className="inline-flex h-7 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {openingFifa14 ? t('projects.wizardStep1Busy') : t('projects.quickBtn')}
                </button>
                {onOpenSelectLanDb && (
                  <button
                    type="button"
                    disabled={openingFifa14}
                    onClick={onOpenSelectLanDb}
                    className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    {t('projects.quickLan')}
                  </button>
                )}
                {onOpenSelectAll && (
                  <button
                    type="button"
                    disabled={openingFifa14}
                    onClick={onOpenSelectAll}
                    className="inline-flex h-7 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    {t('projects.quickAll')}
                  </button>
                )}
              </div>
            </div>
          </fieldset>
        )}

        <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
            {t('projects.savedLegend')}
          </legend>

          {projects.length === 0 ? (
            <p className="py-4 text-center text-[12px] text-[#555]">
              {t('projects.savedEmpty')}
            </p>
          ) : (
            <div className="mt-1 overflow-x-auto border border-[#adb5bd]">
              <table className="w-full border-collapse text-left text-[12px]">
                <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                  <tr>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('projects.colName')}</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('projects.colId')}</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">{t('projects.colDb')}</th>
                    <th className="w-48 border-b border-[#c8cdd3] px-2 py-1.5 text-center">{t('projects.colActions')}</th>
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
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => onSelectProject(p.id)}
                              className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                            >
                              <FolderOpen className="h-3 w-3" />
                              {t('projects.btnOpen')}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOpenFolder('project_assets', p.id)}
                              title={t('projects.btnFolderTitle')}
                              className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                            >
                              <Folder className="h-3 w-3" />
                              {t('projects.btnFolder')}
                            </button>
                            <button
                              type="button"
                              onClick={() => (onRequestDelete ? onRequestDelete(p) : setDeleteTarget(p))}
                              title={t('projects.btnDeleteTitle')}
                              className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[11px] text-[#991b1b] hover:border-[#dc2626] hover:bg-[#fef2f2]"
                            >
                              <Trash2 className="h-3 w-3" />
                              {t('projects.btnDelete')}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </fieldset>

        <fieldset
          ref={newFieldsetRef}
          className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2"
        >
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">
            {t('projects.newLegend')}
          </legend>
          <form onSubmit={handleCreate} className="mt-1 space-y-3">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <label className="min-w-[220px] flex-1 text-[11px] text-[#333]">
                {t('projects.newNameLabel')}
                <input
                  ref={newNameInputRef}
                  type="text"
                  value={nome}
                  onChange={(e) => setNome(e.target.value)}
                  placeholder={t('projects.newNamePlaceholder')}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] text-[#111] outline-none focus:border-[#0078d7]"
                />
              </label>
              <button
                type="button"
                onClick={handleDetect}
                disabled={detecting}
                className="inline-flex h-7 shrink-0 items-center gap-1.5 border border-[#0078d7] bg-[#e5f1fb] px-3 text-[12px] font-medium text-[#003c74] hover:bg-[#cce4f7] disabled:opacity-50"
              >
                <Search className="h-3.5 w-3.5" />
                {detecting ? t('projects.detectBusy') : t('projects.detectBtn')}
              </button>
            </div>

            {detectNote && (
              <div className="border border-[#b4cce2] bg-[#f0f7fe] px-2.5 py-1.5 text-[11px] text-[#003c74]">
                {detectNote}
              </div>
            )}

            {detectedList && detectedList.length > 1 && (
              <div className="space-y-1 border border-[#b9c2cc] bg-[#f8f9fa] p-2">
                <div className="text-[11px] font-semibold text-[#333]">
                  {t('projects.foundInstalls')}
                </div>
                {detectedList.map((inst) => (
                  <div
                    key={inst.fifa_path}
                    className="flex flex-wrap items-center justify-between gap-2 border border-[#d8dde3] bg-white px-2 py-1"
                  >
                    <span className="truncate font-mono text-[11px] text-[#222]">
                      {inst.fifa_path}
                    </span>
                    <button
                      type="button"
                      onClick={() => applyInstall(inst)}
                      className="border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                    >
                      {t('projects.useThis')}
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <label className="block text-[11px] text-[#333]">
                {t('projects.dbPathLabel')}
                <div className="mt-1 flex gap-1">
                  <input
                    type="text"
                    value={fifaPath}
                    onChange={(e) => setFifaPath(e.target.value)}
                    className="h-7 min-w-0 flex-1 border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                  />
                  <button
                    type="button"
                    disabled={browsing !== null}
                    onClick={() => handleBrowse('db')}
                    className="h-7 shrink-0 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    {browsing === 'db' ? '...' : t('projects.browseBtn')}
                  </button>
                </div>
              </label>
              <label className="block text-[11px] text-[#333]">
                {t('projects.xmlPathLabel')}
                <div className="mt-1 flex gap-1">
                  <input
                    type="text"
                    value={metaPath}
                    onChange={(e) => setMetaPath(e.target.value)}
                    className="h-7 min-w-0 flex-1 border border-[#adadad] bg-white px-2 font-mono text-[11px] text-[#111] outline-none focus:border-[#0078d7]"
                  />
                  <button
                    type="button"
                    disabled={browsing !== null}
                    onClick={() => handleBrowse('xml')}
                    className="h-7 shrink-0 border border-[#adadad] bg-[#e1e1e1] px-2.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                  >
                    {browsing === 'xml' ? '...' : t('projects.browseBtn')}
                  </button>
                </div>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="text-[11px] text-[#555]">
                {t('projects.safeEditNote')}
              </span>
              <button
                type="submit"
                disabled={creating}
                className="inline-flex items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                {creating ? t('projects.createBusy') : t('projects.createBtn')}
              </button>
            </div>
          </form>
        </fieldset>
      </div>

      {deleteTarget && (
        <div
          className="modal-backdrop-fade fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t('dialog.delete.title')}
        >
          <div className="modal-panel-fade w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              {t('dialog.delete.title')}
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p>{t('dialog.delete.confirm', { name: deleteTarget.nome })}</p>
              <p className="text-[#495057]">{t('dialog.delete.safeNote')}</p>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  disabled={deleting}
                  onClick={() => setDeleteTarget(null)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  {t('dialog.delete.cancel')}
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={handleConfirmDelete}
                  className="border border-[#991b1b] bg-[#dc2626] px-4 py-1 font-medium text-white hover:bg-[#b91c1c] disabled:opacity-50"
                >
                  {deleting ? t('dialog.delete.deleting') : t('projects.btnDelete')}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

