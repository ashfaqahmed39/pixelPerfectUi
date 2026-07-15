/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontSize: {
        'xxs': '8px',
      },
      colors: {
        primary: {
          50: '#f5f7ff',
          100: '#ebf0fe',
          200: '#d6e0fd',
          300: '#b3c7fb',
          400: '#8aa5f7',
          500: '#667eea',
          600: '#5568d3',
          700: '#4553b8',
          800: '#3a4695',
          900: '#333d77',
          950: '#db4baf',
          960: '#8a3de6',
          970: '#c23ac8',
          980: '#b952e1',
          940: '#fcfafc',
          
        },
      },
      animation: {
        'spin-slow': 'spin 3s linear infinite',
      },
      boxShadow: {
        soft: '0 10px 30px rgba(50, 75, 130, 0.1)',
      },
    },
  },
  plugins: [],
}
