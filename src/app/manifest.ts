import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "食迹 · DayBites", short_name: "食迹", lang: "zh-CN",
    start_url: "/", display: "standalone", background_color: "#fffdf6", theme_color: "#fffdf6",
    icons: [192, 512].map(size => ({ src: `/icon-${size}.png`, sizes: `${size}x${size}`, type: "image/png" })),
  };
}
