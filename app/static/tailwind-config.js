// accent = petrol; data colors (variant categories) keep Tailwind's own hues
tailwind.config = {
  theme: {
    extend: {
      fontSize: {
        xs: ["var(--min-text-size)", "1.25rem"],
        sm: ["var(--min-text-size)", "1.25rem"],
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "ui-sans-serif", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "monospace"],
      },
      colors: {
        accent: {
          50: "#1f3b3e",
          100: "#24494c",
          200: "#2c5d61",
          300: "#357479",
          400: "#3f8f95",
          500: "#1d7f88",
          600: "#4fb3bb",
          700: "#6cc4cb",
          800: "#8fd4d9",
          900: "#b5e4e7",
        },
        // one dim palette: slate scale inverted (50 = raised surface, 900 = brightest text)
        slate: {
          50: "#2b3238",
          100: "#313940",
          200: "#3a434b",
          300: "#4a545d",
          400: "#7f8b95",
          500: "#98a4ad",
          600: "#aeb9c1",
          700: "#c3ccd3",
          800: "#d5dde2",
          900: "#e6ecf0",
        },
        white: "#262c31",
        rose: { 600: "#f28b82", 700: "#f08a80" },
        amber: { 700: "#e3b45a" },
        emerald: { 700: "#5ccb9b" },
      },
    },
  },
};
