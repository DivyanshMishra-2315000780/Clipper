/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: '#070B14',
        panel: '#0F1624',
        panelHover: '#162033',
      },
    },
  },
  plugins: [],
};
