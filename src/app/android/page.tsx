import { headers } from "next/headers";
import { requiredUpgrade } from "@/lib/android-version";
import Upgrade from "./Upgrade";

export default async function AndroidDownload() {
  return (
    <Upgrade version={requiredUpgrade((await headers()).get("user-agent"))} />
  );
}
