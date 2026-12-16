export interface TapsGoalSnapshot {
  currentAmount: number;
  goalAmount: number;
}

export function parseTapsGoalFromHtml(html: string): TapsGoalSnapshot | null;
export function fetchLiveTapsGoal(url?: string): Promise<TapsGoalSnapshot | null>;
