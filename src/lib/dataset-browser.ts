import type {Nutrition} from "./journal";

export const states={pending:"待审核",approved:"已通过",flagged:"需复核",excluded:"已排除"};
export type State=keyof typeof states;
export const roles:Record<string,string>={angle:"其他角度",before:"餐前",after:"餐后",label:"营养表",single:"单图",other:"其他"};
export type SampleView={
  id:string;version:string;state:State;day:string;kind:"images"|"text";
  schema:number;model:string|null;corrected:boolean;original:string|null;
  corrections:(string|null)[];manual:string[];final:string;
  images:{role:string;width:number;height:number}[];
  items:{name:string;meal:string;amount:number|null;unit:string;nutrition:Nutrition;
    source:string;note:string;explicitAmount:boolean}[];
};
export type Collection={
  total:number;imageCount:number;foodCount:number;contributors:number;grants:number;
  counts:Record<State,number>;matching:number;page:number;pages:number;rows:SampleView[];
};
