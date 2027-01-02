import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  Eye,
  ImagePlus,
  Save,
  Shield,
  Smile,
  Star,
  Trash2,
  User,
} from 'lucide-react';
import {
  ACCESSORY_OPTIONS,
  ATTRIBUTE_GROUPS,
  BODY_TYPE_OPTIONS,
  eaDateToIso,
  isoToEaDate,
  JERSEY_STYLE_OPTIONS,
  POSITION_FULL_OPTIONS,
  REPUTATION_OPTIONS,
  SLEEVE_OPTIONS,
  SOCKS_OPTIONS,
  WEAK_FOOT_OPTIONS,
  WINTER_ACC_OPTIONS,
} from '../lib/fifa';
import { useReportUnsaved } from '../lib/unsavedChanges';
import {
  api,
  ApiError,
  type NationItem,
  type PlayerDetail,
} from '../services/api';

interface PlayerCm14EditorProps {
  projectId: string;
  playerId: number;
  nations: NationItem[];
  onSaved: (message: string, updated: PlayerDetail) => void;
  onNotify: (kind: 'success' | 'error', message: string) => void;
  onRequestTransfer: (player: PlayerDetail) => void;
}

type InnerTab = 'info' | 'skills' | 'face';

interface RawMetaDraft {
  playerjointeamdate: number;
  isloaned: boolean;
  bodytypecode: number;
  sleeves_length: number;
  jersey_style: number;
  jersey_fit: boolean;
  socks_style: number;
  winter_accessories: number;
  gk_gloves: number;
  gk_training_pants: boolean;
  accessory1: number;
  accessory2: number;
  accessory3: number;
  accessory4: number;
  acc1_flag: boolean;
  acc2_flag: boolean;
  acc3_flag: boolean;
  acc4_flag: boolean;
  shoetypecode: number;
  shoedesigncode: number;
  shoecolorcode1: number;
  shoecolorcode2: number;
  haircolorcode: number;
  skintonecode: number;
  eyecolorcode: number;
  facialhairtypecode: number;
  facialhaircolorcode: number;
}

function asInt(val: unknown, fallback = 0): number {
  const n = Number(val);
  return Number.isFinite(n) ? Math.round(n) : fallback;
}

function asBool(val: unknown): boolean {
  return val === true || val === 1 || val === '1' || val === 'true';
}

function buildRawMeta(raw: Record<string, unknown> | undefined): RawMetaDraft {
  const r = raw ?? {};
  return {
    playerjointeamdate: asInt(r.playerjointeamdate, 155000),
    isloaned: asBool(r.isloaned),
    bodytypecode: asInt(r.bodytypecode, 0),
    sleeves_length: asInt(r.sleeves_length, 0),
    jersey_style: asInt(r.jersey_style, 0),
    jersey_fit: asBool(r.jersey_fit),
    socks_style: asInt(r.socks_style, 0),
    winter_accessories: asInt(r.winter_accessories, 0),
    gk_gloves: asInt(r.gk_gloves, 0),
    gk_training_pants: asBool(r.gk_training_pants),
    accessory1: asInt(r.accessory1, 0),
    accessory2: asInt(r.accessory2, 0),
    accessory3: asInt(r.accessory3, 0),
    accessory4: asInt(r.accessory4, 0),
    acc1_flag: asBool(r.acc1_flag),
    acc2_flag: asBool(r.acc2_flag),
    acc3_flag: asBool(r.acc3_flag),
    acc4_flag: asBool(r.acc4_flag),
    shoetypecode: asInt(r.shoetypecode, 0),
    shoedesigncode: asInt(r.shoedesigncode, 0),
    shoecolorcode1: asInt(r.shoecolorcode1, 0),
    shoecolorcode2: asInt(r.shoecolorcode2, 0),
    haircolorcode: asInt(r.haircolorcode, 0),
    skintonecode: asInt(r.skintonecode, 2),
    eyecolorcode: asInt(r.eyecolorcode, 0),
    facialhairtypecode: asInt(r.facialhairtypecode, 0),
    facialhaircolorcode: asInt(r.facialhaircolorcode, 0),
  };
}

function getAttrColor(value: number): string {
  if (value >= 85) return 'text-[#166534] font-semibold';
  if (value >= 75) return 'text-[#1e40af] font-semibold';
  if (value < 50) return 'text-[#6b7280]';
  return 'text-[#111]';
}

const BOOT_SWATCHES = [
  '#111111', '#ffffff', '#dc2626', '#2563eb', '#eab308', '#16a34a',
  '#ea580c', '#9333ea', '#06b6d4', '#ec4899', '#64748b', '#78350f',
];

export function PlayerCm14Editor({
  projectId,
  playerId,
  nations,
  onSaved,
  onNotify,
  onRequestTransfer,
}: PlayerCm14EditorProps) {
  const [innerTab, setInnerTab] = useState<InnerTab>('info');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploadingFace, setUploadingFace] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [detail, setDetail] = useState<PlayerDetail | null>(null);
  const [names, setNames] = useState({
    firstname: '',
    lastname: '',
    commonname: '',
    playerjerseyname: '',
  });
  const [cols, setCols] = useState<Record<string, number>>({});
  const [rawMeta, setRawMeta] = useState<RawMetaDraft>(() => buildRawMeta(undefined));
  const [isDirty, setIsDirty] = useState(false);
  const [failedImgUrls, setFailedImgUrls] = useState<Record<string, true>>({});

  useReportUnsaved('player-cm14', isDirty);

  const markImgFailed = useCallback((url: string) => {
    setFailedImgUrls((prev) => (prev[url] ? prev : { ...prev, [url]: true }));
  }, []);

  const faceInputRef = useRef<HTMLInputElement | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getPlayer(projectId, playerId);
      setDetail(data);
      setNames({
        firstname: data.firstname ?? '',
        lastname: data.lastname ?? '',
        commonname: data.commonname ?? '',
        playerjerseyname: data.playerjerseyname ?? '',
      });
      const numericCols: Record<string, number> = {
        nationality: asInt(data.nationality, 54),
        birthdate: asInt(data.birthdate, 150000),
        height: asInt(data.height, 180),
        weight: asInt(data.weight, 75),
        preferredfoot: asInt(data.preferredfoot, 1),
        weakfootabilitytypecode: asInt(data.weakfootabilitytypecode, 3),
        skillmoves: asInt(data.skillmoves, 2),
        preferredposition1: asInt(data.preferredposition1, 14),
        preferredposition2: asInt(data.preferredposition2, -1),
        preferredposition3: asInt(data.preferredposition3, -1),
        preferredposition4: asInt(data.preferredposition4, -1),
        overallrating: asInt(data.overallrating, 70),
        potential: asInt(data.potential, 75),
        internationalrep: asInt(data.internationalrep, 1),
        contractvaliduntil: asInt(data.contractvaliduntil, 2016),
        headassetid: asInt(data.headassetid, 0),
        headclasscode: asInt(data.headclasscode, 0),
        hairtypecode: asInt(data.hairtypecode, 0),
      };
      for (const group of ATTRIBUTE_GROUPS) {
        for (const f of group.fields) {
          numericCols[f.key] = asInt(data[f.key], 50);
        }
      }
      setCols(numericCols);
      setRawMeta(buildRawMeta(data.raw_json));
      setIsDirty(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao carregar jogador.');
    } finally {
      setLoading(false);
    }
  }, [projectId, playerId]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const setCol = (key: string, value: number) => {
    setIsDirty(true);
    setCols((prev) => ({ ...prev, [key]: value }));
  };

  const setMeta = <K extends keyof RawMetaDraft>(key: K, value: RawMetaDraft[K]) => {
    setIsDirty(true);
    setRawMeta((prev) => ({ ...prev, [key]: value }));
  };

  const setNameField = (
    key: 'firstname' | 'lastname' | 'commonname' | 'playerjerseyname',
    value: string,
  ) => {
    setIsDirty(true);
    setNames((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = useCallback(async () => {
    if (!detail) return;
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        firstname: names.firstname.trim(),
        lastname: names.lastname.trim(),
        commonname: names.commonname.trim(),
        playerjerseyname: names.playerjerseyname.trim(),
        nationality: cols.nationality,
        birthdate: cols.birthdate,
        height: Math.max(150, Math.min(210, cols.height)),
        weight: Math.max(50, Math.min(120, cols.weight)),
        preferredfoot: cols.preferredfoot,
        weakfootabilitytypecode: Math.max(1, Math.min(5, cols.weakfootabilitytypecode)),
        skillmoves: Math.max(0, Math.min(4, cols.skillmoves)),
        preferredposition1: cols.preferredposition1,
        preferredposition2: cols.preferredposition2,
        preferredposition3: cols.preferredposition3,
        preferredposition4: cols.preferredposition4,
        overallrating: Math.max(1, Math.min(99, cols.overallrating)),
        potential: Math.max(1, Math.min(99, cols.potential)),
        internationalrep: Math.max(1, Math.min(5, cols.internationalrep)),
        contractvaliduntil: cols.contractvaliduntil,
        headassetid: cols.headassetid,
        headclasscode: cols.headclasscode,
        hairtypecode: cols.hairtypecode,
        raw_meta: {
          ...rawMeta,
          isloaned: rawMeta.isloaned ? 1 : 0,
          jersey_fit: rawMeta.jersey_fit ? 1 : 0,
          gk_training_pants: rawMeta.gk_training_pants ? 1 : 0,
          acc1_flag: rawMeta.acc1_flag ? 1 : 0,
          acc2_flag: rawMeta.acc2_flag ? 1 : 0,
          acc3_flag: rawMeta.acc3_flag ? 1 : 0,
          acc4_flag: rawMeta.acc4_flag ? 1 : 0,
        },
      };
      for (const group of ATTRIBUTE_GROUPS) {
        for (const f of group.fields) {
          payload[f.key] = Math.max(1, Math.min(99, cols[f.key] ?? 50));
        }
      }
      const updated = await api.updatePlayer(projectId, detail.playerid, payload);
      setDetail(updated);
      setIsDirty(false);
      const displayName =
        updated.commonname || `${updated.firstname} ${updated.lastname}`.trim() || `ID ${updated.playerid}`;
      onSaved(`Jogador "${displayName}" salvo.`, updated);
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao salvar jogador.');
    } finally {
      setSaving(false);
    }
  }, [detail, names, cols, rawMeta, projectId, onSaved, onNotify]);

  useEffect(() => {
    const onGlobalSave = (e: Event) => {
      if (!detail || saving) return;
      e.preventDefault();
      handleSave();
    };
    window.addEventListener('fifa14:save', onGlobalSave);
    return () => window.removeEventListener('fifa14:save', onGlobalSave);
  }, [detail, saving, handleSave]);

  const handleFaceUpload = async (file: File) => {
    if (!detail) return;
    setUploadingFace(true);
    try {
      const res = await api.uploadPlayerFace(projectId, detail.playerid, file);
      setDetail((prev) =>
        prev ? { ...prev, has_face: true, has_custom_face: true, face_url: res.face_url } : prev,
      );
      onNotify('success', 'Miniface do jogador atualizada.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao enviar miniface.');
    } finally {
      setUploadingFace(false);
      if (faceInputRef.current) faceInputRef.current.value = '';
    }
  };

  const handleFaceDelete = async () => {
    if (!detail) return;
    setUploadingFace(true);
    try {
      await api.deletePlayerFace(projectId, detail.playerid);
      const refreshed = await api.getPlayer(projectId, detail.playerid);
      setDetail(refreshed);
      onNotify('success', 'Miniface customizada removida.');
    } catch (err) {
      onNotify('error', err instanceof ApiError ? err.message : 'Erro ao remover miniface.');
    } finally {
      setUploadingFace(false);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-1 items-center justify-center bg-[#f0f0f0] p-6 text-[12px] text-[#555]">
        Carregando ficha do jogador #{playerId}...
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="flex flex-1 items-center justify-center bg-[#f0f0f0] p-6 text-[12px] text-[#b91c1c]">
        {error || 'Jogador não encontrado.'}
      </div>
    );
  }

  const displayName =
    names.commonname || `${names.firstname} ${names.lastname}`.trim() || `Jogador #${detail.playerid}`;

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-[#f0f0f0]">
      {/* Input oculto para upload de miniface */}
      <input
        ref={faceInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleFaceUpload(f);
        }}
      />

      {/* Abas internas estilo CM14 */}
      <div className="flex items-end justify-between gap-2 border-b border-[#adb5bd] bg-[#e9edf2] px-2 pt-1">
        <div className="flex items-end gap-0.5" role="tablist" aria-label="Seções do jogador">
          {(
            [
              { id: 'info', label: 'Info', icon: User },
              { id: 'skills', label: 'Habilidades', icon: Star },
              { id: 'face', label: 'Rosto', icon: Smile },
            ] as const
          ).map(({ id, label, icon: Icon }) => {
            const active = innerTab === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setInnerTab(id)}
                className={`inline-flex items-center gap-1.5 border border-b-0 px-3 py-1 text-[12px] transition-colors duration-150 ${
                  active
                    ? 'relative -mb-px border-[#adb5bd] bg-[#f0f0f0] font-semibold text-[#003c74]'
                    : 'border-transparent text-[#333] hover:bg-[#dfe6ee]'
                }`}
              >
                <Icon className="h-3.5 w-3.5 text-[#005a9e]" />
                {label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 pb-1">
          <span className="hidden text-[11px] text-[#495057] sm:inline">
            <strong className="text-[#111]">{displayName}</strong> · OVR{' '}
            <strong className="font-mono text-[#003c74]">{cols.overallrating}</strong> · POT{' '}
            <strong className="font-mono text-[#166534]">{cols.potential}</strong>
          </span>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="inline-flex h-6 items-center gap-1 border border-[#005a9e] bg-[#0078d7] px-3 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
          >
            <Save className="h-3 w-3" />
            {saving ? 'Salvando...' : 'Salvar (Ctrl+S)'}
          </button>
        </div>
      </div>

      {/* Conteúdo */}
      <div className="min-h-0 flex-1 overflow-auto p-3 text-[12px]">
        <div key={innerTab} className="subtab-fade">
        {innerTab === 'info' && (
          <div className="grid max-w-[1120px] grid-cols-1 gap-3 lg:grid-cols-[370px_330px_1fr]">
            {/* Coluna 1: Cartão de Identidade, Corpo, Visual */}
            <div className="space-y-3">
              {/* Cartão de Identidade */}
              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Cartão de Identidade
                </legend>
                <div className="flex gap-3">
                  {/* Miniface */}
                  <div className="flex w-[108px] shrink-0 flex-col gap-1.5">
                    <div className="flex h-[108px] w-[108px] items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                      {detail.face_url && !failedImgUrls[detail.face_url] ? (
                        <img
                          src={detail.face_url}
                          alt={displayName}
                          onError={() => markImgFailed(detail.face_url!)}
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="text-center text-[10px] text-[#666]">
                          <User className="mx-auto mb-1 h-9 w-9 text-[#adb5bd]" />
                          Sem foto
                        </div>
                      )}
                    </div>
                    <div className="flex items-center justify-between gap-1 border border-[#c5cbd3] bg-[#e9edf2] px-1 py-0.5">
                      <button
                        type="button"
                        onClick={() => setInnerTab('face')}
                        title="Abrir aba Rosto"
                        className="p-0.5 text-[#333] hover:bg-[#cce4f7]"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={uploadingFace}
                        onClick={() => faceInputRef.current?.click()}
                        title="Enviar miniface (PNG/JPG)"
                        className="p-0.5 text-[#005a9e] hover:bg-[#cce4f7] disabled:opacity-50"
                      >
                        <ImagePlus className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={uploadingFace || !(detail.has_custom_face ?? detail.has_face)}
                        onClick={handleFaceDelete}
                        title="Remover miniface customizada"
                        className="p-0.5 text-[#b91c1c] hover:bg-[#fee2e2] disabled:opacity-40"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Campos de identidade */}
                  <div className="min-w-0 flex-1 space-y-1.5 text-[11px]">
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <span className="text-[#333]">Player ID</span>
                      <input
                        type="text"
                        readOnly
                        value={detail.playerid}
                        className="h-6 border border-[#adadad] bg-[#e9ecef] px-1.5 font-mono text-[#333]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome</label>
                      <input
                        type="text"
                        value={names.firstname}
                        onChange={(e) => setNameField('firstname', e.target.value)}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Sobrenome</label>
                      <input
                        type="text"
                        value={names.lastname}
                        onChange={(e) => setNameField('lastname', e.target.value)}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nome Comum</label>
                      <input
                        type="text"
                        value={names.commonname}
                        onChange={(e) => setNameField('commonname', e.target.value)}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Camisa</label>
                      <input
                        type="text"
                        value={names.playerjerseyname}
                        onChange={(e) => setNameField('playerjerseyname', e.target.value)}
                        className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#333]">Nascimento</label>
                      <input
                        type="date"
                        value={eaDateToIso(cols.birthdate)}
                        onChange={(e) => setCol('birthdate', isoToEaDate(e.target.value))}
                        className="h-6 border border-[#adadad] bg-white px-1.5 font-mono text-[11px] outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div className="grid grid-cols-[78px_1fr] items-center gap-1.5">
                      <label className="text-[#005a9e] underline">País</label>
                      <select
                        value={cols.nationality ?? 54}
                        onChange={(e) => setCol('nationality', Number(e.target.value))}
                        className="h-6 border border-[#adadad] bg-white px-1 outline-none focus:border-[#0078d7]"
                      >
                        {nations.map((n) => (
                          <option key={n.nationid} value={n.nationid}>
                            {n.nationname}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>
              </fieldset>

              {/* Corpo */}
              <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Corpo
                </legend>
                <div className="grid grid-cols-2 gap-2">
                  <div className="grid grid-cols-[54px_1fr] items-center gap-1">
                    <label className="text-[#333]">Altura</label>
                    <input
                      type="number"
                      min={150}
                      max={210}
                      value={cols.height ?? 180}
                      onChange={(e) => setCol('height', Number(e.target.value) || 180)}
                      className="h-6 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                    />
                  </div>
                  <div className="grid grid-cols-[54px_1fr] items-center gap-1">
                    <label className="text-[#333]">Peso</label>
                    <input
                      type="number"
                      min={50}
                      max={120}
                      value={cols.weight ?? 75}
                      onChange={(e) => setCol('weight', Number(e.target.value) || 75)}
                      className="h-6 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-[54px_1fr] items-center gap-1">
                  <label className="text-[#333]">Corpo</label>
                  <select
                    value={rawMeta.bodytypecode}
                    onChange={(e) => setMeta('bodytypecode', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {BODY_TYPE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="grid grid-cols-[54px_1fr] items-center gap-1">
                    <label className="text-[#333]">Pé Pref.</label>
                    <select
                      value={cols.preferredfoot ?? 1}
                      onChange={(e) => setCol('preferredfoot', Number(e.target.value))}
                      className="h-6 border border-[#adadad] bg-white px-1 outline-none focus:border-[#0078d7]"
                    >
                      <option value={1}>Direito</option>
                      <option value={2}>Esquerdo</option>
                    </select>
                  </div>
                  <div className="grid grid-cols-[54px_1fr] items-center gap-1">
                    <label className="text-[#333]">Pé Fraco</label>
                    <select
                      value={cols.weakfootabilitytypecode ?? 3}
                      onChange={(e) => setCol('weakfootabilitytypecode', Number(e.target.value))}
                      className="h-6 border border-[#adadad] bg-white px-1 outline-none focus:border-[#0078d7]"
                    >
                      {WEAK_FOOT_OPTIONS.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </fieldset>

              {/* Visual / Look */}
              <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Visual
                </legend>
                <div className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Manga</label>
                  <select
                    value={rawMeta.sleeves_length}
                    onChange={(e) => setMeta('sleeves_length', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {SLEEVE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-[95px_1fr_auto] items-center gap-1.5">
                  <label className="text-[#333]">Estilo da Camisa</label>
                  <select
                    value={rawMeta.jersey_style}
                    onChange={(e) => setMeta('jersey_style', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {JERSEY_STYLE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  <label className="inline-flex items-center gap-1 whitespace-nowrap text-[#222]">
                    <input
                      type="checkbox"
                      checked={rawMeta.jersey_fit}
                      onChange={(e) => setMeta('jersey_fit', e.target.checked)}
                    />
                    Camisa Justa
                  </label>
                </div>
                <div className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Meião</label>
                  <select
                    value={rawMeta.socks_style}
                    onChange={(e) => setMeta('socks_style', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {SOCKS_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-[95px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Inverno</label>
                  <select
                    value={rawMeta.winter_accessories}
                    onChange={(e) => setMeta('winter_accessories', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {WINTER_ACC_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-[95px_70px_1fr] items-center gap-1.5">
                  <label className="text-[#005a9e] underline">Luvas GK</label>
                  <input
                    type="number"
                    min={0}
                    max={99}
                    value={rawMeta.gk_gloves}
                    onChange={(e) => setMeta('gk_gloves', Number(e.target.value) || 0)}
                    className="h-6 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                  />
                  <label className="inline-flex items-center gap-1 text-[#222]">
                    <input
                      type="checkbox"
                      checked={rawMeta.gk_training_pants}
                      onChange={(e) => setMeta('gk_training_pants', e.target.checked)}
                    />
                    Calça de Goleiro
                  </label>
                </div>
                <div className="pt-1">
                  <div className="mb-1 text-center font-semibold text-[#333]">Acessórios</div>
                  <div className="space-y-1">
                    {(
                      [
                        ['accessory1', 'acc1_flag'],
                        ['accessory2', 'acc2_flag'],
                        ['accessory3', 'acc3_flag'],
                        ['accessory4', 'acc4_flag'],
                      ] as const
                    ).map(([accKey, flagKey]) => (
                      <div key={accKey} className="flex items-center gap-2">
                        <select
                          value={rawMeta[accKey]}
                          onChange={(e) => setMeta(accKey, Number(e.target.value))}
                          className="h-6 flex-1 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                        >
                          {ACCESSORY_OPTIONS.map((o) => (
                            <option key={o.value} value={o.value}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                        <input
                          type="checkbox"
                          checked={rawMeta[flagKey]}
                          onChange={(e) => setMeta(flagKey, e.target.checked)}
                          title="Ativo"
                        />
                      </div>
                    ))}
                  </div>
                </div>
              </fieldset>
            </div>

            {/* Coluna 2: Jogando por, Chuteiras, Info de Jogo */}
            <div className="space-y-3">
              {/* Jogando por */}
              <fieldset className="space-y-2 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Jogando por
                </legend>
                <div className="flex items-center justify-between gap-2 border border-[#c5cbd3] bg-white p-2">
                  <div className="flex min-w-0 items-center gap-2.5">
                    <div className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden border border-[#d0d7de] bg-[#f8f9fa]">
                      {detail.team?.logo_url && !failedImgUrls[detail.team.logo_url] ? (
                        <img
                          src={detail.team.logo_url}
                          alt={detail.team.teamname}
                          onError={() => markImgFailed(detail.team!.logo_url!)}
                          className="h-10 w-10 object-contain"
                        />
                      ) : (
                        <Shield className="h-6 w-6 text-[#9aa5b1]" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="truncate text-[12px] font-semibold text-[#111]">
                        {detail.team ? detail.team.teamname : 'Sem clube'}
                      </div>
                      {detail.team && (
                        <div className="text-[10px] text-[#555]">
                          ID {detail.team.teamid} · Camisa #{detail.team.jerseynumber}
                          {detail.team.is_captain ? ' · (C)' : ''}
                        </div>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onRequestTransfer(detail)}
                    className="inline-flex h-6 shrink-0 items-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-2 text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                  >
                    <ArrowLeftRight className="h-3 w-3" />
                    Transferir
                  </button>
                </div>

                <div className="grid grid-cols-[105px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Data de chegada</label>
                  <input
                    type="date"
                    value={eaDateToIso(rawMeta.playerjointeamdate)}
                    onChange={(e) => setMeta('playerjointeamdate', isoToEaDate(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 font-mono text-[11px] outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div className="grid grid-cols-[105px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Emprestado</label>
                  <input
                    type="checkbox"
                    checked={rawMeta.isloaned}
                    onChange={(e) => setMeta('isloaned', e.target.checked)}
                    className="h-4 w-4"
                  />
                </div>
                <div className="grid grid-cols-[105px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Contrato até</label>
                  <input
                    type="number"
                    min={2010}
                    max={2040}
                    value={cols.contractvaliduntil ?? 2016}
                    onChange={(e) => setCol('contractvaliduntil', Number(e.target.value) || 2016)}
                    className="h-6 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
              </fieldset>

              {/* Chuteiras */}
              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Chuteiras
                </legend>
                <div className="grid grid-cols-[1fr_118px] gap-2.5">
                  <div className="space-y-1.5">
                    <div>
                      <label className="mb-0.5 block text-[#333]">Marca / ID</label>
                      <input
                        type="number"
                        min={0}
                        max={999}
                        value={rawMeta.shoetypecode}
                        onChange={(e) => setMeta('shoetypecode', Number(e.target.value) || 0)}
                        className="h-6 w-full border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div>
                      <label className="mb-0.5 block text-[#333]">Design</label>
                      <input
                        type="number"
                        min={0}
                        max={99}
                        value={rawMeta.shoedesigncode}
                        onChange={(e) => setMeta('shoedesigncode', Number(e.target.value) || 0)}
                        className="h-6 w-full border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                      />
                    </div>
                    <div>
                      <label className="mb-0.5 block text-[#333]">Cores (1 / 2)</label>
                      <div className="flex items-center gap-2">
                        <input
                          type="number"
                          min={0}
                          max={31}
                          value={rawMeta.shoecolorcode1}
                          onChange={(e) => setMeta('shoecolorcode1', Number(e.target.value) || 0)}
                          className="h-6 w-14 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                        />
                        <input
                          type="number"
                          min={0}
                          max={31}
                          value={rawMeta.shoecolorcode2}
                          onChange={(e) => setMeta('shoecolorcode2', Number(e.target.value) || 0)}
                          className="h-6 w-14 border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7]"
                        />
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-col items-center justify-center border border-[#adb5bd] bg-white p-2">
                    <span className="mb-1 text-[10px] font-medium text-[#005a9e] underline">
                      Prévia
                    </span>
                    <div
                      className="flex h-16 w-20 items-center justify-center border border-[#d0d7de]"
                      style={{
                        background: `linear-gradient(135deg, ${
                          BOOT_SWATCHES[rawMeta.shoecolorcode1 % BOOT_SWATCHES.length]
                        } 55%, ${
                          BOOT_SWATCHES[rawMeta.shoecolorcode2 % BOOT_SWATCHES.length]
                        } 55%)`,
                      }}
                    >
                      <span className="bg-white/85 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#111]">
                        #{rawMeta.shoetypecode}
                      </span>
                    </div>
                    <span className="mt-1 text-[10px] text-[#555]">
                      Design {rawMeta.shoedesigncode}
                    </span>
                  </div>
                </div>
              </fieldset>

              {/* Info de Jogo */}
              <fieldset className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Info de Jogo
                </legend>
                <div className="text-center font-semibold text-[#333]">Posições Preferidas</div>
                {(
                  [
                    ['preferredposition1', '1ª Posição (principal)'],
                    ['preferredposition2', '2ª Posição'],
                    ['preferredposition3', '3ª Posição'],
                    ['preferredposition4', '4ª Posição'],
                  ] as const
                ).map(([key, label], idx) => (
                  <select
                    key={key}
                    aria-label={label}
                    value={cols[key] ?? (idx === 0 ? 14 : -1)}
                    onChange={(e) => setCol(key, Number(e.target.value))}
                    className="h-6 w-full border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {idx > 0 && <option value={-1}>Nenhuma</option>}
                    {POSITION_FULL_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                ))}

                <div className="grid grid-cols-2 gap-2 pt-1">
                  <div>
                    <label className="mb-0.5 block text-[#333]">Overall (1–99)</label>
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={cols.overallrating ?? 70}
                      onChange={(e) => setCol('overallrating', Number(e.target.value) || 1)}
                      className={`h-6 w-full border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7] ${getAttrColor(
                        cols.overallrating ?? 70,
                      )}`}
                    />
                  </div>
                  <div>
                    <label className="mb-0.5 block text-[#333]">Potencial (1–99)</label>
                    <input
                      type="number"
                      min={1}
                      max={99}
                      value={cols.potential ?? 75}
                      onChange={(e) => setCol('potential', Number(e.target.value) || 1)}
                      className={`h-6 w-full border border-[#adadad] bg-white px-1.5 font-mono outline-none focus:border-[#0078d7] ${getAttrColor(
                        cols.potential ?? 75,
                      )}`}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-[120px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Fintas (estrelas)</label>
                  <select
                    value={cols.skillmoves ?? 2}
                    onChange={(e) => setCol('skillmoves', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {[0, 1, 2, 3, 4].map((v) => (
                      <option key={v} value={v}>
                        {v + 1} estrela{v > 0 ? 's' : ''}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-[120px_1fr] items-center gap-1.5">
                  <label className="text-[#333]">Reputação Internac.</label>
                  <select
                    value={cols.internationalrep ?? 1}
                    onChange={(e) => setCol('internationalrep', Number(e.target.value))}
                    className="h-6 border border-[#adadad] bg-white px-1.5 outline-none focus:border-[#0078d7]"
                  >
                    {REPUTATION_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
              </fieldset>
            </div>

            {/* Coluna 3: Resumo rápido de atributos */}
            <div className="hidden space-y-3 xl:block">
              <fieldset className="border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]">
                <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                  Resumo de Habilidades
                </legend>
                <div className="space-y-2">
                  {ATTRIBUTE_GROUPS.map((group) => {
                    const avg = Math.round(
                      group.fields.reduce((acc, f) => acc + (cols[f.key] ?? 50), 0) /
                        group.fields.length,
                    );
                    return (
                      <div key={group.title} className="space-y-0.5">
                        <div className="flex justify-between text-[#222]">
                          <span>{group.title}</span>
                          <span className={`font-mono ${getAttrColor(avg)}`}>{avg}</span>
                        </div>
                        <div className="h-2 w-full border border-[#c5cbd3] bg-white">
                          <div
                            className="h-full bg-[#0078d7]"
                            style={{ width: `${Math.max(4, Math.min(100, avg))}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
                <button
                  type="button"
                  onClick={() => setInnerTab('skills')}
                  className="mt-3 h-6 w-full border border-[#adadad] bg-[#e1e1e1] text-[11px] text-[#111] hover:border-[#0078d7] hover:bg-[#e5f1fb]"
                >
                  Editar todos os 29 atributos →
                </button>
              </fieldset>
            </div>
          </div>
        )}

        {innerTab === 'skills' && (
          <div className="max-w-[1160px] space-y-3">
            <div className="flex flex-wrap items-center gap-4 border border-[#adb5bd] bg-[#f4f5f6] px-3 py-2 text-[12px]">
              <div className="flex items-center gap-2">
                <label className="font-semibold text-[#222]">Overall</label>
                <input
                  type="number"
                  min={1}
                  max={99}
                  value={cols.overallrating ?? 70}
                  onChange={(e) => setCol('overallrating', Number(e.target.value) || 1)}
                  className={`h-7 w-16 border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7] ${getAttrColor(
                    cols.overallrating ?? 70,
                  )}`}
                />
              </div>
              <div className="flex items-center gap-2">
                <label className="font-semibold text-[#222]">Potencial</label>
                <input
                  type="number"
                  min={1}
                  max={99}
                  value={cols.potential ?? 75}
                  onChange={(e) => setCol('potential', Number(e.target.value) || 1)}
                  className={`h-7 w-16 border border-[#adadad] bg-white px-2 text-center font-mono outline-none focus:border-[#0078d7] ${getAttrColor(
                    cols.potential ?? 75,
                  )}`}
                />
              </div>
              <span className="text-[11px] text-[#555]">
                Todos os atributos variam de 1 a 99 · pressione Ctrl+S para salvar.
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-5">
              {ATTRIBUTE_GROUPS.map((group) => (
                <fieldset
                  key={group.title}
                  className="space-y-1.5 border border-[#adb5bd] bg-[#f4f5f6] p-2.5 text-[11px]"
                >
                  <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                    {group.title}
                  </legend>
                  {group.fields.map((f) => {
                    const val = cols[f.key] ?? 50;
                    return (
                      <div key={f.key} className="grid grid-cols-[1fr_54px] items-center gap-1.5">
                        <label className="truncate text-[#222]">{f.label}</label>
                        <input
                          type="number"
                          min={1}
                          max={99}
                          value={val}
                          onChange={(e) =>
                            setCol(f.key, Math.max(1, Math.min(99, Number(e.target.value) || 1)))
                          }
                          className={`h-6 w-full border border-[#adadad] bg-white px-1.5 text-right font-mono outline-none focus:border-[#0078d7] ${getAttrColor(
                            val,
                          )}`}
                        />
                      </div>
                    );
                  })}
                </fieldset>
              ))}
            </div>
          </div>
        )}

        {innerTab === 'face' && (
          <div className="grid max-w-[900px] grid-cols-1 gap-3 md:grid-cols-[260px_1fr]">
            <fieldset className="flex flex-col items-center gap-3 border border-[#adb5bd] bg-[#f4f5f6] p-3">
              <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                Miniface / Retrato
              </legend>
              <div className="flex h-48 w-48 items-center justify-center overflow-hidden border border-[#9aa5b1] bg-white">
                {detail.face_url && !failedImgUrls[detail.face_url] ? (
                  <img
                    src={detail.face_url}
                    alt={displayName}
                    onError={() => markImgFailed(detail.face_url!)}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="text-center text-[11px] text-[#666]">
                    <User className="mx-auto mb-1 h-12 w-12 text-[#adb5bd]" />
                    Sem miniface encontrada
                  </div>
                )}
              </div>
              <div className="flex w-full flex-col gap-1.5">
                <button
                  type="button"
                  disabled={uploadingFace}
                  onClick={() => faceInputRef.current?.click()}
                  className="inline-flex h-7 w-full items-center justify-center gap-1.5 border border-[#005a9e] bg-[#0078d7] px-3 text-[11px] font-medium text-white hover:bg-[#0063b1] disabled:opacity-50"
                >
                  <ImagePlus className="h-3.5 w-3.5" />
                  {uploadingFace ? 'Enviando...' : 'Importar Miniface (PNG/JPG)'}
                </button>
                {(detail.has_custom_face ?? detail.has_face) && (
                  <button
                    type="button"
                    disabled={uploadingFace}
                    onClick={handleFaceDelete}
                    className="inline-flex h-7 w-full items-center justify-center gap-1 border border-[#adadad] bg-[#e1e1e1] px-3 text-[11px] text-[#b91c1c] hover:border-[#dc2626] hover:bg-[#fef2f2]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Remover Miniface Customizada
                  </button>
                )}
              </div>
            </fieldset>

            <fieldset className="space-y-2 border border-[#adb5bd] bg-[#f4f5f6] p-3 text-[11px]">
              <legend className="px-1.5 text-[11px] font-semibold text-[#1a1f26]">
                Cabeça, Cabelo e Rosto (FIFA 14)
              </legend>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div>
                  <label className="mb-0.5 block text-[#333]">Head Asset ID</label>
                  <input
                    type="number"
                    min={0}
                    value={cols.headassetid ?? 0}
                    onChange={(e) => setCol('headassetid', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Head Class Code</label>
                  <input
                    type="number"
                    min={0}
                    max={5}
                    value={cols.headclasscode ?? 0}
                    onChange={(e) => setCol('headclasscode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Tipo de Cabelo (ID)</label>
                  <input
                    type="number"
                    min={0}
                    value={cols.hairtypecode ?? 0}
                    onChange={(e) => setCol('hairtypecode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Cor do Cabelo (ID)</label>
                  <input
                    type="number"
                    min={0}
                    max={20}
                    value={rawMeta.haircolorcode}
                    onChange={(e) => setMeta('haircolorcode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Tom de Pele (ID)</label>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={rawMeta.skintonecode}
                    onChange={(e) => setMeta('skintonecode', Number(e.target.value) || 1)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Cor dos Olhos (ID)</label>
                  <input
                    type="number"
                    min={0}
                    max={10}
                    value={rawMeta.eyecolorcode}
                    onChange={(e) => setMeta('eyecolorcode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Tipo de Barba (ID)</label>
                  <input
                    type="number"
                    min={0}
                    max={30}
                    value={rawMeta.facialhairtypecode}
                    onChange={(e) => setMeta('facialhairtypecode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[#333]">Cor da Barba (ID)</label>
                  <input
                    type="number"
                    min={0}
                    max={20}
                    value={rawMeta.facialhaircolorcode}
                    onChange={(e) => setMeta('facialhaircolorcode', Number(e.target.value) || 0)}
                    className="h-6 w-full border border-[#adadad] bg-white px-2 font-mono outline-none focus:border-[#0078d7]"
                  />
                </div>
              </div>
              <p className="pt-2 text-[11px] text-[#555]">
                Os códigos de rosto, cabelo e barba são gravados no projeto isolado e enviados
                para o jogo ao aplicar o Patch.
              </p>
            </fieldset>
          </div>
        )}
        </div>
      </div>
    </div>
  );
}
