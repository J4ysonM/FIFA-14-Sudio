import { useCallback, useEffect, useState } from 'react';
import {
  formatFoot,
  formatPosition,
  NATION_OPTIONS,
  POSITION_FULL_OPTIONS,
} from '../lib/fifa';
import { api, ApiError, type GeneratedPlayer } from '../services/api';

interface GeneratorViewProps {
  projectId: string;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onCommitted: () => void;
}

export function GeneratorView({ projectId, onNotify, onCommitted }: GeneratorViewProps) {
  const [mode, setMode] = useState<'single' | 'batch'>('single');
  const [nation, setNation] = useState('Brasil');
  const [position, setPosition] = useState(25);
  const [age, setAge] = useState(18);
  const [nivel, setNivel] = useState<'promessa' | 'rotacao' | 'estrela'>('promessa');
  const [estilo, setEstilo] = useState('');

  const [quantidade, setQuantidade] = useState(10);
  const [pctPromessa, setPctPromessa] = useState(40);
  const [pctRotacao, setPctRotacao] = useState(40);
  const [pctEstrela, setPctEstrela] = useState(20);

  const [previewList, setPreviewList] = useState<GeneratedPlayer[]>([]);
  const [generating, setGenerating] = useState(false);
  const [committing, setCommitting] = useState(false);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      if (mode === 'single') {
        const player = await api.generatePlayer(projectId, {
          nacionalidade: nation,
          posicao: position,
          idade: age,
          nivel,
          estilo_opcional: estilo.trim() || undefined,
        });
        setPreviewList([player]);
      } else {
        const res = await api.generateBatch(projectId, {
          quantidade,
          distribuicao: { promessa: pctPromessa, rotacao: pctRotacao, estrela: pctEstrela },
        });
        setPreviewList(res.jogadores);
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao gerar jogador.');
    } finally {
      setGenerating(false);
    }
  };

  const handleCommit = useCallback(async () => {
    if (previewList.length === 0) return;
    setCommitting(true);
    try {
      const res = await api.commitGeneratedBatch(projectId, previewList);
      onNotify('success', `${res.criados} jogador(es) adicionado(s) ao projeto.`);
      setPreviewList([]);
      onCommitted();
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao gravar jogadores.');
    } finally {
      setCommitting(false);
    }
  }, [previewList, projectId, onNotify, onCommitted]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (previewList.length > 0 && !committing) {
        e.preventDefault();
        handleCommit();
      }
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [previewList.length, committing, handleCommit]);

  return (
    <div className="mx-auto w-full max-w-5xl border border-[#7a8694] bg-[#f5f6f7] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#c5cbd3] bg-[#e9edf2] px-4 py-2">
        <h2 className="text-[13px] font-semibold text-[#1a1f26]">Gerador Procedural de Jogadores</h2>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setMode('single');
              setPreviewList([]);
            }}
            className={`border px-3 py-0.5 text-[12px] transition-colors duration-150 ${
              mode === 'single'
                ? 'border-[#0078d7] bg-[#dcebfa] font-semibold text-[#003c74]'
                : 'border-[#adadad] bg-[#e1e1e1] text-[#222] hover:bg-[#e5f1fb]'
            }`}
          >
            Um jogador
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('batch');
              setPreviewList([]);
            }}
            className={`border px-3 py-0.5 text-[12px] transition-colors duration-150 ${
              mode === 'batch'
                ? 'border-[#0078d7] bg-[#dcebfa] font-semibold text-[#003c74]'
                : 'border-[#adadad] bg-[#e1e1e1] text-[#222] hover:bg-[#e5f1fb]'
            }`}
          >
            Vários em lote
          </button>
        </div>
      </div>

      <div className="space-y-4 bg-white p-4">
        <fieldset className="border border-[#b9c2cc] px-3.5 pb-3.5 pt-2">
          <legend className="px-1 text-[12px] font-semibold text-[#003c74]">Parâmetros</legend>
          <div key={mode} className="subtab-fade">
          {mode === 'single' ? (
            <div className="mt-1 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <label className="block text-[11px] text-[#333]">
                Nacionalidade
                <select
                  value={nation}
                  onChange={(e) => setNation(e.target.value)}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                >
                  {NATION_OPTIONS.map((n) => (
                    <option key={n.id} value={n.label}>
                      {n.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-[11px] text-[#333]">
                Posição
                <select
                  value={position}
                  onChange={(e) => setPosition(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                >
                  {POSITION_FULL_OPTIONS.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-[11px] text-[#333]">
                Idade
                <input
                  type="number"
                  min={15}
                  max={40}
                  value={age}
                  onChange={(e) => setAge(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="block text-[11px] text-[#333]">
                Nível
                <select
                  value={nivel}
                  onChange={(e) => setNivel(e.target.value as 'promessa' | 'rotacao' | 'estrela')}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                >
                  <option value="promessa">Promessa (60–72 / pot 78–90)</option>
                  <option value="rotacao">Rotação (68–78 / pot 74–82)</option>
                  <option value="estrela">Estrela (82–93 / pot 84–95)</option>
                </select>
              </label>
              <label className="block text-[11px] text-[#333]">
                Estilo opcional
                <input
                  type="text"
                  value={estilo}
                  onChange={(e) => setEstilo(e.target.value)}
                  placeholder="ex: velocista"
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 text-[12px] outline-none focus:border-[#0078d7]"
                />
              </label>
            </div>
          ) : (
            <div className="mt-1 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="block text-[11px] text-[#333]">
                Quantidade
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={quantidade}
                  onChange={(e) => setQuantidade(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="block text-[11px] text-[#333]">
                Promessa (%)
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={pctPromessa}
                  onChange={(e) => setPctPromessa(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="block text-[11px] text-[#333]">
                Rotação (%)
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={pctRotacao}
                  onChange={(e) => setPctRotacao(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                />
              </label>
              <label className="block text-[11px] text-[#333]">
                Estrela (%)
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={pctEstrela}
                  onChange={(e) => setPctEstrela(Number(e.target.value))}
                  className="mt-1 h-7 w-full border border-[#adadad] bg-white px-2 font-mono text-[12px] tabular-nums outline-none focus:border-[#0078d7]"
                />
              </label>
            </div>
          )}
          </div>

          <div className="mt-3 flex justify-end">
            <button
              type="button"
              onClick={handleGenerate}
              disabled={generating}
              className="border border-[#005a9e] bg-[#0078d7] px-4 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
            >
              {generating ? 'Gerando...' : 'Gerar prévia'}
            </button>
          </div>
        </fieldset>

        {previewList.length > 0 && (
          <div className="border border-[#adb5bd]">
            <div className="flex items-center justify-between border-b border-[#c5cbd3] bg-[#f5f6f7] px-3 py-2">
              <span className="text-[12px] font-semibold text-[#1a1a1a]">
                Prévia ({previewList.length} jogador(es)) — ainda não salvo
              </span>
              <button
                type="button"
                onClick={handleCommit}
                disabled={committing}
                className="border border-[#005a9e] bg-[#0078d7] px-3.5 py-1 text-[12px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
              >
                {committing ? 'Salvando...' : 'Adicionar ao projeto'}
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-[12px]">
                <thead className="bg-[#eceff2] text-[11px] font-semibold text-[#222]">
                  <tr>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nome</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">País</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-center">Pos</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5">Nível</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">Idade</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">OVR</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2 py-1.5 text-right">POT</th>
                    <th className="border-b border-r border-[#c8cdd3] px-2.5 py-1.5 text-right">Alt / Peso</th>
                    <th className="border-b border-[#c8cdd3] px-2 py-1.5 text-center">Pé</th>
                  </tr>
                </thead>
                <tbody>
                  {previewList.map((p, idx) => (
                    <tr
                      key={`${p.nome_completo}-${idx}`}
                      className={idx % 2 === 1 ? 'bg-[#f7f9fb]' : 'bg-white'}
                    >
                      <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 font-medium text-[#111]">
                        {p.nome_completo}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-[#333]">
                        {p.nacionalidade_nome}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-center font-mono text-[11px]">
                        {formatPosition(p.preferredposition1)}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-[#333]">
                        {p.nivel}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[11px] tabular-nums">
                        {p.idade}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[12px] font-semibold tabular-nums">
                        {p.overallrating}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2 py-1 text-right font-mono text-[12px] tabular-nums text-[#005a9e]">
                        {p.potential}
                      </td>
                      <td className="border-b border-r border-[#e2e6ea] px-2.5 py-1 text-right font-mono text-[11px] tabular-nums text-[#444]">
                        {p.height} cm · {p.weight} kg
                      </td>
                      <td className="border-b border-[#e2e6ea] px-2 py-1 text-center text-[#333]">
                        {formatFoot(p.preferredfoot)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
