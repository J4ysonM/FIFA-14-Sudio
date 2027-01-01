/**
 * Cliente HTTP tipado para a API FastAPI do FIFA 14 Studio (`/api/*`).
 */

export interface ProjectSummary {
  id: string;
  nome: string;
  caminho: string;
  criado_em: string | null;
  fifa_path: string | null;
}

export interface PlayerGridItem {
  playerid: number;
  nome_completo: string;
  overallrating: number;
  potential: number;
  posicao: number;
  nacionalidade: string;
  time_principal: string | null;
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
    request<Record<string, unknown>>(`/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`),

  updatePlayer: (projectId: string, playerId: number, patch: Record<string, number>) =>
    request<Record<string, unknown>>(`/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deletePlayer: (projectId: string, playerId: number) =>
    request<{ deleted: boolean; playerid: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/players/${playerId}`,
      { method: 'DELETE' },
    ),

  validateProject: (projectId: string) =>
    request<ValidationReport>(`/api/projects/${encodeURIComponent(projectId)}/validate`, {
      method: 'POST',
    }),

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
    },
  ) =>
    request<LeagueItem>(`/api/projects/${encodeURIComponent(projectId)}/leagues/${leagueId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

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
    payload: {
      teamname?: string;
      teamnameabbr?: string;
      leagueid?: number | null;
      nationid?: number | null;
      transferbudget?: number;
      domesticprestige?: number;
      internationalprestige?: number;
    },
  ) =>
    request<ClubDetail>(`/api/projects/${encodeURIComponent(projectId)}/clubs/${teamId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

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
  logo_url: string | null;
}

export interface ClubsPage {
  total: number;
  page: number;
  page_size: number;
  items: ClubSummary[];
}

export interface ClubDetail extends Omit<ClubSummary, 'player_count'> {
  kits: ClubKit[];
  squad: Array<{
    playerid: number;
    nome_completo: string;
    overallrating: number;
    posicao: number;
    jerseynumber: number;
    is_captain: boolean;
  }>;
}
