import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#070B14",
        surface: {
          DEFAULT: "#0D1424",
          elevated: "#121B2E",
          subtle: "#162238"
        },
        border: {
          subtle: "rgba(148, 163, 184, 0.14)",
          strong: "rgba(59, 130, 246, 0.35)"
        },
        brand: {
          blue: "#3B82F6",
          cyan: "#06B6D4"
        }
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif"
        ],
        mono: [
          "JetBrains Mono",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace"
        ]
      }
    }
  },
  plugins: []
} satisfies Config;
