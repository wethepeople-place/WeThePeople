import { ExpoConfig, ConfigContext } from "expo/config";

const LOCAL_API_URL = "http://127.0.0.1:8006";
const LOCAL_PUBLIC_WEB_URL = "http://127.0.0.1:5173";
const REQUIRE_REMOTE_ORIGINS =
  process.env.WTP_REQUIRE_REMOTE_ORIGINS === "1"
  || Boolean(process.env.EAS_BUILD_PROFILE || process.env.EAS_BUILD_PLATFORM);

function resolveOrigin(variableName: "WTP_API_URL" | "WTP_PUBLIC_WEB_URL", localFallback: string): string {
  const configured = process.env[variableName]?.trim();
  if (!configured) {
    if (REQUIRE_REMOTE_ORIGINS) {
      throw new Error(`${variableName} must be set for a PoliticsGram release build.`);
    }
    return localFallback;
  }

  let parsed: URL;
  try {
    parsed = new URL(configured);
  } catch {
    throw new Error(`${variableName} must be a valid URL origin.`);
  }
  if (!["http:", "https:"].includes(parsed.protocol)) {
    throw new Error(`${variableName} must use HTTP or HTTPS.`);
  }
  if (
    parsed.username
    || parsed.password
    || parsed.search
    || parsed.hash
    || parsed.pathname !== "/"
  ) {
    throw new Error(`${variableName} must contain an origin only, without credentials, a path, query, or fragment.`);
  }
  if (REQUIRE_REMOTE_ORIGINS && parsed.protocol !== "https:") {
    throw new Error(`${variableName} must use HTTPS for a PoliticsGram release build.`);
  }
  return parsed.origin;
}

const API_URL = resolveOrigin("WTP_API_URL", LOCAL_API_URL);
const PUBLIC_WEB_URL = resolveOrigin("WTP_PUBLIC_WEB_URL", LOCAL_PUBLIC_WEB_URL);
const CREATOR_VIDEO_UPLOADS_ENABLED = process.env.WTP_CREATOR_VIDEO_UPLOADS_ENABLED === "1";

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: "PoliticsGram",
  slug: "WeThePeople-App",
  version: "1.1.0",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "light",
  newArchEnabled: true,
  splash: {
    image: "./assets/splash-icon.png",
    resizeMode: "contain",
    backgroundColor: "#FFFFFF",
  },
  ios: {
    supportsTablet: false,
    bundleIdentifier: "com.wethepeople.app",
  },
  android: {
    adaptiveIcon: {
      foregroundImage: "./assets/adaptive-icon.png",
      backgroundColor: "#FFFFFF",
    },
    edgeToEdgeEnabled: true,
    package: "com.wethepeople.app",
  },
  web: {
    favicon: "./assets/favicon.png",
  },
  plugins: ["expo-video", "expo-font"],
  owner: "obelus-labs-llc",
  runtimeVersion: {
    policy: "appVersion",
  },
  updates: {
    url: "https://u.expo.dev/ae474545-4ca6-48f8-be3d-64b03515ad55",
  },
  extra: {
    apiUrl: API_URL,
    publicWebUrl: PUBLIC_WEB_URL,
    creatorVideoUploadsEnabled: CREATOR_VIDEO_UPLOADS_ENABLED,
    eas: {
      projectId: "ae474545-4ca6-48f8-be3d-64b03515ad55",
    },
  },
});
