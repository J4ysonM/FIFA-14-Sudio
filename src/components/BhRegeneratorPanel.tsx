import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  RefreshCw,
  RotateCcw,
  Wrench,
} from 'lucide-react';
import {
  api,
  ApiError,
  type BhBackupEntry,
  type BhRegenerateResult,
  type BhScanItem,
  type BhScanResult,
} from '../services/api';

interface BhRegeneratorPanelProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onRegenerated?: () => void;
}

const STATUS_META: Record<BhScanItem['status'], { label: string; cls: string }> = {
  ok: { label: 'OK', cls: 'border-[#86efac] bg-[#dcfce7] text-[#166534]' },
  precisa_regenerar: {
    label: 'Regenerar',
    cls: 'border-[#fcd34d] bg-[#fef3c7] text-[#92400e]',
  },
  cabecalho_divergente: {
    label: 'Cabeçalho',
    cls: 'border-[#fcd34d] bg-[#fef3c7] text-[#92400e]',
  },
  corrompido: {
    label: 'Corrompido',
    cls: 'border-[#fca5a5] bg-[#fee2e2] text-[#991b1b]',
  },
  sem_bh: { label: 'Sem .bh', cls: 'border-[#93c5fd] bg-[#dbeafe] text-[#1e40af]' },
  muito_grande: {
    label: 'Acima do limite',
    cls: 'border-[#cbd5e1] bg-[#f1f5f9] text-[#475569]',
  },
  erro_leitura: {
    label: 'Erro leitura',
    cls: 'border-[#fca5a5] bg-[#fee2e2] text-[#991b1b]',
  },
};

export function BhRegeneratorPanel({
  projectId,
  onNotify,
  onRegenerated,
}: BhRegeneratorPanelProps) {
  const [scan, setScan] = useState<BhScanResult | null>(null);
  const [backups, setBackups] = useState<BhBackupEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<BhRegenerateResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [ignoreDb, setIgnoreDb] = useState(true);
  const [removeConflicts, setRemoveConflicts] = useState(true);
  const [removeCorrupt, setRemoveCorrupt] = useState(true);
  const [removeDuplicates, setRemoveDuplicates] = useState(true);
  const [rebuildFromBig, setRebuildFromBig] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const loadStatus = useCallback(
    async (ignoreDbOpt = ignoreDb) => {
      setLoading(true);
      setError(null);
      try {
        const [scanRes, bkpRes] = await Promise.all([
          api.scanBhFiles(projectId, ignoreDbOpt),
          api.listBhBackups(projectId),
        ]);
        setScan(scanRes);
        setBackups(bkpRes);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Erro ao inspecionar arquivos .bh.');
      } finally {
        setLoading(false);
      }
    },
    [projectId, ignoreDb],
  );

  useEffect(() => {
    void loadStatus(ignoreDb);
  }, [loadStatus, ignoreDb]);

  const handleRegenerate = async () => {
    setConfirmOpen(false);
    setRunning(true);
    setError(null);
    setLastResult(null);
    try {
      const res = await api.regenerateBhFiles(projectId, {
        ignore_db: ignoreDb,
        remove_conflicts: removeConflicts,
        remove_corrupt: removeCorrupt,
        remove_duplicates: removeDuplicates,
        rebuild_from_big: rebuildFromBig,
      });
      setLastResult(res);
      onNotify('success', res.mensagem);
      onRegenerated?.();
      await loadStatus(ignoreDb);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Falha ao regenerar arquivos .bh.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setRunning(false);
    }
  };

  const handleRestore = async (backupId: string) => {
    setRestoringId(backupId);
    setError(null);
    try {
      const res = await api.restoreBhBackup(projectId, backupId);
      onNotify(
        'success',
        `Backup .bh restaurado (${res.restaurados} restaurado(s), ${res.removidos} removido(s)).`,
      );
      onRegenerated?.();
      await loadStatus(ignoreDb);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Falha ao restaurar backup .bh.';
      setError(msg);
      onNotify('error', msg);
    } finally {
      setRestoringId(null);
    }
  };

  const folderEntries = Object.entries(scan?.soltos_por_pasta ?? {}).sort((a, b) => b[1] - a[1]);

  return (
    <div className="border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1a1f26]">
          <Database className="h-4 w-4 text-[#005a9e]" />
          Regenerador Completo de Arquivos .bh
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={loading || running}
            onClick={() => void loadStatus(ignoreDb)}
            className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2.5 py-1 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            {loading ? 'Analisando...' : 'Analisar .bh'}
          </button>
          <button
            type="button"
            disabled={loading || running || !scan?.disponivel}
            onClick={() => setConfirmOpen(true)}
            className="inline-flex items-center gap-1 border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[11px] font-medium text-white hover:bg-[#15803d] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Wrench className="h-3.5 w-3.5" />
            {running ? 'Regenerando...' : 'Regenerar .bh agora'}
          </button>
        </div>
      </div>

      <div className="space-y-3 bg-white p-4 text-[12px]">
        {error && (
          <div className="flex items-start gap-2 border border-[#d69e9e] bg-[#fdf2f2] px-3 py-2 text-[#991b1b]">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {scan && !scan.disponivel ? (
          <div className="border border-[#d0d5db] bg-[#f8f9fa] px-3 py-2 text-[#4b5563]">
            {scan.mensagem || 'Pasta do FIFA 14 não encontrada neste computador.'}
          </div>
        ) : (
          <>
            {/* Resumo */}
            {scan && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                <div className="border border-[#d0d5db] bg-[#f8f9fa] px-2.5 py-1.5 text-center">
                  <div className="font-mono text-[15px] font-semibold text-[#111]">
                    {scan.resumo.total_bh}
                  </div>
                  <div className="text-[10px] text-[#555]">Arquivos .bh</div>
                </div>
                <div className="border border-[#d0d5db] bg-[#f8f9fa] px-2.5 py-1.5 text-center">
                  <div className="font-mono text-[15px] font-semibold text-[#111]">
                    {scan.resumo.total_entradas.toLocaleString('pt-BR')}
                  </div>
                  <div className="text-[10px] text-[#555]">Entradas</div>
                </div>
                <div className="border border-[#d0d5db] bg-[#f8f9fa] px-2.5 py-1.5 text-center">
                  <div className="font-mono text-[15px] font-semibold text-[#005a9e]">
                    {scan.arquivos_soltos.toLocaleString('pt-BR')}
                  </div>
                  <div className="text-[10px] text-[#555]">Soltos em data/</div>
                </div>
                <div
                  className={`border px-2.5 py-1.5 text-center ${
                    scan.resumo.conflitos_soltos > 0
                      ? 'border-[#fcd34d] bg-[#fffbeb]'
                      : 'border-[#86efac] bg-[#f0fdf4]'
                  }`}
                >
                  <div
                    className={`font-mono text-[15px] font-semibold ${
                      scan.resumo.conflitos_soltos > 0 ? 'text-[#92400e]' : 'text-[#166534]'
                    }`}
                  >
                    {scan.resumo.conflitos_soltos}
                  </div>
                  <div className="text-[10px] text-[#555]">Conflitos</div>
                </div>
                <div
                  className={`border px-2.5 py-1.5 text-center ${
                    scan.resumo.corrompidas + scan.resumo.duplicadas > 0
                      ? 'border-[#fca5a5] bg-[#fef2f2]'
                      : 'border-[#d0d5db] bg-[#f8f9fa]'
                  }`}
                >
                  <div
                    className={`font-mono text-[15px] font-semibold ${
                      scan.resumo.corrompidas + scan.resumo.duplicadas > 0
                        ? 'text-[#991b1b]'
                        : 'text-[#111]'
                    }`}
                  >
                    {scan.resumo.corrompidas + scan.resumo.duplicadas}
                  </div>
                  <div className="text-[10px] text-[#555]">Inválidas/Dup.</div>
                </div>
                <div
                  className={`border px-2.5 py-1.5 text-center ${
                    scan.resumo.sem_bh > 0
                      ? 'border-[#93c5fd] bg-[#eff6ff]'
                      : 'border-[#d0d5db] bg-[#f8f9fa]'
                  }`}
                >
                  <div className="font-mono text-[15px] font-semibold text-[#1e40af]">
                    {scan.resumo.sem_bh}
                  </div>
                  <div className="text-[10px] text-[#555]">.big sem .bh</div>
                </div>
              </div>
            )}

            {/* Opções */}
            <div className="grid grid-cols-1 gap-2 border border-[#d0d5db] bg-[#f5f6f7] p-2.5 text-[11px] text-[#222] sm:grid-cols-2 lg:grid-cols-3">
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={removeConflicts}
                  onChange={(e) => setRemoveConflicts(e.target.checked)}
                />
                Remover hashes conflitantes com arquivos soltos
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={removeCorrupt}
                  onChange={(e) => setRemoveCorrupt(e.target.checked)}
                />
                Remover entradas fora dos limites do .big
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={removeDuplicates}
                  onChange={(e) => setRemoveDuplicates(e.target.checked)}
                />
                Deduplicar hashes repetidos
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={ignoreDb}
                  onChange={(e) => setIgnoreDb(e.target.checked)}
                />
                Ignorar pasta <code>data/db</code> (recomendado)
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5 sm:col-span-2">
                <input
                  type="checkbox"
                  checked={rebuildFromBig}
                  onChange={(e) => setRebuildFromBig(e.target.checked)}
                />
                Reconstruir .bh do zero a partir do TOC interno do .big (avançado — use se o .bh estiver corrompido)
              </label>
            </div>

            {folderEntries.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#4b5563]">
                <span className="font-medium text-[#222]">Arquivos soltos por pasta:</span>
                {folderEntries.map(([folder, count]) => (
                  <span
                    key={folder}
                    className="border border-[#d0d5db] bg-[#f8f9fa] px-1.5 py-0.5 font-mono text-[10px]"
                  >
                    data/{folder}: {count}
                  </span>
                ))}
              </div>
            )}

            {lastResult && (
              <div className="flex items-start gap-2 border border-[#86efac] bg-[#f0fdf4] px-3 py-2 text-[#166534]">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <div className="space-y-0.5">
                  <div className="font-medium">{lastResult.mensagem}</div>
                  {lastResult.alterado && (
                    <div className="text-[11px]">
                      Conflitos removidos: <strong>{lastResult.resumo.conflitos_removidos}</strong> ·{' '}
                      Inválidas removidas: <strong>{lastResult.resumo.corrompidas_removidas}</strong> ·{' '}
                      Duplicadas removidas: <strong>{lastResult.resumo.duplicadas_removidas}</strong> ·{' '}
                      Reconstruídos do .big: <strong>{lastResult.resumo.reconstruidos_do_big}</strong>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Tabela de arquivos .bh/.big */}
            {scan && scan.arquivos.length > 0 && (
              <div className="max-h-56 overflow-y-auto border border-[#c5cbd3]">
                <table className="w-full border-collapse text-[11px]">
                  <thead className="sticky top-0 bg-[#e9edf2] text-left text-[#222]">
                    <tr>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Arquivo</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Formato</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 text-right font-semibold">Entradas</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 text-right font-semibold">Conflitos</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 text-right font-semibold">Inv./Dup.</th>
                      <th className="border-b border-[#c5cbd3] px-2 py-1 font-semibold">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scan.arquivos.map((it) => {
                      const meta = STATUS_META[it.status];
                      return (
                        <tr
                          key={it.rel_bh || it.rel_big || it.nome}
                          className="border-b border-[#e5e7eb] odd:bg-white even:bg-[#f9fafb]"
                        >
                          <td className="px-2 py-1">
                            <div className="font-mono text-[10px] text-[#111]">
                              {it.rel_bh || it.nome}
                            </div>
                            {it.exemplos_conflitos.length > 0 && (
                              <div className="text-[10px] text-[#666]">
                                ex.: {it.exemplos_conflitos.slice(0, 2).join(', ')}
                              </div>
                            )}
                          </td>
                          <td className="px-2 py-1 font-mono text-[10px] text-[#444]">
                            {it.magic || '—'}
                            {it.shift_bits ? ' (<<4)' : ''}
                          </td>
                          <td className="px-2 py-1 text-right font-mono text-[#222]">
                            {it.total_entradas.toLocaleString('pt-BR')}
                          </td>
                          <td
                            className={`px-2 py-1 text-right font-mono ${
                              it.conflitos_soltos > 0 ? 'font-semibold text-[#92400e]' : 'text-[#555]'
                            }`}
                          >
                            {it.conflitos_soltos}
                          </td>
                          <td
                            className={`px-2 py-1 text-right font-mono ${
                              it.corrompidas + it.duplicadas > 0
                                ? 'font-semibold text-[#991b1b]'
                                : 'text-[#555]'
                            }`}
                          >
                            {it.corrompidas + it.duplicadas}
                          </td>
                          <td className="px-2 py-1">
                            <span
                              className={`inline-block whitespace-nowrap border px-1.5 py-0.5 text-[10px] font-medium ${meta.cls}`}
                            >
                              {meta.label}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {/* Backups de .bh para rollback rápido */}
            {backups.length > 0 && (
              <div className="border border-[#d0d5db] bg-[#f8f9fa] p-2.5">
                <div className="mb-1.5 text-[11px] font-semibold text-[#222]">
                  Backups do Regenerador .bh (restauração rápida)
                </div>
                <div className="space-y-1">
                  {backups.slice(0, 5).map((b) => (
                    <div
                      key={b.backup_id}
                      className="flex flex-wrap items-center justify-between gap-2 border border-[#d8dde3] bg-white px-2.5 py-1 text-[11px]"
                    >
                      <div className="font-mono text-[10px] text-[#333]">
                        {b.backup_id} · {b.created_at.replace('T', ' ')} · {b.total_arquivos} arq.
                      </div>
                      <button
                        type="button"
                        disabled={Boolean(restoringId) || running}
                        onClick={() => void handleRestore(b.backup_id)}
                        className="inline-flex items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 py-0.5 text-[10px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb] disabled:opacity-50"
                      >
                        <RotateCcw className="h-3 w-3" />
                        {restoringId === b.backup_id ? 'Restaurando...' : 'Restaurar .bh'}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Modal de confirmação */}
      {confirmOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar regeneração de .bh"
        >
          <div className="w-full max-w-md border border-[#7a8694] bg-[#f5f6f7] shadow-xl">
            <div className="border-b border-[#c5cbd3] bg-[#e9edf2] px-3 py-2 text-[12px] font-semibold text-[#1a1f26]">
              Confirmar regeneração de .bh
            </div>
            <div className="space-y-2.5 bg-white p-4 text-[12px] text-[#222]">
              <p>
                Um backup verificado por SHA-256 será criado automaticamente antes de alterar qualquer
                arquivo <strong>.bh</strong> do FIFA 14.
              </p>
              {rebuildFromBig && (
                <p className="border border-[#fcd34d] bg-[#fffbeb] px-2.5 py-1.5 text-[11px] text-[#92400e]">
                  Atenção: o modo avançado de reconstrução pelo TOC do .big recriará os índices do
                  zero para todo arquivo .big compatível.
                </p>
              )}
              <div className="flex justify-end gap-2 border-t border-[#e5e7eb] pt-2.5">
                <button
                  type="button"
                  onClick={() => setConfirmOpen(false)}
                  className="border border-[#adadad] bg-[#e1e1e1] px-3 py-1 text-[12px] text-[#111] hover:bg-[#d5d5d5]"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={() => void handleRegenerate()}
                  className="border border-[#15803d] bg-[#16a34a] px-3 py-1 text-[12px] font-medium text-white hover:bg-[#15803d]"
                >
                  Criar backup e regenerar
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
