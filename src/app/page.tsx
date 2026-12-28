import { headers } from "next/headers";
import { requiredUpgrade } from "@/lib/android-version";
import Upgrade from "./android/Upgrade";
import { connection } from "next/server";
import LegacyHome from "@/components/LegacyHome";
import LabShell from "./lab/LabShell";

export default async function Home() {
  await connection();
  const old = requiredUpgrade((await headers()).get("user-agent"));
  if (old) return <Upgrade version={old} />;
  return process.env.DAYBITES_CHAT === "1" ? (
    <LabShell hosted />
  ) : (
    <LegacyHome />
  );
}
