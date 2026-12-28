import { Evidence } from "./MealTable";
import { foodSource } from "@/lib/meal-analysis";
import { NutrientSources } from "./NutrientSources";
import { GoalBars } from "./GoalBars";
import { duplicateIds } from "@/lib/meal-duplicates";
import { useEffect, useState } from "react";
import { ArrowRight, CalendarDays, ChevronLeft, ChevronRight, Flame } from "lucide-react";
import { monthGrid, type CalendarTotal, type MonthView } from "@/lib/calendar";
import type { JournalApi } from "@/lib/contracts";
import { offsetDay, shortDate, trackedFields, type Entry, type LedgerView, type Meal } from "@/lib/journal";
import { amountText, dailyRecords, nutritionText, summary, weekday } from "@/lib/presentation";
import { ErrorNotice } from "../ui";

const compact = new Intl.NumberFormat("zh-CN", { useGrouping: false, maximumFractionDigits: 0 });
function kcalText(total?: CalendarTotal) {
  if (!total) return "—";
  if (total.kcal === null) return "未知";
  return compact.format(total.kcal) + (total.partial ? "*" : "");
}

export function Calendar({ day, today, load, select, revision }: {
  day: string; today: string; revision: string | null; load: JournalApi["history"]; select: (day: string) => void;
}) {
  const month = day.slice(0, 7);
  const [data, setData] = useState<MonthView>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let current = true;
    setError("");
    load(month).then(next => {
      if (current) setData(next);
    }).catch(err => {
      if (current) setError(err instanceof Error ? err.message : "读取日历失败");
    });
    return () => { current = false; };
  }, [load, month, retry, revision]);

  const { previous, next, dates } = monthGrid(month);
  const days = data?.month === month ? data.days : undefined;
  const [year, mm] = month.split("-");
  function move(target: string) {
    if (target < "0001-01" || target > today.slice(0, 7)) return;
    const last = offsetDay(monthGrid(target).next + "-01", -1);
    const date = target + "-" + day.slice(8);
    select([today, last, date].sort()[0]);
  }
  return <section className="month-card" aria-label="每日热量">
    <div className="month-heading">
      <button className="icon-button" aria-label="上个月" onClick={() => move(previous)}><ChevronLeft size={21} /></button>
      <label className="month"><CalendarDays size={19} />{year} 年 {Number(mm)} 月
        <input type="month" aria-label="选择年月" value={month} min="0001-01" max={today.slice(0, 7)} onChange={event => {
          if (/^\d{4}-\d\d$/.test(event.target.value) && event.target.validity.valid) move(event.target.value);
        }} /></label>
      <button className="icon-button" aria-label="下个月" disabled={next > today.slice(0, 7)} onClick={() => move(next)}><ChevronRight size={21} /></button>
    </div>
    {error && <div className="row"><ErrorNotice message={error} /><button className="link" onClick={() => setRetry(v => v + 1)}>重试</button></div>}
    <div className="calendar" aria-busy={!days && !error}>
      {[..."一二三四五六日"].map(text => <small key={text}>{text}</small>)}
      {dates.map((date, index) => {
        if (!date) return <span key={index} />;
        const total = days?.[date];
        const value = date > today ? "" : days ? kcalText(total) : "…";
        return <button key={date} aria-label={date} aria-pressed={date === day} disabled={date > today}
          aria-current={date === today ? "date" : undefined} aria-describedby={"kcal-" + date}
          className={total ? "has-record" : ""} onClick={() => select(date)}>
          <span>{Number(date.slice(-2))}</span>
          <small id={"kcal-" + date} data-long={value.length > 5}>{value}</small>
        </button>;
      })}
    </div>
    <div className="calendar-caption">
      <span><Flame size={15} fill="#ff9955" />每日热量 · kcal</span>
      <span>— 未记录{days && Object.values(days).some(value => value.partial) && "　* 部分缺失"}</span>
    </div>
  </section>;
}

function HistoryFood({ item, flagged, openDetail }: {
  item: Entry; flagged: boolean; openDetail?: () => void;
}) {
  const line = <>
    <span>{item.name} <small>{amountText(item)}</small> {flagged && <span className="duplicate-flag">可能重复</span>}</span>
    <span>{nutritionText("kcal", item.nutrition.kcal)}{item.nutrition.kcal !== null && " kcal"}<ChevronRight size={15} /></span>
  </>;
  if (openDetail) return <button className="food-line" onClick={openDetail}>{line}</button>;
  return <details className="history-food">
    <summary className="food-line row">{line}</summary>
    <div className="history-facts">
      <dl>{trackedFields.map(({ key, label, unit }) => {
        const amount = item.nutrition[key];
        return <div key={key}><dt>{label}</dt><dd>{amount == null ? "未知" : nutritionText(key, amount) + " " + unit}</dd></div>;
      })}</dl>
      <strong>{foodSource(item)}</strong>
      <Evidence entry={item} />
    </div>
  </details>;
}

export function DailyFoods({ view, jump, detail }: {
  view: LedgerView; jump?: (day: string) => void; detail?: (meal: Meal, entryId: string) => void;
}) {
  const { recorded, groups } = dailyRecords(view);
  const { value, missing } = summary(recorded);
  const flagged = duplicateIds(recorded);
  const skipped = groups.filter(group => group.skipped).map(group => group.label);
  return <section className="history-day" aria-label="当日食物" aria-live="polite">
    <div className="history-date spread">
      <div><h2>{shortDate(view.day)}</h2><small>{weekday(view.day)}</small></div>
      <div className="day-calories">{recorded.length ? <><b>{value("kcal")}</b> kcal</> : "未记录"}</div>
    </div>
    <GoalBars view={view} />
    {recorded.length > 0 && <NutrientSources key={view.day} view={view} items={recorded} />}
    {recorded.length ? groups.map(group => group.items.length > 0 && <div key={group.id} className="history-meal">
      <h3><img width="34" height="30" src={"/art/" + group.id + ".svg"} alt="" />{group.label}</h3>
      {group.items.map(item => <HistoryFood key={item.id} item={item} flagged={flagged.has(item.id)}
        openDetail={detail ? () => detail(group.id, item.id) : undefined} />)}
    </div>) : <div className="history-empty">
      <img src="/art/walk.svg" alt="" width="100" /><p>这一天还没有食物入账</p>
    </div>}
    {skipped.length > 0 && <p className="muted">{skipped.join("、")}未吃</p>}
    {missing.includes("kcal") && <p className="muted">部分热量未知，累计仅包含已知数值。</p>}
    {jump && <button className="secondary" onClick={() => jump(view.day)}>查看当天账本<ArrowRight size={17} /></button>}
  </section>;
}

export function History({ view, today, load, select, jump, detail }: {
  view: LedgerView; today: string; load: JournalApi["history"]; select: (day: string) => void;
  jump: (day: string) => void; detail: (meal: Meal, entryId: string) => void;
}) {
  return <>
    <div className="spread day-bar">
      <h1>饮食日历</h1>
      <div className="row">
        <button className="secondary compact" onClick={() => jump(offsetDay(today, -1))}>昨天</button>
        <button className="secondary compact" onClick={() => select(today)}>回到今天</button>
      </div>
    </div>
    <div className="history-layout">
      <Calendar revision={JSON.stringify(view.entries)} day={view.day} today={today} load={load} select={select} />
      <DailyFoods view={view} jump={jump} detail={detail} />
    </div>
  </>;
}
