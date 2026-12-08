/**
 * 本地 SVG 功能图标，复刻需求文档参考图（docs/ref-images/）。
 * 颜色为参考图像素采样近似值（image2/3/4，100% 缩放取色）。
 * 仅负责图标视觉，aria-hidden；交互与标题由卡片按钮提供。
 */
import type { ReactNode } from "react";

const ICON_SIZE = 60;

function Svg({ children }: { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 60 60"
      width={ICON_SIZE}
      height={ICON_SIZE}
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

/** 智能审稿：紫渐变底 + 浅紫文档（折角、横线）+ 红橙铅笔覆盖右下角 */
export function AuditIcon() {
  return (
    <Svg>
      <defs>
        <linearGradient id="ta-audit-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#6878E1" />
          <stop offset="1" stopColor="#7453AD" />
        </linearGradient>
        <linearGradient id="ta-audit-pencil" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FA5E4F" />
          <stop offset="1" stopColor="#FA9953" />
        </linearGradient>
      </defs>
      <rect width="60" height="60" rx="16" fill="url(#ta-audit-bg)" />
      {/* 文档主体（右上折角），整体放大约10% */}
      <path
        d="M19.6 12.2h13.6l9.8 9.8v23.6a3.8 3.8 0 0 1-3.8 3.8H19.6a3.8 3.8 0 0 1-3.8-3.8V16a3.8 3.8 0 0 1 3.8-3.8Z"
        fill="#DCD3E4"
      />
      {/* 折角（深紫） */}
      <path d="M33.2 12.2 43 22h-7.2a2.6 2.6 0 0 1-2.6-2.6Z" fill="#6D65C7" />
      {/* 文档横线 */}
      <rect x="21.6" y="26.2" width="14.6" height="3" rx="1.5" fill="#A49FDC" />
      <rect x="21.6" y="32.2" width="16.6" height="3" rx="1.5" fill="#A49FDC" />
      <rect x="21.6" y="38.2" width="11.4" height="3" rx="1.5" fill="#A49FDC" />
      {/* 红橙铅笔：放大并明显覆盖文档右下角 */}
      <g transform="rotate(45 38 39)">
        <rect x="34.8" y="25.4" width="6.4" height="16.4" rx="1.5" fill="url(#ta-audit-pencil)" />
        <rect x="34.8" y="23.6" width="6.4" height="3" rx="1.3" fill="#FFB59E" />
        <path d="M34.8 41.8h6.4l-3.2 6.4Z" fill="#FFD9A3" />
        <path d="M36.9 46l1.1 2.2 1.1-2.2Z" fill="#6D4C41" />
      </g>
    </Svg>
  );
}

/** 稿件润色：粉玫渐变底 + 黄橙大闪光 + 浅黄小闪光（保持大小层级） */
export function PolishIcon() {
  return (
    <Svg>
      <defs>
        <linearGradient id="ta-polish-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#F18AE6" />
          <stop offset="1" stopColor="#F4577F" />
        </linearGradient>
        <linearGradient id="ta-polish-star" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFD066" />
          <stop offset="1" stopColor="#FA8A5E" />
        </linearGradient>
      </defs>
      <rect width="60" height="60" rx="16" fill="url(#ta-polish-bg)" />
      {/* 大闪光 */}
      <path
        d="M33 18c1.2 6.4 4.6 9.8 11 11-6.4 1.2-9.8 4.6-11 11-1.2-6.4-4.6-9.8-11-11 6.4-1.2 9.8-4.6 11-11Z"
        fill="url(#ta-polish-star)"
      />
      {/* 小闪光 */}
      <path
        d="M21.5 20.5c.7 3.6 2.6 5.5 6.2 6.2-3.6.7-5.5 2.6-6.2 6.2-.7-3.6-2.6-5.5-6.2-6.2 3.6-.7 5.5-2.6 6.2-6.2Z"
        fill="#FFF3C2"
      />
      {/* 点缀 */}
      <circle cx="42.5" cy="41.5" r="2.1" fill="#FFF3E0" />
      <circle cx="20" cy="41" r="1.5" fill="#FFE082" />
    </Svg>
  );
}

/** 风格适配：蓝→亮青渐变底 + 放大20%的粉调调色盘（缺口、中心孔、五颜料点） */
export function AdaptIcon() {
  return (
    <Svg>
      <defs>
        <linearGradient id="ta-adapt-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#45B5FE" />
          <stop offset="1" stopColor="#0EE6FE" />
        </linearGradient>
        <linearGradient id="ta-adapt-palette" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFBCA6" />
          <stop offset="1" stopColor="#FF9FA8" />
        </linearGradient>
      </defs>
      <rect width="60" height="60" rx="16" fill="url(#ta-adapt-bg)" />
      {/* 调色盘主体（放大20%）+ 右侧缺口（evenodd 露出背景） */}
      <path
        fillRule="evenodd"
        d="M30 15a16 16 0 1 0 0 32 16 16 0 1 0 0-32Zm14 15.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 1 0 0-9Z"
        fill="url(#ta-adapt-palette)"
      />
      {/* 中心孔（米色） */}
      <circle cx="33.5" cy="30" r="2.7" fill="#EBC9B4" />
      {/* 五个颜料点 */}
      <circle cx="24.5" cy="25.5" r="2.6" fill="#F0564A" />
      <circle cx="30.5" cy="22.5" r="2.6" fill="#CD62F5" />
      <circle cx="36.8" cy="26.2" r="2.6" fill="#FFB84D" />
      <circle cx="24.2" cy="33.8" r="2.6" fill="#7BC47F" />
      <circle cx="30.5" cy="39.2" r="2.6" fill="#5AA5F5" />
    </Svg>
  );
}
