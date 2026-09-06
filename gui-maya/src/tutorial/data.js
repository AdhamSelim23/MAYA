/** Fixed scripted content for tutorial mode — no LLM or database. */

export const TUTORIAL_PROMPT = 'AI in education';

export const TUTORIAL_THREAD_ID = 'tutorial-demo';

const PAPERS = [
  {
    candidate_id: 'tut_cand_01',
    title: 'Large Language Models for Education: A Survey',
    abstract:
      'Survey of LLMEdu technologies, integration pathways, and challenges for improving teaching quality, education models, and teacher roles.',
    source_db: 'openalex',
    found_by_task_id: 'tut_task_1',
    doi: '10.48550/arxiv.2405.13001',
    url: 'https://arxiv.org/abs/2405.13001',
    raw_source_id: '2405.13001',
    year: 2024,
    authors: ['H. Xu', 'W. Gan', 'Z. Qi', 'J. Wu', 'P. S. Yu'],
  },
  {
    candidate_id: 'tut_cand_02',
    title: 'A comprehensive AI policy education framework for university teaching and learning',
    abstract:
      'Study of generative AI perceptions in Hong Kong universities proposing an AI Ecological Education Policy Framework across Pedagogical, Governance, and Operational dimensions.',
    source_db: 'openalex',
    found_by_task_id: 'tut_task_2',
    doi: '10.1186/s41239-023-00408-3',
    url: 'https://doi.org/10.1186/s41239-023-00408-3',
    year: 2023,
    authors: ['C. K. Y. Chan'],
  },
  {
    candidate_id: 'tut_cand_03',
    title: 'Raising Student Completion Rates with Adaptive Curriculum and Contextual Bandits',
    abstract:
      'Adaptive intelligent tutoring system using contextual bandits; a randomized controlled trial reports superior exercise completion rates and improved student engagement.',
    source_db: 'openalex',
    doi: '10.48550/arxiv.2207.14003',
    url: 'https://arxiv.org/abs/2207.14003',
    raw_source_id: '2207.14003',
    year: 2022,
    authors: ['R. Belfer', 'E. Kochmar', 'I. V. Serban'],
    found_by_task_id: 'ds_tut_task_1',
    deep_search_source_title: 'Large Language Models for Education: A Survey',
    deep_search_parent_citation_count: 2,
    deep_search_parent_influential: true,
  },
];

const TUTORIAL_PDF_META = [
  { pdf_url: 'https://arxiv.org/pdf/2405.13001.pdf', pdf_source: 'arxiv' },
  {
    pdf_url: 'https://link.springer.com/content/pdf/10.1186/s41239-023-00408-3.pdf',
    pdf_source: 'publisher',
  },
  { pdf_url: 'https://arxiv.org/pdf/2207.14003.pdf', pdf_source: 'arxiv' },
];

function scored(candidate, score, rationale) {
  return {
    candidate,
    relevance_score: score,
    criterion_scores: [
      { criterion_id: 'c_relevance', score, rationale },
      {
        criterion_id: 'c_evidence',
        score: score - 0.05,
        rationale: 'Peer-reviewed empirical focus.',
      },
    ],
    scorer_rationale: rationale,
    scorer_notes: '',
    extracted: { population: 'students', method: 'AI tutoring', outcome: 'learning gains' },
  };
}

export const TUTORIAL_VARIANTS = [
  {
    id: 'tut_var_1',
    label: 'Classroom LLM tools',
    interpretation_text:
      'Focus on how generative AI is used directly by teachers and students in classrooms.',
  },
  {
    id: 'tut_var_2',
    label: 'Policy & ethics',
    interpretation_text:
      'Emphasize governance, fairness, and institutional policies for AI in education.',
  },
];

export const TUTORIAL_TAGS = [
  {
    id: 'tag_llm',
    label: 'LLM classroom use',
    description: 'Generative models supporting instruction or student writing.',
    search_terms: ['large language model', 'generative AI', 'classroom'],
  },
  {
    id: 'tag_ethics',
    label: 'Ethics & policy',
    description: 'Responsible deployment and institutional guardrails.',
    search_terms: ['AI ethics education', 'policy', 'fairness'],
  },
  {
    id: 'tag_adaptive',
    label: 'Adaptive learning',
    description: 'Personalized feedback and intelligent tutoring systems.',
    search_terms: ['adaptive learning', 'intelligent tutoring', 'MOOC'],
  },
];

export const TUTORIAL_RELEVANCE_FORM = {
  criteria: [
    {
      id: 'c_relevance',
      name: 'Topical fit',
      description: 'How directly the paper addresses AI in education.',
      weight: 0.4,
      scoring_guide: '0 = unrelated, 1 = core topic',
    },
    {
      id: 'c_evidence',
      name: 'Empirical evidence',
      description: 'Strength of evaluation, datasets, or classroom studies.',
      weight: 0.35,
      scoring_guide: '0 = opinion only, 1 = rigorous study',
    },
    {
      id: 'c_recency',
      name: 'Recency',
      description: 'Preference for work published in the last three years.',
      weight: 0.25,
      scoring_guide: '0 = dated, 1 = very recent',
    },
  ],
  total_score_formula: 'weighted_sum',
};

export const TUTORIAL_SCORED_PAPERS = [
  scored(PAPERS[0], 0.91, 'Broad LLMEdu survey on integrating LLMs into teaching and learning.'),
  scored(PAPERS[1], 0.86, 'Empirical higher-ed AI policy framework with governance dimensions.'),
  scored(PAPERS[2], 0.78, 'RCT evidence for adaptive curriculum raising completion rates.'),
];

export const TUTORIAL_MACRO_PLAN = {
  steps: [
    { step_id: 'memory_retrieve', status: 'completed', label: 'Load prior work' },
    { step_id: 'team1_research', status: 'running', label: 'Literature search & scoring' },
    { step_id: 'team2_results', status: 'pending', label: 'Full-text analysis & draft' },
    { step_id: 'memory_store', status: 'pending', label: 'Save to memory' },
  ],
};

export const TUTORIAL_MACRO_PLAN_TEAM2 = {
  steps: [
    { step_id: 'memory_retrieve', status: 'completed', label: 'Load prior work' },
    { step_id: 'team1_research', status: 'completed', label: 'Literature search & scoring' },
    { step_id: 'team2_results', status: 'running', label: 'Full-text analysis & draft' },
    { step_id: 'memory_store', status: 'pending', label: 'Save to memory' },
  ],
};

export const TUTORIAL_MACRO_PLAN_CONFIRM = {
  steps: [
    { step_id: 'memory_retrieve', status: 'completed', label: 'Load prior work' },
    { step_id: 'team1_research', status: 'completed', label: 'Literature search & scoring' },
    { step_id: 'team2_results', status: 'completed', label: 'Full-text analysis & draft' },
    {
      step_id: 'memory_store',
      status: 'running',
      label: 'Save to memory',
      reason: 'Runs only after G_confirm (Phase C5)',
    },
  ],
};

export const TUTORIAL_MACRO_PLAN_DONE = {
  steps: [
    { step_id: 'memory_retrieve', status: 'completed', label: 'Load prior work' },
    { step_id: 'team1_research', status: 'completed', label: 'Literature search & scoring' },
    { step_id: 'team2_results', status: 'completed', label: 'Full-text analysis & draft' },
    { step_id: 'memory_store', status: 'completed', label: 'Save to memory' },
  ],
};

export const TUTORIAL_SEARCH_MISSIONS = [
  {
    task_id: 'tut_task_1',
    variant_label: 'Classroom LLM tools',
    goal: 'Find empirical studies on generative AI used by teachers and students in classrooms (writing support, lesson planning, tutoring).',
    query: 'large language model classroom education generative AI writing',
    anchor_tag_labels: ['LLM classroom use', 'Ethics & policy'],
    angle_tag_labels: ['LLM classroom use'],
    tag_labels: ['LLM classroom use', 'Adaptive learning'],
    status: 'completed',
    papers_found: 2,
  },
  {
    task_id: 'tut_task_2',
    variant_label: 'Policy & ethics',
    goal: 'Find policy and ethics guidance for deploying AI tutors and automated feedback in universities.',
    query: 'AI ethics higher education policy tutoring fairness',
    anchor_tag_labels: ['LLM classroom use', 'Ethics & policy'],
    angle_tag_labels: ['Ethics & policy'],
    tag_labels: ['Ethics & policy'],
    status: 'completed',
    papers_found: 1,
  },
];

function tutorialHighlight(paperIndex, quote, why) {
  const cid = PAPERS[paperIndex].candidate_id;
  return {
    highlight_id: `tut_hl_${paperIndex}_1`,
    section_id: 'sec_1',
    quote,
    what_it_is: 'Key finding',
    why_relevant: why,
    candidate_id: cid,
  };
}

export const TUTORIAL_PAPER_VIEWS = TUTORIAL_SCORED_PAPERS.map((sp, i) => {
  const highlights = [
    tutorialHighlight(
      i,
      i === 0
        ? 'LLMs have shown great promise in improving teaching quality, changing education models, and modifying teacher roles.'
        : i === 1
          ? 'This framework is organized into three dimensions: Pedagogical, Governance, and Operational.'
          : 'Our model leads to superior completion rates and significantly improved student engagement when compared to other approaches.',
      'Directly supports the tutorial question on AI in education.'
    ),
  ];
  return {
    candidate_id: sp.candidate.candidate_id,
    title: sp.candidate.title,
    executive_summary:
      i === 0
        ? 'Surveys LLMEdu technologies, benefits, and open challenges for schools and universities.'
        : i === 1
          ? 'Proposes an AI Ecological Education Policy Framework from Hong Kong university stakeholder data.'
          : 'Reports an RCT where contextual-bandit scheduling raised completion and engagement.',
    analysis_status: 'ok',
    fulltext_access: 'full_pdf',
    pdf_url: TUTORIAL_PDF_META[i].pdf_url,
    pdf_source: TUTORIAL_PDF_META[i].pdf_source,
    doi: sp.candidate.doi,
    url: sp.candidate.url,
    highlights,
    sections: [
      {
        section_id: 'sec_1',
        title: 'Findings',
        text: highlights[0].quote,
        order: 0,
        highlights,
      },
    ],
  };
});

const TUTORIAL_RANKED_DESCRIPTORS = [
  {
    brief_descriptor: 'Survey of LLMEdu integration, technologies, and teacher-role implications',
    rank_reason:
      'Highlight cites teaching-quality and education-model impacts; breadth of LLM-in-education coverage supports ranking above single-country policy or tutoring-RCT studies.',
    results_rank_score: 0.94,
  },
  {
    brief_descriptor: 'AI Ecological Education Policy Framework from 457 students and 180 staff',
    rank_reason:
      'Pedagogical, Governance, and Operational dimensions give actionable university policy guidance; fewer quantitative learning-outcome claims than the survey or RCT.',
    results_rank_score: 0.88,
  },
  {
    brief_descriptor: 'Contextual-bandit adaptive curriculum with RCT completion gains',
    rank_reason:
      'Highlight documents superior completion rates and engagement in a controlled trial; narrower intelligent-tutoring scope than cross-field LLM surveys.',
    results_rank_score: 0.81,
  },
];

export const TUTORIAL_DRAFT_MARKDOWN = `## Results

### Research question
**AI in education** — how generative and adaptive AI tools are deployed in classrooms and universities, and what evidence exists for learning outcomes, teacher workload, and responsible use.

### Overview
Team 1 search and scoring retained **three papers** after grading and relevance ranking. Team 2 Researchers read full PDFs, extracted validated highlights, and this draft re-ranks findings using that full-text evidence (not abstracts alone).

| Paper | Team 1 score | Results rank | Highlights |
| --- | --- | --- | --- |
| ${PAPERS[0].title.slice(0, 48)}… | 0.91 | 1 | 1 |
| ${PAPERS[1].title.slice(0, 48)}… | 0.86 | 2 | 1 |
| ${PAPERS[2].title.slice(0, 48)}… | 0.78 | 3 | 1 |

### Cross-cutting themes

**1. Integrating large language models into education (LLMEdu)**
The top-ranked survey maps how LLMs are applied across education sectors. The retained highlight stresses that LLMs can **improve teaching quality**, **change education models**, and **modify teacher roles**—core strategic questions for institutions piloting generative tools.

**2. University AI policy and governance**
Chan’s framework synthesizes student and staff perceptions from Hong Kong universities into **Pedagogical, Governance, and Operational** dimensions. It pairs pedagogy with accountability (privacy, security, training) rather than treating AI adoption as a tooling decision alone.

**3. Adaptive tutoring beyond generative chat**
Belfer, Kochmar, and Serban evaluate a contextual-bandit intelligent tutoring system in a **randomized controlled trial**, reporting **superior completion rates** and **higher engagement** versus alternative schedulers. This anchors the set with quantitative evidence outside LLM chat interfaces.

### Ranked synthesis

#### 1. ${PAPERS[0].title}
Xu et al. review LLMEdu technologies, integration processes, and future optimization paths. The highlight on teaching quality and changing teacher roles supports ranking this survey first for breadth. **Limitation:** survey synthesis aggregates heterogeneous primary studies with varying evaluation rigor.

#### 2. ${PAPERS[1].title}
Chan proposes an AI Ecological Education Policy Framework grounded in mixed-methods campus data. The three-dimension highlight is directly usable for committee charters and syllabus policies. Less outcome measurement than the RCT, hence a lower results rank despite high policy relevance.

#### 3. ${PAPERS[2].title}
This AIED 2022 paper combines model-based reinforcement learning (LinUCB) with live student traffic. The completion-and-engagement highlight is the strongest controlled-trial claim in the set, though findings come from an intelligent tutoring context rather than generative writing tools.

### Methods represented
- Structured literature survey (LLMEdu)
- Mixed-methods policy framework (quantitative + qualitative campus study)
- Randomized controlled trial with contextual-bandit activity scheduling

### Gaps and limitations
- Few longitudinal studies beyond one academic term
- Limited overlap between K-12 generative pilots and university policy papers
- Underrepresentation of non-English classrooms and low-resource school contexts
- One failed or partial analysis would trigger a "partial" results status in live runs (none in this tutorial set)

### Implications for practitioners
1. **Map LLMEdu pilots** to teaching-quality and teacher-role impacts using the survey’s integration checklist.
2. **Adopt a three-dimension AI policy** (Pedagogical, Governance, Operational) before campus-wide GenAI rollout.
3. **Evaluate adaptive tutors with RCT-style metrics** where completion and engagement are primary success criteria.

### Suggested next steps
- Run a follow-up search on **teacher professional development** for classroom LLM use
- Deep-search references from the systematic review for primary empirical studies
- Compare institutional policies across EU and North American higher-ed case studies

---
*Draft generated by Team 2 Draft Generator from validated PDF highlights. Tutorial mode — scripted content.*`;

export const TUTORIAL_RESULTS_REPORT = {
  status: 'ok',
  user_prompt: TUTORIAL_PROMPT,
  source_research_status: 'ok',
  selected_candidate_ids: PAPERS.map((p) => p.candidate_id),
  papers_analyzed_count: 3,
  ranked_papers: TUTORIAL_SCORED_PAPERS.map((sp, i) => ({
    rank: i + 1,
    candidate_id: sp.candidate.candidate_id,
    title: sp.candidate.title,
    brief_descriptor: TUTORIAL_RANKED_DESCRIPTORS[i].brief_descriptor,
    rank_reason: TUTORIAL_RANKED_DESCRIPTORS[i].rank_reason,
    team1_relevance_score: sp.relevance_score,
    results_rank_score: TUTORIAL_RANKED_DESCRIPTORS[i].results_rank_score,
    highlight_count: 1,
    fulltext_access: 'full_pdf',
    analysis_status: 'ok',
  })),
  draft_markdown: TUTORIAL_DRAFT_MARKDOWN,
  paper_analyses_summary: TUTORIAL_PAPER_VIEWS.map((v) => ({
    candidate_id: v.candidate_id,
    title: v.title,
    analysis_status: 'ok',
    highlight_count: 1,
  })),
  paper_views: TUTORIAL_PAPER_VIEWS,
  stats: {
    papers_offered: 3,
    papers_selected: 3,
    analysis_tasks_planned: 3,
    analysis_tasks_failed: 0,
    papers_analyzed_ok: 3,
    papers_analyzed_partial: 0,
    papers_analyzed_failed: 0,
    total_highlights: 3,
  },
  failed_tasks: [],
  notes_for_conductor:
    'Re-ranked after full-text review: LLMEdu survey leads on breadth; Chan policy framework elevated for governance audiences; contextual-bandit RCT retained for completion-rate evidence.',
};

export const TUTORIAL_RESEARCH_REPORT = {
  user_prompt: TUTORIAL_PROMPT,
  status: 'ok',
  papers: TUTORIAL_SCORED_PAPERS,
  retrieved_papers: TUTORIAL_SCORED_PAPERS.map((sp) => ({
    candidate: sp.candidate,
    relevance_score: sp.relevance_score,
    decision: 'keep',
  })),
  search_diagnostics: [],
  notes: 'Tutorial scripted search — no live database.',
};

export const TUTORIAL_MEMORY_PREVIEW = {
  thread_id: TUTORIAL_THREAD_ID,
  storage_mode_default: 'compact',
  summary:
    'Save this run so a future MAYA session can reuse the research question, selected papers, highlights, and final synthesis.',
};

export const TUTORIAL_TOKEN_USAGE = {
  by_agent: [
    {
      agent_id: 'prompt_handler',
      team: 'team1',
      input_tokens: 420,
      output_tokens: 180,
      total_tokens: 600,
      calls: 1,
      api_calls: 0,
      estimated_calls: 1,
    },
    {
      agent_id: 'grader',
      team: 'team1',
      input_tokens: 2400,
      output_tokens: 320,
      total_tokens: 2720,
      calls: 1,
      api_calls: 0,
      estimated_calls: 1,
    },
    {
      agent_id: 'scorer',
      team: 'team1',
      input_tokens: 2100,
      output_tokens: 280,
      total_tokens: 2380,
      calls: 1,
      api_calls: 0,
      estimated_calls: 1,
    },
    {
      agent_id: 'researcher',
      team: 'team2',
      input_tokens: 12000,
      output_tokens: 900,
      total_tokens: 12900,
      calls: 3,
      api_calls: 0,
      estimated_calls: 3,
    },
    {
      agent_id: 'draft_generator',
      team: 'team2',
      input_tokens: 3200,
      output_tokens: 450,
      total_tokens: 3650,
      calls: 1,
      api_calls: 0,
      estimated_calls: 1,
    },
  ],
  input_tokens: 20120,
  output_tokens: 2130,
  total_tokens: 22250,
  calls: 7,
  estimated_calls: 7,
};

export const TUTORIAL_RUN_SUMMARY = {
  user_prompt: TUTORIAL_PROMPT,
  memory_stored: true,
  research_status: 'ok',
  results_status: 'ok',
  ranked_count: 3,
  notes: 'Tutorial mode — scripted demo with no live model or database. Memory save is simulated.',
  top_papers: TUTORIAL_SCORED_PAPERS.map((sp) => ({
    title: sp.candidate.title,
    relevance_score: sp.relevance_score,
  })),
};
