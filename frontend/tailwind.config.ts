import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#07090c",
          900: "#0b0e13",
          850: "#10141b",
          800: "#151a23",
          700: "#1e2530",
          600: "#2a3240",
          500: "#3b4556",
          400: "#5b6678",
          300: "#8a94a6",
          200: "#b9c1cf",
          100: "#e4e8ef",
        },
        lime: {
          DEFAULT: "#c6f24e",
          soft: "#d9f78a",
          dim: "#7d9a2f",
        },
        ok: "#4ade80",
        warn: "#fbbf24",
        bad: "#f87171",
        info: "#7dd3fc",
      },
      fontFamily: {
        display: ['"Space Grotesk"', "ui-sans-serif", "system-ui", "sans-serif"],
        sans: ['"Space Grotesk"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
