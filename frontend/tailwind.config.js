/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ivory: '#faf8f5',
        burgundy: {
          50: '#fdf2f4',
          100: '#fbe6ea',
          200: '#f6d0d9',
          600: '#9f2c48',
          700: '#84223b',
          800: '#6f1f34',
          900: '#5e1d2f',
        },
        marigold: {
          50: '#fffbeb',
          100: '#fef3c7',
          200: '#fde68a',
          500: '#d97706',
          600: '#b45309',
          700: '#92400e',
        },
      },
    },
  },
  plugins: [],
};
