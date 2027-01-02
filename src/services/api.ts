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
