import { DEFAULT_EXTRACTION_SCHEME } from "../constants.js";
import {
  TUTORIAL_MACRO_PLAN,
  TUTORIAL_MACRO_PLAN_CONFIRM,
  TUTORIAL_MACRO_PLAN_DONE,
  TUTORIAL_MACRO_PLAN_TEAM2,
  TUTORIAL_MEMORY_PREVIEW,
  TUTORIAL_PROMPT,
  TUTORIAL_RELEVANCE_FORM,
  TUTORIAL_RESEARCH_REPORT,
  TUTORIAL_RESULTS_REPORT,
  TUTORIAL_RUN_SUMMARY,
  TUTORIAL_SCORED_PAPERS,
  TUTORIAL_SEARCH_MISSIONS,
  TUTORIAL_TAGS,
  TUTORIAL_THREAD_ID,
  TUTORIAL_TOKEN_USAGE,
  TUTORIAL_VARIANTS,
} from "./data.js";

const PAPERS_IDS = TUTORIAL_SCORED_PAPERS.map((p) => p.candidate.candidate_id);

/**
 * @typedef {object} TutorialHighlight
 * @property {string} target - CSS selector for [data-tutorial="…"]
 * @property {string} [label]
 * @property {"callout"} [variant] - Sidebar pointer callout style
 *
 * @typedef {object} TutorialStep
 * @property {string} id
 * @property {string} title
 * @property {string} body
 * @property {TutorialHighlight[]} highlights
 * @property {(ctx: object) => object} apply - Returns partial App state patch
 */

export const TUTORIAL_STEPS = [
  {
    id: "main",
    title: "Welcome to MAYA",
    body:
      "MAYA turns a research question into a guided literature review. This tutorial uses the fixed prompt “AI in education” and walks through every stage. No model or database is contacted. Deep search is enabled here to show how MAYA can follow references from accepted papers.",
    highlights: [
      { target: "search-card", label: "Your question" },
      { target: "deep-search-toggle", label: "Deep search" },
      { target: "sidebar-settings", label: "Settings", variant: "callout" },
      { target: "sidebar-database", label: "Database", variant: "callout" },
    ],
    apply: () => ({
      userPrompt: TUTORIAL_PROMPT,
      deepSearch: true,
      sessionId: "",
      response: null,
      finalState: null,
      busy: false,
      processing: false,
      error: "",
    }),
  },
  {
    id: "plan-loading",
    title: "Macro plan",
    body:
      "The Conductor loads prior memory (if any), then plans Team 1 (search & score) and Team 2 (full-text analysis & draft).",
    highlights: [{ target: "phase-loading", label: "Planning" }],
    apply: () => ({
      sessionId: TUTORIAL_THREAD_ID,
      busy: true,
      processing: true,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "planning",
        phase: "planning",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: true,
        macro_plan: TUTORIAL_MACRO_PLAN,
        progress: { team: "conductor", phase: "planning" },
      },
      finalState: null,
    }),
  },
  {
    id: "g1-variants",
    title: "Gate 1 — Interpretations",
    body:
      "The Prompt Handler proposes ways to read your question. You choose which angles Team 1 should search for.",
    highlights: [{ target: "g1-variants", label: "Interpretations" }],
    apply: () => ({
      busy: false,
      processing: false,
      variants: TUTORIAL_VARIANTS,
      selectedVariantIds: TUTORIAL_VARIANTS.map((v) => v.id),
      tags: TUTORIAL_TAGS,
      extractionScheme: DEFAULT_EXTRACTION_SCHEME,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "g1",
        phase: "await_g1",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: false,
        macro_plan: TUTORIAL_MACRO_PLAN,
        g1: {
          prompt_variants: TUTORIAL_VARIANTS,
          tags: TUTORIAL_TAGS,
          relevance_form_draft: TUTORIAL_RELEVANCE_FORM,
        },
        example_extraction_scheme: DEFAULT_EXTRACTION_SCHEME,
      },
    }),
  },
  {
    id: "g1-tags",
    title: "Gate 1 — Search tags",
    body:
      "Tags bundle keywords for each search mission. The Research Manager turns variants + tags into parallel Searcher tasks.",
    highlights: [{ target: "g1-tags", label: "Search tags" }],
    apply: () => ({}),
  },
  {
    id: "g2-form",
    title: "Gate 2 — Relevance rubric",
    body:
      "You confirm how papers will be scored: criteria, weights, and the formula Grader and Scorer agents use.",
    highlights: [{ target: "g2-criteria", label: "Scoring criteria" }],
    apply: () => ({
      relevanceForm: TUTORIAL_RELEVANCE_FORM,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "g2",
        phase: "await_g2",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: false,
        macro_plan: TUTORIAL_MACRO_PLAN,
        g2: { relevance_form_draft: TUTORIAL_RELEVANCE_FORM },
      },
    }),
  },
  {
    id: "team1-search",
    title: "Team 1 — Searchers",
    body:
      "Searcher agents query the literature database in parallel. Each mission maps to one interpretation + tag set.",
    highlights: [{ target: "search-missions", label: "Search missions" }],
    apply: () => ({
      busy: true,
      processing: true,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "team1",
        phase: "team1",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: true,
        macro_plan: TUTORIAL_MACRO_PLAN,
        search_started_at: "2020-01-01T00:00:00.000Z",
        search_elapsed_sec: 8,
        progress: {
          team: "team1",
          phase: "team1",
          agent_id: "searcher",
          searcher_count: 2,
          search_tasks_planned: 2,
          search_tasks_completed: 2,
          papers_retrieved: 3,
          papers_after_dedupe: 3,
          search_missions: TUTORIAL_SEARCH_MISSIONS,
        },
      },
    }),
  },
  {
    id: "team1-grade",
    title: "Team 1 — Graders",
    body:
      "Graders read abstracts and decide keep/reject against your extraction scheme before expensive scoring.",
    highlights: [{ target: "grader-progress", label: "Grader progress" }],
    apply: () => ({
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "team1",
        phase: "team1",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: true,
        macro_plan: TUTORIAL_MACRO_PLAN,
        search_elapsed_sec: 14,
        progress: {
          team: "team1",
          phase: "team1",
          agent_id: "grader",
          grader_count: 2,
          grader_batches_total: 1,
          grader_batches_done: 1,
          papers_graded_kept: 3,
          papers_graded_rejected: 0,
          search_missions: TUTORIAL_SEARCH_MISSIONS,
        },
      },
    }),
  },
  {
    id: "team1-score",
    title: "Team 1 — Scorers",
    body:
      "Scorers rank kept papers against your relevance rubric. Top papers are offered for full-text analysis.",
    highlights: [{ target: "scorer-progress", label: "Scorer progress" }],
    apply: () => ({
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "team1",
        phase: "team1",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: true,
        macro_plan: TUTORIAL_MACRO_PLAN,
        search_elapsed_sec: 20,
        progress: {
          team: "team1",
          phase: "team1",
          agent_id: "scorer",
          scorer_count: 2,
          scorer_batches_total: 1,
          scorer_batches_done: 1,
          papers_scored: 3,
          search_missions: TUTORIAL_SEARCH_MISSIONS,
        },
        research_report: TUTORIAL_RESEARCH_REPORT,
      },
    }),
  },
  {
    id: "g3-select",
    title: "Gate 3 — Select papers",
    body:
      "Choose which scored papers Team 2 Researchers should read in full and highlight for your question. Papers discovered through reference-following are marked with a Deep search badge and show which accepted paper cited them.",
    highlights: [{ target: "g3-papers", label: "Paper selection" }],
    apply: () => ({
      busy: false,
      processing: false,
      papersOffered: TUTORIAL_SCORED_PAPERS,
      selectedPaperIds: PAPERS_IDS,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "g3",
        phase: "await_g3",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: false,
        macro_plan: TUTORIAL_MACRO_PLAN_TEAM2,
        g3: { papers_offered: TUTORIAL_SCORED_PAPERS },
        research_report: TUTORIAL_RESEARCH_REPORT,
      },
    }),
  },
  {
    id: "team2-run",
    title: "Team 2 — Researchers",
    body:
      "Researchers fetch full PDFs, identify relevant passages, and validate highlight quotes. A draft ranks findings.",
    highlights: [{ target: "agent-progress", label: "Agent progress" }],
    apply: () => ({
      busy: true,
      processing: true,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "team2",
        phase: "team2",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: true,
        macro_plan: TUTORIAL_MACRO_PLAN_TEAM2,
        progress: {
          team: "team2",
          phase: "team2",
          agent_id: "researcher",
          researchers_completed: 2,
          researchers_planned: 3,
        },
        results_report: {
          ...TUTORIAL_RESULTS_REPORT,
          ranked_papers: TUTORIAL_RESULTS_REPORT.ranked_papers.slice(0, 2),
          paper_views: TUTORIAL_RESULTS_REPORT.paper_views.slice(0, 2),
        },
      },
    }),
  },
  {
    id: "memory-save",
    title: "Final gate — Save to memory",
    body:
      "After Team 2 finishes, MAYA asks whether to save the run under a thread id. Saved runs can be reused as memory for future research sessions.",
    highlights: [{ target: "memory-save-gate", label: "Memory save" }],
    apply: () => ({
      busy: false,
      processing: false,
      tutorialDoneTab: "summary",
      saveThreadId: TUTORIAL_THREAD_ID,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "g_confirm",
        phase: "await_g_confirm",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: false,
        macro_plan: TUTORIAL_MACRO_PLAN_CONFIRM,
        research_report: TUTORIAL_RESEARCH_REPORT,
        results_report: TUTORIAL_RESULTS_REPORT,
        token_usage: TUTORIAL_TOKEN_USAGE,
        memory_preview: TUTORIAL_MEMORY_PREVIEW,
        g_confirm: TUTORIAL_MEMORY_PREVIEW,
        run_elapsed_sec: 38,
      },
    }),
  },
  {
    id: "done-summary",
    title: "Results — Summary",
    body:
      "The run report lists papers found, analysis status, memory status, and links. Token usage is tracked per agent.",
    highlights: [{ target: "done-tabs", label: "Result tabs" }],
    apply: () => ({
      busy: false,
      processing: false,
      finalState: null,
      response: {
        session_id: TUTORIAL_THREAD_ID,
        thread_id: TUTORIAL_THREAD_ID,
        step: "done",
        phase: "done",
        user_prompt: TUTORIAL_PROMPT,
        deep_search_enabled: true,
        job_running: false,
        macro_plan: TUTORIAL_MACRO_PLAN_DONE,
        research_report: TUTORIAL_RESEARCH_REPORT,
        results_report: TUTORIAL_RESULTS_REPORT,
        run_summary: TUTORIAL_RUN_SUMMARY,
        token_usage: TUTORIAL_TOKEN_USAGE,
        run_elapsed_sec: 38,
      },
    }),
  },
  {
    id: "done-highlights",
    title: "Results — Highlights",
    body:
      "Each paper shows validated quotes from the full text, why they matter, and an optional highlighted PDF download.",
    highlights: [{ target: "done-highlights", label: "Paper highlights" }],
    apply: () => ({
      tutorialDoneTab: "papers",
    }),
  },
  {
    id: "done-finish",
    title: "Tutorial complete",
    body:
      "You have seen the full MAYA workflow. Start a live run anytime with your own question — connect a model and database first.",
    highlights: [{ target: "done-new-run", label: "New run" }],
    apply: () => ({
      tutorialDoneTab: "summary",
    }),
  },
];

export function getTutorialStep(index) {
  return TUTORIAL_STEPS[index] ?? null;
}

export function tutorialStepCount() {
  return TUTORIAL_STEPS.length;
}
