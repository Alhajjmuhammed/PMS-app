/**
 * A release build may only be given an https address. Anything else stops the build
 * (metro.config.js) and, should one get through, the app says so (App.tsx): it must
 * never use the live server in silence instead of the one that was asked for.
 * CommonJS, because metro.config.js reads it too.
 */
function releaseAddressError(address) {
  const given = (address || '').trim();
  if (!given || /^https:\/\/[^\s/?#]+(\/\S*)?$/i.test(given)) return null;   // empty: the live server, on purpose
  return `EXPO_PUBLIC_API_BASE_URL is "${given}": a release build needs an address that starts with https:// `
    + '(leave it empty for the live server).';
}

module.exports = { releaseAddressError };
