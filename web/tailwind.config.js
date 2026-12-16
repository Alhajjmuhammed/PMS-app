/** @type {import('tailwindcss').Config} */

// Easyfix design system - same palette as Easyfix EMS (ems.easyfixsoft.com),
// converted from its OKLCH values so the products look like one family.
//   brand  - deep Easyfix green/teal (sidebar, primary buttons, focus)
//   accent - the lime from the Easyfix logo (highlights, active markers)
//   ink    - neutral greys for text, borders and backgrounds
const brand = {
  50: '#edfbf9',
  100: '#d4f5f0',
  200: '#adece2',
  300: '#76dbcc',
  400: '#3fc0ae',
  500: '#18a391',
  600: '#048374',
  700: '#02655a',
  800: '#084e46',
  900: '#0b3e39',
  950: '#01211e',
};

module.exports = {
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        brand,
        // Small grey words must stay readable on white (4.5 : 1; Tailwind's own 400 has 2.6 : 1)
        slate: { 400: '#64748b' },
        gray: { 400: '#6b7280' },
        accent: {
          300: '#c4e08a',
          400: '#a7cf4e',
          500: '#8fbb36',
          600: '#1b9b52',
          700: '#115535',
        },
        ink: {
          50: '#f9fafb',
          100: '#f3f4f7',
          200: '#e5e8ec',
          300: '#d0d4da',
          400: '#9da1a9',
          500: '#6f747c',
          600: '#50545c',
          700: '#3c4047',
          800: '#25292e',
          900: '#16191d',
          950: '#080a0d',
        },
        // The pages were built with blue/indigo/primary as the main colour;
        // pointing them at the brand palette re-themes every page at once.
        primary: brand,
        blue: brand,
        indigo: brand,
      },
      boxShadow: {
        card: '0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.06)',
        raised: '0 4px 6px -1px rgb(15 23 42 / 0.07), 0 2px 4px -2px rgb(15 23 42 / 0.05)',
        float: '0 20px 40px -12px rgb(15 23 42 / 0.25)',
      },
    },
  },
  plugins: [],
}
