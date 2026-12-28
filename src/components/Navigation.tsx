import { BookOpen, CalendarDays, ChevronLeft, ChevronRight, CircleUserRound, Plus, ReceiptText, Target } from "lucide-react";
import { offsetDay, shortDate } from "@/lib/journal";
import { weekday } from "@/lib/presentation";
import { Brand } from "./ui";

export function Navigation({ today, inHistory, jump, account, open, add, disabled }: {
  today: string; inHistory: boolean; jump: (day: string) => void; account: string;
  open: (name: "history" | "goals" | "account") => void; add: () => void; disabled: boolean;
}) {
  return <header className="topbar">
    <div className="container">
      <Brand />
      <nav aria-label="主导航">
        <button disabled={disabled} aria-current={!inHistory ? "page" : undefined} onClick={() => jump(today)}><BookOpen />今日</button>
        <button disabled={disabled} aria-current={inHistory ? "page" : undefined} onClick={() => open("history")}><CalendarDays />历史</button>
        <button disabled={disabled} className="nav-add primary" onClick={add}><span><Plus /></span>记一笔</button>
        <button disabled={disabled} className="nav-goals" onClick={() => open("goals")}><Target />目标</button>
        <button disabled={disabled} className="nav-profile" aria-label="我的账户" onClick={() => open("account")}>
          <CircleUserRound /><span>{account}</span><span>我的</span>
        </button>
      </nav>
    </div>
  </header>;
}

export function DayBar({ day, today, jump, settle, history }: {
  day: string; today: string; jump: (day: string) => void; settle: () => void; history: () => void;
}) {
  const title = today === day ? "今天" : day === offsetDay(today, -1) ? "昨天" : shortDate(day);
  return <div className="day-bar spread">
    <div className="row date-switch">
      <button className="icon-button" aria-label="前一天" onClick={() => jump(offsetDay(day, -1))}><ChevronLeft /></button>
      <button className="date-label" onClick={history}>
        <h1>{title}</h1><span>{title !== shortDate(day) ? shortDate(day) : day.slice(0, 4) + "年"} {weekday(day)}</span>
      </button>
      <button className="icon-button" aria-label="后一天" disabled={today === day} onClick={() => jump(offsetDay(day, 1))}><ChevronRight /></button>
    </div>
    <button className="secondary compact" onClick={settle}><ReceiptText size={18} />查看结算</button>
  </div>;
}
