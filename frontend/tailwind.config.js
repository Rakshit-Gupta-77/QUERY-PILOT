/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // Renamed in spirit only — every existing `brand-*` className in the
        // app now resolves to the new emerald accent instead of the old blue,
        // so the whole product re-skins without touching every file's markup.
        brand: {
          50: "#e9fdf4",
          100: "#c8f9e2",
          200: "#94f2c6",
          300: "#57e6a4",
          400: "#22d480",
          500: "#0fbf72",
          600: "#059a5c",
          700: "#04794a",
          800: "#065f3e",
          900: "#064e34",
          950: "#022c1f",
        },
        // Dark neutral scale — background/surface/border/text for the whole
        // black-and-green shell. 950 is the page background, 800 is a card
        // surface, 500-600 are borders, 300/400 are muted/secondary text,
        // 50-100 are primary (near-white) text.
        ink: {
          50: "#f4f6f8",
          100: "#e4e8ec",
          200: "#c7cdd6",
          300: "#9aa3b2",
          400: "#6b7484",
          500: "#4d5563",
          600: "#363c48",
          700: "#262b35",
          800: "#181c24",
          900: "#101319",
          950: "#08090c",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(15,191,114,0.35), 0 0 24px -4px rgba(15,191,114,0.35)",
      },
    },
  },
  plugins: [],
}
