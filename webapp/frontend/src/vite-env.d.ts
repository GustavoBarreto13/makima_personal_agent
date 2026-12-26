/// <reference types="vite/client" />
/// <reference types="vite-plugin-pwa/client" />

/** Versão do site, do package.json. Preenchida por `define` no vite.config.ts. */
declare const __SITE_VERSION__: string
/** Momento da montagem do site (ISO 8601). */
declare const __SITE_BUILT_AT__: string
