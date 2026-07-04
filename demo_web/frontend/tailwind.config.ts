import type { Config } from "tailwindcss";

// Token màu Honda trỏ vào CSS variables (định nghĩa ở globals.css). Nhờ vậy đổi theme
// sáng/tối chỉ cần đổi biến — component không cần biến thể dark:.
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        hred: "var(--h-accent)",
        hredStrong: "var(--h-accent-strong)",
        hredSoft: "var(--h-accent-soft)",
        surface: "var(--h-surface)",
        surface2: "var(--h-surface-2)",
        hborder: "var(--h-border)",
        hborderStrong: "var(--h-border-strong)",
        ink: "var(--h-text)",
        muted: "var(--h-muted)",
        faint: "var(--h-faint)",
        ok: "var(--h-ok)",
        okSoft: "var(--h-ok-soft)",
        warn: "var(--h-warn)",
        warnSoft: "var(--h-warn-soft)",
        info: "var(--h-info)",
        infoSoft: "var(--h-info-soft)",
      },
      boxShadow: {
        h: "var(--h-shadow)",
        hlg: "var(--h-shadow-lg)",
      },
      borderRadius: {
        xl2: "16px",
      },
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica",
          "Arial",
          "sans-serif",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
