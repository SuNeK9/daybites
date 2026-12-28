"use client";

import { httpApi } from "@/client/api";
import { defaultViews } from "@/components/views";
import { DayBites } from "@/components/DayBites";

export default function Home() {
  return <DayBites api={httpApi} views={defaultViews} />;
}
