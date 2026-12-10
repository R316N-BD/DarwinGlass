/**
 * Golden Gate glass presets.
 * KDE reference values are preserved for traceability; GNOME values are the
 * practical CSS/St approximations used by the shell extension.
 */
export const GG_GLASS_PRESETS = Object.freeze({
  'golden-gate-official': Object.freeze({
    label: 'Golden Gate (Official)',
    kde: Object.freeze({
      BlurStrength: 4.0,
      NoiseStrength: 0,
      RgbDriftStrength: 8.0,
      MagnifyGlassStrength: 0.032,
      RefractionWidth: 64.0,
      HighlightWidth: 16.0,
      HighlightStrength: 0.1,
      Brightness: 1.1,
      Contrast: 1.0,
      Saturation: 1.13,
      DarkGradientOverlay: true,
      GradientTopColor: '#cecece',
      GradientCenterColor: '#cecece',
      GradientBottomColor: '#cecece',
      GradientTopOpacity: 1.0,
      GradientCenterOpacity: 0.69,
      GradientBottomOpacity: 0.0,
      GradientCenterPosition: 0.56,
    }),
    gnome: Object.freeze({
      light: Object.freeze({
        background: 'rgba(242, 238, 232, 0.74)',
        backgroundStrong: 'rgba(248, 245, 240, 0.86)',
        border: 'rgba(255, 255, 255, 0.55)',
        highlight: 'rgba(255, 255, 255, 0.45)',
        text: '#1F1A14',
      }),
      dark: Object.freeze({
        background: 'rgba(28, 26, 24, 0.58)',
        backgroundStrong: 'rgba(36, 33, 30, 0.74)',
        border: 'rgba(255, 255, 255, 0.16)',
        highlight: 'rgba(255, 255, 255, 0.10)',
        text: '#F7F3EA',
      }),
    }),
  }),
});

export const DEFAULT_GLASS_PRESET = 'golden-gate-official';
