import { useEffect, useState } from "react";
import { CheckCircle2, Trash2, Undo2 } from "lucide-react";
import { useJournal } from "@/client/use-journal";
import { beijingDate, beijingMeal, estimatedPortion, shortDate, type Entry, type Meal } from "@/lib/journal";
import { amountText, dailyRecords, mealName, nutritionText, summary } from "@/lib/presentation";
import type { Action, JournalApi } from "@/lib/contracts";
import type { Views } from "./views";
import { FoodEditor, MealPicker } from "./record/FoodEditor";
import { Brand, ErrorNotice, Sheet } from "./ui";

type Panel =
  | { kind: "record"; meal: Meal; amend: boolean }
  | { kind: "meal"; meal: Meal; initialId?: string; deleted?: string }
  | { kind: "deleteMeal"; meal: Meal }
  | { kind: "edit" | "delete"; entry: Entry }
  | { kind: "goals" | "account" | "settle" | "library" };

function notice(action: Action) {
  switch (action.kind) {
    case "save":
      if (action.status === "trial") return "试算已保存，确认后计入累计";
      if (action.changes.length === 1 && !action.changes[0].entryId) {
        const { food } = action.changes[0];
        const estimate = food.source === "estimate" || estimatedPortion(food) ? "约 " : "";
        if (food.nutrition.kcal !== null && (food.fromLibrary || food.official || food.source === "label")) {
          return food.name + " " + amountText(food) + " · " + estimate + nutritionText("kcal", food.nutrition.kcal) + " 千卡";
        }
      }
      return mealName(action.meal) + (action.changes.some(change => change.entryId) ? "已更新" : "已记录");
    case "remember": return "已保存到食品库，未计入摄入";
    case "answerSuggestion": return action.accept ? "已加入食品库" : "仅保留记餐记录";
    case "forget": return "已从食品库移除";
    case "confirm": return "试算已入账";
    case "skip": return action.skipped ? "已标为未吃" : "已取消未吃";
    case "undo": return "已撤销上一步";
    case "dish": return "菜名词表已更新";
    case "measure": return "食品换算已更新";
    case "acceptReference": return "已加入营养库";
    case "habit": return "饮食习惯已更新";
    case "estimateSettings": return "估算温度已保存";
    case "goals": return "每日目标已更新";
    case "delete": return "已删除记录";
    case "reviseDay": return "已更新当日记录";
    case "deleteMeal": return "已删除整餐";
  }
}

function EditEntry({ entry, save }: { entry: Entry; save: (action: Action) => void }) {
  const [meal, setMeal] = useState(entry.meal);
  return <div className="stack">
    <MealPicker value={meal} onChange={setMeal} />
    <FoodEditor initial={entry} buttonText="保存修改" submit={food => save({
      kind: "save", meal, day: entry.day, status: entry.status, changes: [{ entryId: entry.id, food }],
    })} />
  </div>;
}

export function DayBites({ api, views, replaceHistory=false }: { replaceHistory?:boolean; api: JournalApi; views: Views }) {
  const { Navigation, DayBar, Summary, MealDetail, MealList, TrialList, Settlement, Goals, FoodLibrary, History, Login, Profile, RecordForm } = views;
  const journal = useJournal(api);
  const { view, account, busy, error, run, read, resetError } = journal;
  const [panel, setPanel] = useState<Panel>();
  const [inHistory, setInHistory] = useState(false);
  useEffect(() => {
    function syncPage() {
      setInHistory(window.location.hash === "#history");
      setPanel(undefined);
      window.scrollTo({ top: 0 });
    }
    syncPage();
    window.addEventListener("hashchange", syncPage);
    return () => window.removeEventListener("hashchange", syncPage);
  }, []);
  const [message, setMessage] = useState("");
  const [today, setToday] = useState(beijingDate);

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(""), 4500);
    return () => window.clearTimeout(timer);
  }, [message]);

  useEffect(() => {
    if (!account) { setPanel(undefined); setMessage(""); }
  }, [account]);

  useEffect(() => {
    if (panel || !view || busy) return;
    function sync() {
      const current = beijingDate();
      if (current !== today) {
        if (view?.day === today) void run(() => read(current));
        setToday(current);
      }
    }
    sync();
    window.addEventListener("focus", sync);
    const timer = window.setInterval(sync, 30_000);
    return () => { window.removeEventListener("focus", sync); window.clearInterval(timer); };
  }, [today, panel, busy, view, run, read]);

  if (account === null) return <Login error={error} busy={busy} login={journal.initialize} />;
  if (!account || !view) return <main className="center"><div className="stack"><Brand />
    {error ? <><ErrorNotice message={error} /><button className="primary" onClick={() => journal.initialize()}>重试</button></> : <p>正在打开账本…</p>}
  </div></main>;

  const { day, undoToken } = view;
  const { recorded, groups, trials } = dailyRecords(view);
  function open(next?: Panel) { resetError(); setMessage(""); setPanel(next); }
  function showHistory() {
    open();
    if (replaceHistory) {
      window.history.replaceState(window.history.state,"","#history");
      setInHistory(true);
      window.scrollTo(0,0);
    } else if (!inHistory) window.location.hash = "history";
  }
  function showLedger() {
    if (inHistory) {
      if(replaceHistory)window.history.replaceState(window.history.state,"","#ledger");
      else window.history.pushState(null, "", window.location.pathname + window.location.search);
      setInHistory(false);
      window.scrollTo({ top: 0 });
    }
  }
  const jump = (date: string) => run(async () => { await read(date); open(); showLedger(); });
  const settle = async (date: string) => { await read(date); showLedger(); open({ kind: "settle" }); };
  const add = (meal: Meal, amend = false) => open({ kind: "record", meal, amend });
  const detail = (meal: Meal, initialId?: string) => open({ kind: "meal", meal, initialId });
  function closePanel() {
    if (panel?.kind === "deleteMeal") return detail(panel.meal);
    if (panel?.kind === "delete" && panel.entry.status === "recorded") return detail(panel.entry.meal, panel.entry.id);
    open();
  }
  const actions = {
    edit: (entry: Entry) => open({ kind: "edit", entry }),
    remove: (entry: Entry) => open({ kind: "delete", entry }),
  };
  async function save(action: Action) {
    await journal.write(action);
    if (!["goals", "remember", "forget"].includes(action.kind)) showLedger();
    open();
    setMessage(notice(action));
    if (action.kind === "save" && action.status === "trial") window.scrollTo({ top: 0 });
  }
  const commit = (action: Action) => run(() => save(action));
  const undo = undoToken ? () => commit({ kind: "undo", token: undoToken }) : undefined;

  function removeFromMeal(meal: Meal, entry?: Entry) {
    const items = groups.find(group => group.id === meal)!.items;
    const index = items.findIndex(item => item.id === entry?.id);
    const adjacent = entry ? items[index + 1] ?? items[index - 1] : undefined;
    const action: Action = entry ? { kind: "delete", entryId: entry.id }
      : { kind: "deleteMeal", day, meal, entryIds: items.map(item => item.id) };
    run(async () => {
      await journal.write(action);
      open({ kind: "meal", meal, initialId: adjacent?.id, deleted: notice(action) });
    });
  }

  function content(current: Panel) {
    if (!view || !account) return;
    switch (current.kind) {
      case "account": return <Profile account={account} enabled={view.analysisEnabled} logout={journal.logout} library={() => open({ kind: "library" })} />;
      case "library": return <FoodLibrary products={view.products ?? []} commit={commit} run={run} provider={view.analysisProvider}
        resetError={resetError} scanLabel={view.analysisEnabled ? api.scanLabel : undefined} />;
      case "goals": return <Goals goals={view.goals} save={goals => commit({ kind: "goals", goals })} />;
      case "settle": return <Settlement view={view} today={today} />;
      case "edit": return <EditEntry entry={current.entry} save={commit} />;
      case "delete":
      case "deleteMeal": {
        const entry = current.kind === "delete" ? current.entry : undefined;
        const meal = current.kind === "deleteMeal" ? current.meal : current.entry.meal;
        const items = groups.find(group => group.id === meal)!.items;
        return <div className="stack">
          {entry ? <p>确定删除「{entry.name} {amountText(entry)}」吗？</p> : <>
            <p>确定删除 {shortDate(day)}{mealName(meal)}的全部 {items.length} 项记录吗？共 {summary(items).value("kcal")} kcal。</p>
            <p className="muted">待确认的试算和食品库会保留。删除后可撤销。</p>
          </>}
          <div className="row equal"><button className="secondary" onClick={closePanel}>取消</button>
            <button className="danger" onClick={() => entry?.status === "trial"
              ? commit({ kind: "delete", entryId: entry.id }) : removeFromMeal(meal, entry)}>确认删除</button></div>
        </div>;
      }
      case "meal": {
        const group = groups.find(item => item.id === current.meal)!;
        return <>
          {current.deleted && <div className="spread meal-deleted" role="status">
            <span>{current.deleted}</span>
            {undoToken && <button onClick={() => run(async () => {
              await journal.write({ kind: "undo", token: undoToken });
              detail(group.id);
            })}><Undo2 size={15} />撤销</button>}
          </div>}
          <MealDetail group={group} goals={view.goals} initialId={current.initialId} {...actions} add={add} skip={() =>
            commit({ kind: "skip", day, meal: group.id, skipped: !group.skipped })} />
        </>;
      }
      case "record": return <RecordForm {...{ api, view, run, save, settle, busy, resetError }}
        cache={journal.cache} initialMeal={current.meal} amend={current.amend} />;
    }
  }
  const titles = {
    library: "我的食品库", account: "我的账户", goals: "每日目标", settle: shortDate(day) + "结算", deleteMeal: "删除整餐",
    meal: panel?.kind === "meal" ? mealName(panel.meal) + "详情" : "", edit: "编辑记录", delete: "删除记录",
    record: panel?.kind === "record" && panel.amend ? "补图或更正" : "记一笔",
  };
  return <>
    <Navigation inHistory={inHistory} today={today} account={account.name} disabled={busy} add={() => add(beijingMeal())}
      open={kind => kind === "history" ? showHistory() : open({ kind })} jump={jump} />
    <main className="container">
      <fieldset disabled={busy}>
        {!panel && <ErrorNotice message={error} />}
        {inHistory ? <History view={view} today={today} load={api.history}
          select={date => run(() => read(date))} jump={jump} detail={detail} /> : <>
        <DayBar day={day} today={today} jump={jump} history={showHistory} settle={() => run(() => settle(day))} />
        <Summary entries={recorded} goals={view.goals} openGoals={() => open({ kind: "goals" })} />
        <TrialList groups={trials} {...actions} confirm={entry => commit({ kind: "confirm", entryId: entry.id })} />
        <MealList key={day} groups={groups} {...actions} undo={undo} detail={detail} add={add} />
        </>}
      </fieldset>
    </main>
    {panel && <Sheet key={panel.kind} title={titles[panel.kind]} wide={panel.kind === "settle"}
      headerAction={panel.kind === "meal" && recorded.some(item => item.meal === panel.meal) &&
        <button className="delete-meal" disabled={busy} onClick={() => open({ kind: "deleteMeal", meal: panel.meal })}>
          <Trash2 size={16} />删除整餐
        </button>}
      error={error} busy={busy} close={closePanel}>{content(panel)}</Sheet>}
    {message && <div className="toast" role="status"><CheckCircle2 size={18} />{message}
      {undo && <button disabled={busy} onClick={undo}><Undo2 size={15} />撤销</button>}</div>}
  </>;
}
