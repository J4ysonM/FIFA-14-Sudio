/**
 * Mapeamentos e helpers do domínio FIFA 14 (pt-BR).
 */

export const POSITION_LABELS: Record<number, string> = {
  0: 'GOL',
  1: 'LIB',
  2: 'ALD',
  3: 'LD',
  4: 'ZAG-D',
  5: 'ZAG',
  6: 'ZAG-E',
  7: 'LE',
  8: 'ALE',
  9: 'VOL-D',
  10: 'VOL',
  11: 'VOL-E',
  12: 'MD',
  13: 'MC-D',
  14: 'MC',
  15: 'MC-E',
  16: 'ME',
  17: 'MEI-D',
  18: 'MEI',
  19: 'MEI-E',
  20: 'PD-R',
  21: 'SA',
  22: 'PE-L',
  23: 'PD',
  24: 'ATA-D',
  25: 'ATA',
  26: 'ATA-E',
  27: 'PE',
};

export const POSITION_FULL_OPTIONS: Array<{ value: number; label: string }> = [
  { value: 0, label: '0 · GOL (Goleiro)' },
  { value: 3, label: '3 · LD (Lateral Direito)' },
  { value: 5, label: '5 · ZAG (Zagueiro)' },
  { value: 7, label: '7 · LE (Lateral Esquerdo)' },
  { value: 10, label: '10 · VOL (Volante)' },
  { value: 12, label: '12 · MD (Meia Direita)' },
  { value: 14, label: '14 · MC (Meia Central)' },
  { value: 16, label: '16 · ME (Meia Esquerda)' },
  { value: 18, label: '18 · MEI (Meia Ofensivo)' },
  { value: 21, label: '21 · SA (Segundo Atacante)' },
  { value: 23, label: '23 · PD (Ponta Direita)' },
  { value: 25, label: '25 · ATA (Centroavante)' },
  { value: 27, label: '27 · PE (Ponta Esquerda)' },
];

export const NATION_OPTIONS: Array<{ id: number; label: string }> = [
  { id: 54, label: 'Brasil' },
  { id: 52, label: 'Argentina' },
  { id: 38, label: 'Portugal' },
  { id: 45, label: 'Espanha' },
  { id: 14, label: 'Inglaterra' },
  { id: 18, label: 'França' },
  { id: 21, label: 'Alemanha' },
  { id: 27, label: 'Itália' },
];

export const CSV_SCHEMA_FIELDS: Array<{ value: string; label: string }> = [
  { value: '', label: 'Ignorar coluna' },
  { value: 'firstname', label: 'Primeiro Nome (firstname)' },
  { value: 'lastname', label: 'Sobrenome (lastname)' },
  { value: 'commonname', label: 'Apelido / Nome Comum (commonname)' },
  { value: 'nacionalidade', label: 'Nacionalidade (nome ou ID)' },
  { value: 'preferredposition1', label: 'Posição Principal (0..27)' },
  { value: 'idade', label: 'Idade (anos)' },
  { value: 'overallrating', label: 'Overall (1..99)' },
  { value: 'potential', label: 'Potencial (1..99)' },
  { value: 'height', label: 'Altura em cm (150..210)' },
  { value: 'weight', label: 'Peso em kg (50..120)' },
  { value: 'preferredfoot', label: 'Pé Preferido (1=Dir, 2=Esq)' },
  { value: 'weakfootabilitytypecode', label: 'Perna Ruim (1..5)' },
  { value: 'skillmoves', label: 'Fintas (0..4)' },
  { value: 'contractvaliduntil', label: 'Fim de Contrato (ano)' },
  { value: 'finishing', label: 'Finalização' },
  { value: 'shortpassing', label: 'Passe Curto' },
  { value: 'dribbling', label: 'Drible' },
  { value: 'sprintspeed', label: 'Velocidade' },
  { value: 'acceleration', label: 'Aceleração' },
  { value: 'stamina', label: 'Resistência' },
  { value: 'strength', label: 'Força' },
  { value: 'marking', label: 'Marcação' },
  { value: 'standingtackle', label: 'Desarme' },
  { value: 'gkreflexes', label: 'Reflexos GK' },
];

export const ATTRIBUTE_GROUPS: Array<{
  title: string;
  fields: Array<{ key: string; label: string }>;
}> = [
  {
    title: 'Ritmo e Físico',
    fields: [
      { key: 'acceleration', label: 'Aceleração' },
      { key: 'sprintspeed', label: 'Velocidade' },
      { key: 'agility', label: 'Agilidade' },
      { key: 'balance', label: 'Equilíbrio' },
      { key: 'jumping', label: 'Impulsão' },
      { key: 'stamina', label: 'Resistência' },
      { key: 'strength', label: 'Força' },
      { key: 'reactions', label: 'Reação' },
    ],
  },
  {
    title: 'Finalização e Drible',
    fields: [
      { key: 'finishing', label: 'Finalização' },
      { key: 'shotpower', label: 'Força do Chute' },
      { key: 'longshots', label: 'Chute de Longe' },
      { key: 'headingaccuracy', label: 'Cabeceio' },
      { key: 'ballcontrol', label: 'Controle de Bola' },
      { key: 'dribbling', label: 'Drible' },
    ],
  },
  {
    title: 'Passe',
    fields: [
      { key: 'shortpassing', label: 'Passe Curto' },
      { key: 'longpassing', label: 'Passe Longo' },
      { key: 'vision', label: 'Visão de Jogo' },
      { key: 'crossing', label: 'Cruzamento' },
      { key: 'curve', label: 'Curva' },
      { key: 'freekickaccuracy', label: 'Cobrança de Falta' },
    ],
  },
  {
    title: 'Defesa',
    fields: [
      { key: 'interceptions', label: 'Interceptação' },
      { key: 'marking', label: 'Marcação' },
      { key: 'standingtackle', label: 'Desarme em Pé' },
      { key: 'slidingtackle', label: 'Carrinho' },
    ],
  },
  {
    title: 'Goleiro',
    fields: [
      { key: 'gkdiving', label: 'Elasticidade GK' },
      { key: 'gkhandling', label: 'Manuseio GK' },
      { key: 'gkkicking', label: 'Chute GK' },
      { key: 'gkpositioning', label: 'Posicionamento GK' },
      { key: 'gkreflexes', label: 'Reflexos GK' },
    ],
  },
];

export function formatPosition(code: number): string {
  return POSITION_LABELS[code] ?? String(code);
}

export function formatFoot(code: number): string {
  return code === 2 ? 'Esq' : 'Dir';
}

export function guessCsvMapping(headers: string[]): Record<string, string> {
  const mapping: Record<string, string> = {};
  for (const raw of headers) {
    const h = raw.trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
    if (h === 'nome' || h === 'firstname' || h === 'primeiro nome') mapping[raw] = 'firstname';
    else if (h === 'sobrenome' || h === 'lastname' || h === 'ultimo nome') mapping[raw] = 'lastname';
    else if (h === 'apelido' || h === 'commonname' || h === 'nome comum') mapping[raw] = 'commonname';
    else if (h.includes('nacionalidade') || h === 'nationality' || h === 'pais') mapping[raw] = 'nacionalidade';
    else if (h.includes('posicao') || h === 'preferredposition1' || h === 'pos') mapping[raw] = 'preferredposition1';
    else if (h === 'idade' || h === 'age') mapping[raw] = 'idade';
    else if (h === 'overall' || h === 'overallrating' || h === 'ovr') mapping[raw] = 'overallrating';
    else if (h === 'potential' || h === 'potencial' || h === 'pot') mapping[raw] = 'potential';
    else if (h === 'altura' || h === 'height') mapping[raw] = 'height';
    else if (h === 'peso' || h === 'weight') mapping[raw] = 'weight';
    else if (h === 'pe' || h === 'preferredfoot' || h === 'foot') mapping[raw] = 'preferredfoot';
    else if (h === 'contrato' || h === 'contractvaliduntil') mapping[raw] = 'contractvaliduntil';
  }
  return mapping;
}
