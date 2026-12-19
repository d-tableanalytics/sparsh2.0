/* ─────────────────────────────────────────────────────────────
   TPSC ▸ every word of in-app help, in one place.

   Written for someone who has never seen TPSC: simple English, short sentences, and an
   example wherever a rule is not obvious. Keep it that way when you edit:
     • TIPS      the ⓘ next to a field — one or two sentences, plus an optional example.
     • GUIDES    the "How this works" steps at the top of each page.
     • HELP      the Help side panel of each page.
   tpscHelpText.test.js checks that every tip a screen asks for exists here, and that no tip
   here is unused — so renaming a field means renaming its tip id in both places.

   Examples use made-up numbers and the default setup, never a client's data.
   ───────────────────────────────────────────────────────────── */

// ── Field tips ──────────────────────────────────────────────────────────────────────────

export const TIPS = {
  // Setup ▸ Verticals
  'vertical.order': {
    text: 'The order in which verticals appear on every page and report. Lower numbers come first.',
    example: '1 for North, 2 for South.',
  },
  'vertical.code': {
    text: 'A short name used in tabs, reports and Excel files. Use letters, numbers, - or _.',
    example: 'NORTH',
  },
  'vertical.name': {
    text: 'The full name of the business unit.',
    example: 'North Region',
  },
  'vertical.departments': {
    text: 'People are counted in a vertical through their department. This is how form scores are split by vertical.',
    example: 'Add Sales and Production to North. Everyone in those two departments counts for North.',
  },
  'vertical.active': {
    text: 'Untick to stop scoring this vertical. Its past scores stay visible. This is safer than removing it.',
  },

  // Setup ▸ Metrics
  'metric.name': {
    text: 'The name shown in Data Entry, on the Scorecard and in Excel files.',
  },
  'metric.key': {
    text: 'A fixed ID used inside the system and in Excel imports. It never changes, so old values stay linked to this metric.',
  },
  'metric.partOf': {
    text: 'The score this metric feeds into. "Not scored" means the value is collected but not used in any score.',
    example: 'Customer Satisfaction Index is part of KPI Score.',
  },
  'metric.scope': {
    text: 'Each vertical: every vertical gets its own value. Company-wide: one value is entered once and used for every vertical.',
    example: 'HR DRM Score is company-wide. Training % is entered per vertical.',
  },
  'metric.appliesTo': {
    text: 'Untick a vertical if this metric does not apply to it. The metric is then left out of that vertical\'s score. It is not counted as 0.',
  },
  'metric.valueType': {
    text: 'Percentage: a number from 0 to 100. Points: a number out of the maximum you set below.',
    example: 'Customer Satisfaction Index = 8 points out of 10.',
  },
  'metric.max': {
    text: 'The highest possible value. For a percentage it is always 100.',
    example: 'With a maximum of 10, a score of 8 means 8 out of 10.',
  },
  'metric.cap': {
    text: 'If someone enters more than the maximum, the maximum is used instead.',
    example: 'Maximum 100: an entry of 105 counts as 100.',
  },
  'metric.required': {
    text: 'The month cannot be published while this is empty for any vertical, unless the person publishing gives a reason.',
  },
  'metric.source': {
    text: 'Manual entry: typed in, or imported from Excel. TPMS form or Leadership: filled in automatically when "Refresh from modules" is clicked on Data Entry.',
  },
  'metric.form': {
    text: 'The TPMS form whose average score is used for this metric.',
  },
  'metric.active': {
    text: 'Untick to stop using this metric from this version on. Months already scored are not changed.',
  },
  'metric.enterers': {
    text: 'People who can enter this metric on Data Entry. They see only the metrics assigned to them. The MD and Sparsh admins can always enter every metric.',
    example: 'Assign the HR manager to HR DRM Score.',
  },
  'metric.addDepartment': {
    text: 'Adds a score for one department to Other Score, for every vertical that holds the department. It is entered by hand for now.',
  },
  'metric.addOther': {
    text: 'Adds a new metric to the score you choose. Open it afterwards to set its scale and where its value comes from.',
  },

  // Setup ▸ Score tree
  'node.method': {
    text: 'Sum ÷ total max: adds points and turns them into a percentage. Average: a simple average. Weighted average: inputs with a bigger weight count more.',
    example: 'Sum ÷ total max with 8 of 10 and 16 of 20: 24 ÷ 30 × 100 = 80.',
  },
  'node.na': {
    text: 'Leave it out: average only the inputs that have a value. Count it as 0: an empty input pulls the score down.',
    example: 'Inputs 80 and empty. Leave it out → 80. Count it as 0 → 40.',
  },
  'node.inputs': {
    text: 'The metrics or other scores this score is built from. Use the arrows to change their order.',
  },
  'node.weight': {
    text: 'How much this input counts compared with the others. Equal weights give a simple average.',
    example: 'Weights 2 and 1 with scores 90 and 60: (90×2 + 60×1) ÷ 3 = 80.',
  },
  'node.add': {
    text: 'Adds a new score. Then add its inputs and use it as an input of another score, or pick it as the final score in Rules.',
  },

  // Setup ▸ Rules
  'rules.root': {
    text: 'The score shown as each vertical\'s TPSC. It is usually the top of the score tree.',
  },
  'rules.companyMethod': {
    text: 'How the single Company TPSC number is worked out from the verticals\' scores.',
  },
  'rules.flatRows': {
    text: 'The scores that are averaged to get the Company TPSC. Tick "each of its rows separately" to count every input of that score as its own row.',
  },
  'rules.monthMapping': {
    text: 'Leadership is scored in two-month cycles. Choose whether a cycle\'s score counts for both months or only for the last one.',
    example: 'Cycle Jun–Jul. Both months: Jun and Jul get the score. Closing month: only Jul does.',
  },
  'rules.minLeaders': {
    text: 'A vertical\'s leadership score is shown only if at least this many leaders were scored. This stops anyone from working out one person\'s score.',
    example: '3',
  },
  'rules.bands': {
    text: 'A label shown next to a score that reaches the minimum. The highest band also appears as a dashed line on the trend chart.',
    example: 'From 85: Excellent. From 70: Good.',
  },
  'rules.decimals': {
    text: 'How many decimal places scores show. Calculations use full precision. Only the result is rounded.',
    example: '2 shows 78.75.',
  },
  'rules.hodVisibility': {
    text: 'What heads of department can see on the Scorecard.',
  },
  'rules.clientConfigure': {
    text: 'When this is off, only Sparsh admins can change this setup. The MD can still view scores and enter values.',
  },

  // Setup ▸ Activate
  'activate.from': {
    text: 'The first month that uses this setup. Earlier months keep their old setup. Published months never change.',
    example: 'Pick Jul 2026 to use it from July onwards.',
  },
  'activate.note': {
    text: 'A short note on what changed and why. It is shown on the Versions tab.',
    example: 'Added Training % for the South vertical.',
  },

  // Data Entry
  'entry.month': {
    text: 'The month you are entering values for. Use the arrows to move one month back or forward.',
  },
  'entry.status': {
    text: 'Open: values can still change. Published: the month is frozen. An MD or Sparsh admin can reopen it with a reason.',
  },
  'entry.refresh': {
    text: 'Fetches the latest TPMS form and Leadership scores for this month. Values you overrode by hand are kept.',
  },
  'entry.valueOrNa': {
    text: 'A value: the score for this month. NA: there is no score this month, so it is left out of averages. NA is not the same as 0.',
  },
  'entry.value': {
    text: 'Type the score. Points are out of the metric\'s maximum. A percentage is from 0 to 100.',
  },
  'entry.overrideReason': {
    text: 'You are replacing a value that came from a module. Say why. The reason is saved with the value.',
    example: 'Late form scores corrected by HR.',
  },
  'entry.note': {
    text: 'Optional. Others see it when they point at the cell.',
  },
  'entry.file': {
    text: 'Use the file from "Excel template". Fill one row per value and keep the column headings as they are.',
  },
  'entry.publishReason': {
    text: 'Some required values are still empty. Say why you are publishing anyway. The reason is saved.',
    example: 'IT DRM score not received this month.',
  },
  'entry.reopenReason': {
    text: 'Say what needs to change. Use at least 5 characters. The reason is saved, and the published revision is kept.',
    example: 'IT DRM score corrected.',
  },

  // Scorecard
  'score.range': {
    text: 'The months to show. Use Last 3, 6 or 12 for a quick range.',
  },
  'score.table': {
    text: 'Metrics come first, then the score they feed. The final score is highlighted at the bottom. Point at a number for details.',
  },
  'score.monthStatus': {
    text: 'Provisional: not published yet, so it can still change. Published r1, r2…: frozen. The number goes up each time the month is published again.',
  },
};

// ── "How this works" steps (the ProcessGuide shape: { id, title, intro, steps[] }) ────────

export const GUIDES = {
  setup: {
    id: 'tpsc-setup',
    title: 'How TPSC setup works',
    intro: 'You change a draft. Nothing changes for anyone until you activate it.',
    steps: [
      { title: 'Start a draft', text: 'Click "Edit the current setup", or start from a template.' },
      { title: 'Verticals', text: 'Add each business unit and the departments it holds.' },
      { title: 'Metrics', text: 'Add what is scored, where each value comes from, and who enters it.' },
      { title: 'Score tree', text: 'Decide how metrics combine into scores, up to the final score.' },
      { title: 'Rules', text: 'Choose the final score, the company score, bands and who sees what.' },
      { title: 'Save and check', text: 'Click Save draft, then Check. Fix any problem shown in red.' },
      { title: 'Activate', text: 'Click Activate and pick the first month it applies to.' },
    ],
  },
  entry: {
    id: 'tpsc-entry',
    title: 'How to fill a month',
    intro: 'One month at a time. Publishing freezes the month\'s scores.',
    steps: [
      { title: 'Pick the month', text: 'Use the month box or the arrows.' },
      { title: 'Refresh from modules', text: 'MD or admin: fetch TPMS form and Leadership scores.' },
      { title: 'Enter values', text: 'Type in the grid, or fill the Excel template and import it.' },
      { title: 'Save', text: 'Click Save. Values are not kept until you save them.' },
      { title: 'Check the tiles', text: '"Required, still empty" should be 0.' },
      { title: 'Publish', text: 'MD or admin: click Publish month to freeze it.' },
    ],
  },
  scorecard: {
    id: 'tpsc-scorecard',
    title: 'How to read the scorecard',
    intro: 'Scores are worked out from the values entered on Data Entry.',
    steps: [
      { title: 'Pick the months', text: 'Use From and To, or Last 3, 6 or 12.' },
      { title: 'Pick a tab', text: 'Company, or one vertical.' },
      { title: 'Read the tiles', text: 'The latest score, the change from last month and its main parts.' },
      { title: 'Read the trend', text: 'One line per vertical. The dashed line is the top band.' },
      { title: 'Read the table', text: 'Every metric and score, month by month. Point at a number for details.' },
    ],
  },
};

/** Which setup step to highlight: no draft yet → "Start a draft"; otherwise the open tab. */
export const setupGuideStep = ({ hasDraft, tab }) => {
  if (!hasDraft) return 0;
  return { verticals: 1, metrics: 2, tree: 3, rules: 4 }[tab] ?? null;
};

/**
 * Which entry step to highlight. Published → every step done (steps.length). Unsaved
 * changes → Save. Required values missing → Enter values. Otherwise → Publish.
 */
export const entryGuideStep = ({ hasSetup, locked, dirty, missing }) => {
  if (!hasSetup) return null;
  if (locked) return GUIDES.entry.steps.length;
  if (dirty) return 3;
  if (missing > 0) return 2;
  return 5;
};

// ── Help panel ──────────────────────────────────────────────────────────────────────────

/** One vertical, one month, the default setup, made-up numbers. Checked by the test. */
export const WORKED_EXAMPLE = {
  heading: 'Example: how a vertical\'s score is worked out',
  intro: 'Made-up numbers for one vertical in one month, using the default setup. Your company\'s setup may differ. See the Score tree tab.',
  rows: [
    { label: 'KPI Score', calc: '8 + 16 + 8 + 16 + 24 = 72 points out of 90. 72 ÷ 90 × 100', result: '80' },
    { label: 'COLA / OD Score', calc: 'Leadership 80, Culture 70, Ownership 75, Accountability NA. (80 + 70 + 75) ÷ 3', result: '75' },
    { label: 'ORM Score', calc: '(KPI 80 + COLA 75) ÷ 2', result: '77.5' },
    { label: 'Other Score', calc: 'Training 90, department 70, Accounts 80, HR 85, IT 75. 400 ÷ 5', result: '80' },
    { label: 'Team Productivity Score', calc: '(ORM 77.5 + Other 80) ÷ 2', result: '78.75' },
  ],
  note: 'Accountability was NA, so it was left out. If it had been 0, COLA would be (80 + 70 + 75 + 0) ÷ 4 = 56.25, and every score above it would drop.',
};

const FAQ = [
  {
    pages: ['setup', 'entry', 'scorecard'],
    q: 'What is the difference between NA and 0?',
    a: 'NA means there is no score this month, so it is left out of averages. 0 is a real score and pulls the average down. Example: the average of 80 and NA is 80, but the average of 80 and 0 is 40.',
  },
  {
    pages: ['entry', 'scorecard'],
    q: 'Why is the Leadership score NA?',
    a: 'Leadership is scored in two-month cycles. It appears only after the cycle is published in Leadership, and only if enough leaders were scored in that vertical (see Rules ▸ Leadership score). Click "Refresh from modules" after the cycle is published.',
  },
  {
    pages: ['entry'],
    q: 'Why can I not change a value?',
    a: 'Either the month is published (frozen), or the metric is not assigned to you. An MD or Sparsh admin can reopen a month with a reason, or assign the metric to you in Setup ▸ Metrics.',
  },
  {
    pages: ['entry'],
    q: 'What is an override?',
    a: 'A value from a module (TPMS form or Leadership) that someone replaced by hand. It needs a reason, it shows in orange, and it is kept when values are refreshed. To undo it, open the cell and click "Use the module value".',
  },
  {
    pages: ['entry', 'scorecard'],
    q: 'Who can enter values?',
    a: 'The MD and Sparsh admins can enter every metric. Other people can enter only the metrics assigned to them in Setup ▸ Metrics.',
  },
  {
    pages: ['setup'],
    q: 'What is a draft?',
    a: 'A copy of the setup that only you are changing. Nobody sees the changes until you activate the draft. You can discard it at any time.',
  },
  {
    pages: ['setup', 'scorecard'],
    q: 'Will changing the setup change old months?',
    a: 'No. Published months keep their frozen numbers. Months before the "Applies from" month keep the setup they had.',
  },
  {
    pages: ['scorecard'],
    q: 'What does Provisional mean?',
    a: 'The month is not published yet. Its numbers are worked out live from the current values, so they can still change.',
  },
  {
    pages: ['scorecard'],
    q: 'How is the Company score worked out?',
    a: 'Each company row is the average of the verticals that have a value. By default, the Company TPSC is then the average of the company ORM Score and every row of Other Score. This can be changed in Setup ▸ Rules.',
  },
];

const GLOSSARY = [
  ['Vertical', 'A business unit that gets its own score, such as a region or a product line.'],
  ['Metric', 'One thing that is scored, such as Customer Satisfaction Index. A row in Data Entry.'],
  ['Score', 'A number built from metrics or other scores, such as KPI Score.'],
  ['Final score (TPSC)', 'The score at the top of the tree. It is the vertical\'s Team Productivity Score.'],
  ['Auto', 'A metric filled in from another Sparsh module when values are refreshed.'],
  ['Override', 'An auto value that someone replaced by hand, with a reason.'],
  ['NA', 'No score this month. Left out of averages, not counted as 0.'],
  ['Publish', 'Freeze a month\'s numbers. Each publish is kept as a revision (r1, r2…).'],
  ['Band', 'A label such as Excellent, shown when a score reaches a minimum.'],
];

/**
 * Each page's Help panel, as a list of sections. Section kinds:
 *   text {paras[]} · list {items[]} · steps (the page's GUIDES steps) · example · faq · glossary
 */
export const HELP = {
  setup: {
    title: 'Help: TPSC Setup',
    sections: [
      {
        kind: 'text', heading: 'What this page does',
        paras: [
          'Setup decides how TPSC is scored for this company: which verticals there are, what is measured, and how the numbers add up to one score.',
          'Every change is made on a draft. When you activate the draft, it becomes a new version that applies from the month you choose.',
        ],
      },
      { kind: 'steps', heading: 'Steps' },
      {
        kind: 'list', heading: 'Good to know',
        items: [
          'A department can sit in more than one vertical.',
          'To retire a vertical or a metric, untick Active instead of removing it. Its past scores stay easy to read.',
          'Points metrics are added up by a "Sum ÷ total max" score. Percentage metrics are averaged.',
          'Check shows problems in red (these block activation) and warnings in yellow (these do not).',
        ],
      },
      { kind: 'example' },
      { kind: 'faq', heading: 'Questions' },
      { kind: 'glossary', heading: 'Words used' },
    ],
  },
  entry: {
    title: 'Help: TPSC Data Entry',
    sections: [
      {
        kind: 'text', heading: 'What this page does',
        paras: [
          'Here you fill in one month\'s values. Some values come from other Sparsh modules automatically. The rest are typed in or imported from Excel.',
          'When the month is complete, an MD or Sparsh admin publishes it. Publishing freezes the scores shown on the Scorecard.',
        ],
      },
      { kind: 'steps', heading: 'Steps' },
      {
        kind: 'list', heading: 'Colours in the grid',
        items: [
          'Green number: came from a module (TPMS form or Leadership).',
          'Orange number: a module value replaced by hand (an override).',
          '— : not entered yet.',
          'NA: no score this month. Left out of averages.',
          '· : this metric does not apply to this vertical.',
        ],
      },
      {
        kind: 'list', heading: 'Importing from Excel',
        items: [
          'Click "Excel template" to download a file for this month.',
          'Fill one row per value. Do not change the column headings.',
          'Click Import, choose the file and click Preview. You see every change before anything is saved.',
          'If any row has a problem, nothing is imported. Fix the rows listed and try again.',
        ],
      },
      { kind: 'faq', heading: 'Questions' },
      { kind: 'glossary', heading: 'Words used' },
    ],
  },
  scorecard: {
    title: 'Help: TPSC Scorecard',
    sections: [
      {
        kind: 'text', heading: 'What this page shows',
        paras: [
          'The Team Productivity Score of the company and of each vertical, month by month, with every metric and score that makes it up.',
          'Published months show their frozen numbers. Months not yet published are marked Provisional.',
        ],
      },
      { kind: 'steps', heading: 'Steps' },
      {
        kind: 'list', heading: 'Reading the table',
        items: [
          'Metrics come first, then the score they feed, shaded.',
          'The final score is the highlighted row at the bottom.',
          'NA: no score that month. Point at it to see why.',
          'Point at a score to see how many of its inputs had a value.',
          'Excel downloads the months shown, with one sheet per tab. PDF downloads only the tab you are on.',
        ],
      },
      { kind: 'example' },
      { kind: 'faq', heading: 'Questions' },
      { kind: 'glossary', heading: 'Words used' },
    ],
  },
};

export const faqFor = (page) => FAQ.filter((f) => f.pages.includes(page));
export { GLOSSARY };
