import { useEffect, useState } from "react";
import { localDay } from "@/lib/meal-date";

export function useLocalDay() {
  const [today, setToday] = useState(() => localDay());
  useEffect(() => {
    const refresh = () => setToday(localDay());
    const timer = setInterval(refresh, 15000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, []);
  return today;
}
