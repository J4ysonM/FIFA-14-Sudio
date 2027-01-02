import type { ReactNode } from 'react';
import { useI18n, type TranslationKey } from '../lib/i18n';

export type MenuTabIconId =
  | 'projects'
  | 'players'
  | 'leagues'
  | 'clubs'
  | 'world'
  | 'compdata'
  | 'lang'
  | 'generator'
  | 'csv'
  | 'validation'
  | 'patch'
  | 'history'
  | 'undo';

const IMAGE_ICONS: Partial<
  Record<
    MenuTabIconId,
    {
      src: string;
      altKey: TranslationKey;
      cropClass: string;
    }
  >
> = {
  players: {
    src: '/src/assets/images/menu_player_cr7_1798886757200.jpg',
    altKey: 'icon.playersAlt',
    cropClass: 'object-cover object-[50%_18%] scale-[1.18] rounded-[3px]',
  },
  clubs: {
    src: '/src/assets/images/menu_club_madrid_1798886759147.jpg',
    altKey: 'icon.clubsAlt',
    cropClass: 'object-contain scale-[1.08] mix-blend-multiply',
  },
  leagues: {
    src: '/src/assets/images/menu_league_premier_1798886757791.jpg',
    altKey: 'icon.leaguesAlt',
    cropClass: 'object-contain scale-[1.06] mix-blend-multiply',
  },
  world: {
    src: '/src/assets/images/menu_tactics_pitch_1798886757544.jpg',
    altKey: 'icon.worldAlt',
    cropClass: 'object-contain scale-[1.14] mix-blend-multiply',
  },
  compdata: {
    src: '/src/assets/images/menu_trophy_compdata_1798886758180.jpg',
    altKey: 'icon.compdataAlt',
    cropClass: 'object-contain scale-[1.08] mix-blend-multiply',
  },
  patch: {
    src: '/src/assets/images/menu_patch_disc_1798886758101.jpg',
    altKey: 'icon.patchAlt',
    cropClass: 'object-contain scale-[1.12] mix-blend-multiply',
  },
};

function renderCustomSvg(id: MenuTabIconId, sizeClass: string, langBadge: string): ReactNode {
  switch (id) {
    case 'projects':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <path
            d="M3 8.5C3 7.1 4.1 6 5.5 6H12l2.4 2.8H26.5C27.9 8.8 29 9.9 29 11.3V24.5C29 25.9 27.9 27 26.5 27H5.5C4.1 27 3 25.9 3 24.5V8.5Z"
            fill="#eab308"
            stroke="#854d0e"
            strokeWidth="1.4"
          />
          <path
            d="M3 12.2C3 11.2 3.8 10.4 4.8 10.4H27.2C28.2 10.4 29 11.2 29 12.2V24.5C29 25.9 27.9 27 26.5 27H5.5C4.1 27 3 25.9 3 24.5V12.2Z"
            fill="#fde047"
            stroke="#854d0e"
            strokeWidth="1.4"
          />
          <circle cx="22.5" cy="19.5" r="5" fill="#ffffff" stroke="#1e293b" strokeWidth="1.3" />
          <polygon points="22.5,16.7 24.6,18.2 23.8,20.7 21.2,20.7 20.4,18.2" fill="#1e293b" />
        </svg>
      );
    case 'lang':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <circle cx="16" cy="16" r="12" fill="#38bdf8" stroke="#0369a1" strokeWidth="1.6" />
          <path
            d="M11 8.5c2.2.8 4.4.4 5.5 2.1.8 1.3-.9 2.9.2 4.2 1.2 1.4 3.8.5 5 2 1.1 1.4-.4 4.6-2.4 5.9-2 1.2-3.4.2-4.8-1.1-1.3-1.2-1.9-3-3.5-4.3-1.7-1.4-1.5-4.5-.8-6.6.3-.9.5-1.6.8-2.2Z"
            fill="#22c55e"
            stroke="#15803d"
            strokeWidth="1"
          />
          <ellipse cx="16" cy="16" rx="5.5" ry="12" fill="none" stroke="#bae6fd" strokeWidth="1.1" />
          <line x1="4.5" y1="16" x2="27.5" y2="16" stroke="#bae6fd" strokeWidth="1.1" />
          <rect x="17" y="18" width="12" height="9" rx="1.5" fill="#ffffff" stroke="#0f172a" strokeWidth="1.2" />
          <text
            x="23"
            y="24.5"
            textAnchor="middle"
            fontSize="6.5"
            fontWeight="700"
            fill="#005a9e"
          >
            {langBadge}
          </text>
        </svg>
      );
    case 'generator':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <circle cx="14" cy="10" r="5" fill="#fcd34d" stroke="#92400e" strokeWidth="1.4" />
          <path
            d="M5 26c0-4.8 4-8.2 9-8.2s9 3.4 9 8.2"
            fill="#2563eb"
            stroke="#1e3a8a"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <path
            d="M24.5 4.5l1.3 3 3.2.4-2.4 2.2.7 3.2-2.8-1.6-2.8 1.6.7-3.2-2.4-2.2 3.2-.4 1.3-3Z"
            fill="#facc15"
            stroke="#a16207"
            strokeWidth="1.2"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'csv':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <rect x="5" y="4" width="22" height="24" rx="2" fill="#ffffff" stroke="#166534" strokeWidth="1.6" />
          <rect x="5" y="4" width="22" height="6.5" rx="1.5" fill="#16a34a" />
          <line x1="5" y1="16" x2="27" y2="16" stroke="#86efac" strokeWidth="1.4" />
          <line x1="5" y1="22" x2="27" y2="22" stroke="#86efac" strokeWidth="1.4" />
          <line x1="13" y1="10.5" x2="13" y2="28" stroke="#86efac" strokeWidth="1.4" />
          <line x1="20.5" y1="10.5" x2="20.5" y2="28" stroke="#86efac" strokeWidth="1.4" />
          <text x="16" y="9" textAnchor="middle" fontSize="5" fontWeight="700" fill="#ffffff">
            CSV
          </text>
        </svg>
      );
    case 'validation':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <path
            d="M16 3.5L27 7.5V15.5C27 22.1 22.3 26.8 16 29C9.7 26.8 5 22.1 5 15.5V7.5L16 3.5Z"
            fill="#22c55e"
            stroke="#14532d"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path
            d="M11 16.2L14.5 19.7L21.5 12.2"
            fill="none"
            stroke="#ffffff"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'history':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <circle cx="16" cy="16" r="11.5" fill="#fef3c7" stroke="#b45309" strokeWidth="1.7" />
          <circle cx="16" cy="16" r="8.8" fill="#ffffff" stroke="#fde68a" strokeWidth="1" />
          <path
            d="M16 9.5V16L20.5 18.8"
            fill="none"
            stroke="#1d4ed8"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="16" cy="16" r="1.4" fill="#b45309" />
        </svg>
      );
    case 'undo':
      return (
        <svg viewBox="0 0 32 32" className={sizeClass} aria-hidden="true">
          <path
            d="M11 8L4.5 14L11 20V16.2C17.2 16.2 21.8 18.3 25 24.5C24.4 16.6 19.4 11.8 11 11.8V8Z"
            fill="#0284c7"
            stroke="#075985"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      );
    default:
      return null;
  }
}

export function MenuTabIcon({
  id,
  size = 'toolbar',
  disabled = false,
}: {
  id: MenuTabIconId;
  size?: 'toolbar' | 'menu';
  disabled?: boolean;
}) {
  const { t } = useI18n();
  const imgSpec = IMAGE_ICONS[id];
  const boxClass = size === 'toolbar' ? 'h-7 w-7' : 'h-4 w-4';

  if (imgSpec) {
    return (
      <span
        className={`menu-icon-img-frame relative inline-flex ${boxClass} shrink-0 items-center justify-center overflow-hidden transition-all duration-150 ${
          disabled ? 'opacity-45 grayscale' : ''
        }`}
      >
        <img
          src={imgSpec.src}
          alt={t(imgSpec.altKey)}
          referrerPolicy="no-referrer"
          className={`h-full w-full select-none ${imgSpec.cropClass}`}
          draggable={false}
        />
      </span>
    );
  }

  return (
    <span
      className={`inline-flex ${boxClass} shrink-0 items-center justify-center transition-opacity duration-150 ${
        disabled ? 'opacity-45 grayscale' : ''
      }`}
    >
      {renderCustomSvg(id, 'h-full w-full', t('icon.langBadge'))}
    </span>
  );
}
