import { FoodLibrary } from "./settings/FoodLibrary";
import { Navigation, DayBar } from "./Navigation";
import { Summary } from "./journal/Summary";
import { MealDetail, MealList, TrialList } from "./journal/Meals";
import { Settlement } from "./journal/Settlement";
import { History } from "./journal/History";
import { Goals, Login, Profile } from "./settings/Panels";
import { RecordForm } from "./record/RecordForm";

// Replace one view at the page boundary without changing navigation or state.
export const defaultViews = {
  Navigation, DayBar, Summary, MealDetail, MealList, TrialList, Settlement,
  Goals, FoodLibrary, History, Login, Profile, RecordForm,
};
export type Views = typeof defaultViews;
