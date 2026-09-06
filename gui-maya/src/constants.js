export const PLAN_STEP_LABELS = {
  memory_retrieve: 'Load prior work',
  team1_research: 'Literature search & scoring',
  team2_results: 'Full-text analysis & draft',
  memory_store: 'Save to memory',
};

export const DEFAULT_EXTRACTION_SCHEME = {
  version: '1',
  fields: [
    { key: 'population', label: 'Population / setting', type: 'string', required: true },
    { key: 'method', label: 'Method / intervention', type: 'string', required: true },
    { key: 'outcome', label: 'Outcome measured', type: 'string', required: false },
    {
      key: 'study_type',
      label: 'Study type',
      type: 'enum',
      required: false,
      enum_values: ['RCT', 'cohort', 'review', 'benchmark', 'other'],
    },
  ],
};

export const GATE_TITLES = {
  g1: 'Confirm search plan',
  g2: 'Relevance scoring form',
  g3: 'Select papers to analyze',
  g_confirm: 'Save run to memory',
};

export function isGateStep(step) {
  return step === 'g1' || step === 'g2' || step === 'g3' || step === 'g_confirm';
}

export const GRADER_MODE_OPTIONS = [
  {
    id: 'balanced',
    label: 'Balanced',
    description:
      'Recommended default — keeps clearly relevant papers and requires abstract evidence for borderline ones.',
  },
  {
    id: 'strict',
    label: 'Strict',
    description:
      'Smallest result set — rejects borderline papers early and only keeps those above your score cutoff.',
  },
  {
    id: 'open',
    label: 'Open',
    description:
      'Widest search — keeps peripheral and background papers so you can filter by score afterward.',
  },
];
