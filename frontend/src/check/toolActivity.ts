/**
 * What the person reads while the agent runs a tool, by the tool's name as `turn.step` names it.
 * The backend's tests read this file and require one entry for each of the agent's tools, each
 * on a line of its own as `name: 'text',`.
 */
export const TOOL_ACTIVITY: Readonly<Record<string, string>> = {
  set_loan: 'שומר את סכום ההלוואה',
  set_rolling_plan: 'מחשב מחדש את התכנית',
  open_rolling_plan: 'בונה את התכנית',
  set_term: 'שומר את מספר החודשים',
  set_ceiling: 'שומר את התקרה להחזר החודשי',
  update_finances: 'שומר את הנתונים הכספיים',
  save_examples: 'מחשב מסלולי דוגמא',
  save_offer: 'מחשב את ההצעה',
  read_offer: 'מזהה את סוג ההצעה',
  answer_offer_amount: 'שומר את תשובת הגורם המממן',
  choose_option: 'מעדכן את ההמלצה לבחירה שלך',
  report_taken: 'מכין את ההלוואה לאישור',
  taken_paid: 'מחשב כמה שולם עד היום',
  if_prime_moves: 'מחשב את ההלוואה בשינוי הפריים',
  if_repaid_early: 'מחשב פירעון מוקדם',
  compare_terms: 'משווה בין תקופות',
  ask: 'מנסח שאלה',
  ask_term: 'מחשב את מספר החודשים',
  ask_offer: 'מכין את טופס ההצעה',
  ask_prime_average: 'מכין את טופס הממוצע',
  show_chart: 'מכין גרף של נתוני השוק',
  show_scenario: 'מחשב תרחיש',
  show_status: 'מסכם את מצב הבדיקה',
  sum_tracks: 'מסכם את המסלולים',
  track_statement: 'קורא את פירוט המסלול',
  set_mortgage_ceiling: 'שומר את ההחזר המרבי של המשכנתא',
  set_track_terms: 'מחשב את המסלולים בתקופה החדשה',
  refinance_at_average: 'מחשב מיחזור לריבית הממוצעת',
  simulate_loan: 'מחשב את ההלוואה',
  market_series: 'קורא את נתוני השוק',
}

/** What a tool is said to do in a folder planned from a bank's offer, where it differs. */
export const OFFER_TOOL_ACTIVITY: Readonly<Record<string, string>> = {
  refinance_at_average: 'משווה את ההצעה לריבית הממוצעת',
}
