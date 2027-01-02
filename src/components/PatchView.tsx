import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Folder,
  HardDriveUpload,
  History,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  api,
  ApiError,
  type BackupEntry,
  type PatchApplyResult,
  type PatchExportResult,
  type PatchPreview,
} from '../services/api';
import { BhRegeneratorPanel } from './BhRegeneratorPanel';
import { CrashLogAnalyzer } from './CrashLogAnalyzer';
import { ModPackPanel } from './ModPackPanel';

interface PatchViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onApplied?: () => void;
}

const OP_LABELS: Record<string, string> = {
  jogador_criado: 'Novo jogador',
  jogador_editado: 'Jogador editado',
  jogador_excluido: 'Jogador excluído',
  clube_criado: 'Novo clube',
  clube_editado: 'Clube editado',
  clube_excluido: 'Clube excluído',
  liga_criada: 'Nova liga',
  liga_editada: 'Liga editada',
  liga_excluida: 'Liga excluída',
  vinculo_liga: 'Vínculo liga–clube',
  vinculo_criado: 'Transferência / entrada',
  vinculo_editado: 'Camisa / capitão',
  vinculo_excluido: 'Jogador liberado',
  escudo_clube: 'Escudo (.dds)',
  logo_liga: 'Logo liga (.dds)',
  kit_textura: 'Uniforme (.rx3)',
  rosto_jogador: 'Rosto 2D (.dds)',
  texto_idioma: 'Texto idioma (.db)',
  estadio_criado: 'Novo estádio',
  estadio_editado: 'Estádio editado',
  treinador_criado: 'Novo treinador',
  treinador_editado: 'Treinador editado',
  formacao_criada: 'Nova formação',
  formacao_editada: 'Formação / tática',
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function PatchView({ projectId, onNotify, onApplied }: PatchViewProps) {
  const [preview, setPreview] = useState<PatchPreview | null>(null);
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [cleanSquads, setCleanSquads] = useState(true);
  const [backupLabel, setBackupLabel] = useState('Backup automático pré-patch');

  const [confirmApply, setConfirmApply] = useState(false);
  const [applying, setApplying] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<BackupEntry | null>(null);
  const [restoring, setRestoring] = useState(false);

  const [lastResult, setLastResult] = useState<
    | { kind: 'apply'; data: PatchApplyResult }
    | { kind: 'export'; data: PatchExportResult }
    | null
  >(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [pv, bks] = await Promise.all([
        api.previewPatch(projectId),
        api.listBackups(projectId),
      ]);
      setPreview(pv);
      setBackups(bks);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao analisar alterações do patch.');
    } finally {
      setLoading(false);
    }
  }, [projectId, onNotify]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleApply = async () => {
    setApplying(true);
    setConfirmApply(false);
    try {
      const res = await api.applyPatch(projectId, {
        limpar_squads: cleanSquads,
        rotulo_backup: backupLabel.trim() || 'Backup automático pré-patch',
      });
      setLastResult({ kind: 'apply', data: res });
      onNotify(
        'success',
        `Patch aplicado com segurança (${res.operacoes} operação(ões), backup ${res.backup_id}).`,
      );
      onApplied?.();
      await loadAll();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Falha ao aplicar patch no jogo.');
    } finally {
      setApplying(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await api.exportPatch(projectId);
      setLastResult({ kind: 'export', data: res });
      onNotify('success', `Cópia segura exportada com ${res.operacoes} operação(ões).`);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Falha ao exportar cópia.');
    } finally {
      setExporting(false);
    }
  };

  const handleRestore = async () => {
    if (!restoreTarget) return;
    setRestoring(true);
    try {
      const res = await api.restoreBackup(projectId, restoreTarget.backup_id);
      const gfxNote =
        (res.graficos_restaurados ?? 0) > 0
          ? `, ${res.graficos_restaurados} gráfico(s)/.bh revertido(s)`
          : '';
      onNotify(
        'success',
        `Backup ${res.backup_id} restaurado com sucesso (${res.squads_restaurados.length} squad(s) devolvido(s)${gfxNote}).`,
      );
      setRestoreTarget(null);
      setLastResult(null);
      await loadAll();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao restaurar backup.');
    } finally {
      setRestoring(false);
    }
  };

  const handleOpenFolder = async (
    target: 'backups' | 'exports' | 'documents_fifa' | 'custom',
    extra?: { project_id?: string; path?: string },
  ) => {
    try {
      const res = await api.openFolder({ target, ...extra });
      if (res.opened) {
        onNotify('success', `Pasta aberta no Explorador: ${res.path}`);
      } else {
        try {
          await navigator.clipboard.writeText(res.path);
          onNotify('success', `Abertura direta só no Windows. Caminho copiado: ${res.path}`);
        } catch {
          onNotify('success', `${res.mensagem || 'Caminho:'} ${res.path}`);
        }
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Pasta ainda não encontrada neste PC.');
    }
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-3">
      <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
          <div>
            <h2 className="text-[13px] font-semibold text-[#1a1f26]">
              Patcher Seguro — Aplicar alterações no FIFA 14
            </h2>
            <p className="text-[11px] text-[#495057]">
              Backup verificado por SHA-256, validação prévia, gravação via t3db e proteção anti-crash
              para Modo Carreira.
            </p>
          </div>
          <button
            type="button"
            disabled={loading || applying || exporting}
            onClick={loadAll}
            className="inline-flex h-7 items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-3 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Atualizar prévia
          </button>
        </div>

        <div className="space-y-4 bg-white p-4 text-[12px]">
          {loading && !preview ? (
            <div className="py-10 text-center text-[#555]">Analisando diferenças do projeto...</div>
          ) : preview ? (
            <>
              {/* Resultado recente */}
              {lastResult && (
                <div className="border border-[#16a34a] bg-[#f0fdf4] p-3 text-[#166534]">
                  <div className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#16a34a]" />
                    <div className="space-y-1">
                      {lastResult.kind === 'apply' ? (
                        <>
                          <p className="font-semibold">
                            Patch aplicado com sucesso no FIFA 14 ({lastResult.data.operacoes}{' '}
                            operação(ões) · {lastResult.data.jogadores_verificados.toLocaleString('pt-BR')}{' '}
                            jogadores verificados
                            {(lastResult.data.graficos_aplicados ?? 0) > 0
                              ? ` · ${lastResult.data.graficos_aplicados} arquivo(s) gráfico(s) gravado(s)`
                              : ''}
                            ).
                          </p>
                          <p className="text-[11px]">
                            Backup salvo: <code className="font-mono">{lastResult.data.backup_dir}</code>
                          </p>
                          <button
                            type="button"
                            onClick={() => handleOpenFolder('custom', { path: lastResult.data.backup_dir })}
                            className="inline-flex h-6 items-center gap-1 border border-[#16a34a] bg-white px-2 text-[11px] font-medium text-[#166534] hover:bg-[#dcfce7]"
                          >
                            <Folder className="h-3 w-3" />
                            Abrir pasta do backup
                          </button>
                          {(lastResult.data.bh_atualizados ?? 0) > 0 && (
                            <p className="text-[11px]">
                              Índices <code>.bh</code> atualizados automaticamente (
                              {lastResult.data.bh_atualizados} arquivo(s)) para o FIFA 14 carregar os
                              escudos, kits, logos e rostos personalizados.
                            </p>
                          )}
                          {lastResult.data.squads_removidos.length > 0 && (
                            <p className="text-[11px]">
                              Elencos em cache limpos (arquivados no backup):{' '}
                              {lastResult.data.squads_removidos.join(', ')}
                            </p>
                          )}
                        </>
                      ) : (
                        <>
                          <p className="font-semibold">
                            Cópia patcheada gerada sem alterar o jogo original (
                            {lastResult.data.operacoes} operação(ões)
                            {(lastResult.data.graficos_exportados ?? 0) > 0
                              ? ` · ${lastResult.data.graficos_exportados} gráfico(s) .dds/.rx3`
                              : ''}
                            ).
                          </p>
                          <p className="break-all text-[11px]">
                            Arquivo: <code className="font-mono">{lastResult.data.arquivo}</code> (
                            {formatBytes(lastResult.data.bytes)})
                          </p>
                          <button
                            type="button"
                            onClick={() => handleOpenFolder('exports')}
                            className="inline-flex h-6 items-center gap-1 border border-[#16a34a] bg-white px-2 text-[11px] font-medium text-[#166534] hover:bg-[#dcfce7]"
                          >
                            <Folder className="h-3 w-3" />
                            Abrir pasta de exportados
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Alertas de status */}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div
                  className={`flex items-center gap-2 border px-3 py-2 ${
                    preview.source_exists && preview.meta_exists
                      ? 'border-[#16a34a]/70 bg-[#f0fdf4] text-[#166534]'
                      : 'border-[#dc2626] bg-[#fef2f2] text-[#991b1b]'
                  }`}
                >
                  {preview.source_exists && preview.meta_exists ? (
                    <ShieldCheck className="h-4 w-4 shrink-0" />
                  ) : (
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="font-semibold">
                      {preview.source_exists && preview.meta_exists
                        ? 'Banco do FIFA 14 localizado'
                        : 'Banco do FIFA 14 não encontrado neste PC'}
                    </div>
                    <div className="truncate font-mono text-[10px] opacity-80">
                      {preview.source_db_path}
                    </div>
                  </div>
                </div>

                <div
                  className={`flex items-center gap-2 border px-3 py-2 ${
                    preview.validacao.ok
                      ? 'border-[#16a34a]/70 bg-[#f0fdf4] text-[#166534]'
                      : 'border-[#dc2626] bg-[#fef2f2] text-[#991b1b]'
                  }`}
                >
                  {preview.validacao.ok ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  ) : (
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                  )}
                  <div>
                    <div className="font-semibold">
                      {preview.validacao.ok
                        ? 'Validação aprovada para patch'
                        : `Bloqueado: ${preview.validacao.erros.length} erro(s) crítico(s)`}
                    </div>
                    <div className="text-[11px] opacity-80">
                      {preview.validacao.avisos.length} aviso(s) · pressione F5 para ver detalhes
                    </div>
                  </div>
                </div>
              </div>

              {preview.sha256_alterado && (
                <div className="flex items-start gap-2 border border-[#d97706] bg-[#fffbeb] px-3 py-2 text-[#92400e]">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    Atenção: o arquivo <code>fifa_ng_db.db</code> na pasta do jogo mudou desde a
                    criação deste projeto. Um backup completo será criado antes de qualquer
                    gravação.
                  </span>
                </div>
              )}

              {/* Resumo numérico */}
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Jogadores alterados</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {preview.resumo.jogadores_editados +
                      preview.resumo.jogadores_criados +
                      preview.resumo.jogadores_excluidos}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.resumo.jogadores_editados} edit. · {preview.resumo.jogadores_criados}{' '}
                    novos · {preview.resumo.jogadores_excluidos} excl.
                  </div>
                </div>
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Ligas alteradas</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {preview.resumo.ligas_modificadas}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.resumo.ligas_editadas ?? preview.resumo.ligas_modificadas} edit. ·{' '}
                    {preview.resumo.ligas_criadas ?? 0} novas ·{' '}
                    {preview.resumo.ligas_excluidas ?? 0} excl.
                  </div>
                </div>
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Clubes alterados</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {preview.resumo.clubes_editados +
                      preview.resumo.clubes_criados +
                      preview.resumo.clubes_excluidos}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.resumo.clubes_editados} edit. · {preview.resumo.clubes_criados} novos ·{' '}
                    {preview.resumo.clubes_excluidos} excl.
                  </div>
                </div>
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Vínculos / nomes</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {(preview.resumo.vinculos_alterados ?? 0) +
                      (preview.resumo.vinculos_liga_alterados ?? 0)}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.resumo.vinculos_liga_alterados ?? 0} liga · {preview.resumo.nomes_novos}{' '}
                    nome(s)
                  </div>
                </div>
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Imagens (.dds/.rx3)</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {preview.resumo.graficos_pendentes ??
                      preview.resumo.logos_pendentes +
                        preview.resumo.kits_pendentes +
                        (preview.resumo.rostos_pendentes ?? 0)}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.resumo.logos_pendentes} logo · {preview.resumo.kits_pendentes} kit ·{' '}
                    {preview.resumo.rostos_pendentes ?? 0} rosto
                    {(preview.resumo.idioma_pendentes ?? 0) > 0
                      ? ` · ${preview.resumo.idioma_pendentes} idioma`
                      : ''}
                  </div>
                </div>
                <div className="border border-[#c8cdd3] bg-[#f8f9fa] px-3 py-2">
                  <div className="text-[11px] text-[#555]">Squads em cache</div>
                  <div className="font-mono text-[16px] font-semibold text-[#111]">
                    {preview.arquivos_squad.length}
                  </div>
                  <div className="text-[10px] text-[#666]">
                    {preview.docs_fifa_dir ? 'Documentos/FIFA 14' : 'pasta não detectada'}
                  </div>
                </div>
              </div>

              {(preview.resumo.graficos_pendentes ?? 0) > 0 && (
                <div
                  className={`border px-3 py-2 text-[11px] ${
                    preview.game_dir_exists === false
                      ? 'border-[#d97706] bg-[#fffbeb] text-[#92400e]'
                      : 'border-[#0078d7]/40 bg-[#f0f7fe] text-[#003c74]'
                  }`}
                >
                  {preview.game_dir_exists === false ? (
                    <>
                      <strong>Atenção:</strong> pasta <code>Game</code> do FIFA 14 não detectada
                      para gravar os gráficos personalizados (use &ldquo;Exportar cópia segura&rdquo;
                      ou aponte um projeto dentro da pasta do jogo).
                    </>
                  ) : (
                    <>
                      <strong>Gráficos prontos para gravação:</strong> {preview.resumo.logos_pendentes}{' '}
                      escudo(s)/logo(s), {preview.resumo.kits_pendentes} uniforme(s) e{' '}
                      {preview.resumo.rostos_pendentes ?? 0} rosto(s) serão convertidos para{' '}
                      <code>.dds</code> e <code>.rx3</code> em <code>Game/data</code> com
                      desbloqueio automático dos arquivos <code>.bh</code> e backup completo.
                    </>
                  )}
                </div>
              )}

              {/* Lista de alterações pendentes */}
              <fieldset className="border border-[#c5cbd3] p-3">
                <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                  Alterações pendentes ({preview.resumo.total_operacoes})
                </legend>
                {preview.itens.length === 0 ? (
                  <p className="py-4 text-center text-[#555]">
                    Nenhuma alteração pendente desde o último patch. Edite jogadores, ligas, clubes
                    ou envie imagens personalizadas para preparar um novo patch.
                  </p>
                ) : (
                  <div className="max-h-56 overflow-auto border border-[#d0d5db]">
                    <table className="w-full border-collapse text-left text-[11px]">
                      <thead className="sticky top-0 bg-[#eceff2] font-semibold text-[#222]">
                        <tr>
                          <th className="w-36 border-b border-r border-[#c8cdd3] px-2.5 py-1">
                            Operação
                          </th>
                          <th className="w-48 border-b border-r border-[#c8cdd3] px-2.5 py-1">
                            Alvo
                          </th>
                          <th className="border-b border-[#c8cdd3] px-2.5 py-1">Detalhes</th>
                        </tr>
                      </thead>
                      <tbody>
                        {preview.itens.map((it, i) => (
                          <tr
                            key={i}
                            className={i % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}
                          >
                            <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#111]">
                              {OP_LABELS[it.tipo] ?? it.tipo}
                            </td>
                            <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[#333]">
                              {it.entidade}
                            </td>
                            <td className="border-b border-[#e2e6ea] px-2.5 py-1 text-[#495057]">
                              {it.detalhe}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </fieldset>

              {/* Opções anti-crash e botões de ação */}
              <fieldset className="space-y-3 border border-[#c5cbd3] bg-[#f8f9fa] p-3">
                <legend className="px-1.5 text-[11px] font-semibold text-[#333]">
                  Opções de segurança antes de aplicar
                </legend>
                <label className="flex items-start gap-2 text-[12px] text-[#222]">
                  <input
                    type="checkbox"
                    checked={cleanSquads}
                    onChange={(e) => setCleanSquads(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    Arquivar e limpar arquivos de elenco (<code>Squads*</code>) em{' '}
                    <code>Documentos/FIFA 14</code> (recomendado para evitar crash no Modo Carreira;
                    saves de Carreira nunca são apagados).
                  </span>
                </label>

                <div className="flex flex-wrap items-center gap-2">
                  <label htmlFor="backup-label" className="text-[12px] font-medium text-[#222]">
                    Rótulo do backup:
                  </label>
                  <input
                    id="backup-label"
                    type="text"
                    maxLength={120}
                    value={backupLabel}
                    onChange={(e) => setBackupLabel(e.target.value)}
                    className="h-7 min-w-[240px] flex-1 max-w-md border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[#d8dde3] pt-3">
                  <button
                    type="button"
                    disabled={!preview.pode_aplicar || applying || exporting}
                    onClick={handleExport}
                    className="inline-flex h-8 items-center gap-1.5 border border-[#adadad] bg-[#e1e1e1] px-4 text-[12px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    {exporting ? 'Exportando...' : 'Exportar cópia segura'}
                  </button>
                  <button
                    type="button"
                    disabled={!preview.pode_aplicar || applying || exporting}
                    onClick={() => setConfirmApply(true)}
                    className="inline-flex h-8 items-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-4 text-[12px] font-semibold text-white hover:bg-[#0063b1] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <HardDriveUpload className="h-3.5 w-3.5" />
                    {applying ? 'Aplicando patch...' : 'Aplicar patch no FIFA 14'}
                  </button>
                </div>
              </fieldset>
            </>
          ) : null}
        </div>
      </div>

      {/* Analisador de Crash & Modo Carreira */}
      <CrashLogAnalyzer
        projectId={projectId}
        compact
        onNotify={onNotify}
        onFixed={() => void loadAll()}
      />

      {/* Regenerador Completo de Arquivos .bh */}
      <BhRegeneratorPanel
        projectId={projectId}
        onNotify={onNotify}
        onRegenerated={() => void loadAll()}
      />

      {/* Exportar / Importar Pacote do Mod */}
      <ModPackPanel
        projectId={projectId}
        onNotify={onNotify}
        onImported={() => {
          void loadAll();
          onApplied?.();
        }}
      />

      {/* Painel de Backups e Rollback */}
      <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1a1f26]">
            <History className="h-4 w-4 text-[#3c4856]" />
            Backups salvos e Restauração rápida (Rollback)
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => handleOpenFolder('backups', { project_id: projectId })}
              className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            >
              <Folder className="h-3 w-3" />
              Abrir pasta de Backups
            </button>
            <button
              type="button"
              onClick={() => handleOpenFolder('exports')}
              className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            >
              <Folder className="h-3 w-3" />
              Exportados
            </button>
            <button
              type="button"
              onClick={() => handleOpenFolder('documents_fifa')}
              className="inline-flex h-6 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
            >
              <Folder className="h-3 w-3" />
              Documentos / FIFA 14
            </button>
          </div>
        </div>
        <div className="bg-white p-4 text-[12px]">
          {backups.length === 0 ? (
            <p className="py-4 text-center text-[#555]">
              Nenhum backup criado ainda. Um backup completo é feito automaticamente antes de cada
              patch aplicado.
            </p>
          ) : (
            <div className="overflow-auto border border-[#d0d5db]">
              <table className="w-full border-collapse text-left text-[12px]">
                <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                  <tr>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Data</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Rótulo</th>
                    <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">
                      Tamanho
                    </th>
                    <th className="w-24 border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">
                      Squads
                    </th>
                    <th className="w-28 border-b border-[#c8cdd3] px-2 py-1.5 text-center">Ação</th>
                  </tr>
                </thead>
                <tbody>
                  {backups.map((bk, idx) => (
                    <tr
                      key={bk.backup_id}
                      className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}
                    >
                      <td className="whitespace-nowrap border-b border-r border-[#e2e6ea] px-2.5 py-1 font-mono text-[11px] text-[#333]">
                        {bk.created_at.replace('T', ' ')}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-[#111]">
                        {bk.label}
                        <span className="ml-2 font-mono text-[10px] text-[#666]">
                          {bk.source_sha256.slice(0, 10)}…
                        </span>
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[11px]">
                        {formatBytes(bk.file_size)}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono text-[11px]">
                        {bk.archived_squad_files.length}
                      </td>
                      <td className="border-b border-[#e2e6ea] px-2 py-1 text-center">
                        <button
                          type="button"
                          disabled={!bk.disponivel || restoring}
                          onClick={() => setRestoreTarget(bk)}
                          className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-0.5 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-45"
                        >
                          <RotateCcw className="h-3 w-3" />
                          Restaurar
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Confirmar aplicação do patch */}
      {confirmApply && preview && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar aplicação do patch"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Confirmar aplicação no FIFA 14
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p>
                Certifique-se de que o <strong>FIFA 14 está fechado</strong> antes de continuar.
              </p>
              <p>
                O programa criará um backup verificado e aplicará{' '}
                <strong>{preview.resumo.total_operacoes} operação(ões)</strong> em{' '}
                <code className="break-all font-mono text-[11px]">{preview.source_db_path}</code>.
              </p>
              {cleanSquads && preview.arquivos_squad.length > 0 && (
                <p className="text-[#92400e]">
                  {preview.arquivos_squad.length} arquivo(s) de elenco em cache serão arquivados e
                  limpos de <code>Documentos/FIFA 14</code>.
                </p>
              )}
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setConfirmApply(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={handleApply}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1]"
                >
                  Confirmar e aplicar
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Confirmar restauração de backup */}
      {restoreTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar restauração de backup"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f0f0f0] shadow-lg">
            <div className="border-b border-[#c5cbd3] bg-white px-3 py-2 text-[12px] font-semibold text-[#1a1a1a]">
              Restaurar backup
            </div>
            <div className="space-y-2 p-4 text-[12px] leading-relaxed text-[#222]">
              <p>
                Restaurar o backup <strong>{restoreTarget.label}</strong> de{' '}
                <span className="font-mono">{restoreTarget.created_at.replace('T', ' ')}</span>?
              </p>
              <p className="text-[#495057]">
                A integridade SHA-256 será verificada antes de substituir o banco do jogo. Se havia
                arquivos de elenco arquivados neste backup, eles também serão restaurados.
              </p>
              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  disabled={restoring}
                  onClick={() => setRestoreTarget(null)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-4 py-1 text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={restoring}
                  onClick={handleRestore}
                  className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  {restoring ? 'Restaurando...' : 'Restaurar agora'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
