/**
 * Metro configuration for React Native with code obfuscation
 * https://facebook.github.io/metro/docs/configuration
 *
 * @type {import('metro-config').MetroConfig}
 */

const { getDefaultConfig } = require('expo/metro-config');

const { releaseAddressError } = require('./src/config/apiAddress');

const config = getDefaultConfig(__dirname);

// The address is written into the built code: without it in the cache key a build for another
// server would keep the address of the build before it.
config.cacheVersion = `${config.cacheVersion || ''}|${process.env.EXPO_PUBLIC_API_BASE_URL || ''}`;

// Production optimizations
if (process.env.NODE_ENV === 'production') {
  const wrong = releaseAddressError(process.env.EXPO_PUBLIC_API_BASE_URL);
  if (wrong) throw new Error(wrong);

  // Enable minification
  config.transformer = {
    ...config.transformer,
    minifierConfig: {
      keep_classnames: false, // Obfuscate class names
      keep_fnames: false, // Obfuscate function names
      mangle: {
        toplevel: true, // Mangle top-level variable and function names
        keep_classnames: false,
        keep_fnames: false,
      },
      compress: {
        drop_console: true, // Remove console.log statements
        drop_debugger: true, // Remove debugger statements
        pure_funcs: ['console.log', 'console.info', 'console.debug'], // Remove specific console methods
        passes: 3, // Multiple compression passes for better results
      },
      output: {
        comments: false, // Remove all comments
        beautify: false, // Don't beautify output (makes it harder to read)
      },
    },
  };
}

module.exports = config;
