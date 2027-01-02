import { useState } from 'react';
import type { KitPattern } from '../services/api';

interface KitPreviewSvgProps {
  color1: string;
  color2: string;
  color3: string;
  numberColor: string;
  pattern: KitPattern;
  collarType: number;
  logoUrl?: string | null;
  onLogoError?: () => void;
  number?: string;
}

export function KitPreviewSvg({
  color1,
  color2,
  color3,
  numberColor,
  pattern,
  collarType,
  logoUrl,
  onLogoError,
  number = '10',
}: KitPreviewSvgProps) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const effectiveLogoUrl = logoUrl && logoUrl !== failedUrl ? logoUrl : null;
  const clipId = `kit-torso-clip-${pattern}-${color1.replace('#', '')}-${color2.replace('#', '')}`;

  const sleeveFill = pattern === 'sleeves' ? color2 : color1;
  const collarFill = collarType % 2 === 1 ? color2 : color3;

  return (
    <svg
      viewBox="0 0 180 180"
      className="h-44 w-44 select-none"
      role="img"
      aria-label="Prévia do uniforme"
    >
      <defs>
        <clipPath id={clipId}>
          <path d="M55 24 L125 24 L129 66 L125 144 L55 144 L51 66 Z" />
        </clipPath>
      </defs>

      {/* Manga esquerda */}
      <path
        d="M55 24 L20 50 L36 78 L55 62 Z"
        fill={sleeveFill}
        stroke="#2c3e50"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      {/* Barra manga esquerda */}
      <path
        d="M20 50 L36 78 L42 73 L26 45 Z"
        fill={color3}
        opacity="0.9"
      />

      {/* Manga direita */}
      <path
        d="M125 24 L160 50 L144 78 L125 62 Z"
        fill={sleeveFill}
        stroke="#2c3e50"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      {/* Barra manga direita */}
      <path
        d="M160 50 L144 78 L138 73 L154 45 Z"
        fill={color3}
        opacity="0.9"
      />

      {/* Corpo principal */}
      <path
        d="M55 24 L125 24 L129 66 L125 144 L55 144 L51 66 Z"
        fill={color1}
        stroke="#2c3e50"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />

      {/* Estampa */}
      <g clipPath={`url(#${clipId})`}>
        {pattern === 'stripes_v' && (
          <>
            <rect x="63" y="20" width="12" height="130" fill={color2} />
            <rect x="84" y="20" width="12" height="130" fill={color2} />
            <rect x="105" y="20" width="12" height="130" fill={color2} />
          </>
        )}
        {pattern === 'stripes_h' && (
          <>
            <rect x="45" y="42" width="90" height="14" fill={color2} />
            <rect x="45" y="70" width="90" height="14" fill={color2} />
            <rect x="45" y="98" width="90" height="14" fill={color2} />
            <rect x="45" y="126" width="90" height="14" fill={color2} />
          </>
        )}
        {pattern === 'sash' && (
          <polygon points="48,22 72,22 134,146 110,146" fill={color2} />
        )}
        {pattern === 'halves' && (
          <rect x="90" y="20" width="46" height="130" fill={color2} />
        )}
      </g>

      {/* Contorno por cima da estampa */}
      <path
        d="M55 24 L125 24 L129 66 L125 144 L55 144 L51 66 Z"
        fill="none"
        stroke="#2c3e50"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />

      {/* Gola */}
      {collarType >= 2 ? (
        <path
          d="M72 24 L90 42 L108 24"
          fill={collarFill}
          stroke="#2c3e50"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M71 24 Q90 38 109 24 L104 20 Q90 30 76 20 Z"
          fill={collarFill}
          stroke="#2c3e50"
          strokeWidth="1.3"
        />
      )}

      {/* Escudo no peito (se houver logo) */}
      {effectiveLogoUrl && (
        <image
          href={effectiveLogoUrl}
          x="99"
          y="44"
          width="20"
          height="20"
          preserveAspectRatio="xMidYMid meet"
          onError={() => {
            setFailedUrl(effectiveLogoUrl);
            onLogoError?.();
          }}
        />
      )}

      {/* Número */}
      <text
        x="90"
        y="108"
        textAnchor="middle"
        fill={numberColor}
        fontSize="38"
        fontWeight="700"
        fontFamily="Segoe UI, Arial, sans-serif"
      >
        {number}
      </text>

      {/* Mini calção inferior (mostra cor 3) */}
      <rect
        x="62"
        y="150"
        width="56"
        height="20"
        rx="2"
        fill={color3}
        stroke="#2c3e50"
        strokeWidth="1.4"
      />
      <line x1="90" y1="158" x2="90" y2="170" stroke="#2c3e50" strokeWidth="1.2" />
    </svg>
  );
}
