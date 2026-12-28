import { useState } from 'react';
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

  // Modo único
  const [nation, setNation] = useState('Brasil');
  const [position, setPosition] = useState(25);
  const [age, setAge] = useState(18);
  const [nivel, setNivel] = useState<'promessa' | 'rotacao' | 'estrela'>('promessa');
  const [estilo, setEstilo] = useState('');

  // Modo lote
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
          distribuicao: {
            promessa: pctPromessa,
            rotacao: pctRotacao,
            estrela: pctEstrela,
          },
        });
        setPreviewList(res.jogadores);
      }
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao gerar jogador.');
    } finally {
      setGenerating(false);
    }
  };

  const handleCommit = async () => {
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
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-white">Gerar Jogadores</h2>
          <p className="mt-1 text-sm text-[#929bad]">
            Crie promessas ou lotes completos com atributos coerentes para a posição. Nada é salvo
            antes de você revisar.
          </p>
        </div>

        <div className="flex items-center gap-1 rounded-lg bg-[#151820] p-1 border border-[#232836]">
          <button
            type="button"
            onClick={() => {
              setMode('single');
              setPreviewList([]);
            }}
            className={`whitespace-nowrap shrink-0 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              mode === 'single'
                ? 'bg-[#232938] text-white'
                : 'text-[#929bad] hover:text-white'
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
            className={`whitespace-nowrap shrink-0 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              mode === 'batch'
                ? 'bg-[#232938] text-white'
                : 'text-[#929bad] hover:text-white'
            }`}
          >
            Vários em lote
          </button>
        </div>
      </div>

      {/* Formulário */}
      <div className="rounded-xl border border-[#232836] bg-[#151820] p-6">
        {mode === 'single' ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <label className="block text-xs text-[#929bad]">
              Nacionalidade
              <select
                value={nation}
                onChange={(e) => setNation(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
              >
                {NATION_OPTIONS.map((n) => (
                  <option key={n.id} value={n.label}>
                    {n.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs text-[#929bad]">
              Posição
              <select
                value={position}
                onChange={(e) => setPosition(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
              >
                {POSITION_FULL_OPTIONS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs text-[#929bad]">
              Idade
              <input
                type="number"
                min={15}
                max={40}
                value={age}
                onChange={(e) => setAge(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
              />
            </label>

            <label className="block text-xs text-[#929bad]">
              Nível
              <select
                value={nivel}
                onChange={(e) => setNivel(e.target.value as 'promessa' | 'rotacao' | 'estrela')}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white outline-none focus:border-[#16a34a]"
              >
                <option value="promessa">Promessa (60–72 / pot 78–90)</option>
                <option value="rotacao">Rotação (68–78 / pot 74–82)</option>
                <option value="estrela">Estrela (82–93 / pot 84–95)</option>
              </select>
            </label>

            <label className="block text-xs text-[#929bad]">
              Estilo opcional
              <input
                type="text"
                value={estilo}
                onChange={(e) => setEstilo(e.target.value)}
                placeholder="ex: velocista, finalizador"
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 text-sm text-white placeholder-[#687084] outline-none focus:border-[#16a34a]"
              />
            </label>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <label className="block text-xs text-[#929bad]">
              Quantidade
              <input
                type="number"
                min={1}
                max={200}
                value={quantidade}
                onChange={(e) => setQuantidade(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
              />
            </label>
            <label className="block text-xs text-[#929bad]">
              Peso Promessa (%)
              <input
                type="number"
                min={0}
                max={100}
                value={pctPromessa}
                onChange={(e) => setPctPromessa(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
              />
            </label>
            <label className="block text-xs text-[#929bad]">
              Peso Rotação (%)
              <input
                type="number"
                min={0}
                max={100}
                value={pctRotacao}
                onChange={(e) => setPctRotacao(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
              />
            </label>
            <label className="block text-xs text-[#929bad]">
              Peso Estrela (%)
              <input
                type="number"
                min={0}
                max={100}
                value={pctEstrela}
                onChange={(e) => setPctEstrela(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-[#2a3040] bg-[#0f1115] px-3 py-2 font-mono text-sm tabular-nums text-white outline-none focus:border-[#16a34a]"
              />
            </label>
          </div>
        )}

        <div className="mt-5 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={handleGenerate}
            disabled={generating}
            className="whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#15803d] disabled:opacity-50"
          >
            {generating ? 'Gerando...' : 'Gerar prévia'}
          </button>
        </div>
      </div>

      {/* Prévia antes de salvar */}
      {previewList.length > 0 && (
        <div className="overflow-hidden rounded-xl border border-[#232836] bg-[#151820]">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#232836] px-5 py-4">
            <p className="text-sm font-medium text-white">
              Prévia ({previewList.length} jogador(es)) — ainda não salvo no projeto
            </p>
            <button
              type="button"
              onClick={handleCommit}
              disabled={committing}
              className="whitespace-nowrap shrink-0 rounded-lg bg-[#16a34a] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#15803d] disabled:opacity-50"
            >
              {committing ? 'Salvando...' : 'Adicionar ao projeto'}
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[#232836] bg-[#11141b] text-xs font-medium text-[#929bad]">
                  <th className="px-4 py-2.5">Nome</th>
                  <th className="px-4 py-2.5">País</th>
                  <th className="px-4 py-2.5">Pos</th>
                  <th className="px-4 py-2.5">Nível</th>
                  <th className="px-4 py-2.5 text-right">Idade</th>
                  <th className="px-4 py-2.5 text-right">OVR</th>
                  <th className="px-4 py-2.5 text-right">POT</th>
                  <th className="px-4 py-2.5 text-right">Alt / Peso</th>
                  <th className="px-4 py-2.5 text-center">Pé</th>
                </tr>
              </thead>
              <tbody>
                {previewList.map((p, idx) => (
                  <tr
                    key={`${p.nome_completo}-${idx}`}
                    className="h-10 border-b border-[#1d222f] last:border-b-0"
                  >
                    <td className="px-4 py-2 font-medium text-white">{p.nome_completo}</td>
                    <td className="px-4 py-2 text-xs text-[#9ea6b8]">{p.nacionalidade_nome}</td>
                    <td className="px-4 py-2 font-mono text-xs text-[#c5cbd6]">
                      {formatPosition(p.preferredposition1)}
                    </td>
                    <td className="px-4 py-2 text-xs text-[#9ea6b8]">{p.nivel}</td>
                    <td className="px-4 py-2 text-right font-mono text-xs tabular-nums text-[#c5cbd6]">
                      {p.idade}
                    </td>
                    <td className="px-4 py-2 text-right font-mono text-xs font-semibold tabular-nums text-white">
                      {p.overallrating}
                    </td>
                    <td className="px-4 py-2 text-right font-mono text-xs tabular-nums text-[#16a34a]">
                      {p.potential}
                    </td>
                    <td className="px-4 py-2 text-right font-mono text-xs tabular-nums text-[#9ea6b8]">
                      {p.height} cm · {p.weight} kg
                    </td>
                    <td className="px-4 py-2 text-center text-xs text-[#9ea6b8]">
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
  );
}
