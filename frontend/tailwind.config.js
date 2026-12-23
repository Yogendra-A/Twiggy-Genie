/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        cream: "#FAF7F2",
        surface: "#FFFFFF",
        ink: "#1C1917",
        muted: "#6B6560",
        coral: {
          DEFAULT: "#E85D2C",
          hover: "#D1491B",
          soft: "#FFF1EC",
        },
        leaf: {
          DEFAULT: "#15803D",
          soft: "#ECFDF3",
        },
        line: "#E8E1D9",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "Inter", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
