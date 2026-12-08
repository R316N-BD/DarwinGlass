/**
 * Golden Gate GNOME design tokens (GG Core).
 * Source of truth mirrors design-system/tokens/*.json.
 * Keep values in sync when updating the design system.
 */
export const GG_TOKENS = Object.freeze({
  version: '0.2.0',
  accent: Object.freeze({
    gold: '#F5B041',
    goldSoft: '#F5D27A',
    goldDeep: '#C98A1F',
    amber: '#FFB84D',
  }),
  radii: Object.freeze({
    xs: 6,
    sm: 10,
    md: 14,
    lg: 20,
    xl: 28,
    pill: 999,
    window: 14,
    control: 8,
  }),
  motion: Object.freeze({
    fast: 120,
    normal: 220,
    slow: 320,
    emphasis: 480,
    easing: Object.freeze({
      standard: 'ease-out',
      decelerate: 'cubic-bezier(0.0, 0.0, 0.2, 1)',
      accelerate: 'cubic-bezier(0.4, 0.0, 1, 1)',
    }),
  }),
  borders: Object.freeze({
    width: '1px',
    focusWidth: '2px',
    specularLight: 'rgba(255, 255, 255, 0.55)',
    specularDark: 'rgba(255, 255, 255, 0.16)',
    subtleDark: 'rgba(255, 255, 255, 0.08)',
    accent: 'rgba(245, 176, 65, 0.45)',
  }),
  typography: Object.freeze({
    ui: "Cantarell, 'SF Pro Text', 'Helvetica Neue', sans-serif",
    mono: "'JetBrains Mono', 'SF Mono', monospace",
    size: Object.freeze({xs: 10, sm: 11, md: 13, lg: 15, xl: 20}),
    weight: Object.freeze({regular: 400, medium: 500, semibold: 600, bold: 700}),
  }),
  geometry: Object.freeze({
    dock: Object.freeze({
      iconSize: 39,
      safeArea: 56,
      iconCanvas: 64,
      trashArtworkHeight: 53,
      edgeMargin: 0,
      spacing: 4,
      magnification: 1.09,
      magnifyDurationMs: 140,
      compact: true,
    }),
    menu: Object.freeze({
      cornerExtent: 17,
      contentInset: 5,
      selectedRowRadius: 8,
      referenceRowHeight: 24,
      borderWidth: 1,
      shape: 'continuous-squircle',
    }),
    icon: Object.freeze({
      squircleExponent: 4,
      topbarSymbolicViewBox: 16,
      topbarSymbolicInset: 1,
    }),
  }),
  shadows: Object.freeze({
    light: Object.freeze({
      panel: '0 8px 24px rgba(24, 18, 10, 0.18)',
      surface: '0 2px 10px rgba(24, 18, 10, 0.12)',
      insetHighlight: 'inset 0 1px 0 rgba(255,255,255,0.65)',
    }),
    dark: Object.freeze({
      panel: '0 10px 28px rgba(0, 0, 0, 0.35)',
      surface: '0 2px 12px rgba(0, 0, 0, 0.28)',
      insetHighlight: 'inset 0 1px 0 rgba(255,255,255,0.12)',
    }),
  }),
  status: Object.freeze({
    success: '#7ED957',
    warning: '#FFB84D',
    danger: '#FF6B6B',
    info: '#6EC6FF',
  }),
});
