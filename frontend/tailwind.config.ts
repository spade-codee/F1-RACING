import type { Config } from "tailwindcss";

/**
 * Design tokens for the Race Intelligence instrument panel.
 *
 * The palette is deliberately near-monochrome. Colour in this interface is a
 * data channel, not decoration: team identity, tyre compound, sector state and
 * severity all need to be distinguishable at a glance, and they cannot be if
 * the chrome is already competing for attention. One accent (hi-vis chartreuse)
 * is reserved exclusively for interactive and live state.
 */
const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Surfaces, darkest to lightest
        void: "#08090A",
        panel: "#0C0E10",
        raised: "#111417",
        elevated: "#161A1E",

        // Hairline structure
        rule: "#1A1E23",
        "rule-strong": "#272E36",

        // Type
        ink: "#E9ECEF",
        "ink-dim": "#9AA3AC",
        "ink-faint": "#5E666E",
        "ink-ghost": "#3A4148",

        // The single interactive accent
        signal: "#D9FF47",
        "signal-dim": "#A5C42A",
        "signal-deep": "#2A3308",

        // Semantic state
        ok: "#3DD68C",
        warn: "#FFB020",
        alert: "#FF4D4D",
        info: "#4DA3FF",

        // Tyre compounds -- canonical motorsport colours
        "tyre-soft": "#FF3B3B",
        "tyre-medium": "#FFD23F",
        "tyre-hard": "#EAEAEA",
        "tyre-inter": "#3DD68C",
        "tyre-wet": "#3B8CFF",

        // Timing sectors
        "sector-purple": "#B36BFF",
        "sector-green": "#3DD68C",
        "sector-yellow": "#FFD23F",
      },
      fontFamily: {
        // Condensed grotesque for technical labels -- the voice of broadcast
        // timing graphics and instrument silkscreen.
        display: ["var(--font-display)", "Barlow Condensed", "sans-serif"],
        sans: ["var(--font-sans)", "Archivo", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "ui-monospace", "monospace"],
      },
      fontSize: {
        // A deliberately tight scale. Dense interfaces need many steps at the
        // small end and almost nothing above 24px.
        micro: ["9px", { lineHeight: "12px", letterSpacing: "0.09em" }],
        tiny: ["10px", { lineHeight: "13px", letterSpacing: "0.07em" }],
        xs: ["11px", { lineHeight: "15px", letterSpacing: "0.02em" }],
        sm: ["12px", { lineHeight: "17px" }],
        base: ["13px", { lineHeight: "19px" }],
        md: ["15px", { lineHeight: "21px" }],
        lg: ["18px", { lineHeight: "24px" }],
        xl: ["22px", { lineHeight: "27px" }],
        "2xl": ["28px", { lineHeight: "32px", letterSpacing: "-0.01em" }],
        "3xl": ["38px", { lineHeight: "40px", letterSpacing: "-0.02em" }],
        "4xl": ["56px", { lineHeight: "56px", letterSpacing: "-0.03em" }],
        "5xl": ["84px", { lineHeight: "80px", letterSpacing: "-0.035em" }],
      },
      borderRadius: {
        // Instruments have tight corners. Nothing here is a pill.
        none: "0",
        sm: "2px",
        DEFAULT: "3px",
        md: "4px",
        lg: "6px",
      },
      transitionTimingFunction: {
        instrument: "cubic-bezier(0.2, 0, 0, 1)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "sweep-in": {
          from: { opacity: "0", clipPath: "inset(0 100% 0 0)" },
          to: { opacity: "1", clipPath: "inset(0 0 0 0)" },
        },
        "pulse-live": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.3" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.4s cubic-bezier(0.2,0,0,1) both",
        "sweep-in": "sweep-in 0.6s cubic-bezier(0.2,0,0,1) both",
        "pulse-live": "pulse-live 2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
