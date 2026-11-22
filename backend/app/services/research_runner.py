import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.research_specialists import RESEARCH_SPECIALISTS
from app.agents.research_tasks import build_research_task, research_task_dedupe_key
from app.core.config import Settings, get_settings
from app.database import connection
from app.database.models import (
    AnalysisRun,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
)
from app.graph.events import ProgressEvent, ProgressStatus, create_progress_event
from app.schemas.claims import ClaimsExtractionResult
from app.schemas.research import (
    ResearchFindingBatch,
    ResearchFindingProposal,
    ResearchProviderResult,
    ResearchStatus,
    ResearchTaskInput,
)
from app.services.model_providers.base import ProviderError
from app.services.model_router import ModelRouter
from app.tools.credibility import assess_credibility
from app.tools.providers import ResearchProviderRouter, build_research_providers
from app.tools.research_provider import ResearchProvider, ResearchProviderError
from app.tools.safe_fetch import UnsafeUrlError
from app.tools.source_types import classify_source_type

logger = logging.getLogger(__name__)
_MIN_RELEVANCE = 0.25
_MAX_QUERY_CHARS = 500
_TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


@dataclass(frozen=True)
class _TaskSource:
    result: ResearchProviderResult


@dataclass(frozen=True)
class _GroundedFinding:
    proposal: ResearchFindingProposal
    source: ResearchProviderResult


@dataclass
class _TaskOutcome:
    status: ResearchStatus
    sources: list[_TaskSource]
    findings: list[_GroundedFinding]
    query_count: int
    fetch_count: int
    model_call_count: int
    discarded_findings: int
    error_message: str | None = None


@dataclass
class _TaskUsage:
    query_count: int = 0
    fetch_count: int = 0
    model_call_count: int = 0


ProgressCallback = Callable[[ProgressEvent], Awaitable[None]]


def normalize_source_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("A source must use an absolute HTTP or HTTPS URL.")
    host = parsed.hostname.lower().removeprefix("www.")
    default_port = 443 if parsed.scheme.lower() == "https" else 80
    if parsed.port and parsed.port != default_port:
        host = f"{host}:{parsed.port}"
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in _TRACKING_PARAMETERS
    ]
    path = parsed.path or "/"
    return urlunsplit(
        (parsed.scheme.lower(), host, path, urlencode(sorted(query)), "")
    )


def _queries_for_task(task: ResearchTaskInput) -> list[str]:
    candidates = [
        f'"{task.entity}" "{task.claim_text}"',
        " ".join(
            item
            for item in (task.entity, task.metric or "", task.value or "", task.time_period or "")
            if item
        ),
    ]
    queries: list[str] = []
    for candidate in candidates:
        query = " ".join(candidate.split())[:_MAX_QUERY_CHARS]
        if query and query not in queries:
            queries.append(query)
    return queries


def _source_is_primary_for_task(
    source_type: str,
    task: ResearchTaskInput,
) -> bool:
    if source_type == "regulatory_filing":
        return task.agent == "financial"
    if source_type == "government":
        return task.agent in {"market", "financial", "traction"}
    if source_type == "patent_database":
        return task.agent == "product"
    if source_type == "company_website":
        return task.agent in {"financial", "traction", "product", "team"}
    return False


class ResearchCoordinator:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        providers: dict[str, ResearchProvider] | None = None,
        model_router: ModelRouter | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.providers = providers or build_research_providers(self.settings)
        self.provider_router = ResearchProviderRouter(
            self.providers,
            self.settings.research_provider_order,
        )
        self.fetch_provider = self._select_fetch_provider()
        self.model_router = model_router or ModelRouter(settings=self.settings)
        self.session_factory = session_factory or connection.AsyncSessionLocal
        self._source_write_lock = asyncio.Lock()

    def _select_fetch_provider(self) -> ResearchProvider | None:
        for name in self.settings.research_provider_order:
            provider = self.providers.get(name.lower())
            if provider is not None and provider.configured:
                return provider
        return None

    async def run(
        self,
        analysis_id: str,
        claims: ClaimsExtractionResult,
        *,
        prior_events: Sequence[ProgressEvent] = (),
        event_callback: ProgressCallback | None = None,
    ) -> list[ProgressEvent]:
        async with self.session_factory() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
        if analysis is None:
            raise RuntimeError("The analysis record is unavailable for research.")

        tasks = [
            build_research_task(analysis_id, analysis.company_name, claim)
            for claim in claims.claims
        ]
        initial_statuses = self._initial_statuses(tasks)
        await self._prepare_tasks(analysis_id, tasks, initial_statuses)

        emitted: list[ProgressEvent] = []
        next_sequence = max(
            (event.sequence for event in prior_events),
            default=0,
        )

        async def emit(message: str, event_status: ProgressStatus) -> None:
            nonlocal next_sequence
            next_sequence += 1
            event = create_progress_event(
                analysis_id=analysis_id,
                event="research_agents",
                status=event_status,
                message=message,
                sequence=next_sequence,
            )
            emitted.append(event)
            if event_callback is not None:
                await event_callback(event)

        runnable = [
            task for task in tasks if initial_statuses[task.task_id] == "queued"
        ]
        usage_by_id = {task.task_id: _TaskUsage() for task in runnable}
        semaphore = asyncio.Semaphore(max(1, self.settings.research_max_concurrency))

        async def run_bounded(task: ResearchTaskInput) -> None:
            async with semaphore:
                await self._set_running(task.task_id)
                await emit(
                    f"{task.agent} research started for claim {task.claim_id}.",
                    "running",
                )
                usage = usage_by_id[task.task_id]
                try:
                    outcome = await asyncio.wait_for(
                        self._research_task(task, usage),
                        timeout=max(1, self.settings.research_task_timeout_seconds),
                    )
                except asyncio.TimeoutError:
                    outcome = self._empty_outcome(
                        "budget_exhausted",
                        query_count=usage.query_count,
                        fetch_count=usage.fetch_count,
                        model_call_count=usage.model_call_count,
                        error_message="The research task exceeded its time budget.",
                    )
                except ResearchProviderError:
                    outcome = self._empty_outcome(
                        "provider_unavailable",
                        query_count=usage.query_count,
                        fetch_count=usage.fetch_count,
                        model_call_count=usage.model_call_count,
                        error_message="No configured research source provider was available.",
                    )
                except ProviderError:
                    outcome = self._empty_outcome(
                        "research_failed",
                        query_count=usage.query_count,
                        fetch_count=usage.fetch_count,
                        model_call_count=usage.model_call_count,
                        error_message="The configured model providers could not synthesize evidence.",
                    )
                except Exception:
                    logger.exception(
                        "Research task %s failed unexpectedly",
                        task.task_id,
                    )
                    outcome = self._empty_outcome(
                        "research_failed",
                        query_count=usage.query_count,
                        fetch_count=usage.fetch_count,
                        model_call_count=usage.model_call_count,
                        error_message="Research failed unexpectedly.",
                    )
                await self._finish_task(task, outcome)
                await emit(
                    f"{task.agent} research finished for claim {task.claim_id}: "
                    f"{outcome.status}.",
                    "running",
                )

        workers = [asyncio.create_task(run_bounded(task)) for task in runnable]
        if workers:
            done, pending = await asyncio.wait(
                workers,
                timeout=max(1, self.settings.research_max_analysis_time_seconds),
            )
            if pending:
                for worker in pending:
                    worker.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                pending_ids = {
                    task.task_id
                    for task, worker in zip(runnable, workers)
                    if worker in pending
                }
                for task in runnable:
                    if task.task_id in pending_ids:
                        await self._finish_task(
                            task,
                            self._empty_outcome(
                                "budget_exhausted",
                                query_count=usage_by_id[task.task_id].query_count,
                                fetch_count=usage_by_id[task.task_id].fetch_count,
                                model_call_count=usage_by_id[
                                    task.task_id
                                ].model_call_count,
                                error_message="The analysis research time budget was exhausted.",
                            ),
                        )
                        await emit(
                            f"{task.agent} research finished for claim {task.claim_id}: "
                            "budget_exhausted.",
                            "running",
                        )
            for worker in done:
                exception = worker.exception()
                if exception is not None:
                    raise exception

        for task in tasks:
            initial_status = initial_statuses[task.task_id]
            if initial_status in {"not_researchable", "budget_exhausted"}:
                await emit(
                    f"{task.agent} research was not run for claim {task.claim_id}: "
                    f"{initial_status}.",
                    "running",
                )
        await emit(
            f"Research agents completed: {len(runnable)} task(s) run; "
            f"{len(tasks) - len(runnable)} task(s) were not run.",
            "completed",
        )
        return emitted

    def _initial_statuses(
        self,
        tasks: list[ResearchTaskInput],
    ) -> dict[str, ResearchStatus]:
        max_tasks = max(0, self.settings.research_max_tasks_per_analysis)
        status_by_id: dict[str, ResearchStatus] = {}
        used_research_slots = 0
        for task in tasks:
            if task.agent == "not_researchable":
                status_by_id[task.task_id] = "not_researchable"
            elif used_research_slots >= max_tasks:
                status_by_id[task.task_id] = "budget_exhausted"
            else:
                status_by_id[task.task_id] = "queued"
                used_research_slots += 1
        return status_by_id

    async def _prepare_tasks(
        self,
        analysis_id: str,
        tasks: list[ResearchTaskInput],
        initial_statuses: dict[str, ResearchStatus],
    ) -> None:
        async with self.session_factory.begin() as session:
            for task in tasks:
                row = await session.get(ResearchTaskRecord, task.task_id)
                if row is None:
                    row = ResearchTaskRecord(
                        id=task.task_id,
                        analysis_id=analysis_id,
                        claim_id=task.claim_id,
                        agent=task.agent,
                        entity=task.entity,
                        metric=task.metric,
                        value=task.value,
                        time_period=task.time_period,
                        claim_type=task.claim_type,
                        dedupe_key=research_task_dedupe_key(task),
                    )
                    session.add(row)
                else:
                    row.status = "queued"
                    row.query_count = 0
                    row.fetch_count = 0
                    row.model_call_count = 0
                    row.discarded_findings = 0
                    row.error_message = None
                    row.started_at = None
                    row.finished_at = None
                await session.execute(
                    delete(ResearchFindingRecord).where(
                        ResearchFindingRecord.task_id == task.task_id
                    )
                )
                row.status = initial_statuses[task.task_id]
                if row.status != "queued":
                    row.finished_at = datetime.now(timezone.utc)
                if row.status == "not_researchable":
                    row.error_message = task.research_instructions

    async def _set_running(self, task_id: str) -> None:
        async with self.session_factory.begin() as session:
            row = await session.get(ResearchTaskRecord, task_id)
            if row is None:
                raise RuntimeError("The research task record is unavailable.")
            row.status = "running"
            row.started_at = datetime.now(timezone.utc)

    async def _research_task(
        self,
        task: ResearchTaskInput,
        usage: _TaskUsage,
    ) -> _TaskOutcome:
        if self.fetch_provider is None:
            raise ResearchProviderError(
                "No configured research source provider was available."
            )
        if (
            self.settings.research_max_queries_per_task <= 0
            or self.settings.research_max_fetches_per_task <= 0
            or self.settings.research_max_model_calls_per_task <= 0
            or self.settings.research_max_results_per_query <= 0
        ):
            return self._empty_outcome("budget_exhausted")
        search_succeeded = False
        provider_errors = 0
        search_results: list[ResearchProviderResult] = []
        for query in _queries_for_task(task)[
            : max(0, self.settings.research_max_queries_per_task)
        ]:
            usage.query_count += 1
            try:
                results = await self.provider_router.search(
                    query,
                    self.settings.research_max_results_per_query,
                )
                search_succeeded = True
                search_results.extend(results)
            except ResearchProviderError:
                provider_errors += 1

        unique_results: dict[str, ResearchProviderResult] = {}
        for result in search_results:
            try:
                key = normalize_source_url(result.url)
            except ValueError:
                continue
            unique_results.setdefault(key, result)

        if not unique_results:
            if provider_errors and not search_succeeded:
                raise ResearchProviderError("All source providers failed.")
            return self._empty_outcome(
                "no_relevant_evidence",
                query_count=usage.query_count,
            )

        sources: list[_TaskSource] = []
        for search_result in list(unique_results.values())[
            : max(0, self.settings.research_max_fetches_per_task)
        ]:
            usage.fetch_count += 1
            try:
                fetched = await self.fetch_provider.fetch(search_result.url)
            except UnsafeUrlError:
                continue
            except ResearchProviderError:
                fetched = None

            content = fetched.content if fetched and fetched.content else search_result.content
            if not content.strip():
                continue
            source_type = classify_source_type(
                fetched.url if fetched else search_result.url,
                entity=task.entity,
                provider_hint=search_result.source_type,
            )
            sources.append(
                _TaskSource(
                    ResearchProviderResult(
                        title=(
                            fetched.title
                            if fetched and fetched.title
                            else search_result.title
                        ),
                        url=fetched.url if fetched else search_result.url,
                        content=content,
                        source_type=source_type,
                        publication_date=(
                            search_result.publication_date
                            or (fetched.publication_date if fetched else None)
                        ),
                        retrieved_at=(
                            fetched.retrieved_at
                            if fetched
                            else search_result.retrieved_at
                        ),
                    )
                )
            )

        if not sources:
            return self._empty_outcome(
                "no_relevant_evidence",
                query_count=usage.query_count,
                fetch_count=usage.fetch_count,
            )

        specialist = RESEARCH_SPECIALISTS[task.agent]
        remaining_chars = 40_000
        prompt_sources: list[dict[str, str | None]] = []
        for source in sources:
            excerpt = source.result.content[:remaining_chars]
            remaining_chars -= len(excerpt)
            prompt_sources.append(
                {
                    "title": source.result.title,
                    "url": source.result.url,
                    "source_type": source.result.source_type,
                    "publication_date": source.result.publication_date,
                    "content": excerpt,
                }
            )
            if remaining_chars <= 0:
                break
        usage.model_call_count += 1
        output = await self.model_router.complete_json(
            specialist.system_prompt,
            specialist.build_prompt(task, prompt_sources),
            ResearchFindingBatch,
        )
        batch = (
            output
            if isinstance(output, ResearchFindingBatch)
            else ResearchFindingBatch.model_validate(output)
        )
        grounded: list[_GroundedFinding] = []
        discarded = 0
        seen_summaries: list[str] = []
        source_by_url = {
            normalize_source_url(source.result.url): source.result
            for source in sources
        }
        for proposal in batch.findings:
            try:
                source = source_by_url.get(normalize_source_url(proposal.source_url))
            except ValueError:
                source = None
            if (
                source is None
                or not proposal.evidence_text.strip()
                or proposal.evidence_text not in source.content
                or proposal.relevance < _MIN_RELEVANCE
            ):
                discarded += 1
                continue
            normalized_summary = " ".join(proposal.finding_summary.casefold().split())
            if any(
                SequenceMatcher(None, normalized_summary, previous).ratio() >= 0.92
                for previous in seen_summaries
            ):
                discarded += 1
                continue
            seen_summaries.append(normalized_summary)
            grounded.append(_GroundedFinding(proposal=proposal, source=source))

        return _TaskOutcome(
            status="evidence_found" if grounded else "no_relevant_evidence",
            sources=sources,
            findings=grounded,
            query_count=usage.query_count,
            fetch_count=usage.fetch_count,
            model_call_count=usage.model_call_count,
            discarded_findings=discarded,
        )

    def _empty_outcome(
        self,
        status: ResearchStatus,
        *,
        sources: list[_TaskSource] | None = None,
        query_count: int = 0,
        fetch_count: int = 0,
        model_call_count: int = 0,
        discarded_findings: int = 0,
        error_message: str | None = None,
    ) -> _TaskOutcome:
        return _TaskOutcome(
            status=status,
            sources=sources or [],
            findings=[],
            query_count=query_count,
            fetch_count=fetch_count,
            model_call_count=model_call_count,
            discarded_findings=discarded_findings,
            error_message=error_message,
        )

    async def _finish_task(
        self,
        task: ResearchTaskInput,
        outcome: _TaskOutcome,
    ) -> None:
        async with self._source_write_lock:
            async with self.session_factory.begin() as session:
                row = await session.get(ResearchTaskRecord, task.task_id)
                if row is None:
                    raise RuntimeError("The research task record is unavailable.")
                row.status = outcome.status
                row.query_count = outcome.query_count
                row.fetch_count = outcome.fetch_count
                row.model_call_count = outcome.model_call_count
                row.discarded_findings = outcome.discarded_findings
                row.error_message = outcome.error_message
                row.finished_at = datetime.now(timezone.utc)
                for grounded in outcome.findings:
                    source = await self._get_or_create_source(
                        session,
                        grounded.source,
                    )
                    proposal = grounded.proposal
                    credibility, credibility_reason = assess_credibility(
                        grounded.source.source_type,
                        grounded.source.publication_date,
                        primary_for_claim=_source_is_primary_for_task(
                            grounded.source.source_type,
                            task,
                        ),
                        claim_category=task.category,
                    )
                    limitations = (
                        "Forward-looking claims cannot be verified as facts; "
                        "available evidence describes forecasts, assumptions, or "
                        "subsequent outcomes only."
                        if task.claim_type == "forward_looking"
                        else None
                    )
                    session.add(
                        ResearchFindingRecord(
                            analysis_id=row.analysis_id,
                            claim_id=task.claim_id,
                            task_id=task.task_id,
                            source_id=source.id,
                            agent_name=task.agent,
                            finding_summary=proposal.finding_summary,
                            evidence_text=proposal.evidence_text,
                            stance=proposal.stance,
                            stance_rationale=proposal.stance_rationale,
                            source_title=grounded.source.title,
                            source_url=grounded.source.url,
                            source_type=grounded.source.source_type,
                            publication_date=grounded.source.publication_date,
                            retrieved_at=grounded.source.retrieved_at,
                            relevance=proposal.relevance,
                            credibility=credibility,
                            credibility_reason=credibility_reason,
                            research_status=outcome.status,
                            limitations=limitations,
                        )
                    )

    async def _get_or_create_source(
        self,
        session: AsyncSession,
        result: ResearchProviderResult,
    ) -> ResearchSourceRecord:
        normalized_url = normalize_source_url(result.url)
        source = await session.scalar(
            select(ResearchSourceRecord).where(
                ResearchSourceRecord.normalized_url == normalized_url
            )
        )
        credibility, reason = assess_credibility(
            result.source_type,
            result.publication_date,
            primary_for_claim=False,
            claim_category="other",
        )
        content_hash = hashlib.sha256(result.content.encode("utf-8")).hexdigest()
        if source is None:
            source = ResearchSourceRecord(
                normalized_url=normalized_url,
                url=result.url,
                title=result.title,
                source_type=result.source_type,
                publication_date=result.publication_date,
                retrieved_at=result.retrieved_at,
                content_hash=content_hash,
                credibility=credibility,
                credibility_reason=reason,
                content=result.content,
            )
            session.add(source)
            await session.flush()
        else:
            source.url = result.url
            source.title = result.title
            source.source_type = result.source_type
            source.publication_date = result.publication_date
            source.retrieved_at = result.retrieved_at
            source.content_hash = content_hash
            source.credibility = credibility
            source.credibility_reason = reason
            source.content = result.content
        return source
