/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        panel: '#0d1418',
        panel2: '#111b21',
        edge: '#1d2b33',
        accent: '#00e5ff',
        mil: '#7ee81a',
      },
      keyframes: {
        'alert-pulse': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.35' },
        },
        'slide-down': {
          from: { transform: 'translateY(-100%)', opacity: '0' },
          to: { transform: 'translateY(0)', opacity: '1' },
        },
        'scan': {
          from: { transform: 'translateY(-100%)' },
          to: { transform: 'translateY(1000%)' },
        },
      },
      animation: {
        'alert-pulse': 'alert-pulse 0.8s ease-in-out infinite',
        'slide-down': 'slide-down 0.25s ease-out',
        'scan': 'scan 6s linear infinite',
      },
    },
  },
  plugins: [],
};
