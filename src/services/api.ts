/**
 * Cliente HTTP tipado para a API FastAPI do FIFA 14 Studio (`/api/*`).
 */

export interface ProjectSummary {
  id: string;
  nome: string;
  caminho: string;
  criado_em: string | null;
  fifa_path: string | null;
  source_db_path?: string | null;
}

export interface PlayerGridItem {
  playerid: number;
  nome_completo: string;
  overallrating: number;
  potential: number;
  posicao: number;
  nacionalidade: string;
  time_principal: string | null;
  teamid_principal?: number | null;
  times: string | null;
  altura: number;
  peso: number;
  pe_preferido: number;
  is_custom: boolean;
  is_modified: boolean;
  acceleration?: number;
  sprintspeed?: number;
  agility?: number;
  balance?: number;
  jumping?: number;
  stamina?: number;
  strength?: number;
  reactions?: number;
  ballcontrol?: number;
  dribbling?: number;
  finishing?: number;
  shotpower?: number;
  longshots?: number;
  shortpassing?: number;
  longpassing?: number;
  vision?: number;
  crossing?: number;
  curve?: number;
  freekickaccuracy?: number;
  headingaccuracy?: number;
  interceptions?: number;
  marking?: number;
  standingtackle?: number;
  slidingtackle?: number;
  gkdiving?: number;
  gkhandling?: number;
  gkkicking?: number;
  gkpositioning?: number;
  gkreflexes?: number;
}

export interface PlayersPage {
  total: number;
  page: number;
  page_size: number;
  items: PlayerGridItem[];
}

export interface ValidationIssue {
  codigo?: string;
  campo?: string;
  playerid?: number;
  linha?: number;
  mensagem: string;
}

export interface ValidationReport {
  ok: boolean;
  erros: ValidationIssue[];
  avisos: ValidationIssue[];
}

export type CrashSeverity = 'critico' | 'alto' | 'aviso' | 'info';
export type CrashCategory = '1_julho' | 'ids' | 'ligas' | 'elencos' | 'graficos' | 'sistema' | 'log';

export interface CrashDiagnostic {
  codigo: string;
  severidade: CrashSeverity;
  categoria: CrashCategory;
  titulo: string;
  detalhe: string;
  solucao: string;
  evidencias: string[];
  corrigivel?: boolean;
  acao_correcao?: string | null;
}

export interface CrashCitedId {
  tipo: 'playerid' | 'teamid' | 'leagueid';
  id: number;
  encontrado_no_projeto: boolean;
  detalhe: string;
}

export interface DetectedCrashLog {
  nome: string;
  caminho: string;
  tamanho_bytes: number;
  modificado_em: string;
  origem: 'documents' | 'game' | 'studio';
}

export interface CrashAnalysisResult {
  resumo: {
    risco_geral: 'baixo' | 'medio' | 'alto' | 'critico';
    total_diagnosticos: number;
    criticos: number;
    avisos: number;
    corrigiveis?: number;
    checagens_ok: number;
    arquivos_log_encontrados: number;
    squads_em_cache: number;
  };
  diagnosticos: CrashDiagnostic[];
  ids_citados_no_log: CrashCitedId[];
  logs_detectados: DetectedCrashLog[];
  log_analisado: {
    origem: string;
    nome: string;
    tamanho_bytes: number;
    linhas_lidas: number;
    codigos_erro: string[];
    modulos: string[];
  } | null;
}

export interface CrashAutoFixResult {
  corrigidos: Record<string, number>;
  ignorados: string[];
  total_alteracoes: number;
  resumo_acoes: string[];
  undo_id: number | null;
  analise: CrashAnalysisResult;
}

export interface LangFileInfo {
  nome: string;
  codigo: string;
  label: string;
  caminho: string;
  meta_xml: string | null;
  tamanho_bytes: number;
  pendentes: number;
}

export interface LangStringItem {
  hashid: number;
  stringid: string;
  original_text: string;
  current_text: string;
  project_name: string | null;
  entity_type: 'club' | 'league' | 'stadium' | 'custom';
  entity_id: number | null;
  modificado: boolean;
}

export interface LangStringsPage {
  arquivo: LangFileInfo;
  colunas: { hash: string; stringid: string; text: string };
  contadores: {
    todos: number;
    club: number;
    league: number;
    stadium: number;
    custom: number;
    modificados: number;
  };
  total_filtrado: number;
  page: number;
  page_size: number;
  itens: LangStringItem[];
}

export interface LangSyncResult {
  arquivo: string;
  sincronizados: number;
  ignorados_sem_chave: number;
  itens: Array<{
    stringid: string;
    de: string;
    para: string;
    entity_type: string;
    entity_id: number;
  }>;
}

export interface WorldSummary {
  stadiums: number;
  managers: number;
  formations: number;
  nations: Array<{ nationid: number; nationname: string }>;
  teams: Array<{ teamid: number; teamname: string; homestadium: number | null }>;
}

export interface StadiumItem {
  stadiumid: number;
  name: string;
  capacity: number;
  nationid: number | null;
  nationname: string;
  yearbuilt: number;
  total_clubes: number;
  is_custom: boolean;
  is_modified: boolean;
}

export interface ManagerItem {
  managerid: number;
  firstname: string;
  surname: string;
  commonname: string;
  nationality: number | null;
  nationname: string;
  teamid: number | null;
  teamname: string;
  headassetid: number;
  suitcode: number;
  skintypecode: number;
  is_custom: boolean;
  is_modified: boolean;
}

export interface FormationPosition {
  slot: number;
  position: number;
  x: number;
  y: number;
}

export interface FormationItem {
  formationid: number;
  formationname: string;
  teamid: number | null;
  teamname: string;
  positions: FormationPosition[];
  buildupspeed: number;
  builduppassing: number;
  chancecreationpassing: number;
  chancecreationcrossing: number;
  chancecreationshooting: number;
  defencepressure: number;
  defenceaggression: number;
  defenceteamwidth: number;
  defencedefenderline: number;
  is_custom: boolean;
  is_modified: boolean;
}

export interface CsvPreviewResult {
  total_linhas: number;
  encoding: string;
  delimitador: string;
  preview: Array<Record<string, unknown>>;
  erros: ValidationIssue[];
  total_erros: number;
}

export interface CsvImportResult {
  total_linhas: number;
  criados: number;
  ignorados: number;
  erros: ValidationIssue[];
}

export interface GeneratedPlayer {
  firstname: string;
  lastname: string;
  commonname: string;
  nome_completo: string;
  nationality: number;
  nacionalidade_nome: string;
  idade: number;
  birthdate: number;
  nivel: 'promessa' | 'rotacao' | 'estrela';
  estilo: string | null;
  preferredposition1: number;
  overallrating: number;
  potential: number;
  preferredfoot: number;
  height: number;
  weight: number;
  [key: string]: unknown;
}

export class ApiError extends Error {
  status: number;
  details: Array<{ campo: string; mensagem: string }>;

  constructor(message: string, status: number, details: Array<{ campo: string; mensagem: string }> = []) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError('Não foi possível conectar ao servidor local (porta 8000).', 0);
  }

  const isJson = (res.headers.get('content-type') || '').includes('application/json');
  const body = isJson ? await res.json() : await res.text();

  if (!res.ok) {
    if (body && typeof body === 'object' && Array.isArray((body as { detail?: unknown }).detail)) {
      const details = (body as { detail: Array<{ campo: string; mensagem: string }> }).detail;
      const summary = details.map((d) => `${d.campo}: ${d.mensagem}`).join(' · ');
      throw new ApiError(summary || `Erro HTTP ${res.status}`, res.status, details);
    }
    const msg =
      body && typeof body === 'object' && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : `Erro HTTP ${res.status}`;
    throw new ApiError(msg, res.status);
  }

  return body as T;
}

export const api = {
  health: () => request<{ status: string; versao: string }>('/api/health'),

  listProjects: () => request<ProjectSummary[]>('/api/projects'),

  createProject: (payload: { nome: string; fifa_path: string; meta_path: string }) =>
    request<{ id: string; nome: string; total_jogadores: number }>('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  openFifa14: (payload: {
    install_dir?: string;
    fifa_path?: string;
    meta_path?: string;
    lan_db_path?: string;
    project_name?: string;
    force_reimport?: boolean;
  }) =>
    request<OpenFifa14Result>('/api/projects/open-fifa14', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteProject: (projectId: string) =>
    request<{ deleted: boolean; id: string }>(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: 'DELETE',
    }),

  detectFifa14: () => request<SystemDetectResult>('/api/system/detect-fifa14'),

  browseFile: (payload: { kind: 'db' | 'xml' | 'folder' | 'lan'; initial_dir?: string }) =>
    request<BrowseFileResult>('/api/system/browse-file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  setCloseGuard: (payload: {
    should_confirm: boolean;
    has_unsaved: boolean;
    project_name: string;
    locale: string;
  }) =>
    request<{ ok: boolean }>('/api/system/close-guard', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  exitApp: () =>
    request<SystemExitResult>('/api/system/exit', {
      method: 'POST',
    }),

  openFolder: (payload: {
    target: 'projects' | 'backups' | 'exports' | 'documents_fifa' | 'project_assets' | 'custom';
    project_id?: string;
    path?: string;
  }) =>
    request<OpenFolderResult>('/api/system/open-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listPlayers: (
    projectId: string,
    params: { page: number; pageSize: number; search?: string; position?: number | null },
  ) => {
    const qs = new URLSearchParams({
      page: String(params.page),
      page_size: String(params.pageSize),
    });
    if (params.search && params.search.trim()) qs.set('search', params.search.trim());
    if (params.position !== null && params.position !== undefined) {
      qs.set('position', String(params.position));
    }
    return request<PlayersPage>(`/api/projects/${encodeURIComponent(projectId)}/players?${qs.toString()}`);
  },

  getPlayer: (projectId: string, playerId: number) =>
    request<PlayerDetail>(`/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`),

  updatePlayer: (projectId: string, playerId: number, patch: Record<string, unknown>) =>
    request<PlayerDetail>(`/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  uploadPlayerFace: (projectId: string, playerId: number, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ has_face: boolean; face_url: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/${playerId}/face`,
      { method: 'POST', body: form },
    );
  },

  deletePlayerFace: (projectId: string, playerId: number) =>
    request<{ deleted: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/${playerId}/face`,
      { method: 'DELETE' },
    ),

  batchImportMinifaces: (
    projectId: string,
    opts: {
      zipFile?: File | null;
      files?: File[];
      overwrite?: boolean;
      dryRun?: boolean;
      matchHeadassetid?: boolean;
    },
  ) => {
    const form = new FormData();
    if (opts.zipFile) {
      form.append('zip_file', opts.zipFile);
    } else if (opts.files && opts.files.length > 0) {
      for (const f of opts.files) {
        form.append('files', f, f.name);
      }
    }
    form.append('overwrite', String(opts.overwrite ?? true));
    form.append('dry_run', String(opts.dryRun ?? false));
    form.append('match_headassetid', String(opts.matchHeadassetid ?? true));
    return request<MinifaceBatchResult>(
      `/api/projects/${encodeURIComponent(projectId)}/players/faces/batch-import`,
      { method: 'POST', body: form },
    );
  },

  deletePlayer: (projectId: string, playerId: number) =>
    request<{ deleted: boolean; playerid: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`,
      { method: 'DELETE' },
    ),

  validateProject: (projectId: string) =>
    request<ValidationReport>(`/api/projects/${encodeURIComponent(projectId)}/validate`, {
      method: 'POST',
    }),

  scanCrashLogs: (projectId: string) =>
    request<CrashAnalysisResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/crash-logs`,
    ),

  analyzeCrashLog: (
    projectId: string,
    payload: { texto?: string; caminho_log?: string },
  ) =>
    request<CrashAnalysisResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/analyze-crash`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  uploadCrashLog: (projectId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<CrashAnalysisResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/analyze-crash/upload`,
      {
        method: 'POST',
        body: form,
      },
    );
  },

  autoFixCrashIssues: (projectId: string, codigos?: string[]) =>
    request<CrashAutoFixResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/crash-autofix`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(codigos ? { codigos } : {}),
      },
    ),

  listLangFiles: (projectId: string) =>
    request<LangFileInfo[]>(`/api/projects/${encodeURIComponent(projectId)}/lang/files`),

  listLangStrings: (
    projectId: string,
    params: {
      lang_db_path: string;
      search?: string;
      category?: string;
      only_modified?: boolean;
      page?: number;
      page_size?: number;
    },
  ) => {
    const qs = new URLSearchParams();
    qs.set('lang_db_path', params.lang_db_path);
    if (params.search) qs.set('search', params.search);
    if (params.category) qs.set('category', params.category);
    if (params.only_modified) qs.set('only_modified', 'true');
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    return request<LangStringsPage>(
      `/api/projects/${encodeURIComponent(projectId)}/lang/strings?${qs.toString()}`,
    );
  },

  saveLangString: (
    projectId: string,
    payload: {
      lang_db_path: string;
      hashid: number;
      new_text: string;
      stringid?: string;
      original_text?: string;
    },
  ) =>
    request<{ salvo?: boolean; removido?: boolean; hashid: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/lang/strings`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  deleteLangString: (projectId: string, hashid: number, langDbPath: string) =>
    request<{ removido: boolean; hashid: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/lang/strings/${hashid}?lang_db_path=${encodeURIComponent(langDbPath)}`,
      { method: 'DELETE' },
    ),

  syncLangStrings: (projectId: string, payload: { lang_db_path: string; apenas_modificados: boolean }) =>
    request<LangSyncResult>(`/api/projects/${encodeURIComponent(projectId)}/lang/sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getWorldSummary: (projectId: string) =>
    request<WorldSummary>(`/api/projects/${encodeURIComponent(projectId)}/world/summary`),

  syncWorldFromGame: (projectId: string, force = false) =>
    request<{ ok: boolean; stadiums: number; managers: number; formations: number; avisos?: string[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/world/sync?force=${force ? 'true' : 'false'}`,
      { method: 'POST' },
    ),

  listStadiums: (projectId: string, search = '') =>
    request<StadiumItem[]>(
      `/api/projects/${encodeURIComponent(projectId)}/world/stadiums?search=${encodeURIComponent(search)}`,
    ),

  createStadium: (projectId: string, payload: Partial<StadiumItem> & { name: string }) =>
    request<StadiumItem>(`/api/projects/${encodeURIComponent(projectId)}/world/stadiums`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateStadium: (projectId: string, stadiumid: number, payload: Partial<StadiumItem> & { name: string }) =>
    request<StadiumItem>(
      `/api/projects/${encodeURIComponent(projectId)}/world/stadiums/${stadiumid}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  assignStadiumToClub: (projectId: string, stadiumid: number, teamid: number) =>
    request<{ stadiumid: number; teamid: number; teamname: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/world/stadiums/${stadiumid}/assign-club`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ teamid }),
      },
    ),

  listManagers: (projectId: string, search = '') =>
    request<ManagerItem[]>(
      `/api/projects/${encodeURIComponent(projectId)}/world/managers?search=${encodeURIComponent(search)}`,
    ),

  createManager: (projectId: string, payload: Partial<ManagerItem>) =>
    request<ManagerItem>(`/api/projects/${encodeURIComponent(projectId)}/world/managers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateManager: (projectId: string, managerid: number, payload: Partial<ManagerItem>) =>
    request<ManagerItem>(
      `/api/projects/${encodeURIComponent(projectId)}/world/managers/${managerid}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  listFormations: (projectId: string, search = '') =>
    request<FormationItem[]>(
      `/api/projects/${encodeURIComponent(projectId)}/world/formations?search=${encodeURIComponent(search)}`,
    ),

  createFormation: (projectId: string, payload: Partial<FormationItem> & { formationname: string }) =>
    request<FormationItem>(`/api/projects/${encodeURIComponent(projectId)}/world/formations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateFormation: (
    projectId: string,
    formationid: number,
    payload: Partial<FormationItem> & { formationname: string },
  ) =>
    request<FormationItem>(
      `/api/projects/${encodeURIComponent(projectId)}/world/formations/${formationid}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  previewCsv: (projectId: string, file: File, mapping: Record<string, string>) => {
    const form = new FormData();
    form.append('file', file);
    form.append('mapping', JSON.stringify(mapping));
    return request<CsvPreviewResult>(`/api/projects/${encodeURIComponent(projectId)}/import/preview`, {
      method: 'POST',
      body: form,
    });
  },

  importCsv: (projectId: string, file: File, mapping: Record<string, string>) => {
    const form = new FormData();
    form.append('file', file);
    form.append('mapping', JSON.stringify(mapping));
    return request<CsvImportResult>(`/api/projects/${encodeURIComponent(projectId)}/import/csv`, {
      method: 'POST',
      body: form,
    });
  },

  generatePlayer: (
    projectId: string,
    payload: {
      nacionalidade: number | string;
      posicao: number;
      idade: number | null;
      nivel: 'promessa' | 'rotacao' | 'estrela';
      estilo_opcional?: string;
    },
  ) =>
    request<GeneratedPlayer>(`/api/projects/${encodeURIComponent(projectId)}/generate/player`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  generateBatch: (
    projectId: string,
    payload: {
      quantidade: number;
      distribuicao: { promessa: number; rotacao: number; estrela: number };
      nacionalidade?: number | string | null;
      posicao?: number | null;
    },
  ) =>
    request<{ quantidade: number; jogadores: GeneratedPlayer[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/generate/batch`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  commitGeneratedBatch: (projectId: string, jogadores: GeneratedPlayer[]) =>
    request<{ total_recebidos: number; criados: number; ignorados: number; playerids: number[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/generate/batch/commit`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jogadores }),
      },
    ),

  listNations: (projectId: string) =>
    request<NationItem[]>(`/api/projects/${encodeURIComponent(projectId)}/nations`),

  listLeagues: (projectId: string, search = '') => {
    const qs = search.trim() ? `?search=${encodeURIComponent(search.trim())}` : '';
    return request<LeagueItem[]>(`/api/projects/${encodeURIComponent(projectId)}/leagues${qs}`);
  },

  createLeague: (
    projectId: string,
    payload: {
      leagueid?: number;
      leaguename: string;
      leagueabbr?: string;
      nationid?: number | null;
      level?: number;
    },
  ) =>
    request<LeagueItem>(`/api/projects/${encodeURIComponent(projectId)}/leagues`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateLeague: (
    projectId: string,
    leagueId: number,
    payload: {
      leaguename?: string;
      leagueabbr?: string;
      nationid?: number | null;
      level?: number;
      display_name?: string;
      long_name?: string;
      use_default_3d_logo?: boolean;
      obj_win_promo?: number;
      obj_champions?: number;
      obj_europa?: number;
      obj_medium?: number;
      obj_relegation?: number;
    },
  ) =>
    request<LeagueItem>(`/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  swapLeagueIds: (projectId: string, leagueIdA: number, leagueIdB: number) =>
    request<{ swapped: boolean; a: number; b: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/leagues/swap-ids`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ league_id_a: leagueIdA, league_id_b: leagueIdB }),
      },
    ),

  tuneLeagueOverall: (projectId: string, leagueId: number, delta: 1 | -1) =>
    request<{ leagueid: number; delta: number; updated: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}/tune-overall`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ delta }),
      },
    ),

  uploadLeagueLogo: (projectId: string, leagueId: number, slot: 'main' | 'banner', file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ slot: string; has_logo: boolean; logo_url: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}/logo/${slot}`,
      { method: 'POST', body: form },
    );
  },

  deleteLeagueLogo: (projectId: string, leagueId: number, slot: 'main' | 'banner') =>
    request<{ deleted: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}/logo/${slot}`,
      { method: 'DELETE' },
    ),

  deleteLeague: (projectId: string, leagueId: number) =>
    request<{ deleted: boolean; leagueid: number; clubes_desvinculados: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}`,
      { method: 'DELETE' },
    ),

  listClubs: (
    projectId: string,
    params: { page: number; pageSize: number; search?: string; leagueId?: number | null },
  ) => {
    const qs = new URLSearchParams({
      page: String(params.page),
      page_size: String(params.pageSize),
    });
    if (params.search && params.search.trim()) qs.set('search', params.search.trim());
    if (params.leagueId !== null && params.leagueId !== undefined) {
      qs.set('league_id', String(params.leagueId));
    }
    return request<ClubsPage>(`/api/projects/${encodeURIComponent(projectId)}/clubs?${qs.toString()}`);
  },

  getClub: (projectId: string, teamId: number) =>
    request<ClubDetail>(`/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}`),

  createClub: (
    projectId: string,
    payload: {
      teamid?: number;
      teamname: string;
      teamnameabbr?: string;
      leagueid?: number | null;
      nationid?: number | null;
      transferbudget?: number;
      domesticprestige?: number;
      internationalprestige?: number;
    },
  ) =>
    request<ClubDetail>(`/api/projects/${encodeURIComponent(projectId)}/clubs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateClub: (
    projectId: string,
    teamId: number,
    payload: Record<string, unknown>,
  ) =>
    request<ClubDetail>(`/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  uploadClubExtraAsset: (projectId: string, teamId: number, slot: 'adboard' | 'flag', file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ slot: string; has_asset: boolean; url: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/asset/${slot}`,
      { method: 'POST', body: form },
    );
  },

  deleteClubExtraAsset: (projectId: string, teamId: number, slot: 'adboard' | 'flag') =>
    request<{ deleted: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/asset/${slot}`,
      { method: 'DELETE' },
    ),

  deleteClub: (projectId: string, teamId: number) =>
    request<{ deleted: boolean; teamid: number; jogadores_desvinculados: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}`,
      { method: 'DELETE' },
    ),

  updateKit: (
    projectId: string,
    teamId: number,
    kitType: KitType,
    payload: {
      color1: string;
      color2: string;
      color3: string;
      collar_type: number;
      pattern: KitPattern;
      number_color: string;
      name_color: string;
    },
  ) =>
    request<ClubKit>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/kits/${kitType}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  uploadKitImage: (projectId: string, teamId: number, kitType: KitType, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<ClubKit>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/kits/${kitType}/image`,
      { method: 'POST', body: form },
    );
  },

  deleteKitImage: (projectId: string, teamId: number, kitType: KitType) =>
    request<{ deleted: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/kits/${kitType}/image`,
      { method: 'DELETE' },
    ),

  uploadClubLogo: (projectId: string, teamId: number, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ has_logo: boolean; logo_url: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/logo`,
      { method: 'POST', body: form },
    );
  },

  deleteClubLogo: (projectId: string, teamId: number) =>
    request<{ deleted: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/logo`,
      { method: 'DELETE' },
    ),

  previewPatch: (projectId: string) =>
    request<PatchPreview>(`/api/projects/${encodeURIComponent(projectId)}/patch/preview`),

  applyPatch: (projectId: string, payload: { limpar_squads: boolean; rotulo_backup: string }) =>
    request<PatchApplyResult>(`/api/projects/${encodeURIComponent(projectId)}/patch/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  exportPatch: (projectId: string) =>
    request<PatchExportResult>(`/api/projects/${encodeURIComponent(projectId)}/patch/export`, {
      method: 'POST',
    }),

  listBackups: (projectId: string) =>
    request<BackupEntry[]>(`/api/projects/${encodeURIComponent(projectId)}/patch/backups`),

  restoreBackup: (projectId: string, backupId: string) =>
    request<BackupRestoreResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/backups/${encodeURIComponent(backupId)}/restore`,
      { method: 'POST' },
    ),

  scanBhFiles: (projectId: string, ignoreDb = true) =>
    request<BhScanResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/bh/scan?ignore_db=${String(ignoreDb)}`,
    ),

  regenerateBhFiles: (
    projectId: string,
    payload: {
      ignore_db: boolean;
      remove_conflicts: boolean;
      remove_corrupt: boolean;
      remove_duplicates: boolean;
      rebuild_from_big: boolean;
    },
  ) =>
    request<BhRegenerateResult>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/bh/regenerate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  listBhBackups: (projectId: string) =>
    request<BhBackupEntry[]>(`/api/projects/${encodeURIComponent(projectId)}/patch/bh/backups`),

  restoreBhBackup: (projectId: string, backupId: string) =>
    request<{ ok: boolean; backup_id: string; restaurados: number; removidos: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/patch/bh/backups/${encodeURIComponent(backupId)}/restore`,
      { method: 'POST' },
    ),

  listCompdataFiles: (projectId: string) =>
    request<CompdataFileSummary[]>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/files`,
    ),

  syncCompdataFromGame: (projectId: string, force = false) =>
    request<{ ok: boolean; importados: number; arquivos: CompdataFileSummary[]; mensagem: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/sync?force=${String(force)}`,
      { method: 'POST' },
    ),

  getCompdataFile: (projectId: string, filename: string) =>
    request<CompdataFileDetail>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/files/${encodeURIComponent(filename)}`,
    ),

  saveCompdataFile: (projectId: string, filename: string, content: string) =>
    request<CompdataFileDetail>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/files/${encodeURIComponent(filename)}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      },
    ),

  uploadCompdataFile: (projectId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<CompdataFileDetail>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/upload`,
      { method: 'POST', body: form },
    );
  },

  shiftCompdataSchedule: (projectId: string, payload: { day_delta: number; compobjid?: number | null }) =>
    request<CompdataFileDetail & { rodadas_alteradas?: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/schedule/shift`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  validateCompdata: (projectId: string) =>
    request<CompdataValidationResult>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/validate`,
    ),

  applyCompdata: (projectId: string) =>
    request<{ ok: boolean; aplicados: number; backup_id: string | null; pasta_destino?: string; mensagem: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/apply`,
      { method: 'POST' },
    ),

  listCompdataBackups: (projectId: string) =>
    request<CompdataBackupEntry[]>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/backups`,
    ),

  restoreCompdataBackup: (projectId: string, backupId: string) =>
    request<{ ok: boolean; backup_id: string; restaurados: number; removidos: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/compdata/backups/${encodeURIComponent(backupId)}/restore`,
      { method: 'POST' },
    ),

  exportModpack: async (
    projectId: string,
    payload: {
      nome: string;
      autor: string;
      descricao: string;
      incluir_jogadores: boolean;
      incluir_clubes_ligas: boolean;
      incluir_taticas: boolean;
      incluir_idioma: boolean;
      incluir_compdata: boolean;
      incluir_graficos: boolean;
    },
  ): Promise<{ filename: string; blob: Blob }> => {
    const res = await fetch(
      `/api/projects/${encodeURIComponent(projectId)}/modpack/export`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    );
    if (!res.ok) {
      let msg = `Erro ${res.status} ao exportar pacote do mod.`;
      try {
        const body = await res.json();
        const detail = body?.detail;
        if (Array.isArray(detail) && detail[0]?.mensagem) msg = detail[0].mensagem;
      } catch {
        // fallback message
      }
      throw new ApiError(msg, res.status);
    }
    const filename = res.headers.get('X-Modpack-Filename') || 'meu_mod.fifa14mod.zip';
    const blob = await res.blob();
    return { filename, blob };
  },

  importModpack: (
    projectId: string,
    file: File,
    opts: {
      dry_run: boolean;
      overwrite: boolean;
      incluir_jogadores: boolean;
      incluir_clubes_ligas: boolean;
      incluir_taticas: boolean;
      incluir_idioma: boolean;
      incluir_compdata: boolean;
      incluir_graficos: boolean;
    },
  ) => {
    const form = new FormData();
    form.append('file', file);
    form.append('dry_run', String(opts.dry_run));
    form.append('overwrite', String(opts.overwrite));
    form.append('incluir_jogadores', String(opts.incluir_jogadores));
    form.append('incluir_clubes_ligas', String(opts.incluir_clubes_ligas));
    form.append('incluir_taticas', String(opts.incluir_taticas));
    form.append('incluir_idioma', String(opts.incluir_idioma));
    form.append('incluir_compdata', String(opts.incluir_compdata));
    form.append('incluir_graficos', String(opts.incluir_graficos));
    return request<ModpackResult>(
      `/api/projects/${encodeURIComponent(projectId)}/modpack/import`,
      { method: 'POST', body: form },
    );
  },

  addSquadMember: (
    projectId: string,
    teamId: number,
    payload: { playerid: number; jerseynumber?: number; position?: number; is_captain?: boolean },
  ) =>
    request<{ added: boolean; teamid: number; playerid: number; jerseynumber: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/squad`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  updateSquadMember: (
    projectId: string,
    teamId: number,
    playerId: number,
    payload: { jerseynumber?: number; position?: number; is_captain?: boolean },
  ) =>
    request<{ updated: boolean; jerseynumber: number; position: number; is_captain: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/squad/${playerId}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  removeSquadMember: (projectId: string, teamId: number, playerId: number) =>
    request<{ removed: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}/squad/${playerId}`,
      { method: 'DELETE' },
    ),

  transferPlayer: (
    projectId: string,
    payload: {
      playerid: number;
      from_teamid?: number | null;
      to_teamid: number;
      jerseynumber?: number;
      position?: number;
      is_captain?: boolean;
    },
  ) =>
    request<{ transferred: boolean; playerid: number; to_teamid: number; jerseynumber: number | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/transfers`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  createManualPlayer: (
    projectId: string,
    payload: {
      firstname: string;
      lastname: string;
      commonname?: string;
      nationality: number;
      idade: number;
      preferredposition1: number;
      overallrating: number;
      potential: number;
      height: number;
      weight: number;
      preferredfoot: number;
      teamid?: number | null;
      jerseynumber?: number;
    },
  ) =>
    request<{ playerid: number; nome_completo: string; overallrating: number; teamid: number | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/manual`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  duplicatePlayer: (
    projectId: string,
    playerId: number,
    payload: { nome?: string; target_teamid?: number | null; copiar_clube?: boolean },
  ) =>
    request<{ playerid: number; nome_completo: string; overallrating: number; teamid: number | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/${playerId}/duplicate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  getHistory: (projectId: string, params?: { limit?: number; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.search && params.search.trim()) qs.set('search', params.search.trim());
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return request<HistoryResponse>(`/api/projects/${encodeURIComponent(projectId)}/history${q}`);
  },

  undoLast: (projectId: string) =>
    request<UndoResult>(`/api/projects/${encodeURIComponent(projectId)}/history/undo`, {
      method: 'POST',
    }),

  undoTo: (projectId: string, entryId: number) =>
    request<UndoResult>(
      `/api/projects/${encodeURIComponent(projectId)}/history/undo-to/${entryId}`,
      { method: 'POST' },
    ),
};

export interface NationItem {
  nationid: number;
  nationname: string;
}

export interface LeagueItem {
  leagueid: number;
  leaguename: string;
  leagueabbr: string;
  nationid: number | null;
  nation_name: string;
  level: number;
  is_custom: boolean;
  is_modified: boolean;
  club_count: number;
  display_name?: string;
  long_name?: string;
  use_default_3d_logo?: boolean;
  obj_win_promo?: number;
  obj_champions?: number;
  obj_europa?: number;
  obj_medium?: number;
  obj_relegation?: number;
  has_logo_main?: boolean;
  has_custom_logo_main?: boolean;
  logo_main_url?: string | null;
  has_logo_banner?: boolean;
  has_custom_logo_banner?: boolean;
  logo_banner_url?: string | null;
}

export type KitType = 'home' | 'away' | 'gk' | 'third';
export type KitPattern = 'solid' | 'stripes_v' | 'stripes_h' | 'sash' | 'halves' | 'sleeves';

export interface ClubKit {
  kit_type: KitType;
  color1: string;
  color2: string;
  color3: string;
  collar_type: number;
  pattern: KitPattern;
  number_color: string;
  name_color: string;
  has_image: boolean;
  image_url: string | null;
  has_game_kit?: boolean;
  game_frame_count?: number;
  game_frames?: Array<{ index: number; width: number; height: number }>;
  game_image_base_url?: string | null;
  is_modified: boolean;
}

export interface ClubSummary {
  teamid: number;
  teamname: string;
  teamnameabbr: string;
  leagueid: number | null;
  league_name: string;
  nationid: number | null;
  nation_name: string;
  assetid: number;
  homestadium: number | null;
  transferbudget: number;
  domesticprestige: number;
  internationalprestige: number;
  player_count: number;
  is_custom: boolean;
  is_modified: boolean;
  has_logo: boolean;
  has_custom_logo?: boolean;
  logo_url: string | null;
}

export interface ClubsPage {
  total: number;
  page: number;
  page_size: number;
  items: ClubSummary[];
}

export interface ClubDetail extends Omit<ClubSummary, 'player_count'> {
  display_name?: string;
  short_name?: string;
  full_name?: string;
  stadium_name?: string;
  manager_firstname?: string;
  manager_lastname?: string;
  color1?: string;
  color2?: string;
  color3?: string;
  objective?: string;
  highest_expected?: string;
  probable?: string;
  rivalteam?: number | null;
  balltype?: number;
  last_year_league?: number | null;
  last_year_pos?: number;
  last_year_champion?: boolean;
  traits?: Record<string, boolean>;
  has_adboard?: boolean;
  adboard_url?: string | null;
  has_flag?: boolean;
  flag_url?: string | null;
  kits: ClubKit[];
  squad: Array<{
    playerid: number;
    nome_completo: string;
    overallrating: number;
    posicao: number;
    squad_position?: number;
    jerseynumber: number;
    is_captain: boolean;
  }>;
}

export interface PlayerDetail {
  playerid: number;
  firstname: string;
  lastname: string;
  commonname: string;
  playerjerseyname: string;
  nationality: number;
  nation_name: string;
  birthdate: number;
  height: number;
  weight: number;
  preferredfoot: number;
  weakfootabilitytypecode: number;
  skillmoves: number;
  preferredposition1: number;
  preferredposition2: number;
  preferredposition3: number;
  preferredposition4: number;
  overallrating: number;
  potential: number;
  internationalrep: number;
  headassetid: number;
  headclasscode: number;
  hairtypecode: number;
  contractvaliduntil: number;
  is_custom: number;
  is_modified: number;
  has_face: boolean;
  has_custom_face?: boolean;
  face_url: string | null;
  team: {
    teamid: number;
    teamname: string;
    jerseynumber: number;
    position: number;
    is_captain: boolean;
    has_logo: boolean;
    has_custom_logo?: boolean;
    logo_url: string | null;
  } | null;
  raw_json: Record<string, unknown>;
  [key: string]: unknown;
}

export interface PatchPreview {
  source_db_path: string;
  source_meta_xml: string;
  source_exists: boolean;
  meta_exists: boolean;
  game_dir_exists?: boolean;
  sha256_alterado: boolean;
  last_patch_at: string | null;
  last_backup_path: string | null;
  docs_fifa_dir: string | null;
  arquivos_squad: Array<{ nome: string; caminho: string; tamanho_bytes: number }>;
  arquivos_bh: string[];
  validacao: ValidationReport;
  resumo: {
    jogadores_editados: number;
    jogadores_criados: number;
    jogadores_excluidos: number;
    nomes_novos: number;
    clubes_editados: number;
    clubes_criados: number;
    clubes_excluidos: number;
    vinculos_alterados?: number;
    ligas_editadas?: number;
    ligas_criadas?: number;
    ligas_excluidas?: number;
    ligas_modificadas: number;
    vinculos_liga_alterados?: number;
    logos_pendentes: number;
    kits_pendentes: number;
    rostos_pendentes?: number;
    graficos_pendentes?: number;
    idioma_pendentes?: number;
    estadios_modificados?: number;
    treinadores_modificados?: number;
    formacoes_modificadas?: number;
    total_operacoes: number;
  };
  itens: Array<{ tipo: string; entidade: string; detalhe: string }>;
  pode_aplicar: boolean;
}

export interface PatchApplyResult {
  aplicado: boolean;
  backup_id: string;
  backup_dir: string;
  operacoes: number;
  bytes: number;
  jogadores_verificados: number;
  graficos_aplicados?: number;
  bh_atualizados?: number;
  idiomas_aplicados?: number;
  squads_removidos: string[];
  arquivos_bh: string[];
  novo_sha256: string;
}

export interface PatchExportResult {
  exportado: boolean;
  arquivo: string;
  bytes: number;
  operacoes: number;
  graficos_exportados?: number;
  idiomas_exportados?: number;
  jogadores_verificados: number;
  sha256: string;
}

export interface BackupEntry {
  backup_id: string;
  project_id: string;
  label: string;
  created_at: string;
  source_db_path: string;
  source_sha256: string;
  file_size: number;
  archived_squad_files: Array<{ nome: string; origem: string }>;
  disponivel: boolean;
}

export interface BackupRestoreResult {
  restaurado: boolean;
  backup_id: string;
  destino: string;
  sha256: string;
  squads_restaurados: string[];
  graficos_restaurados?: number;
  idiomas_restaurados?: number;
}

export interface UndoEntry {
  id: number;
  action: string;
  entity_type: string;
  entity_id: number | null;
  summary: string;
  created_at: string;
  undone_at?: string | null;
  undone?: boolean;
  is_top?: boolean;
}

export interface AuditEntry {
  id: number;
  action: string;
  entity_type: string | null;
  entity_id: number | null;
  message: string;
  created_at: string;
}

export interface HistoryResponse {
  undo_available: boolean;
  undo_count: number;
  next_undo: UndoEntry | null;
  undo_items: UndoEntry[];
  audit_items: AuditEntry[];
}

export interface UndoResult {
  undone: boolean;
  id: number;
  action?: string;
  entity_type?: string;
  entity_id?: number | null;
  summary: string;
  reverted_count: number;
  undo_count: number;
  next_undo: UndoEntry | null;
}

export interface DetectedFifaInstall {
  install_dir: string;
  db_dir: string;
  fifa_path: string;
  meta_path: string;
  meta_exists: boolean;
  lan_dbs?: Array<{ name: string; path: string; label: string }>;
}

export interface SystemDetectResult {
  platform: string;
  is_windows: boolean;
  is_frozen: boolean;
  installs: DetectedFifaInstall[];
  documents_fifa_dir: string | null;
  projects_dir: string;
  backups_dir: string;
  exports_dir: string;
}

export interface BrowseFileResult {
  cancelled: boolean;
  unsupported: boolean;
  path: string | null;
  meta_path: string | null;
  fifa_path?: string | null;
  install_dir?: string | null;
  mensagem?: string;
}

export interface OpenFolderResult {
  opened: boolean;
  path: string;
  mensagem?: string;
}

export interface OpenFifa14Result {
  status: 'opened' | 'not_found' | 'multiple' | 'missing_meta';
  reused?: boolean;
  id?: string;
  nome?: string;
  total_jogadores?: number;
  fifa_path?: string;
  meta_path?: string;
  lan_db_path?: string | null;
  is_windows?: boolean;
  installs?: DetectedFifaInstall[];
  mensagem?: string;
}

export interface SystemExitResult {
  exited: boolean;
  in_desktop: boolean;
  mensagem?: string;
}

export interface MinifaceBatchItem {
  arquivo: string;
  playerid: number | null;
  nome_jogador: string;
  clube: string;
  match_by: 'playerid' | 'headassetid' | null;
  status:
    | 'importado'
    | 'substituido'
    | 'ignorado_existente'
    | 'sem_correspondencia'
    | 'duplicado'
    | 'invalido';
  detalhe: string;
  tamanho_bytes: number;
}

export interface MinifaceBatchResult {
  dry_run: boolean;
  resumo: {
    total_arquivos: number;
    combinados: number;
    importados: number;
    substituidos: number;
    ignorados_existente: number;
    sem_correspondencia: number;
    invalidos: number;
    duplicados_no_lote: number;
  };
  itens: MinifaceBatchItem[];
  itens_truncados: boolean;
}

export interface BhScanItem {
  nome: string;
  rel_bh: string | null;
  rel_big: string | null;
  status:
    | 'ok'
    | 'precisa_regenerar'
    | 'corrompido'
    | 'cabecalho_divergente'
    | 'sem_bh'
    | 'muito_grande'
    | 'erro_leitura';
  magic: string | null;
  endian: string | null;
  shift_bits: number;
  total_entradas: number;
  conflitos_soltos: number;
  corrompidas: number;
  duplicadas: number;
  tem_toc_big: boolean;
  big_bytes: number;
  bh_bytes: number;
  exemplos_conflitos: string[];
}

export interface BhScanResult {
  disponivel: boolean;
  game_dir: string | null;
  ignore_db?: boolean;
  mensagem?: string;
  arquivos_soltos: number;
  soltos_por_pasta: Record<string, number>;
  resumo: {
    total_bh: number;
    total_entradas: number;
    conflitos_soltos: number;
    corrompidas: number;
    duplicadas: number;
    sem_bh: number;
    precisam_regenerar: number;
  };
  arquivos: BhScanItem[];
}

export interface BhRegenerateResult {
  ok: boolean;
  alterado: boolean;
  backup_id: string | null;
  resumo: {
    arquivos_alterados: number;
    arquivos_criados: number;
    conflitos_removidos: number;
    corrompidas_removidas: number;
    duplicadas_removidas: number;
    reconstruidos_do_big: number;
  };
  detalhes: Array<{
    rel_bh: string;
    acao: string;
    entradas_finais: number;
    conflitos_removidos: number;
    corrompidas_removidas: number;
    duplicadas_removidas: number;
  }>;
  mensagem: string;
}

export interface BhBackupEntry {
  backup_id: string;
  created_at: string;
  total_arquivos: number;
  resumo: Record<string, number>;
}

export interface CompdataFileSummary {
  filename: string;
  source_origin: string;
  virtual_path: string;
  tamanho: number;
  linhas: number;
  is_modified: boolean;
  updated_at: string;
}

export interface CompdataFileDetail {
  filename: string;
  source_origin: string;
  virtual_path: string;
  original_content: string;
  content: string;
  is_modified: boolean;
  updated_at: string;
  parsed: {
    tipo: 'compobj' | 'settings' | 'schedule' | 'advancement' | 'initteams' | 'raw';
    total: number;
    itens: Array<Record<string, string | number | boolean | null>>;
  };
}

export interface CompdataValidationResult {
  carregado: boolean;
  resumo: {
    erros: number;
    avisos: number;
    arquivos_verificados: number;
  };
  diagnosticos: Array<{
    severidade: 'erro' | 'aviso';
    arquivo: string;
    codigo: string;
    mensagem: string;
  }>;
}

export interface CompdataBackupEntry {
  backup_id: string;
  created_at: string;
  total_arquivos: number;
  target_subdir: string;
}

export interface ModpackResult {
  ok: boolean;
  dry_run: boolean;
  manifest: {
    nome: string;
    autor: string;
    descricao: string;
    source_project: string;
    created_at: string;
    version: number;
  };
  resumo: {
    jogadores: number;
    nomes: number;
    vinculos: number;
    ligas: number;
    clubes: number;
    kits: number;
    escudos: number;
    estadios: number;
    treinadores: number;
    formacoes: number;
    textos_idioma: number;
    compdata: number;
    imagens: number;
  };
  mensagem: string;
}




