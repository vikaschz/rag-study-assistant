const color = (token) => `rgb(var(--${token}) / <alpha-value>)`

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        ink: color('ink'),
        muted: color('muted'),
        line: color('line'),
        'switch-track': color('switch-track'),
        canvas: color('canvas'),
        surface: color('surface'),
        accent: {
          DEFAULT: color('accent'),
          strong: color('accent-strong'),
          muted: '#eeebff',
        },
        brand: {
          50: color('brand-50'),
          100: color('brand-100'),
          500: color('brand-500'),
          600: color('brand-600'),
          700: color('brand-700'),
          800: color('brand-800'),
        },
        danger: {
          DEFAULT: color('danger'),
          strong: color('danger-strong'),
          soft: color('danger-soft'),
          line: color('danger-line'),
          ink: color('danger-ink'),
        },
        success: {
          soft: color('success-soft'),
          line: color('success-line'),
          ink: color('success-ink'),
        },
        teal: {
          soft: color('teal-soft'),
          ink: color('teal-ink'),
        },
      },
      boxShadow: {
        soft: '0 8px 24px rgba(0, 0, 0, 0.08)',
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
