import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "食迹 · DayBites",
  description: "记录每一餐，回顾每天的营养摄入。",
  appleWebApp: { capable: true, title: "食迹", statusBarStyle: "default" },
  icons: { icon: "/art/mark.svg", apple: "/icon-180.png" },
};

export const viewport: Viewport = {
  themeColor: "#fffdf6", width: "device-width", initialScale: 1, viewportFit: "cover",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
