interface ImportMetaEnv {
  readonly DEV: boolean
  readonly VITE_API_BASE_URL?: string
  readonly VITE_SITE_IDENTITY?: 'wethepeople' | 'politicsgram'
  readonly VITE_ENABLE_DEVELOPMENT_WATCH_EMBED?: string
  readonly VITE_ENABLE_CREATOR_VIDEO_UPLOADS?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

