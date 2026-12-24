import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AuthRequiredError,
  cancelConductor,
  getAuthStatus,
  getReadiness,
  getStatus,
  resumeConductor,
  saveLlmSettings,
  saveMcpSettings,
  saveResearchSettings,
  setActiveOwnerToken,
  getActiveOwnerToken,
  startConductor,
  uploadUserPaper,
} from './api.js';
import { hostDropMessage, isLikelyHostDropError } from './utils/hostDrop.js';
import { DEFAULT_EXTRACTION_SCHEME, isGateStep } from './constants.js';
import {
  loadClientLlmSettings,
  loadClientMcpSettings,
  loadClientResearchSettings,
  clientCredentialsReady,
  dropDisallowedBaseUrl,
  forceOpenAlexOnlyMcp,
} from './utils/clientCredentials.js';
import {
  ensureNotificationPermission,
  notifyIfGateWaiting,
  resetGateNotificationDedup,
} from './utils/browserNotifications.js';
import {
  clearPersistedSession,
  loadPersistedSession,
  persistSession,
} from './utils/sessionPersistence.js';
import { filterRejectedEntries } from './utils/paperLinks.js';
import CancelRunDialog from './components/CancelRunDialog.jsx';
import UploadPaperDialog from './components/UploadPaperDialog.jsx';
import AppShell from './components/layout/AppShell.jsx';
import { BrandTransitionProvider } from './components/layout/BrandTransition.jsx';
import PageTransition from './components/layout/PageTransition.jsx';
import SettingsDrawer from './components/SettingsDrawer.jsx';
import McpSettingsDialog from './components/McpSettingsDialog.jsx';
import MainPage from './pages/MainPage.jsx';
import SiteAccessPage from './pages/SiteAccessPage.jsx';
import RunningPage from './pages/RunningPage.jsx';
import SearchersPage from './pages/SearchersPage.jsx';
import PhaseLoadingPage from './pages/PhaseLoadingPage.jsx';
import DonePage from './pages/DonePage.jsx';
import ConfirmSearchPage from './pages/ConfirmSearchPage.jsx';
import ConfirmFormPage from './pages/ConfirmFormPage.jsx';
import SelectPapersPage from './pages/SelectPapersPage.jsx';
import WorkflowFallbackPage from './pages/WorkflowFallbackPage.jsx';
import TutorialOfferDialog from './components/TutorialOfferDialog.jsx';
import TutorialCoach from './components/TutorialCoach.jsx';
import { getTutorialStep, tutorialStepCount } from './tutorial/steps.js';

function newTag() {
  return { id: `tag_${Date.now()}`, label: 'New tag', description: '', search_terms: [] };
}

function newVariant() {
  return {
    id: `user_${Date.now()}`,
    label: 'My interpretation',
    interpretation_text: '',
    user_added: true,
  };
}

function selectedVariantsValid(variants, selectedIds) {
  if (selectedIds.length === 0) return false;
  return selectedIds.every((id) => {
    const variant = variants.find((v) => v.id === id);
    return Boolean(variant?.interpretation_text?.trim());
  });
}

function newField() {
  return { key: 'field_key', label: 'New field', type: 'string', required: false };
}

function newCriterion() {
  return {
    id: `c_${Date.now()}`,
    name: 'Criterion',
    description: '',
    weight: 0.25,
    scoring_guide: '0-1',
  };
}

export default function App() {
  const [userPrompt, setUserPrompt] = useState('');
  const [threadId, setThreadId] = useState('');
  /** Only user-typed thread id — never the server-assigned session id. */
  const userThreadIdRef = useRef('');
  const [deepSearch, setDeepSearch] = useState(false);
  const [sessionId, setSessionId] = useState('');
  const [response, setResponse] = useState(null);
  const [finalState, setFinalState] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [processing, setProcessing] = useState(false);
  const [readiness, setReadiness] = useState(null);
  const [readinessError, setReadinessError] = useState('');
  const [credentialsRevision, setCredentialsRevision] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [mcpSettingsOpen, setMcpSettingsOpen] = useState(false);
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [tutorialOfferOpen, setTutorialOfferOpen] = useState(false);
  const [tutorialActive, setTutorialActive] = useState(false);
  const [tutorialStepIndex, setTutorialStepIndex] = useState(0);
  const [tutorialDoneTab, setTutorialDoneTab] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [siteAuthRequired, setSiteAuthRequired] = useState(false);
  const [siteAuthenticated, setSiteAuthenticated] = useState(false);
  const [authBootstrapKey, setAuthBootstrapKey] = useState(0);

  const [variants, setVariants] = useState([]);
  const [selectedVariantIds, setSelectedVariantIds] = useState([]);
  const [tags, setTags] = useState([]);
  const [extractionScheme, setExtractionScheme] = useState(DEFAULT_EXTRACTION_SCHEME);
  const [relevanceForm, setRelevanceForm] = useState(null);
  const [papersOffered, setPapersOffered] = useState([]);
  const [userUploads, setUserUploads] = useState([]);
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [reinstatedPapers, setReinstatedPapers] = useState([]);
  const [selectedPaperIds, setSelectedPaperIds] = useState([]);
  const [storageMode, setStorageMode] = useState('compact');
  const [saveThreadId, setSaveThreadId] = useState('');
  const [restoringSession, setRestoringSession] = useState(() => Boolean(loadPersistedSession()));
  const gateSyncedRef = useRef(new Set());
  const statusFailCountRef = useRef(0);
  const lastRunPhaseRef = useRef('');

  const display = finalState || response;
  const step = display?.step || (sessionId ? 'running' : 'start');
  const macroPlan = display?.macro_plan;
  const progress = display?.progress;
  const jobRunning = Boolean(display?.job_running);
  // Step stays on the last gate until the background job finishes; use job_running for gates.
  const gateWaiting = isGateStep(step) && !jobRunning;

  const loadReadiness = useCallback(async () => {
    setReadinessError('');
    try {
      const data = await getReadiness();
      setReadiness(data);
      return data;
    } catch (err) {
      if (err instanceof AuthRequiredError) {
        setSiteAuthRequired(true);
        setSiteAuthenticated(false);
      }
      setReadiness(null);
      setReadinessError(err.message || String(err));
      return null;
    }
  }, []);

  const refreshAfterSettingsSaved = useCallback(async () => {
    setCredentialsRevision((value) => value + 1);
    await loadReadiness();
  }, [loadReadiness]);

  const localCredentials = useMemo(
    () => clientCredentialsReady(),
    [credentialsRevision, readiness?.client_credentials_only]
  );

  const clientCredentialsOnly = Boolean(readiness?.client_credentials_only);

  useEffect(() => {
    // Deep search is unavailable on the alpha build; never send it on a run.
    if (clientCredentialsOnly && deepSearch) {
      setDeepSearch(false);
    }
  }, [clientCredentialsOnly, deepSearch]);

  const llmReady = clientCredentialsOnly
    ? localCredentials.modelReady
    : Boolean(readiness?.model_ready);
  const databaseReady = clientCredentialsOnly
    ? localCredentials.databaseReady
    : Boolean(readiness?.database_ready);

  useEffect(() => {
    let cancelled = false;

    async function checkSiteAuth() {
      setAuthChecking(true);
      try {
        const status = await getAuthStatus();
        if (cancelled) return;
        setSiteAuthRequired(Boolean(status.required));
        setSiteAuthenticated(Boolean(status.authenticated));
      } catch (err) {
        if (cancelled) return;
        // Fail closed only when the server reports auth is required.
        setSiteAuthRequired(false);
        setSiteAuthenticated(true);
        setReadinessError(err.message || String(err));
      } finally {
        if (!cancelled) setAuthChecking(false);
      }
    }

    checkSiteAuth();
    return () => {
      cancelled = true;
    };
  }, [authBootstrapKey]);

  useEffect(() => {
    if (authChecking) return;
    if (siteAuthRequired && !siteAuthenticated) return;

    let cancelled = false;

    async function bootstrapCredentialsAndReadiness() {
      let data = null;
      try {
        data = await getReadiness();
        if (!cancelled) setReadiness(data);
      } catch (err) {
        if (!cancelled) {
          if (err instanceof AuthRequiredError) {
            setSiteAuthRequired(true);
            setSiteAuthenticated(false);
          }
          setReadiness(null);
          setReadinessError(err.message || String(err));
        }
        return;
      }

      if (data?.client_credentials_only) {
        // Alpha build only supports OpenAlex; drop any stale arXiv/S2 selection
        // so the info panel and run request match the locked-down UI.
        const databaseChanged = forceOpenAlexOnlyMcp();
        const llmChanged = dropDisallowedBaseUrl(data.llm_base_url_allowlist || []);
        if ((databaseChanged || llmChanged) && !cancelled) {
          setCredentialsRevision((value) => value + 1);
        }
        // Research prefs stay on-device only — do not push to shared server disk.
        return;
      }

      const llm = loadClientLlmSettings();
      const mcp = loadClientMcpSettings();
      const research = loadClientResearchSettings();
      try {
        if (llm) {
          await saveLlmSettings(llm, { skipConnectionTest: true });
        }
        if (mcp) {
          await saveMcpSettings(mcp, { skipConnectionTest: true });
        }
        if (research) {
          await saveResearchSettings(research);
        }
      } catch {
        // Stored credentials may be stale — user can re-save in Settings / Database.
      }
      if (!cancelled) {
        await loadReadiness();
      }
    }

    bootstrapCredentialsAndReadiness();
    return () => {
      cancelled = true;
    };
  }, [authChecking, siteAuthRequired, siteAuthenticated, authBootstrapKey, loadReadiness]);

  useEffect(() => {
    const root = document.documentElement;
    if (!tutorialActive) {
      root.classList.remove('maya-tutorial-scroll-lock');
      return undefined;
    }

    const applyScrollLock = () => {
      const panelBody = document.querySelector('.maya-main-content .maya-panel-body');
      if (panelBody) {
        root.classList.remove('maya-tutorial-scroll-lock');
      } else {
        root.classList.add('maya-tutorial-scroll-lock');
      }
    };

    applyScrollLock();
    const raf = requestAnimationFrame(applyScrollLock);
    return () => {
      cancelAnimationFrame(raf);
      root.classList.remove('maya-tutorial-scroll-lock');
    };
  }, [tutorialActive, tutorialStepIndex]);

  useEffect(() => {
    const saved = loadPersistedSession();
    if (!saved?.sessionId) {
      setRestoringSession(false);
      return undefined;
    }

    let cancelled = false;
    if (saved.ownerToken) {
      setActiveOwnerToken(saved.ownerToken);
    }

    async function restore() {
      try {
        const data = await getStatus(saved.sessionId);
        if (cancelled) return;
        applyStatusResponse(data, {
          userPrompt: saved.userPrompt,
          threadId: saved.threadId,
          ownerToken: saved.ownerToken,
        });
      } catch (err) {
        if (cancelled) return;
        clearPersistedSession();
        setActiveOwnerToken('');
        setError(err.message || String(err));
      } finally {
        if (!cancelled) setRestoringSession(false);
      }
    }

    restore();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (tutorialActive) return undefined;
    if (!sessionId) return undefined;
    if (!busy && !gateWaiting && !jobRunning) return undefined;
    let cancelled = false;
    statusFailCountRef.current = 0;

    async function tick() {
      try {
        const data = await getStatus(sessionId);
        if (cancelled) return;
        statusFailCountRef.current = 0;
        if (data.phase) lastRunPhaseRef.current = String(data.phase);
        if (data.progress?.team) {
          lastRunPhaseRef.current = String(data.progress.team);
        }
        setResponse(data);
        if (!data.job_running) {
          syncGateStateFromResponse(data);
          notifyIfGateWaiting(data);
          if (data.step === 'done') {
            setFinalState(data);
            persistSession({
              sessionId: data.session_id || sessionId,
              userPrompt: data.user_prompt || userPrompt,
              threadId: userThreadIdRef.current,
              ownerToken: getActiveOwnerToken(),
            });
            setSessionId('');
          }
          if (data.job_error || data.step === 'failed') {
            setError(data.job_error || data.error || 'Run failed');
          }
          setBusy(false);
          setProcessing(false);
        }
      } catch (err) {
        if (cancelled) return;
        statusFailCountRef.current += 1;
        const fails = statusFailCountRef.current;
        const drop = isLikelyHostDropError(err);
        // Tolerate brief blips; after several misses assume the host dropped
        // (common free-tier OOM → 502 while Team 2 was running).
        if (drop && fails < 3) {
          return;
        }
        const phaseOrTeam = lastRunPhaseRef.current || '';
        if (drop) {
          setError(
            hostDropMessage({
              phase: phaseOrTeam,
              team: phaseOrTeam,
            })
          );
        } else {
          setError(err.message || String(err));
        }
        setBusy(false);
        setProcessing(false);
      }
    }

    tick();
    const id = setInterval(tick, 1200);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [sessionId, busy, gateWaiting, jobRunning, tutorialActive, userPrompt]);

  const canStartRun =
    !tutorialActive &&
    !readinessError &&
    userPrompt.trim().length >= 3 &&
    !sessionId &&
    !busy &&
    (clientCredentialsOnly
      ? Boolean(readiness?.ready && localCredentials.ready)
      : Boolean(readiness?.ready));

  const weightSum = useMemo(() => {
    if (!relevanceForm?.criteria) return 0;
    return relevanceForm.criteria.reduce((s, c) => s + Number(c.weight || 0), 0);
  }, [relevanceForm]);

  const rejectedForG3 = useMemo(() => {
    if (display?.g3?.rejected_papers?.length) {
      return display.g3.rejected_papers;
    }
    return filterRejectedEntries(display?.research_report?.retrieved_papers);
  }, [display]);

  const gradingCountsForG3 = useMemo(() => {
    const stats = display?.research_report?.stats;
    const accepted =
      typeof stats?.graded_kept === 'number' ? stats.graded_kept : papersOffered.length;
    const rejected =
      typeof stats?.graded_rejected === 'number' ? stats.graded_rejected : rejectedForG3.length;
    return { accepted, rejected };
  }, [display, papersOffered.length, rejectedForG3.length]);

  const papersOfferedForG3 = useMemo(() => {
    const byId = new Map();
    for (const p of papersOffered) {
      const id = p.candidate?.candidate_id;
      if (id) byId.set(id, p);
    }
    for (const p of reinstatedPapers) {
      const id = p.candidate?.candidate_id;
      if (id) byId.set(id, p);
    }
    for (const p of userUploads) {
      const id = p.candidate?.candidate_id;
      if (id) byId.set(id, p);
    }
    return [...byId.values()];
  }, [papersOffered, reinstatedPapers, userUploads]);

  const reinstatedIds = useMemo(
    () => reinstatedPapers.map((p) => p.candidate?.candidate_id).filter(Boolean),
    [reinstatedPapers]
  );

  const team2Disabled = useMemo(() => {
    if (tutorialActive) return false;
    return readiness?.team2_enabled === false;
  }, [tutorialActive, readiness]);

  const sessionMeta = tutorialActive
    ? {
        threadId: 'tutorial',
        model: 'Tutorial (offline)',
        database: 'Scripted data',
      }
    : {
        threadId: display?.thread_id || threadId,
        model:
          (clientCredentialsOnly ? localCredentials.llm?.model : '') ||
          readiness?.llm_settings?.model ||
          readiness?.checks?.llm_model ||
          '—',
        database: clientCredentialsOnly
          ? 'openalex'
          : readiness?.mcp_settings?.active_source ||
            readiness?.mcp_settings?.enabled_sources?.[0] ||
            '—',
      };

  function applyTutorialStepPatch(patch) {
    if (patch.userPrompt !== undefined) setUserPrompt(patch.userPrompt);
    if (patch.deepSearch !== undefined) setDeepSearch(patch.deepSearch);
    if (patch.sessionId !== undefined) setSessionId(patch.sessionId);
    if (patch.response !== undefined) setResponse(patch.response);
    if (patch.finalState !== undefined) setFinalState(patch.finalState);
    if (patch.busy !== undefined) setBusy(patch.busy);
    if (patch.processing !== undefined) setProcessing(patch.processing);
    if (patch.error !== undefined) setError(patch.error);
    if (patch.variants !== undefined) setVariants(patch.variants);
    if (patch.selectedVariantIds !== undefined) setSelectedVariantIds(patch.selectedVariantIds);
    if (patch.tags !== undefined) setTags(patch.tags);
    if (patch.extractionScheme !== undefined) setExtractionScheme(patch.extractionScheme);
    if (patch.relevanceForm !== undefined) setRelevanceForm(patch.relevanceForm);
    if (patch.papersOffered !== undefined) setPapersOffered(patch.papersOffered);
    if (patch.selectedPaperIds !== undefined) setSelectedPaperIds(patch.selectedPaperIds);
    if (patch.tutorialDoneTab !== undefined) setTutorialDoneTab(patch.tutorialDoneTab);
    if (patch.saveThreadId !== undefined) setSaveThreadId(patch.saveThreadId);
  }

  function resetTutorialRunState() {
    setSessionId('');
    setResponse(null);
    setFinalState(null);
    setBusy(false);
    setProcessing(false);
    setError('');
    setVariants([]);
    setSelectedVariantIds([]);
    setTags([]);
    setExtractionScheme(DEFAULT_EXTRACTION_SCHEME);
    setRelevanceForm(null);
    setPapersOffered([]);
    setSelectedPaperIds([]);
    setTutorialDoneTab(null);
    setDeepSearch(false);
    setSaveThreadId('');
    gateSyncedRef.current = new Set();
  }

  function goToTutorialStep(index) {
    const clamped = Math.max(0, Math.min(index, tutorialStepCount() - 1));
    resetTutorialRunState();
    for (let i = 0; i <= clamped; i++) {
      const step = getTutorialStep(i);
      if (step) applyTutorialStepPatch(step.apply({}));
    }
    setTutorialStepIndex(clamped);
  }

  function startTutorial() {
    setTutorialOfferOpen(false);
    clearPersistedSession();
    resetGateNotificationDedup();
    userThreadIdRef.current = '';
    setThreadId('');
    setDeepSearch(false);
    setTutorialActive(true);
    setError('');
    goToTutorialStep(0);
  }

  function exitTutorial() {
    setTutorialActive(false);
    setTutorialStepIndex(0);
    setTutorialDoneTab(null);
    startOver();
  }

  function advanceTutorial() {
    const next = tutorialStepIndex + 1;
    if (next >= tutorialStepCount()) {
      exitTutorial();
      return;
    }
    goToTutorialStep(next);
  }

  function retreatTutorial() {
    if (tutorialStepIndex <= 0) return;
    goToTutorialStep(tutorialStepIndex - 1);
  }

  const tutorialStep = tutorialActive ? getTutorialStep(tutorialStepIndex) : null;

  function syncGateStateFromResponse(res) {
    const sid = res.session_id || sessionId || '';

    if (res.g1) {
      const key = `${sid}:g1`;
      if (!gateSyncedRef.current.has(key)) {
        gateSyncedRef.current.add(key);
        setVariants(res.g1.prompt_variants || []);
        setSelectedVariantIds((res.g1.prompt_variants || []).map((v) => v.id));
        setTags(JSON.parse(JSON.stringify(res.g1.tags || [])));
      }
    }
    const g2Payload =
      res.g2 || (res.pending_interrupt?.kind === 'g2' ? res.pending_interrupt.payload : null);
    if (g2Payload?.relevance_form_draft) {
      const key = `${sid}:g2`;
      if (!gateSyncedRef.current.has(key)) {
        gateSyncedRef.current.add(key);
        setRelevanceForm(JSON.parse(JSON.stringify(g2Payload.relevance_form_draft)));
      }
    }
    if (res.g3) {
      const key = `${sid}:g3`;
      if (!gateSyncedRef.current.has(key)) {
        gateSyncedRef.current.add(key);
        const offered = res.g3.papers_offered || [];
        setPapersOffered(offered);
        setReinstatedPapers([]);
        const uploads = res.user_uploads || [];
        setUserUploads(uploads);
        setSelectedPaperIds(
          [
            ...offered.map((p) => p.candidate?.candidate_id),
            ...uploads.map((p) => p.candidate?.candidate_id),
          ].filter(Boolean)
        );
      }
    }
    if (res.step === 'g_confirm' || res.memory_preview) {
      const prev = res.memory_preview || res.g_confirm || {};
      setStorageMode(prev.storage_mode_default || 'compact');
      setSaveThreadId(prev.thread_id || res.thread_id || '');
    }
  }

  function applyStatusResponse(res, saved = null) {
    setResponse(res);
    syncGateStateFromResponse(res);

    if (res.owner_token) {
      setActiveOwnerToken(res.owner_token);
    } else if (saved?.ownerToken) {
      setActiveOwnerToken(saved.ownerToken);
    }

    const nextPrompt = saved?.userPrompt ?? res.user_prompt ?? userPrompt;
    if (res.user_prompt || saved?.userPrompt) setUserPrompt(nextPrompt);
    if (saved?.threadId) {
      setThreadId(saved.threadId);
      userThreadIdRef.current = saved.threadId.trim();
    }

    const sid = res.session_id;
    if (sid) {
      persistSession({
        sessionId: sid,
        userPrompt: nextPrompt,
        threadId: userThreadIdRef.current,
        ownerToken: res.owner_token || saved?.ownerToken || getActiveOwnerToken(),
      });
    }

    if (res.job_running) {
      if (sid) setSessionId(sid);
      setBusy(true);
      setProcessing(true);
      return;
    }

    if (res.step === 'done') {
      setFinalState(res);
      setSessionId(sid || '');
      setBusy(false);
      setProcessing(false);
      return;
    }

    if (res.step === 'failed') {
      setError(res.job_error || res.error || 'Run failed');
      if (sid) setSessionId(sid);
      setBusy(false);
      setProcessing(false);
      return;
    }

    if (sid) setSessionId(sid);
    setBusy(false);
    setProcessing(false);
  }

  function applyStartOrResumeResponse(res) {
    applyStatusResponse(res);
    notifyIfGateWaiting(res);
  }

  function handleThreadChange(value) {
    setThreadId(value);
    userThreadIdRef.current = value.trim();
  }

  async function handleStart(e) {
    e?.preventDefault();
    setError('');
    setBusy(true);
    setFinalState(null);
    resetGateNotificationDedup();
    userThreadIdRef.current = threadId.trim();
    try {
      await ensureNotificationPermission();
      const res = await startConductor(userPrompt, threadId, {
        deepSearch,
        clientCredentialsOnly,
      });
      applyStartOrResumeResponse(res);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function doResume(payload) {
    if (!sessionId) return;
    setError('');
    setBusy(true);
    setProcessing(true);
    try {
      const res = await resumeConductor(sessionId, payload, { clientCredentialsOnly });
      applyStartOrResumeResponse(res);
    } catch (err) {
      setError(err.message);
      setBusy(false);
      setProcessing(false);
    }
  }

  function startOver() {
    resetGateNotificationDedup();
    gateSyncedRef.current = new Set();
    clearPersistedSession();
    const ownerToken = getActiveOwnerToken();
    if (sessionId && ownerToken && !tutorialActive) {
      cancelConductor(sessionId, ownerToken);
    }
    setActiveOwnerToken('');
    userThreadIdRef.current = '';
    setSaveThreadId('');
    setThreadId('');
    setSessionId('');
    setResponse(null);
    setFinalState(null);
    setError('');
    setProcessing(false);
    setBusy(false);
    setPapersOffered([]);
    setUserUploads([]);
    setUploadDialogOpen(false);
    setUploadBusy(false);
    setReinstatedPapers([]);
    setSelectedPaperIds([]);
  }

  const resultsReport = display?.results_report;

  const phaseLoading = useMemo(() => {
    if (!sessionId || gateWaiting) return false;
    if (busy && processing && !jobRunning) return true;
    if (busy && jobRunning && display?.phase === 'planning') return true;
    // Team 1 setup after G1 confirm (apply scheme → G2), before relevance form
    if (busy && jobRunning && step === 'g1') return true;
    return false;
  }, [sessionId, gateWaiting, busy, processing, jobRunning, display?.phase, step]);

  const jobActive = useMemo(() => {
    if (!sessionId || gateWaiting) return false;
    return busy && (jobRunning || processing) && !phaseLoading;
  }, [sessionId, gateWaiting, busy, jobRunning, processing, phaseLoading]);

  const team1Active = useMemo(() => {
    if (!jobRunning) return false;
    // Not past G2 yet — setup job (step g1) or relevance form still open (step g2, paused)
    if (step === 'g1' || (step === 'g2' && gateWaiting)) return false;
    const phase = display?.phase;
    const team = progress?.team;
    return team === 'team1' || phase === 'team1';
  }, [jobRunning, step, gateWaiting, display?.phase, progress?.team]);

  const viewKey = useMemo(() => {
    if (restoringSession) return 'restore';
    if (step === 'g_confirm' || step === 'done' || finalState) return 'done';
    if (step === 'failed') return 'failed';
    if (phaseLoading) return 'loading';
    if (team1Active) return 'searchers';
    if (jobActive) return 'running';
    if (step === 'g1' && gateWaiting) return 'g1';
    if (step === 'g2' && relevanceForm && gateWaiting) return 'g2';
    if (step === 'g3' && gateWaiting) return 'g3';
    return 'main';
  }, [
    restoringSession,
    step,
    sessionId,
    busy,
    gateWaiting,
    relevanceForm,
    finalState,
    phaseLoading,
    jobActive,
    team1Active,
  ]);

  const brandMode = viewKey === 'main' ? 'main' : 'inner';

  const showCancelRun = useMemo(() => {
    if (restoringSession) return false;
    if (tutorialActive) return true;
    if (step === 'done' || step === 'g_confirm' || finalState || step === 'failed') return false;
    return Boolean(sessionId || response?.session_id);
  }, [restoringSession, tutorialActive, step, finalState, sessionId, response?.session_id]);

  function handleConfirmCancelRun() {
    setCancelDialogOpen(false);
    if (tutorialActive) {
      exitTutorial();
    } else {
      startOver();
    }
  }

  async function handleDoneNewRun() {
    if (tutorialActive) {
      exitTutorial();
      return;
    }
    if (step === 'g_confirm' && sessionId) {
      setError('');
      setBusy(true);
      try {
        await resumeConductor(sessionId, { confirmed: false }, { clientCredentialsOnly });
      } catch (err) {
        setError(err.message || String(err));
      } finally {
        setBusy(false);
      }
    }
    startOver();
  }

  function handleSaveToMemory() {
    const tid = saveThreadId.trim();
    doResume({
      confirmed: true,
      storage_mode: storageMode,
      include_research_report: true,
      include_results_report: true,
      ...(tid ? { thread_id: tid } : {}),
    });
  }

  function handleAcceptRejected(_entry, scoredPaper) {
    const id = scoredPaper.candidate?.candidate_id;
    if (!id) return;
    setReinstatedPapers((prev) => {
      if (prev.some((p) => p.candidate?.candidate_id === id)) return prev;
      return [...prev, scoredPaper];
    });
    setSelectedPaperIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }

  function handleUnacceptRejected(id) {
    setReinstatedPapers((prev) => prev.filter((p) => p.candidate?.candidate_id !== id));
    setSelectedPaperIds((prev) => prev.filter((x) => x !== id));
  }

  function handleTogglePaper(id) {
    setSelectedPaperIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  function handleSelectAllPapers() {
    setSelectedPaperIds(papersOfferedForG3.map((p) => p.candidate?.candidate_id).filter(Boolean));
  }

  function handleSelectNonePapers() {
    setSelectedPaperIds([]);
  }

  async function handleUploadPaper({ file, title, doi, url }) {
    if (!sessionId) return;
    setError('');
    setUploadBusy(true);
    try {
      const data = await uploadUserPaper(sessionId, { file, title, doi, url });
      const scored = data.scored_paper;
      const id = data.candidate_id || scored?.candidate?.candidate_id;
      if (scored && id) {
        setUserUploads((prev) => {
          const next = prev.filter((p) => p.candidate?.candidate_id !== id);
          return [...next, scored];
        });
        setSelectedPaperIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
      }
      setUploadDialogOpen(false);
    } catch (err) {
      setError(err.message || String(err));
    } finally {
      setUploadBusy(false);
    }
  }

  function renderPage() {
    if (restoringSession) {
      return (
        <PhaseLoadingPage
          title="Restoring session"
          detail="Reconnecting to your research run…"
          {...sessionMeta}
        />
      );
    }

    if (phaseLoading) {
      return <PhaseLoadingPage response={display} {...sessionMeta} />;
    }

    if (team1Active) {
      return (
        <SearchersPage
          progress={progress}
          jobRunning={jobRunning}
          jobError={display?.job_error}
          response={display}
          macroPlan={macroPlan}
          tutorialMode={tutorialActive}
          {...sessionMeta}
        />
      );
    }

    if (jobActive) {
      return (
        <RunningPage
          progress={progress}
          jobRunning={jobRunning}
          jobError={display?.job_error}
          phase={display?.phase}
          response={display}
          macroPlan={macroPlan}
          resultsReport={resultsReport}
          tutorialMode={tutorialActive}
          {...sessionMeta}
        />
      );
    }

    if (step === 'g1') {
      return (
        <ConfirmSearchPage
          variants={variants}
          selectedIds={selectedVariantIds}
          onToggleVariant={(id) =>
            setSelectedVariantIds((prev) =>
              prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
            )
          }
          onAddVariant={() => {
            const variant = newVariant();
            setVariants((prev) => [...prev, variant]);
            setSelectedVariantIds((prev) => [...prev, variant.id]);
          }}
          onUpdateVariant={(i, field, value) =>
            setVariants((prev) => {
              const next = [...prev];
              next[i] = { ...next[i], [field]: value };
              return next;
            })
          }
          onRemoveVariant={(id) => {
            setVariants((prev) => prev.filter((v) => v.id !== id));
            setSelectedVariantIds((prev) => prev.filter((x) => x !== id));
          }}
          canSubmit={selectedVariantsValid(variants, selectedVariantIds)}
          tags={tags}
          onUpdateTag={(i, field, value) =>
            setTags((prev) => {
              const next = [...prev];
              next[i] = { ...next[i], [field]: value };
              return next;
            })
          }
          onAddTag={() => setTags((t) => [...t, newTag()])}
          onRemoveTag={(i) => setTags((t) => t.filter((_, j) => j !== i))}
          extractionScheme={extractionScheme}
          onUpdateField={(i, field, value) =>
            setExtractionScheme((s) => {
              const fields = [...(s.fields || [])];
              fields[i] = { ...fields[i], [field]: value };
              return { ...s, fields };
            })
          }
          onAddField={() =>
            setExtractionScheme((s) => ({
              ...s,
              fields: [...(s.fields || []), newField()],
            }))
          }
          onRemoveField={(i) =>
            setExtractionScheme((s) => ({
              ...s,
              fields: (s.fields || []).filter((_, j) => j !== i),
            }))
          }
          busy={busy}
          onSubmit={(e) => {
            e.preventDefault();
            doResume({
              confirmed: true,
              selected_variant_ids: selectedVariantIds,
              tags,
              extraction_scheme: extractionScheme,
              prompt_variants: variants,
            });
          }}
          {...sessionMeta}
        />
      );
    }

    if (step === 'g2' && relevanceForm) {
      return (
        <ConfirmFormPage
          relevanceForm={relevanceForm}
          weightSum={weightSum}
          onUpdateCriterion={(i, field, value) =>
            setRelevanceForm((f) => {
              const next = { ...f, criteria: [...(f.criteria || [])] };
              next.criteria[i] = { ...next.criteria[i], [field]: value };
              return next;
            })
          }
          onAddCriterion={() =>
            setRelevanceForm((f) => ({
              ...f,
              criteria: [...(f.criteria || []), newCriterion()],
            }))
          }
          onRemoveCriterion={(i) =>
            setRelevanceForm((f) => ({
              ...f,
              criteria: (f.criteria || []).filter((_, j) => j !== i),
            }))
          }
          onUpdateFormula={(v) => setRelevanceForm((f) => ({ ...f, total_score_formula: v }))}
          busy={busy}
          onSubmit={(e) => {
            e.preventDefault();
            doResume({ relevance_form: relevanceForm });
          }}
          {...sessionMeta}
        />
      );
    }

    if (step === 'g3') {
      return (
        <>
          <SelectPapersPage
            papersOffered={papersOfferedForG3}
            offeredCount={papersOffered.length}
            acceptedCount={gradingCountsForG3.accepted}
            rejectedCount={gradingCountsForG3.rejected}
            rejectedPapers={rejectedForG3}
            reinstatedIds={reinstatedIds}
            onAcceptRejected={handleAcceptRejected}
            onUnacceptRejected={handleUnacceptRejected}
            selectedIds={selectedPaperIds}
            onTogglePaper={handleTogglePaper}
            onSelectAll={handleSelectAllPapers}
            onSelectNone={handleSelectNonePapers}
            team2Disabled={team2Disabled}
            onOpenUpload={() => setUploadDialogOpen(true)}
            busy={busy}
            uploadBusy={uploadBusy}
            onSubmit={(e) => {
              e.preventDefault();
              if (team2Disabled) return;
              doResume({ confirmed: true, selected_candidate_ids: selectedPaperIds });
            }}
            {...sessionMeta}
          />
          <UploadPaperDialog
            open={uploadDialogOpen}
            busy={uploadBusy}
            onClose={() => setUploadDialogOpen(false)}
            onUpload={handleUploadPaper}
          />
        </>
      );
    }

    if (step === 'g_confirm' || step === 'done' || finalState) {
      return (
        <DonePage
          sessionId={sessionId || display?.session_id}
          display={display}
          runSummary={display?.run_summary}
          researchReport={display?.research_report}
          resultsReport={display?.results_report}
          tokenUsage={display?.token_usage}
          memorySavePending={step === 'g_confirm'}
          uploadsAvailable={Boolean(display?.uploads_available)}
          memoryEnabled={readiness?.memory_enabled !== false}
          memorySaved={Boolean(display?.run_summary?.memory_stored)}
          saveBusy={busy}
          saveThreadId={saveThreadId}
          onSaveThreadIdChange={setSaveThreadId}
          onSaveMemory={handleSaveToMemory}
          onNewRun={handleDoneNewRun}
          tutorialTab={tutorialDoneTab}
          tutorialMode={tutorialActive}
          {...sessionMeta}
        />
      );
    }

    if (step === 'failed') {
      return (
        <WorkflowFallbackPage title="Run Failed" primaryLabel="Try again >" onPrimary={startOver}>
          <p className="maya-hint">{display?.error || error}</p>
        </WorkflowFallbackPage>
      );
    }

    return (
      <MainPage
        userPrompt={userPrompt}
        onPromptChange={setUserPrompt}
        threadId={threadId}
        onThreadChange={handleThreadChange}
        deepSearch={deepSearch}
        onDeepSearchChange={setDeepSearch}
        canStart={canStartRun}
        busy={busy}
        onStart={handleStart}
        onInfoClick={() => setTutorialOfferOpen(true)}
        tutorialMode={tutorialActive}
        modelConnected={llmReady}
        databaseConnected={databaseReady}
        clientCredentialsOnly={clientCredentialsOnly}
        readinessIssues={Boolean(
          readinessError ||
          (clientCredentialsOnly
            ? !readiness?.ready || !localCredentials.ready
            : readiness && !readiness.ready)
        )}
      />
    );
  }

  return (
    <BrandTransitionProvider mode={brandMode}>
      {authChecking ? (
        <div className="maya-site-gate">
          <p className="maya-site-gate-copy">Checking access…</p>
        </div>
      ) : siteAuthRequired && !siteAuthenticated ? (
        <SiteAccessPage
          onAuthenticated={() => {
            setSiteAuthenticated(true);
            setSiteAuthRequired(true);
            setAuthBootstrapKey((value) => value + 1);
          }}
        />
      ) : (
        <AppShell
          isLanding={viewKey === 'main'}
          showCancelRun={showCancelRun}
          onCancelRun={() => setCancelDialogOpen(true)}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenMcp={() => setMcpSettingsOpen(true)}
          llmReady={llmReady}
          databaseReady={databaseReady}
        >
          <div className="maya-main-content">
            {error && step !== 'failed' ? <div className="maya-error">{error}</div> : null}
            <PageTransition pageKey={viewKey}>{renderPage()}</PageTransition>
          </div>
          <SettingsDrawer
            open={settingsOpen}
            onClose={() => setSettingsOpen(false)}
            onSaved={refreshAfterSettingsSaved}
            clientCredentialsOnly={clientCredentialsOnly}
            baseUrlAllowlist={readiness?.llm_base_url_allowlist || []}
          />
          <McpSettingsDialog
            open={mcpSettingsOpen}
            onClose={() => setMcpSettingsOpen(false)}
            onSaved={refreshAfterSettingsSaved}
            clientCredentialsOnly={clientCredentialsOnly}
          />
          <CancelRunDialog
            open={cancelDialogOpen}
            onClose={() => setCancelDialogOpen(false)}
            onConfirm={handleConfirmCancelRun}
          />
          <TutorialOfferDialog
            open={tutorialOfferOpen}
            onClose={() => setTutorialOfferOpen(false)}
            onStartTutorial={startTutorial}
          />
          {tutorialActive && tutorialStep ? (
            <TutorialCoach
              step={tutorialStep}
              stepIndex={tutorialStepIndex}
              stepCount={tutorialStepCount()}
              onContinue={advanceTutorial}
              onBack={retreatTutorial}
              canGoBack={tutorialStepIndex > 0}
              onExit={exitTutorial}
              sideMenuOpen={settingsOpen || mcpSettingsOpen}
            />
          ) : null}
        </AppShell>
      )}
    </BrandTransitionProvider>
  );
}
