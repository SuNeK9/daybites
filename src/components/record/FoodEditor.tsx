import { useState } from "react";
import {
  categoryLabels, emptyNutrition, meals, nextAmount, nutritionFields, trackedFields, scaleNutrition, unitSchema,
  weightLabels, type Entry, type Food, type Meal, type Nutrition,
} from "@/lib/journal";

export function MealPicker({ value, onChange }: { value: Meal; onChange: (meal: Meal) => void }) {
  return <div className="segments" aria-label="餐次">{meals.map(({ id, label }) =>
    <button type="button" aria-pressed={value === id} key={id} onClick={() => onChange(id)}>{label}</button>)}</div>;
}

export function NutritionFields({ value, onChange, placeholder, extended = false }: {
  extended?: boolean;
  value: Nutrition; onChange: (nutrition: Nutrition) => void; placeholder: string;
}) {
  return <div className="nutrition-fields">{(extended ? trackedFields : nutritionFields).map(({ key, label, unit }) =>
    <label key={key}>{label} <small>{unit}</small>
      <input type="number" inputMode="decimal" min={0} max={100000} step="any" value={value[key] ?? ""} placeholder={placeholder}
        onChange={event => onChange({ ...value, [key]: event.target.value === "" ? null : event.target.valueAsNumber })} />
    </label>)}</div>;
}

export function FoodEditor({ initial, submit, buttonText }: {
  initial?: Entry; submit: (food: Food) => void; buttonText: string;
}) {
  const [amount, setAmount] = useState(initial?.amount?.toString() ?? "");
  const [unit, setUnit] = useState<Food["unit"]>(initial?.unit ?? "g");
  const [reference, setReference] = useState<Food | undefined>(initial);
  const [label, setLabel] = useState(false);
  const [basisAmount, setBasisAmount] = useState("100");
  const [nutrition, setNutrition] = useState(initial?.nutrition ?? emptyNutrition);
  const scaled = reference && Number(amount) > 0 && reference.amount !== Number(amount)
    ? nextAmount(reference, Number(amount)) : reference;
  const values = scaled?.nutrition ?? nutrition;

  return <form className="stack" onSubmit={event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const quantity = amount ? Number(amount) : null;
    const basis = label ? { amount: Number(basisAmount), unit, nutrition: values } : scaled?.basis;
    submit({
      name: String(data.get("name")).trim(), amount: quantity, unit,
      weight: data.get("weight") as Food["weight"], category: data.get("category") as Food["category"],
      nutrition: label && basis && quantity ? scaleNutrition(values, quantity / basis.amount) : values,
      fromLibrary: scaled?.fromLibrary, official: scaled?.official,
      research: !label && scaled?.name === String(data.get("name")).trim() ? scaled?.research : undefined,
      basis, source: label ? "label" : scaled?.source ?? "manual",
      explicitAmount: quantity !== null && (initial?.amount !== quantity || initial.unit !== unit || initial.explicitAmount),
      note: String(data.get("note")).trim(),
    });
  }}>
    <div className="row">
      <label className="grow">食物名称<input name="name" required maxLength={100} defaultValue={initial?.name} placeholder="例如 蒸蛋" /></label>
      <label>类别<select name="category" defaultValue={initial?.category}>
        {Object.entries(categoryLabels).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
    </div>
    <div className="row">
      <label className="grow">实际吃下<input type="number" inputMode="decimal" placeholder="份量" required={!!initial?.amount || !initial || label}
        min={0.001} max={50000} step="any" value={amount} onChange={event => setAmount(event.target.value)} /></label>
      <label>单位<select value={unit} onChange={event => {
        setUnit(event.target.value as Food["unit"]);
        setReference(undefined);
        setNutrition(emptyNutrition);
      }}>{(label ? ["g","mL","份"] : unitSchema.options).map(option => <option key={option}>{option}</option>)}</select></label>
      <label>口径<select name="weight" defaultValue={initial?.weight}>
        {Object.entries(weightLabels).map(([key, title]) => <option value={key} key={key}>{title || "不指定"}</option>)}
      </select></label>
    </div>
    <label className="check"><input type="checkbox" checked={label} onChange={event => {
      setLabel(event.target.checked);
      if (event.target.checked && unit !== "g" && unit !== "mL") setUnit("份");
      setReference(undefined);
      setNutrition(emptyNutrition);
    }} />按营养标签换算</label>
    {label ? <label>标签每多少 {unit} · 同步存入食品库<input type="number" min={0.001} max={50000} step="any" required inputMode="decimal"
      value={basisAmount} onChange={event => setBasisAmount(event.target.value)} /></label>
      : <p className="muted">填写这笔实际吃下的营养总量，未知可留空。{initial && "改份量会按原单位换算，换单位请重填。"}</p>}
    <NutritionFields extended value={values} onChange={next => {
      setReference(undefined);
      setNutrition(next);
    }} placeholder="未知" />
    <label>备注<input name="note" maxLength={300} defaultValue={initial?.note} placeholder="选填，例如去皮、少油" /></label>
    <button className="primary">{buttonText}</button>
  </form>;
}
