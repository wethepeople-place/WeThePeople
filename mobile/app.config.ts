import { ExpoConfig, ConfigContext } from "expo/config";

// Read from environment - set WTP_API_URL before running expo start/eas update
// to override (e.g. local dev against http://10.0.0.x:8006). The fallback is
// production so an EAS update without WTP_API_URL exported doesn't ship a
// localhost URL that the phone can't reach.
const API_URL = process.env.WTP_API_URL || "https://api.wethepeople.place";
const PUBLIC_WEB_URL = process.env.WTP_PUBLIC_WEB_URL || "https://wethepeople.place";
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

