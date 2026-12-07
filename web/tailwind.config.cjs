/** @type {import('tailwindcss').Config} */
const brand = {
  faint: "#0B0F19",
  muted: "#064E3B",
  subtle: "#047857",
  DEFAULT: "#00A76F",
  emphasis: "#14B87A",
  inverted: "#04140C",
};

const background = {
  muted: "#111827",
  subtle: "#111827",
  DEFAULT: "#161E2E",
  emphasis: "#273244",
};

const content = {
  subtle: "#9CA3AF",
  DEFAULT: "#D1D5DB",
  emphasis: "#F9FAFB",
  strong: "#FFFFFF",
  inverted: "#04140C",
};

const tremor = {
  brand,
  background,
  border: { DEFAULT: "#273244" },
  ring: { DEFAULT: "#273244" },
  content,
};

module.exports = {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
    "./node_modules/@tremor/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: "class",
  theme: {
    transparent: "transparent",
    current: "currentColor",
    extend: {
      colors: {
        canvas: "#0B0F19",
        sidebar: "#111827",
        card: "#161E2E",
        primary: "#00A76F",
        accent: "#FFAB00",
        ink: "#F9FAFB",
        muted: "#9CA3AF",
        line: "#273244",
        tremor,
        "dark-tremor": {
          ...tremor,
          brand: { ...brand, inverted: "#F9FAFB" },
        },
      },
      boxShadow: {
        "tremor-input": "none",
        "tremor-card": "none",
        "tremor-dropdown": "none",
        "dark-tremor-input": "none",
        "dark-tremor-card": "none",
        "dark-tremor-dropdown": "none",
      },
      borderRadius: {
        "tremor-small": "0.375rem",
        "tremor-default": "0.5rem",
        "tremor-full": "9999px",
      },
      fontSize: {
        "tremor-label": ["0.75rem", { lineHeight: "1rem" }],
        "tremor-default": ["0.875rem", { lineHeight: "1.25rem" }],
        "tremor-title": ["1.125rem", { lineHeight: "1.75rem" }],
        "tremor-metric": ["1.875rem", { lineHeight: "2.25rem" }],
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  safelist: [
    {
      pattern:
        /^(bg|text|border|ring|fill|stroke)-(slate|gray|blue|amber|emerald|rose|orange|yellow|cyan|red)-(50|100|200|300|400|500|600|700|800|900|950)(\/\d{1,3})?$/,
    },
  ],
  plugins: [require("@headlessui/tailwindcss")],
};
